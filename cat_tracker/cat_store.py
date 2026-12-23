"""CAT's own small files, all inside <hermes home>/plugin-data/chat-to-action-tracker/ :

  staged.json    a passage the owner pasted with /cat catch, held for that one chat only; stopped after an hour or one catch,
                 removed when its suggestions are checked, or, once expired, the next time the owner types a /cat command
                 (before the hour, a /cat command does not remove a fresh paste; the chat's own text is never copied)
  pending.json   what was caught and is waiting for the owner's choice (nothing else is written before a choice)
  skips.json     a fingerprint (hash) of every quote the owner skipped, so it is never offered again; new skips also keep
                 the item's short title and code in CAT's own folder so /cat unskip can offer it back. The quote is not
                 stored, but the short title may repeat some or all of its wording. (Older hash-only skips have no
                 title to show and are listed honestly as such.)
  saved.json     what each saved catch became (its key, a card or a note), so repeating "save" never duplicates
  notes/         one Markdown note per project, plus inbox.md for catches with no project
  .cat.lock      held while one of the above is being changed

Every write is atomic (temp file, then rename). Reading never creates anything.
"""
import contextlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

from . import paths

try:
    import fcntl
except ImportError:     # not on this platform: the process-local lock below still serialises one Hermes
    fcntl = None
import threading
_LOCAL = threading.RLock()
MAX_PENDING = 400   # above what 14 nights x 15 catches can reach, so nothing unexpired is ever trimmed unseen


def root(home=None):
    return paths.state_dir(home)


_DEPTH = [0]


@contextlib.contextmanager
def locked(home=None):
    """One writer at a time, across threads and processes. Re-entrant: a caller already holding it may call again."""
    with _LOCAL:
        if fcntl is None or _DEPTH[0]:
            _DEPTH[0] += 1
            try:
                yield
            finally:
                _DEPTH[0] -= 1
            return
        d = root(home)
        d.mkdir(parents=True, exist_ok=True)
        with open(d / '.cat.lock', 'a+') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            _DEPTH[0] = 1
            try:
                yield
            finally:
                _DEPTH[0] = 0
                fcntl.flock(fh, fcntl.LOCK_UN)


def _read(path, default):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeError):
        return default
    return data if isinstance(data, type(default)) else default


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, sort_keys=True, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ---------------------------------------------------------------- pending

def pending(home=None, now=None):
    """What is waiting for the owner's choice. A catch the nightly sweep filed expires after 14 days (`expires_at`) and is
    simply not listed any more; reading never deletes (the next write does)."""
    now = now if now is not None else time.time()
    items = _read(root(home) / 'pending.json', {}).get('items')
    return [i for i in items or [] if isinstance(i, dict) and i.get('code') and not (i.get('expires_at') and i['expires_at'] <= now)]


def add_pending(items, home=None, now=None):
    """Add freshly caught items; one already waiting (same key) is not added twice. Expired ones are dropped on the way.
    Returns the items now waiting."""
    with locked(home):
        have = pending(home, now)
        keys = {i['key'] for i in have}
        for it in items:
            if it['key'] not in keys:
                have.append(it)
                keys.add(it['key'])
        have = have[-MAX_PENDING:]
        _write(root(home) / 'pending.json', {'items': have})
        return have


STAGE_SECONDS = 3600


def _staged_all(home=None):
    d = _read(root(home) / 'staged.json', {}).get('sessions')
    return d if isinstance(d, dict) else {}


def _live(entry, now=None):
    return (isinstance(entry, dict) and isinstance(entry.get('text'), str) and entry['text'].strip()
            and (now or time.time()) - (entry.get('at') or 0) < STAGE_SECONDS)


def purge_staged(home=None):
    """Delete every expired staged passage (and an old-format file) from disk. Touches nothing when there is nothing to drop."""
    path = root(home) / 'staged.json'
    if not path.exists():
        return
    with locked(home):
        raw = _read(path, {})
        keep = {k: v for k, v in _staged_all(home).items() if _live(v)}
        if raw.get('sessions') == keep and set(raw) <= {'sessions'}:
            return
        if keep:
            _write(path, {'sessions': keep})
        else:
            try:
                path.unlink()
            except OSError:
                pass


def stage_paste(text, session_id, home=None):
    """Hold the owner's pasted passage FOR ONE CHAT (its session id), so the proposals the assistant gives are checked
    against THESE words and no other chat can see, use or clear them. No session id: nothing is held (False)."""
    if not session_id or not isinstance(session_id, str):
        return False
    with locked(home):
        keep = {k: v for k, v in _staged_all(home).items() if _live(v)}
        keep[session_id] = {'text': text, 'at': int(time.time())}
        _write(root(home) / 'staged.json', {'sessions': keep})
    return True


def staged_paste(session_id, home=None):
    """The pasted passage this chat still has waiting, or None (another chat's is never returned; one older than an hour is no longer returned, and once expired is only removed from disk
    the next time the owner types a /cat command; before the hour, typing /cat does not remove a fresh paste, and a live catch does not run that cleanup)."""
    if not session_id or not isinstance(session_id, str):
        return None
    entry = _staged_all(home).get(session_id)
    return entry['text'] if _live(entry) else None


def clear_staged(session_id, home=None):
    """Drop this chat's staged passage (other chats' stay). Also deletes any expired ones."""
    path = root(home) / 'staged.json'
    if not path.exists():
        return                                   # nothing to clear: touch nothing
    with locked(home):
        keep = {k: v for k, v in _staged_all(home).items() if k != session_id and _live(v)}
        if keep:
            _write(path, {'sessions': keep})
        else:
            try:
                path.unlink()
            except OSError:
                pass


def find_pending(code, home=None):
    code = str(code).strip().lstrip('#').lower()
    if code.isdigit() and 1 <= int(code) <= len(pending(home)) and len(code) < 4:
        return pending(home)[int(code) - 1]          # "2" = the second thing in the waiting list as /cat status shows it
    hits = [i for i in pending(home) if i['code'].startswith(code)] if len(code) >= 4 else []
    return hits[0] if len(hits) == 1 else None


def set_draft(key, draft, home=None):
    """Remember what the owner is about to confirm for one waiting item (None clears it). Returns False if it is gone."""
    with locked(home):
        have, hit = pending(home), False
        for i in have:
            if i['key'] == key:
                hit = True
                if draft is None:
                    i.pop('draft', None)
                else:
                    i['draft'] = draft
        if hit:
            _write(root(home) / 'pending.json', {'items': have})
        return hit


def drop_pending(key, home=None):
    with locked(home):
        left = [i for i in pending(home) if i['key'] != key]
        _write(root(home) / 'pending.json', {'items': left})


# ---------------------------------------------------------------- skips and saved

class SharedCode:
    """find_skipped's answer when one typed code names more than one skipped
    item: the owner is told, and nothing is brought back (never guess)."""

    def __init__(self, entries):
        self.entries = list(entries)

def _skips_data(home=None):
    """{'hashes': [...], 'entries': [{hash, code, title, kind, at}]}. Older files hold hashes only."""
    data = _read(root(home) / 'skips.json', {})
    hashes = data.get('hashes') if isinstance(data.get('hashes'), list) else []
    entries = data.get('entries') if isinstance(data.get('entries'), list) else []
    clean_hashes = [h for h in hashes if isinstance(h, str) and h]
    clean_entries = [e for e in entries if isinstance(e, dict) and isinstance(e.get('hash'), str) and e['hash']]
    # every hash is a skip, even one an older file recorded without an entry
    known = {e['hash'] for e in clean_entries}
    return {'hashes': sorted(set(clean_hashes) | known), 'entries': clean_entries}


def skips(home=None):
    return set(_skips_data(home)['hashes'])


LONG_CODE_MIN = 7   # a typed hash prefix must be longer than a normal six-character code


def skipped_entries(home=None):
    """What /cat unskip can show: entries with words kept, plus hash-only leftovers named honestly.
    Each entry has 'shown': the code to type. It is the entry's code, unless another skipped item
    shares that code; then it is a longer code (a prefix of the item's own fingerprint) that
    names this item alone and works when typed."""
    data = _skips_data(home)
    by_hash = {e['hash']: e for e in data['entries']}
    out = []
    for h in data['hashes']:
        e = by_hash.get(h)
        if e:
            out.append({'hash': h, 'code': str(e.get('code') or h[:6]), 'title': str(e.get('title') or 'Skipped item'),
                        'kind': str(e.get('kind') or ''), 'at': e.get('at'), 'named': True})
        else:
            out.append({'hash': h, 'code': h[:6], 'title': None, 'kind': '', 'at': None, 'named': False})
    codes = [o['code'].lower() for o in out]
    for o in out:
        o['shown'] = o['code']
        if codes.count(o['code'].lower()) > 1:
            others = [x for x in out if x is not o]
            taken = {x['code'].lower() for x in others}
            for n in range(LONG_CODE_MIN, len(o['hash']) + 1):
                cand = o['hash'][:n].lower()
                if cand not in taken and not any(x['hash'].lower().startswith(cand) for x in others):
                    o['shown'] = o['hash'][:n]
                    break
            else:
                o['shown'] = o['hash']
    return out


def remember_skip(quote_hash, home=None, code=None, title=None, kind=None, at=None):
    """Remember one skipped quote. New skips also keep its short title/code (CAT's own folder
    only) so the owner can recognise it in /cat unskip; the hash still does the deduping, and
    an older hash-only file keeps working unchanged."""
    with locked(home):
        data = _skips_data(home)
        hashes = set(data['hashes'])
        hashes.add(quote_hash)
        entries = {e['hash']: dict(e) for e in data['entries']}
        if title is not None or code is not None:
            entries[quote_hash] = {'hash': quote_hash, 'code': str(code or quote_hash[:6]),
                                   'title': str(title or 'Skipped item')[:90], 'kind': str(kind or ''),
                                   'at': int(at) if at is not None else int(time.time())}
        _write(root(home) / 'skips.json', {'hashes': sorted(hashes), 'entries': sorted(entries.values(), key=lambda e: e['hash'])})


def forget_skip(quote_hash, home=None):
    """Bring one skipped quote back: drop its hash and its kept short title/code. Returns True if it was skipped.

    The guarantee, stated exactly: items from different chats are separate items (each has its own
    fingerprint), and un-skipping returns ONE item to how it was before it was skipped. If the same
    words were saved from chat A and skipped in chat B, un-skipping B offers B again while A stays
    saved and suppressed. Nothing here touches saved.json."""
    with locked(home):
        data = _skips_data(home)
        if quote_hash not in data['hashes']:
            return False
        hashes = [h for h in data['hashes'] if h != quote_hash]
        entries = [e for e in data['entries'] if e['hash'] != quote_hash]
        _write(root(home) / 'skips.json', {'hashes': hashes, 'entries': entries})
        return True


def find_skipped(code, home=None):
    """The skipped entry one typed code names; None when nothing matches; SharedCode when
    several share it. A code is matched EXACTLY as shown, whatever it contains (six hex
    characters can be all digits, and old hash-only entries show the first six characters
    of their fingerprint). A longer code (7+ characters) may also be a prefix of the
    fingerprint, which is what is shown when two items share a code. A list position is
    never offered by CAT, and short text that is not a shown code names nothing."""
    entries = skipped_entries(home)
    text = str(code or '').strip().lstrip('#').lower()
    if not text:
        return None
    hits = [e for e in entries if text in (e['shown'].lower(), e['code'].lower())]
    if not hits and len(text) >= LONG_CODE_MIN:
        hits = [e for e in entries if e['hash'].lower().startswith(text)]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        return SharedCode(hits)
    return None


def saved(home=None):
    return _read(root(home) / 'saved.json', {})


def record_saved(key, record, home=None):
    with locked(home):
        data = saved(home)
        data[key] = record
        _write(root(home) / 'saved.json', data)


# ---------------------------------------------------------------- notes (the simple local project notes)

def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-')[:60] or 'inbox'


def note_path(project_slug, home=None):
    return root(home) / 'notes' / ((slug(project_slug) if project_slug else 'inbox') + '.md')


def note_has(path, key):
    try:
        return f'<!-- {key} -->' in Path(path).read_text(encoding='utf-8')
    except OSError:
        return False


def append_note(path, project_name, entry_title, kind_word, quote, said_by, key, extra=(), day=None):
    """Append one entry to a note (creating it with a heading first). A key already in the file is not added again."""
    path = Path(path)
    if note_has(path, key):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()
    day = day or time.strftime('%Y-%m-%d')
    quoted = '\n'.join('> ' + ln for ln in str(quote).splitlines() or [''])
    lines = [f'## {kind_word}: {entry_title}', f'<!-- {key} -->', f'Saved {day}. Said by {said_by}.']
    lines += [str(x) for x in extra if x]
    body = '\n'.join(lines) + '\n\nWords from the chat (evidence only):\n' + quoted + '\n'
    with open(path, 'a', encoding='utf-8') as f:
        if fresh:
            f.write(f"# {project_name or 'Inbox'}\n\nIdeas and decisions kept from chats. Nothing here starts any work.\n\n")
        f.write(body + '\n')
    return True
