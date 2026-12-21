#!/usr/bin/env python3
"""Build the Chat-to-Action Tracker board: Portfolio + project tabs + Hermes updates, from Hermes Projects and Kanban.

    python3 -m cat_tracker --out board.json                 # write the block JSON
    python3 -m cat_tracker --board-id 1a2b3c4d --write      # update an existing GenUI board in place

Only upstream GenUI blocks are used. One bad line or one failing tab never stops the rest of the board.
"""
import argparse
import datetime as dt
import hashlib
import importlib
import importlib.util
import json
import re
import sqlite3
import sys
import time
import types
from collections import Counter
from pathlib import Path

from . import brand, first_project, hermes_updates, home_guard, living_board, metrics_blocks as mb, paths, pm_board, project_tree, safety, sources, story_numbers
from .cat_board import catching_strip, finished_section, pending_section
from .detail_safety import is_project_tie, sanitize_detail
from .kanban import DataUnavailable, project_jobs, read_json_file, task_rows


class Refused(RuntimeError):
    """The whole run cannot continue (no readable Kanban, or an unwritable target). Parts failing is NOT this."""


MAX_TABS = 6            # upstream GenUI: a tabs block holds 2-6 tabs
TAB_LABEL_MAX = 30      # upstream GenUI: a tab label is at most 30 characters
CLOSED = project_tree.CLOSED

DEFAULTS = {
    'board_id': None,                     # the id of an existing GenUI board to update in place (optional)
    'labels': {'portfolio_tab': 'Portfolio', 'updates_tab': 'Hermes updates'},
    'display_names': {},                  # project id -> label shown on the board
    'project_tabs': [],                   # pin tabs: [{"project_id": ..., "label": ...} | {"project_ids": [...], ...}]
    'max_project_tabs': 4,
    'merge_sub_projects': True,           # a sub-project's numbers sit on its parent's tab
    'routine_job_prefixes': [],           # idempotency-key prefixes of scheduled jobs (kept out of "work in motion")
    'plan_steps_dir': None,               # optional folder of <project id>.json plan files
    'reviewer_profiles': ['reviewer'],    # task_runs.profile values that count as reviews for the rework numbers
    'project_homes_path': None,           # optional file of saved home chats {project id: {"home_session": chat id}}
    'draft_chat_id': None,                # optional chat id: "ask Hermes" buttons then draft into that chat
    'hermes_updates': {'enabled': True, 'fixture': None},
    'source_modules': [], 'source_paths': [], 'use_hermes_source': True,
    'jargon_words': None,
    'reads_path': None, 'notes_path': None,
}


PATH_KEYS = ('plan_steps_dir', 'reads_path', 'notes_path', 'project_homes_path')


def _resolve(base, value):
    """A relative path in a setup file means "next to that file"."""
    p = Path(value).expanduser()
    return str(p if p.is_absolute() else base / p)


def load_config(config_path=None, projects_path=None):
    """defaults <- config.json <- projects.json (per-project settings). Missing files are fine."""
    out = json.loads(json.dumps(DEFAULTS))
    for path in (config_path, projects_path):
        data = read_json_file(Path(path).expanduser(), {}) if path else {}
        if isinstance(data, dict):
            base = Path(path).expanduser().resolve().parent
            for k, v in data.items():
                if k.startswith('_'):
                    continue            # _about / _example keys are documentation
                if k in PATH_KEYS and isinstance(v, str):
                    v = _resolve(base, v)
                if k == 'hermes_updates' and isinstance(v, dict) and isinstance(v.get('fixture'), str):
                    v = dict(v, fixture=_resolve(base, v['fixture']))
                out[k] = {**out[k], **v} if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def _ids(item):
    return item.get('project_ids') or ([item['project_id']] if item.get('project_id') else [])


# ---------------------------------------------------------------- reads (optional, authored text)

CONDITIONS = {'rework_per_job_up', 'unlinked_share_over_10', 'project_parked_but_active'}
REWORK_BAND = 0.10
UNLINKED_LIMIT = 0.10
STALE_AFTER_DAYS = 2


def fmt(x):
    return '—' if x is None else str(x)


def date_short(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime('%b %-d') if ts is not None else 'unknown'


def kpis(items):
    return {'type': 'kpis', 'items': items}


def share_of(part, whole):
    if part is None or not whole:
        return None
    return f"{round(100 * part / whole)}%"


def rework_trend(numbers):
    """'more' / 'less' / 'about the same': sent-back per finished job this week vs last week. None when unknown."""
    weeks = numbers.get('weeks') or []
    if len(weeks) < 2:
        return None
    cur, prev = weeks[-1], weeks[-2]
    f1, s1, f0, s0 = cur.get('finished'), cur.get('sent_back'), prev.get('finished'), prev.get('sent_back')
    if not f1 or not f0 or s1 is None or s0 is None:
        return None
    r1, r0 = s1 / f1, s0 / f0
    if r0 == 0:
        return 'more' if r1 > 0 else 'about the same'
    if r1 > r0 * (1 + REWORK_BAND):
        return 'more'
    if r1 < r0 * (1 - REWORK_BAND):
        return 'less'
    return 'about the same'


def condition_value(name, numbers, pid=None):
    """True or False from the numbers; None when the numbers cannot say."""
    weeks = numbers.get('weeks') or []
    this = weeks[-1] if weeks else {}
    if name == 'rework_per_job_up':
        t = rework_trend(numbers)
        return None if t is None else t == 'more'
    if name == 'unlinked_share_over_10':
        no, fin = (numbers.get('unlinked') or {}).get('finished_7d'), this.get('finished')
        return None if no is None or not fin else no / fin > UNLINKED_LIMIT
    if name == 'project_parked_but_active':
        row = next((p for p in numbers.get('projects') or [] if pid is not None and p.get('project_id') == pid), None)
        if row is None or row.get('status') is None or row.get('finished_7d') is None:
            return None
        return row['status'] == 'parked' and row['finished_7d'] > 0
    raise ValueError(f'unknown condition {name!r}')


def check_conditions(reads):
    """Drop (not refuse) any read that names a condition this builder does not know; say so once."""
    portfolio = reads.get('portfolio') or {}
    for pid, r in list((reads.get('projects') or {}).items()):
        n = r.get('when') if isinstance(r, dict) else None
        if n is not None and n not in CONDITIONS:
            safety.log_once('reads', f'unknown condition {n!r} for one project; its read is left out')
            reads['projects'].pop(pid)
    if portfolio.get('when') is not None and portfolio['when'] not in CONDITIONS:
        safety.log_once('reads', f"unknown condition {portfolio['when']!r} in the portfolio read; it is left out")
        reads['portfolio'] = {}
    return reads


def when_holds(item, numbers, pid=None):
    name = item.get('when')
    return name is None or condition_value(name, numbers, pid) is True


def read_age_days(as_of, now):
    try:
        d = dt.date.fromisoformat(str(as_of)[:10])
    except (TypeError, ValueError):
        return None  # unparseable dates are unknown, not stale
    return (dt.datetime.fromtimestamp(now, dt.timezone.utc).date() - d).days


def is_stale(read, now):
    """True when the read's as_of is more than STALE_AFTER_DAYS older than now. Undated reads are not stale."""
    if not isinstance(read, dict):
        return False
    age = read_age_days(read.get('as_of'), now)
    return age is not None and age > STALE_AFTER_DAYS


def stale_text(read):
    return f"Hermes's read from {read.get('as_of')} is out of date; ask for a fresh one."


PLACEHOLDER = re.compile(r'\{([^{}]*)\}')


def placeholder_values(numbers, pid=None):
    """Values for {portfolio.*} and {project.*} placeholders in authored reads, from the same numbers the KPIs use."""
    weeks = numbers.get('weeks') or []
    this = weeks[-1] if weeks else {}
    unlinked = numbers.get('unlinked') or {}
    finished, no_project = this.get('finished'), unlinked.get('finished_7d')
    vals = {'portfolio.finished_7d': finished, 'portfolio.sent_back_7d': this.get('sent_back'),
            'portfolio.unlinked_finished_7d': no_project, 'portfolio.unlinked_share_7d': share_of(no_project, finished),
            'portfolio.rework_trend': rework_trend(numbers)}
    row = next((p for p in numbers.get('projects') or [] if pid is not None and p.get('project_id') == pid), None)
    if row:
        fr = row.get('fix_rounds_30d')
        vals.update({'project.finished_7d': row.get('finished_7d'), 'project.sent_back_7d': row.get('sent_back_7d'),
                     'project.fix_rounds_30d': None if fr is None else round(fr, 1)})
    return vals


def fill_text(text, vals):
    def sub(m):
        v = vals.get(m.group(1).strip())
        return 'unknown' if v is None else str(v)
    return PLACEHOLDER.sub(sub, text).replace('{', '').replace('}', '')


def fill_tree(obj, vals):
    if isinstance(obj, str):
        return fill_text(obj, vals)
    if isinstance(obj, dict):
        return {k: fill_tree(v, vals) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill_tree(v, vals) for v in obj]
    return obj


# ---------------------------------------------------------------- small helpers

def action_text(text, limit):
    # GenUI clips to UTF-16 units. Fit the text without splitting a supplementary character.
    data = text.encode('utf-16-le')
    if len(data) <= limit * 2:
        return text
    return data[:(limit - 1) * 2].decode('utf-16-le', errors='ignore').rstrip() + '…'


ASK_PHRASE = "Let's work through this open ask for"


def open_ask_run(name, clean):
    return f"{ASK_PHRASE} {name}: {clean}"


def ask_buttons(raw_asks, name):
    """('label', 'run') pairs for one project's open asks, in read order, deduped by display text."""
    out = []
    for a in raw_asks or []:
        clean = mb.plain_text(a) if isinstance(a, str) else ''
        if clean and clean not in [x[0] for x in out]:
            out.append((clean, open_ask_run(name, clean)))
    return out


def stuck_buttons(cards):
    """{task id: button} for stopped jobs. Duplicate labels are numbered so every button stays distinct."""
    labels = {tid: action_text(title, 40) for tid, _, title, _ in cards}
    counts = Counter(labels.values())
    used = set(counts)
    numbers = Counter()
    buttons = {}
    for tid, name, title, pid in cards:
        label = base = labels[tid]
        if counts[base] > 1:
            while label in used:
                numbers[base] += 1
                prefix = f'{numbers[base]}. '
                label = prefix + action_text(title, 40 - len(prefix))
            used.add(label)
        subject = re.sub(r'\s*@\s*', ' at ', f'{name}: {title}')
        run = f"Let's work through the stuck job (card {tid}) for {subject}"
        buttons[tid] = {'label': label, 'run': action_text(run, 300), 'project_id': pid}
    return buttons


# ---------------------------------------------------------------- tabs

def select_tabs(numbers, tree, config, limit):
    """[{label, projects, project_ids, missing}]: pinned tabs first, then the most active open projects.
    A sub-project's numbers ride on its parent's tab (merge_sub_projects)."""
    rows = {p['project_id']: p for p in numbers.get('projects', [])}
    names = {**{pid: n for pid, n in tree.names.items() if n}, **(config.get('display_names') or {})}
    labels = mb.project_labels(rows.values(), names)
    out, used = [], set()
    for item in config.get('project_tabs') or []:
        ids = _ids(item)
        if not ids or len(out) >= limit:
            continue
        matches = [rows[i] for i in ids if i in rows]
        out.append({'label': mb.plain_text(item.get('label') or '') or labels.get(ids[0]) or mb.UNLABELED,
                    'projects': matches, 'project_ids': ids, 'missing': [i for i in ids if i not in rows]})
        used.update(ids)
    families = tree.families() if config.get('merge_sub_projects') else {pid: [pid] for pid in tree.order}
    cands = []
    for root, ids in families.items():
        ids = [i for i in ids if i in rows]
        if not ids or root not in rows or tree.status.get(root) in CLOSED or used & set(ids):
            continue
        cands.append((root, ids))
    # also projects that only exist in Kanban (no Projects record) and are not closed
    for pid in rows:
        if pid not in tree.names and pid not in used and not any(pid in ids for _, ids in cands):
            cands.append((pid, [pid]))
    def activity(entry):
        ps = [rows[i] for i in entry[1]]
        return (sum(p.get('finished_7d') or 0 for p in ps), max((p.get('last_moved') or 0 for p in ps), default=0))
    for root, ids in sorted(cands, key=activity, reverse=True)[:max(0, limit - len(out))]:
        out.append({'label': labels.get(root) or mb.UNLABELED, 'projects': [rows[i] for i in ids],
                    'project_ids': ids, 'missing': []})
    for tab in out:
        tab['label'] = action_text(tab['label'], TAB_LABEL_MAX)
    return out


def chat_controls(name, lead_id, project_ids, homes, state_db, opens_ok=False):
    """The project page's chat controls: Continue (the project's live home chat, else a plain sentence), New chat
    (filed under the project; only an explicit press creates one), and the project's recent chats. Nothing here
    sends text. A home is shown only when home_guard says it is live and filed under this same project."""
    sub = lambda t: re.sub(r'\s*@\s*', ' at ', t)
    if not opens_ok:      # the drawing tool cannot open a chat without sending text: words only, no buttons
        none = [] if ((homes or {}).get(lead_id) or {}).get('home_session') else [{'type': 'text', 'text': home_guard.NO_HOME}]
        return none + [{'type': 'text', 'text': living_board.sidebar_chats_text(name)}]
    home = ((homes or {}).get(lead_id) or {}).get('home_session')
    start = []
    if home:
        start.append({'label': 'Continue chat', 'run': action_text(f'Open the {sub(name)} chat', 300), 'open': 'session', 'session': home})
    start.append({'label': 'New chat', 'run': action_text(f'Start a new {sub(name)} chat', 300), 'project_id': lead_id, 'open': 'new'})
    kids = [{'type': 'actions', 'items': start}]
    if not home:
        kids.insert(0, {'type': 'text', 'text': home_guard.NO_HOME})
    chats = home_guard.recent_chats(state_db, project_ids) if state_db else None
    if chats is None:
        kids.append({'type': 'text', 'text': 'Recent chats are not available right now.'})
        return kids
    recent = [(mb.plain_text(t) or 'Untitled chat', sid) for t, sid, _ in chats if sid != home][:home_guard.CHATS_PER_PROJECT]
    if not recent:
        kids.append({'type': 'text', 'text': 'No other chats are filed under this project yet.'})
        return kids
    kids.append({'type': 'text', 'text': 'Recent chats'})
    items = [{'label': action_text(t, 40), 'run': action_text(f'Open the chat: {sub(t)}', 300), 'open': 'session', 'session': sid}\
             for t, sid in recent]
    kids.extend({'type': 'actions', 'items': items[i:i + 3]} for i in range(0, len(items), 3))
    return kids


def project_tab(tab, ps, pr, raw_projects, now, project_jobs_map, stuck, homes=None, state_db=None, opens_ok=False):
    """One project tab, top to bottom: what it's for, where it is, what changed, what needs you, the numbers, the
    buttons, and the job log folded away. A merged tab reads its first project for the words and asks, and sums the
    numbers across all of them."""
    lead_id = tab['project_ids'][0]
    lead = next((p for p in ps if p['project_id'] == lead_id), None)
    missing = tab.get('missing') or []
    total_ids = len(tab['project_ids'])
    r = pr(lead_id)
    raw = raw_projects.get(lead_id) if isinstance(raw_projects.get(lead_id), dict) else {}
    name = tab['label']
    metrics = (lead or {}).get('metrics') or {}
    stale = is_stale(raw, now)
    kids = [{'type': 'heading', 'text': name}]
    purpose = mb.plain_text(r.get('purpose')) if isinstance(r.get('purpose'), str) else ''
    kids.append({'type': 'text', 'text': purpose or ('No current purpose recorded.' if stale else 'No purpose recorded yet.')})
    # Chat controls come first: a project page takes you back to your chat. One that fails never stops the tab.
    kids.append({'type': 'section', 'title': 'Chats', 'children': safety.contain(
        'Chats', lambda: chat_controls(name, lead_id, tab['project_ids'], homes, state_db, opens_ok),
        lambda: [{'type': 'text', 'text': 'Chat controls are not available right now.'}])})
    if lead is None:
        where = [{'type': 'text', 'text': 'Plan not shown: this project record is not available right now.'}]
    else:
        where = [{'type': 'text', 'text': mb.where_line(metrics.get('plan'))}]
        path = mb.path_list(metrics)
        if path:
            where.append(path)
    kids.append({'type': 'section', 'title': 'Where it is', 'children': where})
    as_of = raw.get('as_of')
    changed_title = f"What changed this week · as of {as_of}" if as_of else 'What changed this week'
    changed, items = [], []
    if stale:
        changed = [{'type': 'text', 'text': stale_text(raw)}]
    else:
        items = [x for x in (mb.plain_text(x) for x in (r.get('changed') or []) if isinstance(x, str)) if x][:3]
        if items:
            changed = [{'type': 'list', 'items': [{'title': x} for x in items]}]
    tab_jobs = [row for pid in tab['project_ids'] for row in (project_jobs_map or {}).get(pid, ())]
    # each job keeps its own project (never the tab lead's): a merged tab holds jobs of several projects
    job_project = {row[0]: pid for pid in tab['project_ids'] for row in (project_jobs_map or {}).get(pid, ())}
    merged = total_ids > 1
    recent = sorted((row for row in tab_jobs if row[2] != 'blocked'), key=lambda row: (-row[3], row[0]))
    if recent:
        # one list holds at most 12 rows in the text fallback; chunk without dropping any job
        changed.extend({'type': 'list', 'title': 'Finished jobs · last 7 days' if i == 0 else 'More finished jobs',
                        'items': [{'title': mb.plain_text(title) or 'Untitled job', 'subtitle': date_short(ts)}
                                  for _, title, _, ts in recent[i:i + 12]]} for i in range(0, len(recent), 12))
    elif not changed:
        changed = [{'type': 'text', 'text': 'Nothing written up for this week yet.'}]
    else:
        changed.append({'type': 'text', 'text': 'No jobs finished in the last 7 days.'})
    kids.append({'type': 'section', 'title': changed_title, 'children': changed})
    asks = ask_buttons(r.get('owner_asks'), name)
    # the asks are read from the lead project's own read, so they are tied to it; a button that cannot be tied
    # is kept as a plain line, never sent untied
    buttons = [{'label': label, 'run': run, 'project_id': lead_id} for label, run in asks]
    # a stopped job that asks the same thing as one of the owner's asks is the same item: keep the ask only
    stopped = [tid for tid, title, status, _ in tab_jobs if status == 'blocked'
               and not any(pm_board.same_decision(label, title) for label, _ in asks)]
    stuck_missing = sum(1 for tid in stopped if tid not in stuck)
    buttons.extend(stuck[tid] for tid in stopped if tid in stuck)
    needs = [{'type': 'actions', 'items': buttons[i:i + 3]} for i in range(0, len(buttons), 3)]
    if stuck_missing:
        needs.append({'type': 'text', 'text': f"{stuck_missing} stopped {'job' if stuck_missing == 1 else 'jobs'} in this group could not be tied to one project; ask Hermes in a chat."})
    if not needs and not stale:
        needs.append({'type': 'text', 'text': 'Nothing needs you here.'})
    if stale:
        needs.append({'type': 'text', 'text': stale_text(raw)})
    kids.append({'type': 'section', 'title': 'What needs you', 'children': needs})
    if missing:
        figures = kpis([{'label': 'Jobs finished this week', 'value': mb.UNKNOWN},
                        {'label': 'Average job time · all time', 'value': mb.UNKNOWN},
                        {'label': 'Sent back · 30 days', 'value': mb.UNKNOWN}])
        numbers_children = [figures, {'type': 'text', 'text':
            f"{len(missing)} of {total_ids} project {'record is' if len(missing) == 1 else 'records are'} not available right now, so these totals are not shown."}]
    else:
        jobs = mb.combine_jobs([p.get('metrics') for p in ps])
        finished_details = []
        finished = [row for row in tab_jobs if row[2] != 'blocked']
        for tid, title, _, _ in finished[:19 if len(finished) > 20 else 20]:
            label = re.sub(r'\s+', ' ', mb.plain_text(title) or 'Untitled job').strip(' ·—–') or 'Untitled job'
            item = sanitize_detail(label, name, f'Ask about the finished job: {label}', project_id=job_project.get(tid))
            if item:
                finished_details.append(item)
        if len(finished) > 20:
            finished_details.append(f'+{len(finished) - 19} more')
        figures = kpis([{'label': 'Jobs finished this week', 'value': sum(p.get('finished_7d') or 0 for p in ps)},
                        {'label': 'Average job time · all time', 'value': mb.average_phrase(jobs)},
                        {'label': 'Sent back · 30 days', 'value': sum(p.get('sent_back_30d') or 0 for p in ps)}])
        if finished_details:
            figures['items'][0]['details'] = finished_details
        numbers_children = [figures]
    kids.append({'type': 'section', 'title': 'Numbers that mean something', 'children': numbers_children})
    deeper = next(iter(r.get('deeper') or []), None)
    # The stock buttons speak for ONE project. A merged group has no single project to guess, so it keeps only the
    # button its lead project's own read wrote.
    if not merged:
        items = [{**(deeper or {'label': 'Go deeper', 'run': f"Let's dig into {name}: how is it going and what's next?"}), 'project_id': lead_id},
                 {'label': "What's next?", 'run': f"What's next for {name}?", 'project_id': lead_id}]
    else:
        items = [{**deeper, 'project_id': lead_id}] if deeper else []
    if items:
        kids.append({'type': 'actions', 'items': items})
    log = []
    for p in ps:
        for j in p.get('recent_finished', []):
            log.append((j['date'], {'title': mb.plain_text(j['title']) or 'Untitled job', 'subtitle': f"{name} · finished {j['date']}"}))
    log.sort(key=lambda x: x[0], reverse=True)
    rows = [x[1] for x in log[:8]]
    kids.append({'type': 'section', 'title': 'Job log (for the record)', 'collapsed': True,
                 'children': [{'type': 'list', 'items': rows}] if rows else [{'type': 'text', 'text': 'No finished jobs recorded yet.'}]})
    return kids


# ---------------------------------------------------------------- the board

def about_section(config, tab_limit):
    """How to read this board, in plain words: where each number comes from and what is limited."""
    return {'type': 'section', 'title': 'About this board', 'collapsed': True, 'children': [
        {'type': 'text', 'text': 'From your jobs: what finished, what is running, what is stopped, and which project each belongs to. '
                                 'Only with a recorded plan or update: “step 3 of 4”, the next step and written weekly notes. '
                                 'Without them, a project says “No next step yet”; that does not mean nobody is working on it.'},
        {'type': 'text', 'text': f'Project tabs: up to {tab_limit} (the most active first; sub-projects are grouped with their parent). '
                                 f'The Projects table lists up to {pm_board.TABLE_ROW_CAP} open projects.'},
        {'type': 'text', 'text': f'{brand.REDRAW_HINT} The saved page\'s own Refresh button does not redraw this board. '
                                 'This board only reads; it never changes your jobs.'}]}


def routine_filter(rows, prefixes):
    """Tag scheduled jobs (by idempotency-key prefix) so the Portfolio's 'work in motion' can leave them out."""
    prefixes = tuple(p for p in prefixes or () if p)
    for t in rows:
        t['routine'] = bool(prefixes and str(t.get('idempotency_key') or '').startswith(prefixes))
    return rows


def cat_part(build, home):
    """CAT's read-only pieces of the board. They need a Hermes home; one that fails never stops the rest of the board."""
    if home is None:
        return []
    return safety.contain('CAT', lambda: build(home), lambda: [])


def make_blocks(numbers, reads, config, now, *, tree, tasks=(), notes=None, kanban_path=None, project_jobs_map=None,
                updates_facts=None, plans_dir=None, first_case=None, cat_home=None, has_project=False, homes=None, state_db=None, opens_ok=False):
    """The whole board. Each part is built on its own: a part that fails becomes a one-line notice tab and the
    rest of the board still draws."""
    reads = check_conditions(reads or {'portfolio': {}, 'projects': {}})
    labels = config.get('labels') or {}
    updates_on = (config.get('hermes_updates') or {}).get('enabled', True) is not False
    limit = min(config.get('max_project_tabs') or 4, MAX_TABS - 1 - (1 if updates_on else 0))
    tabs = select_tabs(numbers, tree, config, max(1, limit))
    projreads = {}
    for pid, r in (reads.get('projects') or {}).items():
        if not isinstance(r, dict):
            continue
        v = fill_tree(r, placeholder_values(numbers, pid))
        if not when_holds(r, numbers, pid):
            v = {k: x for k, x in v.items() if k not in ('headline', 'read', 'purpose', 'changed')}
        if is_stale(r, now):
            v = {k: x for k, x in v.items() if k in ('as_of', 'show')}
        projreads[pid] = v
    pr = lambda pid: projreads.get(pid) or {}
    tab_name_of, tab_home_of = {}, {}
    for t in tabs:
        for pid in t['project_ids']:
            tab_name_of.setdefault(pid, t['label'])
            tab_home_of.setdefault(pid, t['project_ids'][0])
    all_labels = mb.project_labels([{'project_id': p['project_id'], 'name': p.get('name')} for p in numbers.get('projects', [])],
                                   {**{k: v for k, v in tree.names.items() if v}, **(config.get('display_names') or {})})
    blocked = sorted(((tid, tab_name_of.get(pid) or all_labels.get(pid) or mb.UNLABELED, title, pid)
                      for pid, rows in (project_jobs_map or {}).items() for tid, title, status, _ in rows if status == 'blocked'),
                     key=lambda x: x[0])
    # a stopped job is tied to its own project; one without a valid project id gets no button
    stuck = stuck_buttons([(tid, name, title, pid) for tid, name, title, pid in blocked if is_project_tie(pid)])
    tab_block = {'type': 'tabs', 'tabs': []}

    def portfolio():
        header = [{'type': 'text', 'text': f'{brand.MASCOT} {brand.FULL_NAME}. {brand.SUBTITLE} {brand.REDRAW_HINT}'}]
        strip = cat_part(lambda home: catching_strip(home, now), cat_home)
        if not (numbers.get('projects') or []):      # a brand-new Hermes: one calm message, no empty cards or charts
            bare = {k: v for k, v in tree.names.items() if v}
            # The chat-first path comes before the switches strip: a newcomer catches a promise in chat before
            # they see any switch. The strip (the switches card) stays below the setup help.
            message = (first_project.blocks(first_case, has_project=has_project) if first_case
                       else [{'type': 'text', 'text': pm_board.EMPTY_PROJECTS}])
            return header + message + strip \
                + cat_part(lambda home: pending_section(home, now), cat_home) \
                + cat_part(lambda home: finished_section(tasks, notes, {**bare, **(config.get('display_names') or {})}, now, kanban_path, home), cat_home)
        weeks = numbers.get('weeks') or []
        this = weeks[-1] if weeks else {}
        names = {**{k: v for k, v in tree.names.items() if v}, **(config.get('display_names') or {})}
        by_num = {p['project_id']: p for p in numbers.get('projects') or []}
        projects_facts = [{'project_id': p['project_id'], 'name': names.get(p['project_id']) or p.get('name') or 'A project',
                           'status': p.get('status') or 'active', 'last_moved': p.get('last_moved'),
                           'steps': (p.get('metrics') or {}).get('plan_steps') or []}
                          for p in by_num.values()]
        facts = {'now': now, 'projects': projects_facts, 'tasks': [t for t in tasks if not t.get('routine')
                                                                  or t.get('status') in ('blocked',)],
                 'names': names, 'tab_keys': set(), 'home_sessions': homes or {}, 'notes': notes or {},
                 'chat_id': config.get('draft_chat_id'), 'plans_dir': plans_dir, 'kanban': kanban_path,
                 'reviewer_profiles': config.get('reviewer_profiles')}
        face = pm_board.build(facts)
        figures = [{'label': 'Jobs finished', 'value': this.get('finished'), 'trend': [w.get('finished') for w in weeks]},
                   {'label': 'Sent back for fixes', 'value': this.get('sent_back'), 'trend': [w.get('sent_back') for w in weeks]},
                   {'label': 'Waiting on you', 'value': face['computed']['waiting']},
                   {'label': 'Bots running', 'value': face['computed']['running']}]
        figures = [dict(i, value=mb.UNKNOWN if i['value'] is None else i['value']) for i in figures]
        for i in figures:
            if 'trend' in i and (len(i['trend']) < 2 or any(x is None for x in i['trend'])):
                i.pop('trend')
        if first_case:          # the board has an empty case: say what to do next before anything else
            message = first_project.blocks(first_case, has_project=has_project)
        else:
            message = []
        out = [face['blocks'][0], kpis(figures), *face['blocks'][1:]]
        if len(weeks) >= 2 and all(w.get('finished') is not None for w in weeks):
            out.append({'type': 'chart', 'title': 'Output vs rework, last 8 weeks', 'kind': 'combo',
                        'x': [(dt.datetime.fromisoformat(w['end']).date() - dt.timedelta(days=1)).strftime('%b %-d') for w in weeks],
                        'series': [{'name': 'Jobs finished', 'unit': 'finished', 'data': [w.get('finished') for w in weeks]},
                                   {'name': 'Sent back', 'data': [w.get('sent_back') for w in weeks]}]})
        if len(tabs) < sum(1 for p in by_num.values() if p.get('status') in ('active', 'parked')):
            out.append({'type': 'text', 'text': 'More projects are listed in the Projects table than have their own tab.'})
        asof = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime('%b %-d, %Y')
        out.insert(0, {'type': 'text', 'text': f'Week to {asof}'})
        # The first-minute message comes before the switches on every branch, not just the brand-new board.
        out[0:0] = header + message
        out += cat_part(lambda home: pending_section(home, now), cat_home)
        out += cat_part(lambda home: finished_section(tasks, notes, names, now, kanban_path, home), cat_home)
        out[len(header) + len(message):len(header) + len(message)] = strip
        out.append(about_section(config, limit))
        return out

    tab_block['tabs'].append({'label': labels.get('portfolio_tab') or 'Portfolio',
        'children': safety.contain('Portfolio', portfolio, lambda: [{'type': 'text', 'text': safety.FALLBACK_TAB}])})
    for tab in tabs:
        children = safety.contain(tab['label'], lambda tab=tab: project_tab(tab, tab['projects'], pr, reads.get('projects') or {}, now, project_jobs_map, stuck, homes, state_db, opens_ok),
                                  lambda tab=tab: living_board.notice_tab(tab['label'])['children'])
        tab_block['tabs'].append({'label': tab['label'], 'children': children})
    if updates_on:
        def updates():
            return hermes_updates.section_for(updates_facts)
        tab_block['tabs'].append({'label': labels.get('updates_tab') or hermes_updates.TITLE,
            'children': safety.contain('Hermes updates', updates, lambda: [{'type': 'text', 'text': safety.FALLBACK_TAB}])})
    if len(tab_block['tabs']) < 2:      # GenUI needs 2-6 tabs; a lone Portfolio gets a quiet second tab
        tab_block['tabs'].append({'label': 'About', 'children': [{'type': 'text', 'text': 'Add a project in Hermes and it appears here.'}]})
    return [tab_block]


def report_summary(blocks):
    tabs_block = next((b for b in blocks if isinstance(b, dict) and b.get('type') == 'tabs'), None)
    if tabs_block is None:
        raise ValueError('no tabs block to report')
    return {'tabs': [t.get('label') for t in tabs_block['tabs']], 'top_level_blocks': len(blocks), 'total_blocks': _count(blocks)}


def _count(node):
    if isinstance(node, dict):
        return (1 if 'type' in node else 0) + sum(_count(v) for v in node.values())
    if isinstance(node, list):
        return sum(_count(v) for v in node)
    return 0


# ---------------------------------------------------------------- GenUI store (optional)

def load_genui(plugin_root=None):
    """The installed hermes-genui plugin's store and checker modules (read from HERMES_GENUI_PLUGIN or HERMES_HOME)."""
    import os
    root = Path(plugin_root or os.environ.get('HERMES_GENUI_PLUGIN') or paths.hermes_home() / 'plugins' / 'hermes-genui')
    if not (root / 'core/store.py').is_file() or not (root / 'core/check.py').is_file():
        raise Refused(f'GenUI store/check modules unavailable at {root}')
    name = _genui_package(root)
    try:
        spec = importlib.util.spec_from_file_location(name + '.store', root / 'core/store.py')
        store = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(store)
        check = importlib.import_module(name + '.core.check')
    except (SyntaxError, ImportError) as exc:      # e.g. hermes-genui written for a newer Python than the one running Hermes
        v = sys.version_info
        raise Refused(f'hermes-genui could not be loaded by the Python that runs Hermes ({v.major}.{v.minor}): {type(exc).__name__}. '
                      'That can mean an older Python (3.12 or newer is needed), or a missing file or a syntax error '
                      'elsewhere. Check the interpreter and the error it names, then press the button again.') from exc
    return store, check


def _genui_package(root):
    """Register the plugin folder as an importable package. One module name per root, so a second root in the same
    process is not shadowed by the first."""
    name = 'mc_genui_' + hashlib.sha1(str(root).encode()).hexdigest()[:12]
    if name not in sys.modules:
        pkg = types.ModuleType(name)
        pkg.__path__ = [str(root)]
        sys.modules[name] = pkg
    return name


def genui_module(dotted, plugin_root=None):
    """Another module of the hermes-genui plugin, e.g. 'core.pages.store'."""
    import os
    root = Path(plugin_root or os.environ.get('HERMES_GENUI_PLUGIN') or paths.hermes_home() / 'plugins' / 'hermes-genui')
    return importlib.import_module(_genui_package(root) + '.' + dotted)


def write_board(blocks, target, hermes_home, plugin_root=None, dry_run=True):
    """Update an EXISTING GenUI board in place. Refuses to create a duplicate or to write a board the checker refuses."""
    if not isinstance(target, str) or not re.fullmatch(r'[A-Za-z0-9_-]{6,64}', target):
        raise Refused('the board id is malformed')
    store, check = load_genui(plugin_root)
    root = Path(hermes_home).expanduser().resolve() / getattr(store, 'STORE_DIR', Path('plugin-data/hermes-genui/blocks'))
    problems = list(check.check_blocks(blocks))
    if problems:
        raise Refused('GenUI checker refused: ' + '; '.join(map(str, problems[:5])))
    if store.find_root(target, [root]) is None:
        raise Refused(f'No stored board at {target}; refusing to create a duplicate')
    old = store.load(target, root)
    if old is None:
        raise Refused(f'Board {target} is unreadable; refusing to create a duplicate')
    prior = store.blocks_of(old)
    same = json.dumps(prior, sort_keys=True, separators=(',', ':')) == json.dumps(blocks, sort_keys=True, separators=(',', ':'))
    if same:
        return {'action': 'unchanged', 'target': target, 'block_count': len(blocks)}
    if dry_run:
        return {'action': 'would_update', 'target': target, 'block_count': len(blocks), 'old_blocks': len(prior)}
    current = {'blocks': blocks, 'live': False, 'as_of': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}
    if isinstance(old, dict):
        for key in ('density', 'palette', 'motion'):
            if key in old:
                current[key] = old[key]
    store.update(target, current, root=root)
    return {'action': 'updated-in-place', 'target': target, 'block_count': len(blocks)}


# ---------------------------------------------------------------- the run

def build_board(config, ctx, now, updates_fixture=None, ties_ok=None, plugin_root=None, in_chat=False, opens_ok=None):
    """Everything from the data to the finished blocks. Returns (blocks, info).

    ties_ok: may project buttons be drawn? None asks the installed drawing tool (living_board.renderer_honours_ties);
    a board for inside a chat passes True (its buttons are made chat-safe afterwards)."""
    if ties_ok is None:
        ties_ok = living_board.renderer_honours_ties(plugin_root)
    if opens_ok is None:      # its own capability: project ties do not prove a button can open a chat without sending
        opens_ok = living_board.renderer_honours_session_open(plugin_root)
    safety.configure(config)
    srcs = sources.load_sources(config)
    projects, notes, reads, source_problems = sources.gather(srcs, ctx)
    for name, problem in source_problems:
        safety.log_once('source', f'{name}: {problem}')
    tree = project_tree.build(projects)
    plans_dir = Path(config['plan_steps_dir']).expanduser() if config.get('plan_steps_dir') else None
    try:
        first_case = first_project.classify(ctx.kanban_path)
    except (sqlite3.Error, OSError):
        first_case = None               # unreadable store: the normal read below refuses with its own reason
    if first_case == first_project.NO_STORE:        # no Kanban yet: nothing to read, one plain message
        numbers, tasks, jobs = {'projects': [], 'weeks': [], 'unlinked': {}}, [], {}
    else:
        numbers = story_numbers.collect(ctx.kanban_path, projects, now, plans_dir=plans_dir)
        if numbers.get('error'):
            raise Refused(f"Cannot read Kanban: {numbers['error']['reason']}")
        tasks = routine_filter(task_rows(ctx.kanban_path, now), config.get('routine_job_prefixes'))
        jobs = project_jobs(ctx.kanban_path, now)
    updates_facts = None
    if (config.get('hermes_updates') or {}).get('enabled', True) is not False:
        fixture = updates_fixture or (config.get('hermes_updates') or {}).get('fixture')
        if isinstance(fixture, (str, Path)):
            fixture = read_json_file(fixture, None)
        updates_facts = safety.contain('Hermes updates', lambda: hermes_updates.build_facts(now, ctx.state_dir, fixture), lambda: {}, kind='source')
    # Saved home chats are used only when the chat list says they are live and filed under the same project.
    state_db = paths.state_db(ctx.hermes_home)
    homes = safety.contain('Home chats', lambda: home_guard.live_homes(
        home_guard.read_homes(home_guard.homes_path(config, ctx.hermes_home)), state_db), lambda: {}, kind='source')
    blocks = make_blocks(numbers, reads, config, now, tree=tree, tasks=tasks, notes=notes, kanban_path=ctx.kanban_path,
                         project_jobs_map=jobs, updates_facts=updates_facts, plans_dir=plans_dir, first_case=first_case,
                         cat_home=ctx.hermes_home, homes=homes, state_db=state_db, opens_ok=opens_ok,
                         has_project=any((p.get('status') or 'active') not in ('done', 'archived') for p in projects))
    return living_board.drop_bare_actions(living_board.plain_board(blocks), ties_ok, in_chat, opens_ok), {'source_problems': source_problems, 'homes': homes, 'opens_ok': opens_ok}


def build_for_home(hermes_home=None, plugin_root=None, now=None):
    """The whole run for one Hermes home, checked by GenUI's own checker. Returns (blocks, report).

    Raises Refused when nothing can be drawn (no readable Kanban, no hermes-genui). Used by the sidebar plugin."""
    now = int(time.time()) if now is None else now
    state = paths.state_dir(hermes_home)
    config = load_config(state / 'config.json', state / 'projects.json')
    safety.use_log(safety.RefusalLog(state / 'refusals.json'))
    ctx = sources.make_context(config, hermes_home, None, None, now)
    blocks, info = build_board(config, ctx, now, plugin_root=plugin_root)
    blocks, left = living_board.isolate_bad_tabs(blocks, load_genui(plugin_root)[1].check_blocks)
    if left:
        raise Refused('GenUI checker refused: ' + '; '.join(map(str, left[:5])))
    return blocks, dict(report_summary(blocks), source_problems=len(info['source_problems']))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='cat_tracker', description='Build the Chat-to-Action Tracker board from Hermes Projects and Kanban.')
    ap.add_argument('--hermes-home', help='Hermes home folder (default: $HERMES_HOME or ~/.hermes)')
    ap.add_argument('--kanban', help='Kanban database (default: <home>/kanban.db)')
    ap.add_argument('--projects-db', help='Projects database (default: <home>/projects.db)')
    ap.add_argument('--config', help='config.json (default: <home>/plugin-data/chat-to-action-tracker/config.json)')
    ap.add_argument('--projects-config', help='projects.json (default: <home>/plugin-data/chat-to-action-tracker/projects.json)')
    ap.add_argument('--now', type=int, help='pretend it is this epoch second (tests, demos)')
    ap.add_argument('--out', help='write the block JSON to this file')
    ap.add_argument('--board-id', help='id of an existing GenUI board to update in place')
    ap.add_argument('--plugin-root', help='hermes-genui plugin folder (default: $HERMES_GENUI_PLUGIN or <home>/plugins/hermes-genui)')
    ap.add_argument('--write', action='store_true', help='with --board-id: really write (default is a dry run)')
    ap.add_argument('--updates-fixture', help='JSON with installed_text and release: no network read (demo, tests)')
    ap.add_argument('--for-chat', action='store_true', help='make the board safe to show inside a chat')
    ap.add_argument('--summary-only', action='store_true', help='print counts, not the blocks')
    a = ap.parse_args(argv)
    now = a.now if a.now is not None else int(time.time())
    state = paths.state_dir(a.hermes_home)
    config = load_config(a.config or state / 'config.json', a.projects_config or state / 'projects.json')
    safety.use_log(safety.RefusalLog(state / 'refusals.json'))
    ctx = sources.make_context(config, a.hermes_home, a.kanban, a.projects_db, now)
    try:
        blocks, info = build_board(config, ctx, now, updates_fixture=a.updates_fixture and read_json_file(a.updates_fixture, None),
                                  ties_ok=True if a.for_chat else None, plugin_root=a.plugin_root, in_chat=a.for_chat)
        if a.for_chat:
            blocks = living_board.plain_board(living_board.conversation_only(blocks, info.get('homes'), info.get('opens_ok', False)))
        board_id = a.board_id or config.get('board_id')
        report = {'action': 'built', 'block_count': len(blocks)}
        checker = None
        try:
            checker = load_genui(a.plugin_root)[1].check_blocks if (a.plugin_root or board_id) else None
        except Refused:
            checker = None
        if checker:
            blocks, left = living_board.isolate_bad_tabs(blocks, checker)
            if left:
                raise Refused('GenUI checker refused: ' + '; '.join(map(str, left[:5])))
        if board_id:
            report = write_board(blocks, board_id, ctx.hermes_home, a.plugin_root, dry_run=not a.write)
        if a.out:
            Path(a.out).expanduser().write_text(json.dumps(blocks, indent=2, ensure_ascii=False), encoding='utf-8')
            report['out'] = str(a.out)
        report.update(report_summary(blocks))
        if not a.summary_only:
            report['blocks'] = blocks
        print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
        return 0
    except (Refused, ValueError, OSError, DataUnavailable) as e:
        print(f'REFUSED: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
