"""Portfolio as the full-width project-manager board.

One page, three questions: what needs me · what is moving · where every project stands.
Deterministic, read-only, zero-token. It never prints a timestamp, so an unchanged rebuild writes nothing.

Face, top to bottom:
  1. `callout`  the verdict: one sentence in words; every number lives in a list title next to its rows.
  2. `columns`  (always at most 3 children; extra waiting lists and the cut-short note follow it as their own blocks)
                Waiting on you (list) | Work in motion (list; shelves read through the subtitle: running /
                in review · round N / queued / finished) | On hold, not on you (list, with the reason category).
  3. `columns`  Projects (structured table, one row per ACTIVE project; each row opens a compact ladder and
                who holds the next step) | Plan-progress chart (every bar opens "Held by: ...").
  4. `section`  How the factory is running (folded): rework rate, a Pareto of sent-back jobs, jobs finished by project.

Rules baked in:
  * One source per number: every count is derived from the very rows shown below it; validate() re-reads the
    FINISHED blocks and flags any mismatch.
  * Closed (done/archived) projects never appear.
  * Rows carry plain short phrases only: no ids, no raw job titles, no jargon (lint).
  * One bad line never freezes the board. A line the lint refuses is replaced by a plain fallback, the refusal is
    logged once, and everything else still draws (see safety.py and build()).
  * Every data row opens (details pop-out) or acts (draft/tab); a missing note reads "Not written yet — ask Hermes."
"""
import datetime as dt
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import safety
from .detail_safety import is_project_tie
from .kanban import ro

CLOSED = ('done', 'archived')
OPEN_JOB = ('running', 'scheduled', 'ready', 'review')
WORK_CAP = 12           # work-in-motion rows (GenUI's own list cap)
DONE_TODAY_CAP = 4
DETAILS_PER_ITEM = 20
DETAILS_PER_BLOCK = 200
TABLE_ROW_CAP = 30      # upstream GenUI: a structured table holds 1-30 rows
FACE_BLOCK_CAP = 8      # top-level blocks on the Portfolio face
REWORK_DAYS = 14
U16 = lambda s: len(s.encode('utf-16-le')) // 2

NOT_YET = 'Not written yet — ask Hermes.'
NOTHING_WAITS = 'Nothing waits on you right now.'
NO_BOTS = 'No bots are working right now.'
NOTHING_STUCK = 'Nothing is stuck for anyone else.'
EMPTY_PROJECTS = ('No projects yet. Add a project in Hermes and give it a job. '
                  'Its next step will show up here.')
QUIET_ROWS = {NOTHING_WAITS, NO_BOTS, NOTHING_STUCK}
NO_NEXT = 'No next step yet'

# board_notes waiting_on -> (icon, plain category). A park with no recorded reason is NOT
# silently called "resting": it reads as not written yet, so the owner fills it in.
CATEGORIES = {
    'you': ('🙋', 'Waiting on you'),
    'deliverable': ('📦', 'Waiting on a deliverable'),
    'another project': ('🔗', 'Waiting on another project'),
    'outside party': ('📮', 'Waiting on someone outside'),
    'nothing': ('🌙', 'Resting by choice'),
}
UNKNOWN_CAT = ('⏸', 'On hold — reason not written yet')
STUCK = ('⛔', 'Stuck, ask Hermes')
BLOCK_KIND_CATEGORY = {'needs_input': 'you', 'dependency': 'another project'}
HELD_LABEL = {'deliverable': 'a deliverable', 'another project': 'another project',
              'outside party': 'someone outside', 'nothing': 'nothing', 'you': 'you'}

SESSION_RE = re.compile(r'^\S{1,200}$')
ID_SHAPE = safety.ID_SHAPE



def clip(text, limit):
    """GenUI clips to UTF-16 units; fit the text without splitting a surrogate pair."""
    text = str(text or '')
    if U16(text) <= limit:
        return text
    return text.encode('utf-16-le')[:(limit - 1) * 2].decode('utf-16-le', errors='ignore').rstrip() + '…'


def clip_words(text, limit):
    """clip() that never cuts mid-word: the ellipsis lands after a whole word."""
    text = str(text or '')
    if U16(text) <= limit:
        return text
    cut = text.encode('utf-16-le')[:limit * 2].decode('utf-16-le', errors='ignore')
    cut = cut.rsplit(' ', 1)[0] if ' ' in cut else cut
    return clip(cut, limit - 1) + '…'


def _words(n, singular, plural=None):
    return f'{n} {singular}' if n == 1 else f'{n} {plural or singular + "s"}'


def _days_ago(n):
    return 'today' if n <= 0 else (f'{n} day ago' if n == 1 else f'{n} days ago')


# ---------------------------------------------------------------- read-only sources

def _plain_notes(value):
    """Owner-written notes may hold a word the face lint calls jargon. Drop the word rather than refuse the board."""
    if isinstance(value, dict):
        return {k: _plain_notes(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain_notes(v) for v in value]
    if isinstance(value, str):
        rx = safety.jargon_re()
        return rx.sub('', value) if rx else value
    return value


def read_plans(plans_dir, pids):
    """{pid: raw plan-steps JSON list} from the one plan store; unreadable entries drop out."""
    out = {}
    if not plans_dir:
        return out
    for pid in pids or []:
        try:
            steps = json.loads((Path(plans_dir) / f'{pid}.json').read_text(encoding='utf-8'))['steps']
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(steps, list):
            out[pid] = [s for s in steps if isinstance(s, dict)]
    return out


def task_paths(kanban_path):
    """{task_id: workspace_path} read-only; {} on any failure (attribution then just skips)."""
    try:
        with closing(ro(kanban_path)) as db:
            return {r[0]: r[1] for r in db.execute("SELECT id, workspace_path FROM tasks WHERE status!='done'")}
    except Exception:
        return {}


def run_stats(kanban_path, now, reviewers=('reviewer',)):
    """Read-only Kanban facts for the shelves and the factory strip. Never raises; {} on failure.

    {'attempts': {task_id: n}, 'review_rounds': {task_id: n},
     'done_today': [(task_id, title, project_id|None, completed_at)],
     'rework': {'runs': n, 'sent': n, 'by_project': {pid|None: [(task_id, title)], 'titles': {task_id: title}}},
     'finished': {pid|None: [(title, day-iso)]}}   — review window: last REWORK_DAYS days
    """
    out = {}
    try:
        with closing(ro(kanban_path)) as db:
            db.row_factory = sqlite3.Row
            att, rr = {}, {}
            for row in db.execute('SELECT task_id, profile FROM task_runs'):
                att[row['task_id']] = att.get(row['task_id'], 0) + 1
                if row['profile'] in reviewers:
                    rr[row['task_id']] = rr.get(row['task_id'], 0) + 1
            out['attempts'], out['review_rounds'] = att, rr
            tz = dt.datetime.now().astimezone().tzinfo
            midnight = int(dt.datetime.fromtimestamp(now, tz).replace(
                hour=0, minute=0, second=0, microsecond=0).timestamp())
            floor14 = now - REWORK_DAYS * 86400
            out['done_today'] = [(r['id'], r['title'], r['project_id'] or None, r['completed_at'])
                                 for r in db.execute(
                                     "SELECT id,title,project_id,completed_at FROM tasks "
                                     "WHERE status='done' AND completed_at>=? ORDER BY completed_at DESC",
                                     (midnight,))]
            runs = [(r['task_id'], r['title'], r['project_id'] or None, r['outcome'])
                    for r in db.execute(
                        'SELECT r.task_id AS task_id,t.title,t.project_id,r.outcome FROM task_runs r JOIN tasks t ON t.id=r.task_id '
                        "WHERE r.profile IN (%s) AND r.outcome IN ('completed','changes_requested') "
                        'AND r.ended_at>=?' % ','.join('?' * len(reviewers)), (*reviewers, floor14))]
            by, titles = {}, {}
            for tid, title, pid, outcome in runs:
                if outcome == 'changes_requested':
                    by.setdefault(pid, []).append((tid, title))
                    titles[tid] = title
            out['rework'] = {'runs': len(runs), 'sent': sum(1 for x in runs if x[3] == 'changes_requested'),
                             'by_project': by, 'titles': titles}
            fin = {}
            for r in db.execute("SELECT title,project_id,completed_at FROM tasks "
                                "WHERE status='done' AND completed_at>=? ORDER BY completed_at DESC", (floor14,)):
                fin.setdefault(r['project_id'] or None, []).append(
                    (r['title'], dt.datetime.fromtimestamp(r['completed_at'], tz).date().isoformat()))
            out['finished'] = fin
    except Exception:
        return {}
    return out


# ---------------------------------------------------------------- plain words

def _plain_step(name):
    """A step's plain words: drop numbering, strip parentheticals, tidy separators."""
    name = re.sub(r'\([^()]*\)', ' ', str(name or ''))
    name = re.sub(r'\s+', ' ', name).strip(' ·—–-,;:')
    return name or 'unnamed step'


OWNER_DECISION = re.compile(r'^(?:decide|choose|owner decision)\b|\byour call\b|\byou decide\b|\bwith you\b', re.I)


_FILLER = frozenset('the a an to of for on in and or your you our call with which what should one step decide choose '
                    'pick select set owner decision is it we be'.split())


def _topic_words(text):
    return {w for w in re.findall(r'[a-z0-9]+', str(text or '').lower()) if len(w) >= 3 and w not in _FILLER}


def same_decision(a, b):
    """True when two short X of the shorter phrase covered. Conservative on purpose; callers also require the same project."""
    wa, wb = _topic_words(a), _topic_words(b)
    common = wa & wb
    return len(common) >= 2 and len(common) / min(len(wa), len(wb)) >= 0.6


def _phrase(text, fallback, limit=8):
    """≤8 plain words for a row title: strip job prefixes and ids, but keep numbers that are part of the words
    (a quantity such as 200 or 100000 is part of the promise, not noise)."""
    text = re.sub(r'^\s*\[?(?:checkpoint|block(?:ed)?|note)\]?[:\s]*', '', str(text or ''), flags=re.I)
    # A known job label before a colon ("Task: …"), not a title that happens to contain a colon and a number.
    text = re.sub(r'^\s*(?:task|job|ticket|item)\s*[:\-–]\s*', ' ', text, flags=re.I)
    # Drop ids that carry their own prefix, then id-like hex (t_a0000001, p_1a2b3c4d, a UUID part). A bare
    # number is never an id: "100000" is a quantity, so it stays.
    text = re.sub(r'\b(?:t|p|j|cat)_[0-9a-z]{4,}\b', ' ', text, flags=re.I)
    # Keep a colon that belongs to the title ("200 guides: send to Dana") instead of dropping it with the words.
    tokens = re.findall(r"[^\W_]+(?:['’][^\W_]+)*|:", text, re.U)
    # Drop id-like hex tokens (t_a0000001, p_1a2b3c4d, a UUID part). Keep plain numbers.
    tokens = [t for t in tokens if not _is_id_token(t)]
    if not tokens:
        return fallback
    # Capitalise the first word only: str.capitalize() would lower-case names ("Dana" -> "dana").
    parts = []
    for t in tokens[:limit]:
        if t == ':' and parts:
            parts[-1] += ':'          # keep the title's own colon attached to the word before it
        else:
            parts.append(t)
    joined = ' '.join(parts)
    return clip(joined[:1].upper() + joined[1:], 52)


def _is_id_token(w):
    """True for machine ids, false for ordinary numbers. A hex token is an id when it carries a hex letter;
    a pure decimal is never an id, so quantities of any length survive."""
    return bool(re.fullmatch(r'[0-9a-f]{6,}', w, re.I) and re.search(r'[a-f]', w, re.I))


def _title_of(job_title):
    text = _phrase(job_title, 'a bot job')
    return clip(text if not safety.is_machine(text) else 'A bot job, not described yet', 60)


def job_title(task_id, raw_title, notes):
    """A job's plain title: the owner note's `title`, else the first sentence of its `what`,
    else the card title in plain words, else an honest 'not described yet'. Never raw jargon."""
    note = ((notes or {}).get('jobs') or {}).get(task_id) or {}
    for field in ('title', 'what'):
        text = str(note.get(field) or '').strip()
        if text:
            first = re.split(r'(?<=[.!?])\s', text, maxsplit=1)[0].rstrip('.')
            return clip_words(first, 56)
    return _title_of(raw_title)


def _tag(name, phrase):
    return clip(f'{name} · {phrase}' if name else phrase, 80)


def _dur(secs):
    h = int(max(0, secs) // 3600)
    return f'{h}h' if h < 48 else f'{h // 24}d'


def _running_label(started, now):
    d = max(0, now - (started or now))
    return 'running · just started' if d < 3600 else f'running · {_dur(d)} in'


def _since(ts, now):
    if not ts:
        return '—'
    return _days_ago(int(max(0, now - ts) // 86400))


def _when_today(ts, now):
    h = int(max(0, now - ts) // 3600) if ts else 0
    return 'just now' if h < 1 else f'{h}h ago'


def _card_pid(task, notes, names=None):
    """Attribution ladder: recorded project on the card → owner note → a whole project-name
    word match in the title → none (Unfiled). Never invents a project."""
    pid = task.get('project_id') or ((notes.get('jobs') or {}).get(task.get('id')) or {}).get('project') or None
    if pid or not names:
        return pid
    title = str(task.get('title') or '')
    for key, nm in names.items():
        nm = str(nm or '').strip()
        if len(nm) >= 4 and re.search(r'(?<![\w-])' + re.escape(nm) + r'(?![\w-])', title, re.I):
            return key
    # No recorded project and no name in the title: read the card's workspace folder name and
    # idempotency key (e.g. ".../hermes-chat-to-action-tracker-x"). A whole project name (>=5 letters, as
    # whole words, separators ignored) inside them attributes the card; the longest name wins.
    hay = ' '.join([Path(str(task.get('workspace_path') or '')).name, str(task.get('idempotency_key') or '')])
    toks = re.findall(r'[a-z0-9]+', hay.lower())
    if toks:
        for key, nm in sorted(names.items(), key=lambda kv: -len(str(kv[1] or ''))):
            want = re.findall(r'[a-z0-9]+', str(nm or '').lower())
            if len(''.join(want)) >= 5 and any(toks[i:i + len(want)] == want for i in range(len(toks))):
                return key
    return None


def _reason_of(task):
    payload = task.get('payload')
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            payload = None
    if isinstance(payload, dict):
        raw = str(payload.get('reason') or payload.get('note') or '')
        # A block reason may name a card ("wait until t_xxxx ...") or hold machine wording. Strip ids; if machine
        # wording is left, this one line becomes a plain fallback and the board still draws (see safety.py).
        clean = re.sub(r'\s*\(\s*\)', '', ID_SHAPE.sub('', raw))
        clean = re.sub(r'\s{2,}', ' ', clean).strip()
        return safety.plain_line(clean, kind='blocked reason') if clean else None
    return None


def _note_holds(notes, key):
    return (notes.get('holds') or {}).get(key) or {}


def open_projects(projects, names):
    """Project records the face may speak of: active or parked, never done/archived."""
    out = []
    for p in projects or []:
        if not isinstance(p, dict) or p.get('status') in CLOSED or not p.get('project_id'):
            continue
        q = dict(p)
        q['name'] = clip_words(names.get(p['project_id']) or _plain_step(p.get('name')) or 'A project', 28)
        out.append(q)
    return out


def merged_steps(p, plans):
    """[{n,label,name,state,card_ids}] — metric states plus the plan file's raw names and cards."""
    raw = plans.get(p['project_id']) or []
    metric = [s for s in (p.get('steps') or []) if isinstance(s, dict)]
    out = []
    for i, m in enumerate(metric):
        r = raw[i] if i < len(raw) else {}
        name = str(r.get('name') or m.get('label') or '').strip()
        state = m.get('state') or ('done' if r.get('done') is True else 'next')
        out.append({'n': m.get('n') or i + 1, 'label': str(m.get('label') or name).strip(), 'name': name,
                    'state': state, 'card_ids': [c for c in (r.get('card_ids') or []) if isinstance(c, str)]})
    if not out:
        for i, r in enumerate(raw):
            name = str(r.get('name') or '').strip()
            out.append({'n': i + 1, 'label': name, 'name': name,
                        'state': 'done' if r.get('done') is True else 'next',
                        'card_ids': [c for c in (r.get('card_ids') or []) if isinstance(c, str)]})
    return out


def _route(p, tab_keys, home_sessions):
    """A row's tap: its rail tab, else a draft into its home chat, else {} (details still open)."""
    pid = p.get('project_id')
    if pid in (tab_keys or ()):
        return {'tab': pid}
    row = (home_sessions or {}).get(pid)
    sid = row.get('home_session') if isinstance(row, dict) else row
    if sid and SESSION_RE.fullmatch(str(sid)):
        return {'draft': {'text': clip(f'How is {p.get("name")} going? What is the next move?', 200),
                          'session': str(sid)}}
    return {}


def route_problems(blocks, out_of_chat=False):
    """Every do-tap on the board names its destination: a `run` or an open-home/new needs a p_… project tie; a
    `draft` needs text (a draft only fills the
    composer, it never sends, so CAT's own `/cat …` drafts stay); an open-session needs its session. A bare action would land in a fresh
    blank chat, so it is a problem. Merged or multi-project rows must carry no tie rather than guess one.
    Returns the problems; [] means no bare destination."""
    problems = []
    for node in _deep(blocks):
        if not isinstance(node, dict) or not any(k in node for k in ('run', 'draft', 'open')):
            continue
        label = clip(str(node.get('label') or node.get('title') or '?'), 40)
        if node.get('open') in ('home', 'new'):
            if not is_project_tie(node.get('project_id')):
                problems.append(f'open {node.get("open")} has no project tie: “{label}”')
        elif node.get('open') == 'session':
            if not node.get('session'):
                problems.append(f'open session has no session: “{label}”')
        elif 'run' in node and not is_project_tie(node.get('project_id')):
            problems.append(f'run has no project tie: “{label}”')
        if 'draft' in node:
            d = node.get('draft')
            d = d if isinstance(d, dict) else {}
            if out_of_chat and not (d.get('session') or is_project_tie(d.get('project'))):
                problems.append(f'sidebar draft has no chat or project: “{label}”')
                continue
            if not (d.get('session') or is_project_tie(d.get('project')) or str(d.get('text') or '').strip()):
                problems.append(f'draft is empty and unfiled: “{label}”')
    return problems


def _ask_draft(chat, text):
    if chat:
        return {'draft': {'text': clip(text, 200), 'session': chat}}
    return {}


NO_REASON = 'No reason was recorded.'
NO_WAIT_TIME = 'Not recorded.'


def _waiting_for(ts, now):
    """How long a stopped job has waited, in plain words; 'Not recorded.' when no time is on file."""
    if not ts:
        return NO_WAIT_TIME
    days = int(max(0, now - ts) // 86400)
    if days < 1:
        return 'Since today.'
    return f'Waiting {_words(days, "day")}.'


def why_details(project, behind, ask, waiting, where, extra=()):
    """The \"Why does this need me?\" pop-out for one waiting item: the project, the job or plan step behind it,
    the recorded question (or an honest \"No reason was recorded.\"), how long it has waited, and where to answer.
    Built from the existing GenUI details items ({label, note}); nothing else is added."""
    out = [{'label': 'Project', 'note': clip(project or 'No project on record.', 120)},
           {'label': 'Behind it', 'note': clip(behind, 120)},
           {'label': 'What it asks', 'note': clip(str(ask or '').strip() or NO_REASON, 120)}]
    out.extend(extra)
    out.append({'label': 'Waiting', 'note': clip(waiting, 120)})
    out.append({'label': 'Where to respond', 'note': clip(where, 120)})
    return out


INFO_TITLE = 'Why does this need me?'
MAX_IN_COLUMNS = 3          # the drawing tool keeps 3 children per columns block (its checker refuses more)
MAX_MORE_LISTS = 2 * MAX_IN_COLUMNS   # extra waiting lists drawn: two columns blocks, so the face stays within FACE_BLOCK_CAP
MAX_WAITING_INFO = 12      # upstream GenUI allows 12 items with details per block (24 per board)
MAX_WAITING_TEXT = 8


def with_info(rows):
    """Give each waiting row upstream GenUI's own details (`info`, the pop-out behind a row), built from the SAME
    label/note pairs as `details`, so there is one source. Rows past the upstream cap keep their details only."""
    for row in rows[:MAX_WAITING_INFO]:
        pairs = [[d['label'], d['note']] for d in row.get('details') or []]
        if pairs:
            row['info'] = [{'type': 'table', 'columns': ['', ''], 'rows': pairs}]
            row['info_title'] = INFO_TITLE
    return rows


def why_section(rows):
    """The same answers as plain folded text, for a hermes-genui that has no details pop-out on list rows yet."""
    kids = []
    for row in rows[:MAX_WAITING_TEXT]:
        lines = ' '.join(f"{d['label']}: {d['note']}" for d in row.get('details') or [])
        kids.append({'type': 'text', 'text': f"{row['title']}. {lines}"})
    if len(rows) > MAX_WAITING_TEXT:
        rest = len(rows) - MAX_WAITING_TEXT
        kids.append({'type': 'text', 'text': (
            f"{_words(rest, 'more waiting row')} not explained here. "
            'Open each one on your Hermes job board or in its project chat to see why it needs you.')})
    return {'type': 'section', 'title': INFO_TITLE, 'collapsed': True, 'children': kids} if kids else None


def waiting_cut_note(total):
    """Say when the per-row help is cut short: how many waiting rows have no pop-out help,
    out of how many waiting in all, and where the rest can be seen. None at or under the cap,
    so short lists look exactly as they did before. The rows themselves are never omitted:
    the waiting list is split into drawing-tool-sized lists (see waiting_lists) so every
    row still draws. The note itself is carried in a drawn text block beside those lists,
    because the drawing tool's list reader keeps only type/title/ranked/max/items and
    would silently drop a `note` field on the list."""
    if total <= MAX_WAITING_INFO:
        return None
    rest = total - MAX_WAITING_INFO
    return (f"{rest} of the {_words(total, 'waiting row')} {'has' if rest == 1 else 'have'} "
            f"no \u201c{INFO_TITLE}\u201d help.")


LIST_DRAW_CAP = 12          # the drawing tool keeps 12 rows per list

# Work in motion / On hold are cut at the drawing tool's 12 rows. The sentence below is the one
# place the missing number is said; validate() reads it back with CUT_LIST_RE, so a title that
# carries a true total is accepted only when the page states the matching number not shown.
CUT_LISTS = {'Work in motion': 'Work in motion', 'On hold': 'On hold'}
CUT_LIST_RE = re.compile(r'(Work in motion|On hold) has (\d+) rows?; (\d+) (?:is|are) not shown')
WAITING_NOTE_RE = re.compile(r'waiting rows? (?:has|have) no ')   # marks the waiting part of the note

# The installed reader keeps at most this many characters of a text block and silently drops the end
# (cutAtWord(text, 600) in its text reader: longer text is cut and ends in an ellipsis).
READER_TEXT_LIMIT = 600
WHERE_ALL = 'You can see every job on your Hermes job board.'     # said once, after all the lists


def list_cut_note(name, total, drawn):
    """One plain sentence, or None when every row is drawn."""
    if total <= drawn:
        return None
    return f"{name} has {_words(total, 'row')}; {total - drawn} {'is' if total - drawn == 1 else 'are'} not shown."


WHERE_JOB = 'Open the job on your Hermes job board and answer there.'
WHERE_PROJECT = 'Open this project in Hermes and answer in its chat.'


# ---------------------------------------------------------------- rows

def waiting_rows(projects, tasks, notes, plans, tab_keys, home_sessions, chat, now, names=None):
    """What the owner owes: open owner-decision plan steps, holds recorded as waiting_on=you, and
    stopped cards that need his answer. One row per project or job; nothing prints twice."""
    rows, seen = [], set()
    decision_rows = {}          # project id -> (row, plan step) for an owner's-call plan step
    blocked_ids = {t['id'] for t in tasks or [] if t.get('status') == 'blocked'}

    def add(key, row):
        if key not in seen:
            seen.add(key)
            rows.append(row)

    for p in sorted(projects, key=lambda x: x['name'].lower()):
        steps = merged_steps(p, plans)
        nxt = next((s for s in steps if s['state'] != 'done'), None)
        hold = _note_holds(notes, p['project_id'])
        rec = ((notes.get('projects') or {}).get(p['project_id']) or {}).get('recommendation') \
            or hold.get('recommendation')
        if nxt and OWNER_DECISION.search(nxt['name'] or nxt['label']):
            decision = _plain_step(nxt['name'] or nxt['label'])
            row = {
                'title': clip(f"{p['name']} · {decision}", 80),
                'subtitle': f"your call — step {nxt['n']} of {len(steps)}", 'icon': 'alert',
                'details': why_details(p['name'], f"Plan step {nxt['n']} of {len(steps)}: {decision}", decision,
                                       NO_WAIT_TIME, WHERE_PROJECT,
                                       extra=[{'label': 'Recommendation',
                                               'note': clip(str(rec).strip(), 120) if rec else 'Not recorded yet — ask Hermes for it.'}]),
                **(_ask_draft(chat, f"Let's decide: {decision}.") or _route(p, tab_keys, home_sessions))}
            add(p['project_id'], row)
            decision_rows[p['project_id']] = (row, nxt, decision)

    def fold_into_step(t, jt, why):
        """A stopped job that asks the same thing as its project's owner's-call plan step is that step's detail,
        not a second row: same project, and the step lists the job or the two phrases clearly match."""
        hit = decision_rows.get(_card_pid(t, notes, names))
        if hit is None:
            return False
        row, step, decision = hit
        if t['id'] not in step.get('card_ids', ()) and not same_decision(decision, jt):
            return False
        row['details'].insert(-2, {'label': 'What the job asks', 'note': why})
        row['details'][-2:] = [{'label': 'Waiting', 'note': _waiting_for(t.get('event_at') or t.get('started_at'), now)},
                               {'label': 'Where to respond', 'note': WHERE_JOB}]
        seen.add(t['id'])
        return True

    for key, entry in sorted((notes.get('holds') or {}).items()):
        if not isinstance(entry, dict) or str(entry.get('waiting_on') or '').strip().lower() != 'you':
            continue
        why = clip(str(entry.get('why') or '').strip() or NO_REASON, 120)
        p = next((x for x in projects if x['project_id'] == key), None)
        if p is not None:
            steps = merged_steps(p, plans)
            nxt = next((s for s in steps if s['state'] != 'done'), None)
            if nxt and OWNER_DECISION.search(nxt['name'] or nxt['label']):
                continue                      # same ask already rows above
            add(key, {'title': p['name'], 'subtitle': 'waiting on you', 'icon': 'pin',
                      'details': why_details(p['name'], 'A note on this project says it waits on you.', why, NO_WAIT_TIME,
                                             WHERE_PROJECT,
                                             extra=([{'label': 'Recommendation', 'note': clip(str(entry['recommendation']), 120)}]
                                                    if entry.get('recommendation') else [])),
                      **(_ask_draft(chat, f"About {p['name']}: {why}") or _route(p, tab_keys, home_sessions))})
            continue
        t = next((x for x in tasks or [] if x.get('id') == key), None)
        if t is not None and t.get('status') == 'blocked':
            jt = job_title(t['id'], t.get('title'), notes)
            if fold_into_step(t, jt, why):
                continue
            hp = next((x for x in projects if x['project_id'] == _card_pid(t, notes, names)), None)
            add(key, {'title': clip(jt, 60), 'subtitle': 'waiting on you', 'icon': 'pin',
                      'details': why_details(hp['name'] if hp else None, f'Job: {jt}', why,
                                             _waiting_for(t.get('event_at') or t.get('started_at'), now), WHERE_JOB),
                      **_ask_draft(chat, f"About “{jt}”: {why}")})
    for t in sorted((x for x in tasks or [] if x.get('status') == 'blocked'
                     and str(x.get('block_kind') or '') == 'needs_input'),
                    key=lambda x: -(x.get('event_at') or x.get('started_at') or 0)):
        if t['id'] in seen:
            continue
        pid = _card_pid(t, notes, names)
        p = next((x for x in projects if x['project_id'] == pid), None)
        jt = job_title(t['id'], t.get('title'), notes)
        why = clip(str(_note_holds(notes, t['id']).get('why') or _reason_of(t) or '').strip() or NO_REASON, 120)
        if fold_into_step(t, jt, why):
            continue
        add(t['id'], {'title': _tag(p['name'] if p else '', jt),
                      'subtitle': 'stopped, needs your answer', 'icon': 'alert',
                      'details': why_details(p['name'] if p else None, f'Job: {jt}', why,
                                             _waiting_for(t.get('event_at') or t.get('started_at'), now), WHERE_JOB),
                      **(_ask_draft(chat, f"About “{jt}”: {why}")
                         or (_route(p, tab_keys, home_sessions) if p else {}))})
    return rows


def hold_rows(projects, tasks, notes, tab_keys, home_sessions, chat, now, names=None):
    """Not moving for a reason that is not the owner: parked records + stopped cards, minus anything
    the waiting list already rows. Every row carries its category and the thing awaited."""
    rows = []
    waiting_here = {k for k, e in (notes.get('holds') or {}).items()
                    if isinstance(e, dict) and str(e.get('waiting_on') or '').strip().lower() == 'you'}
    for p in sorted((x for x in projects if x.get('status') == 'parked'),
                    key=lambda x: (-(x.get('last_moved') or 0), x['name'].lower())):
        if p['project_id'] in waiting_here:
            continue
        entry = _note_holds(notes, p['project_id'])
        cat = CATEGORIES.get(str(entry.get('waiting_on') or '').strip().lower(), UNKNOWN_CAT)
        if not entry:
            cat = UNKNOWN_CAT
        why = clip(str(entry.get('why') or '').strip() or NOT_YET, 120)
        awaited = str(entry.get('waiting_for') or '').strip()
        subtitle = clip(f"{cat[1]} · {awaited}", 60) if awaited and cat[1].startswith('Waiting') else cat[1]
        rows.append({'title': p['name'], 'subtitle': subtitle, 'icon': 'pin',
                     'details': [{'label': cat[1], 'note': why}],
                     **(_route(p, tab_keys, home_sessions) or _ask_draft(chat, f"About {p['name']}: {why}"))})
    for t in sorted((x for x in tasks or [] if x.get('status') == 'blocked'
                     and x['id'] not in waiting_here and str(x.get('block_kind') or '') != 'needs_input'),
                    key=lambda x: -(x.get('event_at') or 0)):
        pid = _card_pid(t, notes, names)
        p = next((x for x in projects if x['project_id'] == pid), None)
        entry = _note_holds(notes, t['id'])
        cat = CATEGORIES.get(str(entry.get('waiting_on') or '').strip().lower(),
                             CATEGORIES.get(BLOCK_KIND_CATEGORY.get(str(t.get('block_kind') or ''), ''), STUCK))
        why = clip(str(entry.get('why') or _reason_of(t) or '').strip() or NOT_YET, 120)
        jt = job_title(t['id'], t.get('title'), notes)
        rows.append({'title': _tag(p['name'] if p else '', jt),
                     'subtitle': clip(cat[1], 60), 'icon': 'alert',
                     'details': [{'label': cat[1], 'note': why}],
                     **((_route(p, tab_keys, home_sessions) if p else {})
                        or _ask_draft(chat, f"About “{jt}”: {why}"))})
    return rows


def work_rows(tasks, notes, tab_keys, home_sessions, stats, projects, chat, now, names=None, cap=WORK_CAP):
    """Work in motion: running first, then in review, queued, finished today. The subtitle
    names the shelf; the pop-out says Doing/Testing — never a bare status. `cap=None`
    returns every row in that order (build() takes the true total from it, then draws the
    first WORK_CAP and says how many are not shown)."""
    rows = []
    rounds = (stats or {}).get('review_rounds') or {}

    def doing_testing(t):
        note = (notes.get('jobs') or {}).get(t.get('id')) or {}
        what = clip(str(note.get('what') or '').strip(), 120)
        testing = clip(str(note.get('testing') or '').strip(), 120)
        details = ([{'label': 'Doing', 'note': what}] if what else []) \
            + ([{'label': 'Testing', 'note': testing}] if testing else [])
        return details or [{'label': 'Not written yet', 'note': NOT_YET}]

    opened = [t for t in tasks or [] if t.get('status') in OPEN_JOB]
    def row_for(t, shelf, value=''):
        pid = _card_pid(t, notes, names)
        p = next((x for x in projects if x['project_id'] == pid), None)
        phrase = job_title(t.get('id'), t.get('title'), notes)
        row = {'title': _tag(p['name'] if p else '', phrase), 'subtitle': clip(shelf, 60), 'icon': 'spark',
               'details': doing_testing(t)}
        if value:
            row['value'] = value
        sid = t.get('chat') if t.get('chat') and SESSION_RE.fullmatch(str(t.get('chat'))) else chat
        if sid:
            row['draft'] = {'text': clip(f"Where does “{phrase}” stand — what is left, and what could speed it up?", 200),
                            'session': str(sid)}
        elif p:
            row.update(_route(p, tab_keys, home_sessions))
        return row

    for t in sorted((x for x in opened if x.get('status') == 'running'), key=lambda x: -(x.get('started_at') or 0)):
        rows.append(row_for(t, _running_label(t.get('started_at'), now)))
    for t in sorted((x for x in opened if x.get('status') == 'review'), key=lambda x: -(x.get('event_at') or 0)):
        rows.append(row_for(t, f"in review · round {max(1, rounds.get(t['id'], 1))}",
                            value=_since(t.get('event_at') or t.get('started_at'), now)))
    for t in sorted((x for x in opened if x.get('status') in ('scheduled', 'ready')),
                    key=lambda x: x.get('created_at') or 0):
        rows.append(row_for(t, 'queued'))
    done = (stats or {}).get('done_today') or []
    for tid, title, pid, ts in done[:DONE_TODAY_CAP]:
        p = next((x for x in projects if x['project_id'] == pid), None)
        note = str((notes.get('jobs') or {}).get(tid, {}).get('what') or '').strip()
        row = {'title': _tag(p['name'] if p else '', job_title(tid, title, notes)),
               'subtitle': f"finished · {_when_today(ts, now)}", 'icon': 'check',
               'details': [{'label': 'Result', 'note': clip(note or _phrase(title, 'finished — ask Hermes for the result'), 120)}]}
        if p:
            row.update(_route(p, tab_keys, home_sessions))
        rows.append(row)
    if len(done) > DONE_TODAY_CAP:
        rest = len(done) - DONE_TODAY_CAP
        rows.append({'title': f"{_words(rest, 'job')} more finished today", 'subtitle': 'finished', 'icon': 'check',
                     'details': [{'label': 'Also done', 'note': clip(
                         '; '.join(_title_of(x[1]) for x in done[DONE_TODAY_CAP:][:4]), 120)}]})
    return rows if cap is None else rows[:cap]


def held_by(p, nxt, steps, open_cards, notes, blocked_ids, names=None):
    """Who or what holds a project's next step: (key, label, note).
    key: 'you' | 'party' | 'bots' | 'nobody'. Order: owner decision → recorded hold →
    owner override → bots on it → nobody assigned."""
    entry = (notes.get('holds') or {}).get(p['project_id']) or {}
    if nxt and OWNER_DECISION.search(nxt['name'] or nxt['label']):
        return ('you', 'you', f"An open step is your call: {_plain_step(nxt['label'] or nxt['name'])}.")
    w = str(entry.get('waiting_on') or '').strip().lower()
    if w and w != 'nothing' and (not nxt or w != 'you'):
        label = (str(entry.get('waiting_for') or '').strip() or HELD_LABEL.get(w, w))[:40]
        if w == 'you':
            return ('you', 'you', f"An open step is your call: {_plain_step(nxt['label'] or nxt['name'])}.")
        return ('party', clip(label, 40), clip(str(entry.get('why') or '').strip() or NOT_YET, 120))
    extra = (notes.get('projects') or {}).get(p['project_id']) or {}
    if extra.get('held_by'):
        return ('party', clip(str(extra['held_by']), 40), clip(str(extra.get('why') or '').strip() or NOT_YET, 120))
    cards = [t for t in open_cards if _card_pid(t, notes, names) == p['project_id']]
    if cards:
        n = len(cards)
        who = ', '.join(_title_of(t.get('title')) for t in cards[:2])
        return ('bots', f"{'1 bot' if n == 1 else str(n) + ' bots'}", clip(
            f"{who}{' and others' if n > 2 else ''} — on: "
            f"{_plain_step(nxt['label'] or nxt['name']) if nxt else 'the next step'}.", 120))
    step_word = _plain_step(nxt['label'] or nxt['name']) if nxt else 'the next step'
    return ('nobody', 'nobody assigned', f"Next step “{step_word}” has no job on it. That is the hold-up.", )


def held_phrase(key, label, note):
    """A pop-out line for a hold, in plain words, never duplicating the label into the note."""
    if key == 'bots':
        return clip(f"{label} on it — {note}", 120)
    if key == 'you':
        return clip(note, 120)
    if key == 'nobody':
        return clip(note, 120)
    return clip(f"held by {label} — {note}", 120)


def steps_cell(done, total):
    """Plain per-row truth: 'done/total' with a small gauge, or the words 'no plan' and nothing else.
    (A table bar column shares one scale across rows and reads as a percent, so it cannot be used.)"""
    if not total:
        return 'no plan'
    cells = 8
    filled = min(cells, round(cells * done / total))
    if 0 < done < total:
        filled = max(1, min(cells - 1, filled))
    return f"{'▰' * filled}{'▱' * (cells - filled)} {done}/{total}"


def project_table_rows(projects, notes, plans, tasks, tab_keys, home_sessions, chat, now, names=None):
    """One row per ACTIVE project: next step · plan-done bar · last move · status badge.
    Sorted: open decision first, then no next step, then the rest by recent activity."""
    rows = []
    open_cards = [t for t in tasks or [] if t.get('status') in OPEN_JOB]
    blocked_ids = {t['id'] for t in tasks or [] if t.get('status') == 'blocked'}
    active = [p for p in projects if p.get('status') == 'active']

    def sort_key(p):
        """open decision -> projects with running or queued bots -> other planned -> no next step."""
        nxt = next((s for s in p['_steps'] if s['state'] != 'done'), None)
        recent = -(p.get('last_touched') or p.get('last_moved') or 0)
        has_bots = any(_card_pid(t, notes, names) == p['project_id'] for t in open_cards)
        if nxt and OWNER_DECISION.search(nxt['name'] or nxt['label']):
            return (0, recent, p['name'])
        if has_bots:
            return (1, recent, p['name'])
        if nxt is None:
            return (3, recent, p['name'])
        return (2, recent, p['name'])

    detail_total = 0
    for p in sorted(active, key=sort_key):
        steps = p['_steps']
        nxt = next((s for s in steps if s['state'] != 'done'), None)
        done = sum(1 for s in steps if s['state'] == 'done')
        cards = [t for t in open_cards if _card_pid(t, notes, names) == p['project_id']]
        if nxt and OWNER_DECISION.search(nxt['name'] or nxt['label']):
            status = 'Open decision'
        elif nxt is None:
            status = 'No next step'
        elif any(t.get('status') == 'running' for t in cards):
            status = 'Bots on it'
        elif cards:
            status = 'Queued work'
        else:
            status = 'Step on file'
        cells = {'project': {'text': p['name']},
                 'next': {'text': clip(_plain_step(nxt['label'] or nxt['name']) if nxt else NO_NEXT, 60)},
                 'steps': {'text': steps_cell(done, len(steps))},
                 'status': {'text': status}}
        details = []
        if steps:
            held_key, held, hold_note = held_by(p, nxt, steps, open_cards, notes, blocked_ids, names)
            nxt_note = held_phrase(held_key, held, hold_note)
            ladder = []
            for s in steps[:10]:
                if s['state'] == 'done':
                    mark, note = '✓', ''
                elif s is nxt:
                    mark, note = '▸', nxt_note
                elif set(s['card_ids']) & blocked_ids:
                    mark, note = '⏳', 'a job on it is stopped'
                else:
                    mark, note = '…', ''
                ladder.append({'label': clip(f"{mark} {_plain_step(s['label'] or s['name'])}", 80), 'note': note})
            details = ladder[:DETAILS_PER_ITEM - 2]          # room left for the count line
            details.append({'label': f'{done} of {len(steps)} steps done',
                            'note': clip(f"tap the rail for the full path · next: "
                                         f"{_plain_step(nxt['label'] or nxt['name'])}" if nxt else 'plan complete', 120)})
            action = None      # table pop-outs cannot draft (details items only send); info only, see OUTCOME
        else:
            details = [{'label': 'No plan file yet',
                        'note': clip(f"No next step is on record for {p['name']} — one draft at check-in fixes it.", 120)}]
            action = None
        if cards:
            jobs = '; '.join(_title_of(t.get('title')) for t in sorted(cards, key=lambda x: x.get('title') or '')[:2])
            details.insert(1, {'label': _words(len(cards), 'open job'),
                               'note': clip(jobs + ('…' if len(cards) > 2 else ''), 120)})
        # "Last touched" moved from a table column into the pop-out: five narrow columns made every
        # cell wrap to 3-4 lines at laptop width (reviewer round 1, item 2).
        touched = _since(p.get('last_touched') or p.get('last_moved'), now) if (p.get('last_touched') or p.get('last_moved')) else 'no chat yet'
        details.insert(min(1, len(details)), {'label': 'Last touched', 'note': touched})
        details = details[:DETAILS_PER_ITEM]
        if detail_total + len(details) > DETAILS_PER_BLOCK:   # block budget: keep one live line
            details = details[:1]
        detail_total += len(details)
        rows.append({'cells': cells, 'details': details})
    return rows


# ---------------------------------------------------------------- face

def verdict_text(c):
    """The one sentence, in words only: a number on the page must open its list, so the counts
    live in the list titles (\"Waiting on you · 3\") and this line only says what to look at."""
    bits = ['Something waits on you — see the first list.' if c['waiting'] else 'Nothing waits on you.']
    if c['running']:
        bits.append('Bots are running' + (', more are queued' if c['queued'] else '') + '.')
    elif c['queued'] or c['review']:
        bits.append('No bots are running right now; jobs are queued or in review.')
    else:
        bits.append('No bots are working right now.')
    if c['no_next']:
        bits.append('Some projects have no next step.')
    elif not c['active']:
        bits.append('No projects have been added yet.')
    else:
        bits.append('Every active project has a next step on file.')
    return clip(' '.join(bits), 300)


def plan_chart(planned, notes, tasks, blocked_ids, names=None):
    """Plan-progress bars (horizontal, so every project is labelled). Every bar opens
    'Held by: …' + a one-line note. Pop-outs cannot draft (details items only send), so the bar
    carries no action item — see OUTCOME for the case list."""
    if not planned:
        return None
    open_cards = [t for t in tasks or [] if t.get('status') in OPEN_JOB]
    order = sorted(planned, key=lambda p: (
        -sum(1 for t in open_cards if _card_pid(t, notes, names) == p['project_id']),
        -(p.get('last_moved') or 0), p['name']))
    x, done, left, details = [], [], [], []
    for p in order:
        steps = p['_steps']
        nxt = next((s for s in steps if s['state'] != 'done'), None)
        d = sum(1 for s in steps if s['state'] == 'done')
        held_key, held, hold_note = held_by(p, nxt, steps, open_cards, notes, blocked_ids, names)
        x.append(clip(p['name'], 24))
        done.append(d)
        left.append(len(steps) - d)
        step_word = _plain_step(nxt['label'] or nxt['name']) if nxt else 'the first step'
        details.append([{'label': clip(f'Being worked: {held}' if held_key == 'bots' else f'Held by: {held}', 80),
                         'note': clip(hold_note, 120)},
                        {'label': clip(f'{d} of {len(steps)} steps done', 80),
                         'note': clip(f'Next: {step_word}', 120)}])
    return {'type': 'chart', 'kind': 'hbar', 'title': clip('Steps done and left, by project — tap a bar', 80),
            'x': x, 'unit': 'steps', 'height': 180,
            'series': [{'name': 'Done', 'data': done}, {'name': 'Left', 'data': left}], 'details': details}


def factory_blocks(stats, names, projects, tab_keys, home_sessions, chat):
    """The folded strip: rework rate, a Pareto whose bars name the sent-back jobs, jobs
    finished by project. Honest zeros read as quiet lines, never empty boxes."""
    out = []
    rw = (stats or {}).get('rework') or {}
    runs, sent = rw.get('runs', 0), rw.get('sent', 0)
    by = rw.get('by_project') or {}
    name_of = lambda pid: names.get(pid) or next((p['name'] for p in projects if p['project_id'] == pid), None) \
        or ('Other jobs' if not pid else clip(pid, 20))
    if runs:
        order = sorted(by.items(), key=lambda kv: (-len(kv[1]), name_of(kv[0])))[:8]
        if order and any(len(v) for _, v in order):
            x, data, details = [], [], []
            for pid, jobs in order:
                x.append(clip(name_of(pid), 24))
                data.append(len(jobs))
                details.append([{'label': clip(_title_of(t), 80), 'note': 'the reviewer asked for changes'}
                                for _, t in jobs[:DETAILS_PER_ITEM]])
            out.append({'type': 'chart', 'kind': 'hbar',
                        'title': clip(f'Sent back {sent} of {runs} reviews, last {REWORK_DAYS} days — tap a bar', 80),
                        'x': x, 'series': [{'name': 'Sent back', 'data': data}], 'unit': 'jobs',
                        'height': 200, 'details': details})
        else:
            out.append({'type': 'text', 'text': 'No work went back this window — every review passed as built.'})
    else:
        out.append({'type': 'text', 'text': 'No reviews ran in this window — no rework to show.'})
    fin = (stats or {}).get('finished') or {}
    rows = []
    for pid, items in sorted(fin.items(), key=lambda kv: (-len(kv[1]), str(kv[0])))[:10]:
        p = next((x for x in projects if x['project_id'] == pid), None) if pid else None
        title = p['name'] if p else 'Other jobs'
        row = {'title': clip(title, 60), 'value': f'{len(items)} in {REWORK_DAYS}d', 'icon': 'check',
               'details': [{'label': clip(_title_of(t), 80), 'note': d} for t, d in items[:6]]}
        if p:
            row.update(_route(p, tab_keys, home_sessions) or _ask_draft(chat, f"How did the {len(items)} finished jobs in {title} go?"))
        rows.append(row)
    if rows:
        out.append({'type': 'list', 'title': clip(f'Jobs finished (last {REWORK_DAYS} days), by project · {len(rows)}', 60),
                    'items': rows})
    else:
        out.append({'type': 'text', 'text': 'No jobs finished in this window.'})
    return out


def build(facts):
    """The whole Portfolio face: {'blocks': [...], 'computed': {...}}.

    facts: now (epoch), kanban (path) or stats (fixture), projects (rows: project_id,
    name, status, last_moved, steps[{n,label,state}]), tasks (kanban rows: id, title,
    status, project_id, block_kind, started_at, created_at, event_at, payload, chat),
    names, tab_keys, home_sessions, notes, chat_id (optional chat to draft into), plans_dir.
    """
    now = facts.get('now') or time.time()
    names = facts.get('names') or {}
    projects = open_projects(facts.get('projects'), names)
    tasks = [dict(t) for t in (facts.get('tasks') or []) if isinstance(t, dict)]
    if facts.get('kanban') and any(not t.get('workspace_path') for t in tasks):
        paths = task_paths(facts['kanban'])
        for t in tasks:
            if not t.get('workspace_path'):
                t['workspace_path'] = paths.get(t.get('id'))
    notes = _plain_notes(facts.get('notes') or {})
    chat = facts.get('chat_id')
    tab_keys = set(facts.get('tab_keys') if facts.get('tab_keys') is not None else set(names))
    home_sessions = facts.get('home_sessions') or {}
    plans = facts.get('plans') if facts.get('plans') is not None else \
        read_plans(facts.get('plans_dir'), [p['project_id'] for p in projects])
    stats = facts.get('stats') if facts.get('stats') is not None else (
        run_stats(facts['kanban'], now, tuple(facts.get('reviewer_profiles') or ('reviewer',))) if facts.get('kanban') else {})
    for p in projects:
        p['_steps'] = merged_steps(p, plans)
    blocked_ids = {t['id'] for t in tasks if t.get('status') == 'blocked'}

    waiting = with_info(waiting_rows(projects, tasks, notes, plans, tab_keys, home_sessions, chat, now, names))
    holds = hold_rows(projects, tasks, notes, tab_keys, home_sessions, chat, now, names)
    work_all = work_rows(tasks, notes, tab_keys, home_sessions, stats, projects, chat, now, names, cap=None)
    work = work_all[:WORK_CAP]      # drawn; the title and shelf counts below use work_all (the true numbers)
    trows = project_table_rows(projects, notes, plans, tasks, tab_keys, home_sessions, chat, now, names)
    planned = [p for p in projects if p['_steps'] and any(s['state'] != 'done' for s in p['_steps'])]
    active = [p for p in projects if p.get('status') == 'active']

    shelf = lambda word: sum(1 for r in work_all if str(r['subtitle']).startswith(word))
    computed = {'waiting': len(waiting), 'holds': len(holds), 'work': len(work_all),
                'running': shelf('running'), 'queued': shelf('queued'), 'review': shelf('in review'),
                'done_today': shelf('finished'), 'active': len(active), 'plans': len(planned),
                'no_next': sum(1 for r in trows if r['cells']['next']['text'] == NO_NEXT),
                'rework_runs': (stats or {}).get('rework', {}).get('runs', 0),
                'rework_sent': (stats or {}).get('rework', {}).get('sent', 0)}

    # The verdict is a calm info callout (not the orange warning tone the reviewer flagged).
    blocks = [{'type': 'callout', 'tone': 'info', 'text': verdict_text(computed)}]

    waiting_list = {'type': 'list', 'title': f"Waiting on you · {computed['waiting']}",
                    'items': waiting or [{'title': NOTHING_WAITS, 'icon': 'check'}]}
    work_list = {'type': 'list', 'title': f"Work in motion · {computed['work']}",
                 'items': work or [{'title': NO_BOTS, 'icon': 'moon'}]}
    hold_list = {'type': 'list', 'title': f"On hold, not on you · {len(holds)}",
                 'items': holds[:LIST_DRAW_CAP] or [{'title': NOTHING_STUCK, 'icon': 'check'}]}
    # Work in motion and On hold are cut at 12 rows by the drawing tool: say so on the page.
    list_cuts = [x for x in (
        list_cut_note('Work in motion', len(work_all), len(work)),
        list_cut_note('On hold', len(holds), min(len(holds), LIST_DRAW_CAP))) if x]
    # The drawing tool keeps at most 12 rows per list (MAX_ITEMS3 in its list
    # reader) and at most 3 children per columns block (MAX_COLUMNS2; the Python
    # checker refuses more). So the first row is always exactly three lists
    # (Waiting, Work in motion, On hold), a long waiting list is split into
    # 12-row lists titled "More waiting on you · N", and those extra lists and
    # the cut-short note sit in their own valid blocks right after that row,
    # still next to the first waiting list. Every row still draws. The note is
    # a text block (a list `note` field would be dropped by the reader).
    row_extra = []
    cut = waiting_cut_note(computed['waiting'])
    if len(waiting) > MAX_WAITING_INFO:
        first_rows, rest_rows = waiting[:MAX_WAITING_INFO], waiting[MAX_WAITING_INFO:]
        waiting_list = {'type': 'list', 'title': f"Waiting on you · {len(first_rows)}",
                        'items': first_rows}
        more_lists = [{'type': 'list',
                       'title': f"More waiting on you · {len(rest_rows[i:i + MAX_WAITING_INFO])}",
                       'items': rest_rows[i:i + MAX_WAITING_INFO]}
                      for i in range(0, len(rest_rows), MAX_WAITING_INFO)]
        drawn = MAX_WAITING_INFO + MAX_MORE_LISTS * MAX_WAITING_INFO
        if len(waiting) > drawn:
            # The face holds a fixed number of blocks, so say on screen how many waiting rows
            # are not drawn on this page at all (they are still waiting; the job board has them).
            more_lists = more_lists[:MAX_MORE_LISTS]
            cut = (f"{cut} {_words(len(waiting) - drawn, 'waiting row')} "
                   f"{'is' if len(waiting) - drawn == 1 else 'are'} not drawn at all because the page is full.")
        if cut or list_cuts:
            row_extra.append({'type': 'text', 'text': ' '.join(([cut] if cut else []) + list_cuts + [WHERE_ALL])})
        for i in range(0, len(more_lists), MAX_IN_COLUMNS):
            chunk = more_lists[i:i + MAX_IN_COLUMNS]
            row_extra.append({'type': 'columns', 'children': chunk} if len(chunk) > 1 else chunk[0])
    if list_cuts and not row_extra:      # the face holds 8 blocks: join into the cut-short block when there is one
        row_extra.append({'type': 'text', 'text': ' '.join(list_cuts + [WHERE_ALL])})
    blocks.append({'type': 'columns', 'children': [waiting_list, work_list, hold_list]})
    blocks.extend(row_extra)
    # Row two gives the Projects table half the page (it was a third and wrapped to 3-4 lines).
    shown_rows = trows[:TABLE_ROW_CAP]
    second = ([{'type': 'table', 'caption': f"Projects · {len(shown_rows)}",
                                          'columns': [{'id': 'project', 'label': 'Project'},
                                                      {'id': 'next', 'label': 'Next step'},
                                                      {'id': 'steps', 'label': 'Steps done'},
                                                      {'id': 'status', 'label': 'Status', 'kind': 'badge'}],
                                          'rows': shown_rows}] if trows else [])
    if len(trows) > TABLE_ROW_CAP:
        second.append({'type': 'text', 'text': 'More active projects exist than fit in this table. The most recently active come first.'})
    chart = plan_chart(planned, notes, tasks, blocked_ids, names)
    if chart:
        second.append(chart)
    if not second:   # a brand-new Hermes: say so in plain words (an empty columns block would be refused)
        second.append({'type': 'text', 'text': EMPTY_PROJECTS})
    # The On-hold list is always shown (owner standing rule: an empty list is one quiet line,
    # never a missing box and never an empty one) — it sits in the first row, above the fold.
    blocks.append({'type': 'columns', 'children': second})

    why = why_section(waiting)
    if why:
        blocks.append(why)
    blocks.append({'type': 'section', 'title': clip(f'How the factory is running (last {REWORK_DAYS} days)', 60),
                   'collapsed': True,
                   'children': factory_blocks(stats, names, projects, tab_keys, home_sessions, chat)})

    blocks, problems = repair(blocks, facts, [p['name'] for p in projects])
    return {'blocks': blocks, 'computed': computed, 'chat_id': chat, 'repaired': bool(problems), 'problems': problems}


# ---------------------------------------------------------------- invariants

NONDISPLAY_KEYS = {'session', 'project_id', 'key', 'id', 'draft', 'url', 'href', 'src', 'type',
                   'color', 'family_key', 'move', 'tab', 'run', 'card_ids', 'kind', 'unit', 'state'}


def _display_strings(value):
    """Every string a reader can see on the face (action addresses and ids excluded on purpose)."""
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            if k in NONDISPLAY_KEYS:
                continue
            out += _display_strings(v)
    elif isinstance(value, list):
        for v in value:
            out += _display_strings(v)
    elif isinstance(value, str):
        out.append(value)
    return out


def _deep(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _deep(v)
    elif isinstance(node, list):
        for v in node:
            yield from _deep(v)


def _own_names(facts):
    """The owner's project names: a name is the owner's own word, never machine wording."""
    return [str(p.get('name')) for p in (facts or {}).get('projects') or [] if isinstance(p, dict) and p.get('name')] + \
           [str(n) for n in ((facts or {}).get('names') or {}).values() if n]


def validate(blocks, facts=None):
    """The Portfolio invariants, read back from the finished blocks (one source: the rows themselves).
    Returns problems; [] means the face is sound. Callers repair, they do not refuse (see repair())."""
    problems = []
    facts = facts or {}
    own = _own_names(facts)
    texts = _display_strings(blocks)

    for t in texts:
        probe = safety._without(t, own)
        if safety.has_id(probe):
            problems.append(f'id on the face: “{clip(t, 40)}”')
        if safety.has_jargon(probe):
            problems.append(f'jargon on the face: “{clip(t, 40)}”')

    problems.extend(route_problems(blocks))

    if len(blocks) > FACE_BLOCK_CAP:
        problems.append(f'face has {len(blocks)} blocks, cap {FACE_BLOCK_CAP}')

    def is_quiet_row(r):
        """A placeholder row this module wrote itself. Matched by exact text, never by a phrase, so a job or project
        whose own title happens to contain those words can never throw the counts off."""
        title = str((r.get('title') if isinstance(r, dict) else r) or '')
        return title in QUIET_ROWS

    # What the page itself says about cut lists: {list name: (true total, number not shown)}.
    said = {}
    for b in blocks:
        for node in _deep(b):
            if node.get('type') == 'text':
                for name, total, hidden in CUT_LIST_RE.findall(str(node.get('text', ''))):
                    said[name] = (int(total), int(hidden))
    used_said = set()

    for b in blocks:
        for node in _deep(b):
            t = node.get('type')
            if t in ('list', 'table'):
                rows = node.get('items') or node.get('rows') or []
                label = str(node.get('title') or node.get('caption') or t)
                m = re.search(r'· (\d+)\s*$', label.strip())
                if m:
                    data_rows = [r for r in rows if isinstance(r, dict) and not is_quiet_row(r)]
                    cut_name = next((n for n in CUT_LISTS if label.strip().startswith(n)), None) if t == 'list' else None
                    if cut_name in said and said[cut_name][0] == int(m.group(1)) \
                            and said[cut_name][1] > 0 and said[cut_name][0] == len(data_rows) + said[cut_name][1]:
                        used_said.add(cut_name)      # a true total, matched by the number the page says is not shown
                    elif int(m.group(1)) != len(data_rows):
                        problems.append(f'“{clip(label, 40)}” count does not match its rows ({len(data_rows)})')
                total = 0
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    total += len(r.get('details') or [])
                    acts = any(k in r for k in ('draft', 'tab', 'run'))
                    is_quiet = is_quiet_row(r)
                    if not (r.get('details') or acts) and not is_quiet:
                        problems.append(f'row goes nowhere: “{clip(r.get("title"), 30)}” in “{clip(label, 30)}”')
                    if t == 'table' and not is_quiet and not r.get('details'):
                        who = str(((r.get('cells') or {}).get('project') or {}).get('text') or '?')
                        problems.append(f'table row opens nothing: “{clip(who, 30)}”')
                if total > DETAILS_PER_BLOCK:
                    problems.append(f'“{clip(label, 30)}” opens {total} detail items, cap {DETAILS_PER_BLOCK}')
            if t == 'chart' and node.get('series'):
                det = node.get('details') or []
                if len(det) != len(node.get('x') or []):
                    problems.append('chart details must cover every bar')
                elif any(not d for d in det):
                    problems.append('a chart bar opens nothing — every bar must do a job')

    callout = next((b for b in blocks if b.get('type') in ('heading', 'callout')), None)
    # The lists and table of the face: top-level blocks, and the children of any columns block.
    flat = []
    for b in blocks:
        if b.get('type') == 'columns':
            for x in _columns_children(b):
                flat.append(x)
        else:
            flat.append(b)
    for b in blocks:
        if b.get('type') == 'columns' and len(b.get('children') or []) > MAX_IN_COLUMNS:
            problems.append(f"a columns block holds {len(b['children'])} children, the drawing tool keeps {MAX_IN_COLUMNS}")
    waiting_list = next((b for b in flat if str(b.get('title', '')).startswith('Waiting on you')), None)
    work_list = next((b for b in flat if str(b.get('title', '')).startswith('Work in motion')), None)
    table = next((b for b in flat if b.get('type') == 'table'), None)
    # Nothing on the face may send: a pop-out `run` goes straight to the model (not a draft).
    for node in _deep(blocks):
        if isinstance(node, dict) and 'run' in node:
            problems.append(f'“{clip(node.get("label") or node.get("title") or "?", 30)}” sends instead of drafting (run)')
    # Counts live only in list/table/chart titles directly above their rows; the verdict is words.
    # The one exception is the cut-short note: a drawn text block beside the waiting
    # lists saying how many waiting rows have no pop-out help (its numbers belong to
    # the waiting rows, exactly what the lists themselves carry). Every other free
    # text number is still refused.
    for name in sorted(set(said) - used_said):
        problems.append(f'the page says “{name}” has rows not shown, its title does not carry the matching total')
    for b in blocks:
        if b.get('type') in ('callout', 'heading') and re.search(r'\d', str(b.get('text', ''))):
            problems.append('a free-floating number: “' + clip(str(b.get('text')), 40) + '”')
        if b.get('type') == 'text' and re.search(r'\d', str(b.get('text', ''))) \
                and not WAITING_NOTE_RE.search(str(b.get('text', ''))) \
                and not (CUT_LIST_RE.search(str(b.get('text', ''))) and 'not shown' in str(b.get('text', ''))):
            problems.append('a free-floating number: “' + clip(str(b.get('text')), 40) + '”')
        if b.get('type') == 'text' and len(str(b.get('text', '')).strip()) > READER_TEXT_LIMIT:
            problems.append(f'a text block is {len(str(b.get("text", "")).strip())} characters; the drawing tool keeps '
                            f'{READER_TEXT_LIMIT} and would drop the end: “' + clip(str(b.get('text')), 40) + '”')
    if waiting_list is not None and any(str(x.get('title', '')).startswith('More waiting on you') for x in flat):
        shown_total = sum(1 for x in flat if str(x.get('title', '')).startswith(('Waiting on you', 'More waiting on you'))
                          for r in x.get('items') or [] if not is_quiet_row(r))
        if callout:
            vtext0 = str(callout.get('text', ''))
            if vtext0.startswith('Something waits on you') and not shown_total:
                problems.append('verdict says something waits on you, the lists are empty')
            elif vtext0.startswith('Nothing waits on you') and shown_total:
                problems.append(f'verdict says nothing waits on you, the lists show {shown_total}')
    if callout:
        vtext = str(callout.get('text', ''))
        if waiting_list is not None:
            shown = sum(1 for r in waiting_list.get('items') or [] if not is_quiet_row(r))
            if vtext.startswith('Something waits on you'):
                if not shown:
                    problems.append('verdict says something waits on you, the list is empty')
            elif vtext.startswith('Nothing waits on you'):
                if shown:
                    problems.append(f'verdict says nothing waits on you, the list shows {shown}')
            else:
                problems.append('verdict waiting sentence malformed: ' + clip(vtext[:50], 50))
        if work_list is not None:
            run_rows = sum(1 for r in work_list.get('items') or [] if str(r.get('subtitle', '')).startswith('running'))
            if 'Bots are running' in vtext:
                if not run_rows:
                    problems.append('verdict says bots are running, the shelf shows none')
            elif 'No bots are running' in vtext or 'No bots are working' in vtext:
                if run_rows:
                    problems.append('verdict says no bots are running, the shelf shows some')
            else:
                problems.append('verdict running sentence malformed: ' + clip(vtext[:50], 50))
        if table is not None:
            no_next = sum(1 for r in table.get('rows') or []
                          if str(((r.get('cells') or {}).get('next') or {}).get('text')) == NO_NEXT)
            if 'Some projects have no next step' in vtext:
                if not no_next:
                    problems.append('verdict says some projects have no next step, the table marks none')
            elif 'Every active project has a next step' in vtext:
                if no_next:
                    problems.append('verdict says every project has a next step, the table marks gaps')
            else:
                problems.append('verdict no-next sentence malformed: ' + clip(vtext[:50], 50))

    return sorted(set(problems))


DEGRADED_FACE = [{'type': 'callout', 'tone': 'info',
                  'text': 'The overview could not be drawn this time. The project tabs are still up to date.'}]


def repair(blocks, facts, names=()):
    """Never refuse the face. Machine wording in a line is replaced by a plain fallback (logged once) and the
    face is checked again. Only a face that is still unsound after that (a bug in the counts, not a bad line)
    becomes the short notice above, so the project tabs and everything else still draw."""
    problems = validate(blocks, facts)
    if not problems:
        return blocks, []
    for p in problems:
        safety.log_once('portfolio line', p)
    fixed = safety.scrub(blocks, ignore=_own_names(facts) or list(names), kind='portfolio line')
    remaining = validate(fixed, facts)
    if remaining:
        for p in remaining:
            safety.log_once('portfolio', p)
        return [dict(b) for b in DEGRADED_FACE], problems
    return fixed, problems


def _columns_children(block):
    return [x for x in block.get('children') or [] if isinstance(x, dict)]


def readback(blocks):
    """The counts a reviewer (or report_summary) can re-derive from the written face alone."""
    counts = {}
    for b in blocks:
        for node in _deep(b):
            t = node.get('type')
            if t == 'list':
                counts[str(node.get('title') or 'list')] = len(node.get('items') or [])
            elif t == 'table':
                counts[str(node.get('caption') or 'table')] = len(node.get('rows') or [])
            elif t in ('callout', 'heading'):
                counts['verdict'] = str(node.get('text') or '')[:160]
    return counts
