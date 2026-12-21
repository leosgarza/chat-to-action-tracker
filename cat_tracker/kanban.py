"""Read-only views of the Hermes Kanban database. Nothing here ever writes."""
import json
import os
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path


class DataUnavailable(RuntimeError):
    """A store could not be read. The caller decides whether that stops the board or one part of it."""


def ro(path):
    """A read-only SQLite connection. Falls back to immutable mode for a file the process cannot lock."""
    if not Path(path).is_file():            # never let SQLite create a missing database
        raise sqlite3.OperationalError(f'no such database: {path}')
    uri = Path(path).resolve().as_uri()
    db = None
    try:
        db = sqlite3.connect(uri + '?mode=ro', uri=True, timeout=2)
        db.execute('SELECT 1 FROM sqlite_master LIMIT 1')
        return db
    except sqlite3.Error:
        if db is not None:
            db.close()
        return sqlite3.connect(uri + '?immutable=1', uri=True, timeout=2)


def task_rows(path, now):
    """Every job with its latest run and latest block/review event: the facts the Portfolio face reads."""
    rows = []
    try:
        with closing(ro(path)) as db:
            db.row_factory = sqlite3.Row
            for row in db.execute('''SELECT t.id,t.project_id,t.title,t.status,t.block_kind,t.created_at,t.started_at,
                         t.completed_at,t.created_by,t.idempotency_key,t.workspace_path,
                         r.status AS run_status,r.outcome,r.ended_at,
                         e.created_at AS event_at,e.kind AS event_kind,e.payload
                    FROM tasks t LEFT JOIN task_runs r ON r.id=(SELECT max(id) FROM task_runs
                       WHERE task_id=t.id AND started_at<=?)
                    LEFT JOIN task_events e ON e.id=(SELECT max(id) FROM task_events
                       WHERE task_id=t.id AND created_at<=? AND kind IN ('blocked','review_requested'))
                    WHERE t.created_at<=? ORDER BY t.id''', (now, now, now)):
                rows.append(dict(row))
    except sqlite3.Error as e:
        raise DataUnavailable(f'Cannot read jobs from Kanban: {e}') from e
    return rows


def project_jobs(path, now):
    """{project id: [(task id, title, status, completed_at)]}: last week's finished jobs plus every job waiting on the owner."""
    jobs = defaultdict(list)
    try:
        with closing(ro(path)) as db:
            rows = db.execute('''SELECT id, title, project_id, status, completed_at FROM tasks
                WHERE project_id IS NOT NULL AND project_id != '' AND
                  ((status IN ('done','archived') AND completed_at BETWEEN ? AND ?)
                   OR (status='blocked' AND block_kind IN ('needs_input','capability')))
                ORDER BY completed_at DESC, id''', (now - 7 * 86400, now))
            for tid, title, pid, status, completed in rows:
                jobs[pid].append((tid, title, status, completed or 0))
    except sqlite3.Error as e:
        raise DataUnavailable(f'Cannot read project jobs from Kanban: {e}') from e
    return jobs


def read_json_file(path, default=None):
    """A JSON object from disk; a missing or damaged file is the default, never an error."""
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeError):
        return default
    return value


def attachments(path, task_ids):
    """{task id: [file names]} for jobs that have a result file attached. A Kanban without the table has none."""
    ids = [t for t in task_ids if t]
    out = defaultdict(list)
    if not ids:
        return out
    try:
        with closing(ro(path)) as db:
            marks = ','.join('?' * len(ids))
            for tid, name in db.execute(f'SELECT task_id, filename FROM task_attachments WHERE task_id IN ({marks}) ORDER BY id', ids):
                out[tid].append(name)
    except sqlite3.Error:
        return defaultdict(list)
    return out


def deliverables(path, task_ids):
    """{task id: {'files': [names that can be opened], 'missing': [names listed but not found], 'summary': text}}.

    A result is a file attached to the job, or a file the job named as its artifact when it was marked done and that is
    still on disk. Words alone (the completion summary) are shown as a summary, never counted as a result."""
    ids = [t for t in task_ids if t]
    out = {t: {'files': [], 'missing': [], 'summary': ''} for t in ids}
    if not ids:
        return out
    marks = ','.join('?' * len(ids))
    try:
        with closing(ro(path)) as db:
            try:
                for tid, name in db.execute(f'SELECT task_id, filename FROM task_attachments WHERE task_id IN ({marks}) ORDER BY id', ids):
                    name = os.path.basename(str(name or '').rstrip('/\\'))     # a file NAME only, never a folder path
                    if name and name not in out[tid]['files']:
                        out[tid]['files'].append(name)
            except sqlite3.Error:
                pass                                              # a Kanban without attachments has none
            try:
                rows = db.execute(f"SELECT task_id, payload FROM task_events WHERE kind='completed' AND task_id IN ({marks}) ORDER BY id", ids).fetchall()
            except sqlite3.Error:
                rows = []
            for tid, payload in rows:
                try:
                    data = json.loads(payload or '{}')
                except ValueError:
                    continue
                if not isinstance(data, dict):
                    continue
                if isinstance(data.get('summary'), str) and data['summary'].strip():
                    out[tid]['summary'] = data['summary'].strip()
                for art in data.get('artifacts') or []:
                    if not isinstance(art, str) or not art.strip():
                        continue
                    name = os.path.basename(art.rstrip('/')) or art
                    bucket = 'files' if os.path.isfile(os.path.expanduser(art)) else 'missing'
                    if name not in out[tid]['files'] and name not in out[tid]['missing']:
                        out[tid][bucket].append(name)
            try:
                for tid, res in db.execute(f"SELECT id, result FROM tasks WHERE id IN ({marks})", ids):
                    if res and str(res).strip() and not out[tid]['summary']:
                        out[tid]['summary'] = str(res).strip()
            except sqlite3.Error:
                pass
    except sqlite3.Error:
        return {t: {'files': [], 'missing': [], 'summary': ''} for t in ids}
    return out


def result_paths(path, task_ids):
    """{task id: [(file name, path on disk)]} for result files that exist now: the same files `deliverables` calls openable.
    Used only to open one result on request (/cat open); the path never reaches the board."""
    ids = [t for t in task_ids if t]
    out = {t: [] for t in ids}
    if not ids:
        return out
    marks = ','.join('?' * len(ids))
    try:
        with closing(ro(path)) as db:
            try:
                for tid, name, stored in db.execute(f'SELECT task_id, filename, stored_path FROM task_attachments WHERE task_id IN ({marks}) ORDER BY id', ids):
                    if stored and os.path.isfile(os.path.expanduser(stored)):
                        out[tid].append((os.path.basename(str(name or stored)), os.path.expanduser(stored)))
            except sqlite3.Error:
                pass
            try:
                rows = db.execute(f"SELECT task_id, payload FROM task_events WHERE kind='completed' AND task_id IN ({marks}) ORDER BY id", ids).fetchall()
            except sqlite3.Error:
                rows = []
            for tid, payload in rows:
                try:
                    data = json.loads(payload or '{}')
                except ValueError:
                    continue
                for art in (data.get('artifacts') or []) if isinstance(data, dict) else []:
                    if isinstance(art, str) and art.strip() and os.path.isfile(os.path.expanduser(art)):
                        pair = (os.path.basename(art.rstrip('/')), os.path.expanduser(art))
                        if pair not in out[tid]:
                            out[tid].append(pair)
    except sqlite3.Error:
        return {t: [] for t in ids}
    return out
