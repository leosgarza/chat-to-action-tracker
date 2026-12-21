"""Home-chat guard: a project's saved "home chat" is used only when it is live and filed under that same project.

A stored home is refused (it counts as "no home") when its chat is missing, archived, hidden, unfiled (no project)
or filed under a different project, and when the chat list cannot be read at all (fail closed: a home is never
guessed from the saved file alone). Everything here is read-only: a chat's messages are never read, and a chat is
never created, renamed, archived or unarchived.

The saved homes live in CAT's own folder (paths.state_dir) as project_homes.json, or at the path the setup file's
`project_homes_path` names:   {"<project id>": {"home_session": "<chat id>"}}   (a bare chat id also works).
The Hermes chat list is <hermes home>/state.db (paths.state_db), one per profile.
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import paths
from .detail_safety import is_project_tie
from .kanban import ro

CHAT_SOURCES = ('local', 'desktop', 'gui', 'cli', 'tui')      # chats a person opens; never job, cron or sub-agent runs
CHATS_PER_PROJECT = 5
NO_HOME = 'This project has no live home chat. Nothing was sent.'


def homes_path(config, hermes_home=None):
    raw = (config or {}).get('project_homes_path')
    return Path(raw).expanduser() if isinstance(raw, str) and raw else paths.state_dir(hermes_home) / 'project_homes.json'


def read_homes(path):
    """{project id: {'home_session': chat id}} from the saved file. Missing, unreadable or malformed means no homes."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for pid, row in data.items():
        sid = row.get('home_session') if isinstance(row, dict) else row
        if is_project_tie(pid) and isinstance(sid, str) and sid.strip() and len(sid) <= 200 and not any(c.isspace() for c in sid):
            out[pid] = {'home_session': sid}
    return out


def home_verdict(stored, project_id, state_path):
    """'none' | 'unreadable' | 'missing' | 'archived' | 'hidden' | 'unfiled' | 'wrong_project' | 'live'."""
    if not stored:
        return 'none'
    try:
        with closing(ro(state_path)) as db:
            found = db.execute('SELECT project_id, archived, hidden FROM sessions WHERE id = ?', (stored,)).fetchone()
    except (sqlite3.Error, OSError, ValueError):
        return 'unreadable'
    if found is None:
        return 'missing'
    filed, archived, hidden = found
    # Only an explicit 0 counts as "not archived / not hidden". NULL or anything odd is unknown, so no home.
    if archived not in (0, 1) or hidden not in (0, 1) or isinstance(archived, bool) or isinstance(hidden, bool):
        return 'unreadable'
    if archived:
        return 'archived'
    if hidden:
        return 'hidden'
    if not filed:
        return 'unfiled'
    if filed != project_id:
        return 'wrong_project'
    return 'live'


def live_homes(homes, state_path):
    """{project id: chat id} for the homes that pass the guard. Every refused pointer is simply left out."""
    out = {}
    for pid, row in (homes or {}).items():
        stored = row.get('home_session') if isinstance(row, dict) else row
        if home_verdict(stored, pid, state_path) == 'live':
            out[pid] = {'home_session': stored}
    return out


def recent_chats(state_path, project_ids, limit=CHATS_PER_PROJECT + 1):
    """[(title, chat id, last activity)] newest first, for the chats filed under any of these projects.
    Archived, hidden, empty and non-human (job, cron, sub-agent) chats are left out. None when the list cannot be read."""
    ids = [p for p in project_ids if is_project_tie(p)]
    if not ids:
        return []
    try:
        with closing(ro(state_path)) as db:
            rows = db.execute(
                f'''SELECT title, id, COALESCE(last_activity_at, started_at) FROM sessions
                    WHERE project_id IN ({','.join('?' * len(ids))}) AND archived = 0 AND hidden = 0
                      AND message_count > 0 AND parent_session_id IS NULL AND source IN ({','.join('?' * len(CHAT_SOURCES))})
                    ORDER BY COALESCE(last_activity_at, started_at) DESC, id LIMIT ?''',
                (*ids, *CHAT_SOURCES, limit)).fetchall()
    except (sqlite3.Error, OSError, ValueError):
        return None
    return [(t or '', sid, ts) for t, sid, ts in rows]
