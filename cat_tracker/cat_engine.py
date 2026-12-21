"""CAT capture engine: one chosen passage plus the in-chat assistant's proposals in, a few checked items out. Never writes.

Shared by every capture mode (by hand now; the live listener reuses it as is; the nightly sweep adds its own proposer).

  * No separate model call is made here. The assistant already in the conversation has the passage, so it proposes items
    by calling the `cat_catch` tool with them as arguments. CAT sends nothing to another chat, provider or destination, and there is no provider to pick or
    fall back from. (The nightly sweep, card 2, runs as a Hermes cron job with an explicit model: see NIGHTLY NOTE in
    cat_chat.py.)
  * The proposals are untrusted. Every one is re-checked against the stored passage itself (from Hermes's own session
    store, or the text the owner pasted with the command): a suggestion whose quote is not a word-for-word piece of
    one message is thrown away, and so is any unknown kind. An owner is kept only when the quote itself shows that
    person doing it (not just receiving it); a due date only when the quote itself holds a date or day. Nothing in a
    quote can start a bot, a card or a message.
"""
import hashlib
import re
import time

KINDS = ('idea', 'decision', 'todo', 'project_update', 'new_project')
KIND_WORDS = {'idea': 'Idea', 'decision': 'Decision', 'todo': 'To-do', 'project_update': 'Project update',
              'new_project': 'New project'}
MAX_ITEMS = 5
QUOTE_MIN, QUOTE_MAX = 8, 300
TITLE_MAX = 90


class CaptureRefused(RuntimeError):
    """The capture could not run (no model, model refused, nothing readable). The message is plain words."""


# ---------------------------------------------------------------- text helpers

def squash(text):
    """Whitespace-collapsed text: the only difference a quote check forgives."""
    return re.sub(r'\s+', ' ', str(text)).strip()


def quote_hash(quote):
    """Stable fingerprint of a quote (what skip memory remembers)."""
    return hashlib.sha256(squash(quote).casefold().encode('utf-8')).hexdigest()[:32]


def item_key(source_id, quote):
    """The idempotency key of one catch: the same source and the same words always give the same key."""
    return 'cat:' + hashlib.sha256((str(source_id) + '\n' + squash(quote)).encode('utf-8')).hexdigest()[:32]


FIRST_PERSON = {'i', 'me', 'myself'}
FIRST_PERSON_PROMISE = re.compile(r"\bI(?:'ll|’ll| will| can| am going to|'m going to|’m going to| need to| should| must| plan to| promise to)\b")
OWNER_LABEL = re.compile(r'(?:assigned to|assign(?: it)? to|owner(?: is|:)?|owned by|handled by|done by|taken by|responsible:?|lead:?)\s*$')
RECIPIENT_BEFORE = re.compile(r'\b(?:to|for|with|from|cc|ask|asks|tell|email|send|ping|remind|show|thank|thanks)\s*$')
DOES_IT_AFTER = re.compile(r"(?:will|'ll|’ll|can|should|must|to\b|is going to|is to|has to|needs to|agreed|promised|owns|is responsible|is handling|is taking|takes)")
DUE_WORDS = re.compile(r'\b(?:today|tonight|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun'
                       r'|(?:next|this|end of|by the end of)\s+(?:week|month|quarter|year|day)|eod|eow|eom|q[1-4]'
                       r'|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?'
                       r'|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|\d{4}-\d{2}-\d{2}|in\s+\d+\s+(?:day|week|month)s?)\b', re.I)


def stated_owner(owner, quote, speaker):
    """The person who will DO the thing, only when the quote itself shows it; else None (an uncertain owner is left out).

    "I'll send the guide to Dana" is the speaker's promise: Dana is the recipient, not the owner. """
    o = squash(owner or '')
    if not o or len(o) > 60:
        return None
    if o.casefold() in FIRST_PERSON:
        return ('you' if speaker == 'user' else 'the assistant') if FIRST_PERSON_PROMISE.search(quote) else None
    if len(o) < 2:
        return None
    for m in re.finditer(r'(?<!\w)' + re.escape(o) + r'(?!\w)', quote, re.I):
        before = quote[:m.start()].rstrip().casefold()
        after = quote[m.end():].lstrip(' ,:').casefold()
        if OWNER_LABEL.search(before):
            return o
        if RECIPIENT_BEFORE.search(before):
            continue
        if DOES_IT_AFTER.match(after):
            return o
    return None


def stated_due(due, quote):
    """A due date only when the quote itself holds a day or date; the words are the speaker's own."""
    d = squash(due or '')
    if not d or len(d) > 60 or d.casefold() not in quote.casefold() or not DUE_WORDS.search(d):
        return None
    return d


def clean_title(text):
    t = squash(re.sub(r'[\x00-\x1f\x7f]', ' ', str(text or '')))
    t = t.lstrip('-–—•*#> ').strip()          # a title can never read as a command-line flag or a heading
    return (t[:TITLE_MAX - 1].rstrip() + '…') if len(t) > TITLE_MAX else t


# ---------------------------------------------------------------- what a proposal looks like

ITEM_SCHEMA = {
    'type': 'object',
    'properties': {
        'kind': {'type': 'string', 'enum': list(KINDS)},
        'title': {'type': 'string', 'description': 'A short plain title.'},
        'quote': {'type': 'string', 'description': 'One or two sentences copied EXACTLY, character for character, from a single message of the chat (no label such as "User:").'},
        'owner': {'type': ['string', 'null'], 'description': 'Only if the chat states who will DO it (never the person it is sent to), else null.'},
        'due': {'type': ['string', 'null'], 'description': 'Only if the chat states a day or date, copied in its words, else null.'},
        'project': {'type': ['string', 'null'], 'description': 'Exactly one known project name if it clearly belongs there, else null.'},
        'first_step': {'type': ['string', 'null'], 'description': 'Only for new_project.'},
    },
    'required': ['kind', 'title', 'quote'],
}

IN_CHAT_LABEL = 'the assistant in this chat'


# ---------------------------------------------------------------- checking what came back

def verify(parsed, messages, known_projects=()):
    """(kept items, rejected count). Re-checks everything the model said against the passage itself."""
    literal = [(role, str(text)) for role, text in messages]       # quotes are matched against the text exactly as it was written
    projects = {squash(p).casefold(): squash(p) for p in known_projects if p}
    kept, seen, rejected = [], set(), 0
    for raw in (parsed.get('items') if isinstance(parsed, dict) else None) or []:
        if not isinstance(raw, dict) or len(kept) >= MAX_ITEMS:
            rejected += 1
            continue
        kind, quote = raw.get('kind'), raw.get('quote') if isinstance(raw.get('quote'), str) else ''
        title = clean_title(raw.get('title'))
        if kind not in KINDS or not title or not (QUOTE_MIN <= len(quote) <= QUOTE_MAX):
            rejected += 1
            continue
        speaker = next((r for r, t in literal if quote in t), None)      # verbatim inside ONE message: exact characters, spaces and line breaks, case and all
        if speaker is None:
            rejected += 1
            continue
        h = quote_hash(quote)
        if h in seen:
            continue
        seen.add(h)

        item = {'kind': kind, 'title': title, 'quote': quote, 'said_by': 'you' if speaker == 'user' else 'the assistant',
                'owner': stated_owner(raw.get('owner'), quote, speaker), 'due': stated_due(raw.get('due'), quote),
                'project': projects.get(squash(raw.get('project') or '').casefold()),
                'first_step': clean_title(raw.get('first_step')) if kind == 'new_project' and raw.get('first_step') else None}
        kept.append(item)
    return kept, rejected


def capture(messages, proposals, known_projects=(), source_id='paste', skipped=(), handled=()):
    """Check one set of proposals against one passage. messages = [(role, text)], user/assistant only. Writes nothing.

    proposals = the list of item dicts the in-chat assistant gave. skipped = quote hashes the owner already skipped;
    handled = item keys already saved. Both are quietly left out."""
    if not messages:
        raise CaptureRefused('There was no text to look through.')
    if not isinstance(proposals, list):
        raise CaptureRefused('The suggestions could not be read, so nothing was caught.')
    items, rejected = verify({'items': proposals}, messages, known_projects)
    out, hidden = [], 0
    skipped, handled = set(skipped), set(handled)
    for it in items:
        it['hash'] = quote_hash(it['quote'])
        it['key'] = item_key(source_id, it['quote'])
        it['code'] = it['key'][4:10]
        if it['hash'] in skipped or it['key'] in handled:
            hidden += 1
            continue
        out.append(it)
    return {'items': out, 'rejected': rejected, 'hidden': hidden, 'model': IN_CHAT_LABEL, 'source_id': source_id,
            'at': int(time.time())}
