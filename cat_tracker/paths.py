"""Where Chat-to-Action Tracker looks for things. Everything hangs off HERMES_HOME (default ~/.hermes)."""
import os
from pathlib import Path


def hermes_home(override=None):
    """The Hermes home folder: an explicit value, else $HERMES_HOME, else ~/.hermes."""
    raw = override or os.environ.get('HERMES_HOME')
    if not raw:
        try:
            from hermes_constants import get_hermes_home     # inside Hermes: profile-aware
            return Path(get_hermes_home())
        except Exception:  # noqa: BLE001 - outside Hermes: the default folder
            pass
    return Path(raw).expanduser() if raw else Path.home() / '.hermes'


def kanban_db(home=None):
    return hermes_home(home) / 'kanban.db'


def state_db(home=None):
    """Hermes's own chat list (one per profile). CAT only ever reads it."""
    return hermes_home(home) / 'state.db'


def projects_db(home=None):
    return hermes_home(home) / 'projects.db'


OLD_STATE_NAME = 'mission-control-board'      # the folder name used before the rename to Chat-to-Action Tracker


def state_dir(home=None):
    """CAT's own small files (settings, notes, caches, refusal log) live here. A folder left by the pre-release name
    is moved to the new name the first time it is needed (only if the new folder does not exist yet)."""
    data = hermes_home(home) / 'plugin-data'
    new, old = data / 'chat-to-action-tracker', data / OLD_STATE_NAME
    if not new.exists() and old.is_dir():
        try:
            old.rename(new)
        except OSError:
            return old                      # could not move it: keep using it where it is rather than lose the settings
    return new
