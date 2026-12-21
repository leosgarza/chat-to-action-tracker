"""CAT (Chat-to-Action Tracker): the three capture switches and the other small settings, in one file.

    <hermes home>/plugin-data/chat-to-action-tracker/settings.json

Defaults: By hand ON; Live and Nightly OFF (opt-in). The file is read fresh on every use, so a switch never needs a
restart. Reading never creates the file; only an explicit change writes it (atomically).
"""
import json
import os
import re
import tempfile
from pathlib import Path

from . import paths

DEFAULTS = {
    'by_hand': True,          # mode 3: "Catch this chat", the owner asks
    'live_listener': False,   # mode 1: the assistant in the chat may add ONE 🐱 line to a reply (opt-in)
    'nightly_sweep': False,   # mode 2: a Hermes cron job files possible catches from the day's chats (opt-in)
    'nightly_time': '02:00',  # local time of the nightly sweep
    'model': None,            # the model the nightly sweep's job is pinned to (chosen at switch-on); by-hand and live catching never call a model themselves
    'provider': None,         # ... and its provider
    'nightly_job_id': None,   # the Hermes cron job the switch created (so the board can check it is really there)
    'board_quotes': False,    # False: the board never shows the words quoted from a chat (they stay in chat); True shows them
    'consented_to': None,     # 'in-chat' once the owner typed /cat allow (by-hand catching uses the assistant already in the chat)
}
SWITCHES = ('live_listener', 'nightly_sweep', 'by_hand')
WORDS = {'live': 'live_listener', 'nightly': 'nightly_sweep', 'byhand': 'by_hand', 'by-hand': 'by_hand', 'hand': 'by_hand'}
LABELS = {'live_listener': 'Live', 'nightly_sweep': 'Nightly', 'by_hand': 'By hand'}
# Switches whose engine exists in this build.
IMPLEMENTED = {'by_hand', 'live_listener', 'nightly_sweep'}


def settings_path(home=None):
    return paths.state_dir(home) / 'settings.json'


def load(home=None):
    """The settings with defaults filled in. A missing or damaged file is the defaults, never an error."""
    out = dict(DEFAULTS)
    try:
        data = json.loads(settings_path(home).read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeError):
        return out
    if isinstance(data, dict):
        for k in SWITCHES + ('board_quotes',):
            if isinstance(data.get(k), bool):
                out[k] = data[k]
        if isinstance(data.get('nightly_time'), str) and re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', data['nightly_time']):
            out['nightly_time'] = data['nightly_time']
        for k in ('model', 'provider', 'nightly_job_id', 'consented_to'):
            if isinstance(data.get(k), str) and data[k].strip():
                out[k] = data[k].strip()[:120]
    return out


def save(values, home=None):
    """Write the whole settings file atomically. Returns the saved settings."""
    path = settings_path(home)
    merged = dict(load(home), **values)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(merged, f, indent=2, sort_keys=True)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return merged


def switch_key(word):
    return WORDS.get(str(word).strip().lower().lstrip('/'))


def set_switch(word, on, home=None):
    key = switch_key(word)
    if key is None:
        raise ValueError('unknown switch: ' + str(word))
    return save({key: bool(on)}, home)


def strip_text(s=None, home=None, nightly_ok=None):
    """'Catching: Live ○ · Nightly ○ · By hand ●' (filled = on; ⚠ = switched on but its Hermes job is not really there)."""
    s = s or load(home)
    mark = lambda k: ('⚠' if k == 'nightly_sweep' and nightly_ok is False else '●') if s[k] else '○'
    return 'Catching: ' + ' · '.join(f"{LABELS[k]} {mark(k)}" for k in ('live_listener', 'nightly_sweep', 'by_hand'))
