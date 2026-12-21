"""Read one chat passage from Hermes's own session store. Read-only; user and assistant text only; this profile only.

The store is <hermes home>/state.db (one per profile, so another profile's chats are never visible here). Tool calls,
tool output, system prompts and reasoning are never read into the passage.
"""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from . import cat_live, paths
from .kanban import ro

MAX_CHARS = 12000
MAX_MESSAGES = 60
OWN_COMMAND = re.compile(r'^\s*/cat\b', re.I)
OWN_MARKER = '‹CAT›'      # every CAT reply carries this, so a later catch never re-reads its own preview


class NoChat(RuntimeError):
    """The chat could not be read; the message is plain words for the owner."""


def _structured(text):
    """Multimodal messages are stored as JSON text parts; return their text, else the string itself."""
    s = text.lstrip()
    if s.startswith('[{') and s.rstrip().endswith('}]'):
        try:
            parts = json.loads(s)
            if isinstance(parts, list) and all(isinstance(p, dict) for p in parts):
                return '\n'.join(p.get('text', '') for p in parts if p.get('type') == 'text' and isinstance(p.get('text'), str))
        except ValueError:
            pass
    return text


def recent_passage(session_id, home=None, max_chars=MAX_CHARS, max_messages=MAX_MESSAGES):
    """[(role, text)] for the newest user/assistant messages of one chat, oldest first, capped in size."""
    if not session_id or not isinstance(session_id, str):
        raise NoChat("I can't tell which chat to read. Paste the passage after the command instead.")
    db_path = paths.hermes_home(home) / 'state.db'
    try:
        with closing(ro(db_path)) as db:
            rows = db.execute("SELECT role, content FROM messages WHERE session_id=? AND role IN ('user','assistant') "
                              "AND COALESCE(active,1)=1 ORDER BY id DESC LIMIT ?", (session_id, max_messages * 3)).fetchall()
    except sqlite3.Error:
        raise NoChat("I couldn't read this chat's history. Paste the passage after the command instead.") from None
    out, used = [], 0
    for role, content in rows:
        text = _structured(content).strip() if isinstance(content, str) else ''
        if not text or OWN_COMMAND.match(text) or OWN_MARKER in text:
            continue
        text = cat_live.strip_notice_lines(text)          # CAT's own one-line question is not chat
        if not text:
            continue
        if used + len(text) > max_chars:
            if not out:                       # one huge message: keep its tail, the newest words
                out.append((role, text[-max_chars:]))
            break
        out.append((role, text))
        used += len(text)
        if len(out) >= max_messages:
            break
    if not out:
        raise NoChat('This chat has no messages to look through yet.')
    return list(reversed(out))
