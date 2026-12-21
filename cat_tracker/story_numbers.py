"""Read-only, deterministic Chat-to-Action Tracker numbers: weekly output and rework, per-project figures, plan progress.

Reads Kanban only. Projects (names, status) come from the data sources, never from here. A figure that cannot be
measured is None ("unknown"), never zero.
"""
import datetime as dt
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .kanban import DataUnavailable, ro

WEEK = 604800
FAILURES = ('crashed', 'timed_out', 'gave_up', 'spawn_failed')
SENT_BACK = ('changes_requested', 'blocked')
PLAN_STATUSES = frozenset({'todo', 'triage', 'ready', 'running', 'review', 'blocked', 'done', 'archived', 'scheduled'})


def _iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()


def _jobs(runs, now):
    """Finished jobs and their average time. A job's time is the sum of its completed runs (work plus review)."""
    per_job = {}
    for r in runs:
        if (r.get('outcome') == 'completed' and isinstance(r.get('ended_at'), int) and isinstance(r.get('started_at'), int)
                and r['started_at'] <= r['ended_at'] <= now):
            per_job[r['task_id']] = per_job.get(r['task_id'], 0) + (r['ended_at'] - r['started_at'])
    secs = list(per_job.values())
    return {'finished': len(per_job), 'average_seconds': (sum(secs) / len(secs)) if secs else None,
            'total_seconds': sum(secs)}


def _plan(plans_dir, pid, task_status):
    """({'state', 'step', 'total', 'percent'}, steps) from an optional plan file <plans_dir>/<project id>.json:
    {"steps": [{"name": "...", "done": true} | {"name": "...", "card_ids": ["t_1"]}]}. No file: state 'missing'."""
    if not plans_dir:
        return {'state': 'missing'}, []
    try:
        steps = json.loads((Path(plans_dir) / f'{pid}.json').read_text(encoding='utf-8'))['steps']
    except FileNotFoundError:
        return {'state': 'missing'}, []
    except (OSError, ValueError, KeyError, TypeError):
        return {'state': 'unknown'}, []
    if not isinstance(steps, list) or not steps or not all(isinstance(s, dict) for s in steps):
        return {'state': 'missing'}, []
    done = []
    for s in steps:
        if isinstance(s.get('done'), bool):
            done.append(s['done'])
        else:
            ids = s.get('card_ids') if isinstance(s.get('card_ids'), list) else []
            done.append(bool(ids) and all(task_status.get(i) in ('done', 'archived') for i in ids))
    n_done = sum(done)
    current = next((i + 1 for i, d in enumerate(done) if not d), None)
    out = []
    for i, s in enumerate(steps, 1):
        state = 'done' if done[i - 1] else ('doing' if i == current else 'next')
        out.append({'n': i, 'label': str(s.get('name', '')).strip(), 'state': state})
    if current is None:
        return {'state': 'complete', 'total': len(steps), 'percent': 100}, out
    return {'state': 'current', 'step': current, 'total': len(steps), 'percent': round(100 * n_done / len(steps))}, out


def collect(kanban_path, projects, now, plans_dir=None):
    """The numbers dict the board reads. `projects` is the merged source list; a project with no jobs still gets a row."""
    stamp = dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat()
    try:
        with closing(ro(kanban_path)) as db:
            db.row_factory = sqlite3.Row
            tasks = {r['id']: dict(r) for r in db.execute('SELECT id,title,project_id,status,created_at FROM tasks')}
            runs = [dict(r) for r in db.execute('SELECT task_id,started_at,ended_at,outcome FROM task_runs')]
    except sqlite3.Error as e:
        return {'as_of': stamp, 'error': {'source': 'kanban', 'reason': f'{type(e).__name__}: {e}'},
                'weeks': None, 'projects': None, 'unlinked': None}
    bounds = [now - WEEK * 8 + i * WEEK for i in range(9)]
    latest = {}
    for r in runs:
        ts = r.get('ended_at')
        if r.get('outcome') == 'completed' and ts is not None:
            latest[r['task_id']] = max(ts, latest.get(r['task_id'], 0))
    pid_of = lambda tid: (tasks.get(tid) or {}).get('project_id')
    result = {'as_of': stamp, 'weeks': [], 'projects': [], 'unlinked': {}}
    for i in range(8):
        start, end = bounds[i], bounds[i + 1]
        sent = failed = 0
        for r in runs:
            ts = r.get('ended_at')
            if ts is None or not start <= ts < end:
                continue
            sent += r.get('outcome') in SENT_BACK
            failed += r.get('outcome') in FAILURES
        result['weeks'].append({'start': _iso(start), 'end': _iso(end),
                                'finished': sum(1 for ts in latest.values() if start <= ts < end),
                                'sent_back': sent, 'failures': failed})
    known = {p['project_id']: p for p in projects}
    ids = list(known) + sorted({t['project_id'] for t in tasks.values() if t.get('project_id')} - set(known))
    status = {tid: t['status'] for tid, t in tasks.items()}
    for pid in ids:
        meta = known.get(pid) or {}
        mine = [t for t in tasks.values() if t.get('project_id') == pid]
        fin = {tid: ts for tid, ts in latest.items() if pid_of(tid) == pid}
        p_runs = [r for r in runs if pid_of(r['task_id']) == pid]
        sent_runs = [r for r in p_runs if r.get('outcome') in SENT_BACK and r.get('ended_at') is not None]
        recent = [{'title': tasks[tid]['title'], 'date': _iso(ended)}
                  for tid, ended in sorted(fin.items(), key=lambda x: x[1], reverse=True)[:8]]
        moved = [r.get('ended_at') or r.get('started_at') for r in p_runs] + [t.get('created_at') for t in mine]
        f7 = sum(now - 7 * 86400 <= ts < now for ts in fin.values())
        f30 = sum(now - 30 * 86400 <= ts < now for ts in fin.values())
        s7 = sum(now - 7 * 86400 <= r['ended_at'] < now for r in sent_runs)
        s30 = sum(now - 30 * 86400 <= r['ended_at'] < now for r in sent_runs)
        plan, steps = _plan(plans_dir, pid, status)
        result['projects'].append({
            'project_id': pid, 'name': meta.get('name'), 'status': meta.get('status') or 'active',
            'finished_7d': f7, 'finished_30d': f30, 'sent_back_7d': s7, 'sent_back_30d': s30,
            'fix_rounds_30d': s30 / f30 if f30 else None,
            'last_moved': max((x for x in moved if x is not None), default=None), 'recent_finished': recent,
            'metrics': {'plan': plan, 'plan_steps': steps, 'jobs': _jobs(p_runs, now)}})
    unlinked = [t for t in tasks.values() if not t.get('project_id')]
    activity = {}
    for t in unlinked:
        vals = [t.get('created_at')] + [x for r in runs if r['task_id'] == t['id'] for x in (r.get('ended_at'), r.get('started_at'))]
        activity[t['id']] = max((x for x in vals if x is not None), default=None)
    recent_unlinked = [t for t in unlinked if activity.get(t['id']) is not None and activity[t['id']] >= now - 7 * 86400]
    result['unlinked'] = {'count_7d': len(recent_unlinked), 'titles_7d': [t['title'] for t in recent_unlinked],
                          'finished_7d': sum(1 for tid, ts in latest.items() if not pid_of(tid) and now - 7 * 86400 <= ts < now)}
    week_runs = [r for r in runs if isinstance(r.get('ended_at'), int) and now - WEEK <= r['ended_at'] <= now]
    result['effort'] = {'window_days': 7, 'reason': None, 'jobs': dict(_jobs(week_runs, now), count=len(week_runs))}
    return result
