"""What CAT adds to the board. Read-only: it only reads settings.json, pending.json, sweep.json, Hermes's cron job list and the
Kanban, and never writes.

  catching_strip     "Catching: Live ○ · Nightly ○ · By hand ●" (real state: ⚠ if Nightly is on but its Hermes job is gone), with a row
                     for each switch and one for "Catch this chat", and an honest note of when the nightly sweep last ran
  pending_section    "🌙 N possible catches from yesterday" (filed overnight, keep or skip each), then "Caught, waiting for your choice"
  finished_section   "Finished": recent finished jobs, with "open the result" only when a real result file exists

The words quoted from a chat are NOT drawn on the board unless the owner turned `board_quotes` on: they stay in chat.

The rows only DRAFT a chat message for the owner to send (they never send anything themselves).
"""
import datetime as dt
import time

from . import cat_engine as eng
from . import cat_settings as cfg
from . import cat_store as store
from . import cat_sweep as sweep
from . import paths
from .kanban import deliverables, result_paths, task_rows
from .pm_board import clip, job_title

FINISHED_DAYS = 14
FINISHED_MAX = 8
NO_RESULT = 'Marked done; no result attached'
BEST = {'idea': 'idea', 'decision': 'decision', 'todo': 'todo', 'project_update': 'add', 'new_project': 'project'}


def _draft(text):
    return {'draft': {'text': text}}


def catching_strip(home=None, now=None):
    s = cfg.load(home)
    st = sweep.real_state(home)
    switch_rows = [{'title': f"{cfg.LABELS[k]}: turn {'off' if s[k] else 'on'}", 'subtitle': f"puts /cat {w} {'off' if s[k] else 'on'} in your message box; you press Enter", 'icon': 'pin',
                    **_draft(f"/cat {w} {'off' if s[k] else 'on'}")}
                   for k, w in (('live_listener', 'live'), ('nightly_sweep', 'nightly'), ('by_hand', 'byhand'))]
    switch_rows.append({'title': 'Catch this chat', 'subtitle': 'asks the assistant in your chat to suggest what is worth keeping', 'icon': 'pin', **_draft('Catch this chat')})
    live = ('Live listener is on: the assistant may add one 🐱 line to a reply when it is confident, and never repeats a quote you skipped.'
            if s['live_listener'] else 'Live listener is off.')
    chose = (f" Model: {s['model']}" + (f" via {s['provider']}." if s['provider'] else '.')) if s['nightly_sweep'] and s['model'] else ''
    # Upstream hermes-genui only accepts a button whose message does not start with "/", so the switches are tappable list rows
    # (a row can draft a message into the message box; the owner still presses Enter themselves).
    return [{'type': 'text', 'text': cfg.strip_text(s, nightly_ok=st['ok'] if s['nightly_sweep'] else None)},
            {'type': 'list', 'title': 'Switches and catching', 'items': switch_rows},
            {'type': 'text', 'text': live},
            {'type': 'text', 'text': sweep.last_run_note(home, now) + chose + sweep.waiting_note(home)}]


def _kinds(it):
    return eng.KIND_WORDS[it['kind']].lower()


def _night_rows(items, home, now):
    shows = cfg.load(home)['board_quotes']
    rows, skips = [], []
    for it in items[::-1]:
        last_day = dt.datetime.fromtimestamp(it['expires_at'] - 1, tz=dt.timezone.utc).strftime('%b %-d') if it.get('expires_at') else ''
        info = ([['What was said', clip(it['quote'], 200)]] if shows else
                [['What was said', 'Kept private: see the exact words in chat with /cat status']]) + [['Said by', it.get('said_by', 'you')]]
        if it.get('project'):
            info.append(['Probably for', clip(it['project'], 80)])
        info.append(['Your choices', 'Keep (saves it the way it was suggested) or Skip (never offered again). It disappears by itself' + (f' after {last_day}' if last_day else '') + '.'])
        rows.append({'title': clip(it['title'], 60), 'subtitle': f'{_kinds(it)} · overnight · tap to keep', 'icon': 'pin',
                     'details': [{'label': a, 'note': b} for a, b in info],
                     'info': [{'type': 'table', 'columns': ['', ''], 'rows': info}], 'info_title': 'Why this was caught',
                     **_draft(f"/cat keep {it['code']}")})
        skips.append({'title': 'Skip: ' + clip(it['title'], 50), 'subtitle': 'never offered again', 'icon': 'pin', **_draft(f"/cat skip {it['code']}")})
    return rows, skips


def _night_title(items, now):
    n = len(items)
    word = f"possible catch{'es' if n != 1 else ''}"
    yesterday = (dt.datetime.fromtimestamp(now) - dt.timedelta(days=1)).strftime('%Y-%m-%d')
    if all(i.get('day') == yesterday for i in items):
        return f'🌙 {n} {word} from yesterday'
    oldest = min(i.get('day') or '9999' for i in items)
    return f'🌙 {n} {word} from the last few days' + (f' (oldest: {dt.datetime.strptime(oldest, "%Y-%m-%d").strftime("%b %-d")})' if oldest != '9999' else '')


def pending_section(home=None, now=None):
    now = now if now is not None else time.time()
    everything = store.pending(home, now)
    night = [i for i in everything if i.get('origin') == 'nightly']
    waiting = [i for i in everything if i.get('origin') != 'nightly']
    out = []
    if night:
        rows, skips = _night_rows(night, home, now)
        out += [{'type': 'list', 'title': _night_title(night, now), 'items': rows},
                {'type': 'list', 'title': 'Not for you? Skip one of these', 'items': skips}]
    if not waiting:
        return out + [{'type': 'text', 'text': 'Caught, waiting for your choice: nothing right now.'}]
    rows = []
    for it in waiting[::-1]:
        shows = cfg.load(home)['board_quotes']
        info = ([['What was said', clip(it['quote'], 200)]] if shows else
                [['What was said', 'Kept private: see the exact words in chat with /cat status']]) + [['Said by', it.get('said_by', 'you')]]
        for label, k in (('Owner', 'owner'), ('Due', 'due'), ('Probably for', 'project')):
            if it.get(k):
                info.append([label, clip(it[k], 80)])
        info.append(['Your choices', 'Save idea, Record decision, Track to-do, Start project, Add to project, or Skip. Pick one in chat.'])
        best = BEST[it['kind']]
        rows.append({'title': clip(it['title'], 60), 'subtitle': f"{eng.KIND_WORDS[it['kind']].lower()} · needs your choice", 'icon': 'pin',
                     'details': [{'label': a, 'note': b} for a, b in info],
                     'info': [{'type': 'table', 'columns': ['', ''], 'rows': info}], 'info_title': 'Why this was caught',
                     **_draft(f"/cat {best} {it['code']}" + (f" {it['project']}" if best == 'add' and it.get('project') else ''))})
    return out + [{'type': 'list', 'title': f'Caught, waiting for your choice · {len(rows)}', 'items': rows}]


def finished_jobs(tasks, now):
    """The Finished rows, newest first. One list for the board and for /cat open, so row numbers always agree."""
    cutoff = now - FINISHED_DAYS * 86400
    return sorted((t for t in tasks or [] if t.get('status') == 'done' and cutoff <= (t.get('completed_at') or 0) <= now),
                  key=lambda t: (-(t.get('completed_at') or 0), t['id']))[:FINISHED_MAX]


def finished_drawn_at(now):
    """Short 'drawn at' line for the Finished list: the list is a saved picture, and its
    row numbers (used by /cat open) belong to that drawing, not to whatever finished later."""
    when = dt.datetime.fromtimestamp(now).strftime('%b %-d, %-I:%M %p')
    return (f'Finished, drawn at {when}. Its row numbers belong to this drawing, '
            'so redraw the board before typing /cat open <number> if anything has finished since.')


def finished_section(tasks, notes, names, now, kanban_path, home=None):
    done = finished_jobs(tasks, now)
    if not done:
        return [{'type': 'text', 'text': finished_drawn_at(now) + ' Nothing finished in the last two weeks.'}]
    found = deliverables(kanban_path, [t['id'] for t in done]) if kanban_path else {}
    rows = []
    for n, t in enumerate(done, 1):
        title = job_title(t['id'], t.get('title'), notes)
        when = dt.datetime.fromtimestamp(t['completed_at'], dt.timezone.utc).strftime('%b %-d')
        got = found.get(t['id']) or {'files': [], 'missing': [], 'summary': ''}
        have, lost = got['files'], got['missing']
        if have:
            result = 'Attached: ' + clip(', '.join(have), 100)
        elif lost:
            result = 'Marked done; its result file (' + clip(', '.join(lost), 60) + ') cannot be found any more'
        else:
            result = NO_RESULT
        info = [['Finished', when], ['Result', result]]
        if got['summary']:
            info.append(['What it reported', clip(got['summary'], 200)])
        # a row with a file shows the file's NAME (never its folder); the open control is /cat open <row number>
        row = {'title': clip(title, 60), 'subtitle': clip(', '.join(have), 100) if have else result, 'icon': 'check',
               'details': [{'label': a, 'note': b} for a, b in info],
               'info': [{'type': 'table', 'columns': ['', ''], 'rows': info}], 'info_title': 'What came of it'}
        if have:
            row.update(_draft(f'/cat open {n}'))
        rows.append(row)
    return [{'type': 'text', 'text': finished_drawn_at(now)},
            {'type': 'list', 'title': f'Finished · {len(rows)}', 'items': rows}]


OPEN_LIMIT = 3000      # characters of one result file shown in chat


def open_result(n, home, now, kanban_path=None):
    """The words of /cat open <n>: the n-th row of Finished, shown in chat. Reads only; names a file, never a folder."""
    path = kanban_path or paths.kanban_db(home)
    try:
        done = finished_jobs(task_rows(path, now), now)
    except Exception:
        return 'The Kanban could not be read, so nothing was opened.'
    if not done:
        return 'Nothing finished in the last two weeks, so there is nothing to open.'
    if not isinstance(n, int) or not 1 <= n <= len(done):
        return f'There is no row {n} in Finished. Say a number from 1 to {len(done)}.'
    t = done[n - 1]
    files = result_paths(path, [t['id']]).get(t['id']) or []
    if not files:
        return f'Row {n} has no result file to open.'
    out = []
    for name, fp in files[:3]:
        try:
            with open(fp, 'rb') as fh:
                raw = fh.read(OPEN_LIMIT * 4 + 1)
            text = raw.decode('utf-8', 'replace')
            if b'\x00' in raw or text.count('\ufffd') > len(text) // 20 + 1:
                raise ValueError('not text')
        except (OSError, ValueError):
            out.append(f'{name}: this is not a plain-text file, so CAT cannot show it here.')
            continue
        more = len(text) > OPEN_LIMIT
        out.append(f'{name}:\n' + text[:OPEN_LIMIT].rstrip() + ('\n…(the rest is not shown)' if more else ''))
    return f"Row {n}, {clip(job_title(t['id'], t.get('title'), {}), 60)} — result:\n\n" + '\n\n'.join(out)
