"""Chat-to-Action Tracker backend: draws the board from this Hermes's own Kanban and Projects and keeps it as a hermes-genui page.

Mounted by Hermes at /api/plugins/chat-to-action-tracker/ (see dashboard/manifest.json). It talks to nothing outside this
Hermes home: it reads <hermes home>/kanban.db and <hermes home>/projects.db through the board engine in this repository
(the `cat_tracker` folder next to this one) and writes one hermes-genui page, <hermes home>/plugin-data/hermes-genui/pages/
chat-to-action-tracker.json. The only network read the engine can make is the optional "Hermes updates" tile (a GET of the public
Hermes release page); set hermes_updates.enabled to false in <hermes home>/plugin-data/chat-to-action-tracker/config.json to turn it off.

    GET  /health   what this plugin can see (no data is changed)
    POST /refresh  redraw the board now and save it; returns the GenUI page path to open
"""
from __future__ import annotations

import sys
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from cat_tracker import brand, build_front_door, paths  # noqa: E402  (needs PLUGIN_ROOT on sys.path)

router = APIRouter()
SLUG = 'chat-to-action-tracker'          # the GenUI page; its sidebar route is /genui-board/<slug>
PAGE_TITLE = brand.FULL_NAME
PAGE_PATH = '/genui-board/' + SLUG
_LOCK = threading.Lock()          # one redraw at a time; the engine keeps a little process-wide state


def _home() -> Path:
    try:
        from hermes_constants import get_hermes_home  # importable inside Hermes; profile-aware
        return Path(get_hermes_home())
    except Exception:  # noqa: BLE001 - outside Hermes (tests, tools): the environment decides
        return paths.hermes_home()


def _genui_root(home: Path) -> Path:
    import os
    return Path(os.environ.get('HERMES_GENUI_PLUGIN') or home / 'plugins' / 'hermes-genui')


def _problem(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({'ok': False, 'error': code, 'message': message}, status_code=status)


@router.get('/health')
def health():
    home = _home()
    genui = _genui_root(home)
    return {'ok': True, 'plugin': 'chat-to-action-tracker', 'page_path': PAGE_PATH,
            'kanban_found': paths.kanban_db(home).is_file(), 'projects_found': paths.projects_db(home).is_file(),
            'genui_found': (genui / 'core' / 'store.py').is_file() and (genui / 'core' / 'check.py').is_file()}


@router.post('/refresh')
def refresh():
    home = _home()
    genui = _genui_root(home)
    if not (genui / 'core' / 'check.py').is_file():
        return _problem(503, 'genui-missing',
                        'Chat-to-Action Tracker draws its board with the Hermes GenUI plugin. Install hermes-genui, then try again.')
    with _LOCK:
        try:
            blocks, report = build_front_door.build_for_home(home, genui)
            store = build_front_door.load_genui(genui)[0]
            pages = build_front_door.genui_module('core.pages.store', genui)
            root = home / getattr(store, 'STORE_DIR', Path('plugin-data/hermes-genui/blocks'))
            old = pages.load(SLUG, root) or {}
            at = datetime.now().astimezone().isoformat()
            page = {'slug': SLUG, 'title': PAGE_TITLE, 'kind': 'dashboard', 'servers': [],
                    'notes': brand.SUBTITLE + " Drawn by the " + brand.FULL_NAME + " plugin from this Hermes's Kanban and Projects.",
                    'job_id': old.get('job_id'), 'snapshot': {'at': at, 'blocks': blocks},
                    'previous': old.get('snapshot'), 'refresh': {'requested_at': None, 'error': None}}
            pages.save(page, root)
        except build_front_door.Refused as exc:
            return _problem(503, 'cannot-draw', str(exc))
        except (OSError, ValueError) as exc:
            return _problem(500, 'cannot-save', 'The board could not be saved: ' + str(exc))
    return {'ok': True, 'page_path': PAGE_PATH, 'slug': SLUG, 'at': at, **report}
