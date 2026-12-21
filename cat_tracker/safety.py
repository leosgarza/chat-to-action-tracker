"""The plain-language safety layer, built so that one bad line can never freeze the whole board.

Why this exists: a single blocked job whose reason held machine wording once made the plain-language check refuse
the ENTIRE refresh, and the board stood still for hours. The rules here are the opposite:

  * A line that fails the check is replaced by a plain fallback (or dropped); everything else still draws.
  * A refusal is logged ONCE (the first time it is seen, kept in the state folder), not on every refresh cycle.
  * Whole-tab and whole-face failures are contained too (see contain() and the callers in build_front_door.py).
"""
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

FALLBACK_LINE = 'A job is paused, open it for details'
FALLBACK_TAB = 'This part of the board could not be drawn right now. The rest is up to date.'

# Identifier shapes that must never reach a reader: Hermes project and job ids, session ids, hash-like runs.
ID_SHAPE = re.compile(r'\b(?:[pt]_[0-9a-z]{4,}|(?:local-)?[0-9a-f]{12,}|[0-9a-f]{8})\b', re.I)

DEFAULT_JARGON = ('forks?', 'prereqs?', 'prerequisites?', 'branches?', 'prs?', 'pull requests?', 'cdp', 'sdk', 'wip', 'ci',
                  'lint(?:ing)?', 'regex', 'json', 'api', 'schema', 'repos?', 'kanban', 'dashboard', 'plugin',
                  'tool[- ]progress')
_jargon = re.compile(r'\b(?:' + '|'.join(DEFAULT_JARGON) + r')\b', re.I)

# Keys whose values are addresses or settings, never prose a reader sees.
NONDISPLAY_KEYS = {'session', 'project_id', 'key', 'id', 'draft', 'url', 'href', 'src', 'type', 'color', 'family_key',
                   'move', 'tab', 'run', 'card_ids', 'kind', 'unit', 'state', 'open', 'style', 'tone', 'icon'}


def configure(config=None):
    """Apply config['jargon_words'] (a list of regex words; [] turns the jargon check off)."""
    global _jargon
    words = (config or {}).get('jargon_words')
    if words is None:
        words = DEFAULT_JARGON
    _jargon = re.compile(r'\b(?:' + '|'.join(words) + r')\b', re.I) if words else None


def jargon_re():
    return _jargon


def has_id(text):
    return bool(ID_SHAPE.search(text))


def has_jargon(text):
    return bool(_jargon and _jargon.search(text))


def _without(text, ignore):
    """Text with the owner's own project names taken out: a project called "Plugin Studio" is not machine wording."""
    for name in sorted(ignore or (), key=len, reverse=True):
        if name:
            text = re.sub(re.escape(name), ' ', text, flags=re.I)
    return text


def is_machine(text, ignore=()):
    probe = _without(text, ignore)
    return has_id(probe) or has_jargon(probe)


class RefusalLog:
    """Remembers which refusals were already reported. note() is True the first time a refusal is seen."""

    def __init__(self, path=None, stream=None):
        self.path = Path(path) if path else None
        self.stream = stream
        self.seen = self._load()

    def _load(self):
        if not self.path:
            return {}
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix='.tmp')
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(dict(list(self.seen.items())[-200:]), f, sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            pass   # the log is a courtesy; never let it stop a board

    def note(self, kind, detail):
        key = hashlib.sha1(f'{kind}|{detail}'.encode('utf-8')).hexdigest()[:16]
        entry = self.seen.get(key)
        first = entry is None
        self.seen[key] = {'kind': kind, 'detail': str(detail)[:200], 'count': (entry or {}).get('count', 0) + 1}
        if first:
            print(f'NOTE (first time seen): a line was replaced and the board still drew: [{kind}] {str(detail)[:160]}',
                  file=self.stream or sys.stderr)
        self._save()        # the running count is kept, but only the first sighting is ever printed
        return first


_log = RefusalLog()


def use_log(log):
    global _log
    _log = log
    return log


def current_log():
    return _log


def log_once(kind, detail):
    return _log.note(kind, detail)


def plain_line(text, fallback=FALLBACK_LINE, ignore=(), kind='line'):
    """`text` if it is plain, else the fallback (and the swap is logged once)."""
    if not isinstance(text, str):
        return fallback
    if is_machine(text, ignore):
        log_once(kind, text)
        return fallback
    return text


def scrub(value, ignore=(), fallback=FALLBACK_LINE, kind='face'):
    """Last-resort repair of finished blocks: every reader-visible string that still holds machine wording is
    replaced by the fallback; addresses and settings are left alone. Structure and counts never change."""
    if isinstance(value, dict):
        return {k: (v if k in NONDISPLAY_KEYS else scrub(v, ignore, fallback, kind)) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v, ignore, fallback, kind) for v in value]
    if isinstance(value, str) and is_machine(value, ignore):
        log_once(kind, value)
        return fallback
    return value


def contain(label, fn, fallback, kind='tab'):
    """Run fn(); if it fails for any reason return fallback() and log the failure once. One part never stops the rest."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001  (the whole point: nothing here may stop the board)
        log_once(kind, f'{label}: {type(e).__name__}: {e}')
        return fallback()
