"""Where Chat-to-Action Tracker looks for things.

Two homes, kept apart on purpose:

- ``hermes_home()`` — the shared Hermes folder set by $HERMES_HOME (default
  ~/.hermes). The board's drawing-tool lookup (living_board.py,
  build_front_door.py) uses this exactly as it always has. Do not make it
  profile-aware: the drawing tool lives in the shared install, not in a
  profile.
- ``cat_data_home()`` — CAT's own profile-scoped data (saved quotes and
  settings, the chat list, Kanban, Projects, the cron job list). Inside
  Hermes this asks the host which profile is active, so CAT never reads one
  profile's quotes or writes another profile's jobs. Outside Hermes it falls
  back to ``hermes_home()``.

An explicit ``home`` argument always wins in both.
"""
import importlib.util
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


def cat_data_home(override=None):
    """The active profile's home for CAT's own data: an explicit value, else the
    host's profile-aware answer inside Hermes, else ``hermes_home()``."""
    if override:
        return Path(override).expanduser()
    # Fall back to hermes_home() ONLY when the host module is genuinely absent
    # (outside Hermes). find_spec checks presence without executing the module;
    # if it is present, any failure importing or calling it propagates — a
    # silent gateway fallback would read/write the wrong profile's data.
    if importlib.util.find_spec('hermes_constants') is None:
        return hermes_home()
    from hermes_constants import get_hermes_home     # inside Hermes: profile-aware
    return Path(get_hermes_home())


def kanban_db(home=None):
    return cat_data_home(home) / 'kanban.db'


def state_db(home=None):
    """Hermes's own chat list (one per profile). CAT only ever reads it."""
    return cat_data_home(home) / 'state.db'


def projects_db(home=None):
    return cat_data_home(home) / 'projects.db'


OLD_STATE_NAME = 'mission-control-board'      # the folder name used before the rename to Chat-to-Action Tracker


def state_dir(home=None):
    """CAT's own small files (settings, notes, caches, refusal log) live here. A folder left by the pre-release name
    is moved to the new name the first time it is needed (only if the new folder does not exist yet)."""
    data = cat_data_home(home) / 'plugin-data'
    new, old = data / 'chat-to-action-tracker', data / OLD_STATE_NAME
    if not new.exists() and old.is_dir():
        try:
            old.rename(new)
        except OSError:
            return old                      # could not move it: keep using it where it is rather than lose the settings
    return new
