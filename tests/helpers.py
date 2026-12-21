"""Shared test helpers: a fictional Hermes home, built fresh in a temporary folder."""
import io
import json
import os
import sys
import time
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'samples'))
os.environ['TZ'] = 'UTC'
time.tzset()

import build_samples  # noqa: E402
from cat_tracker import build_front_door, safety  # noqa: E402

NOW = build_samples.SAMPLE_NOW
GENUI = os.environ.get('HERMES_GENUI_PLUGIN')


def make_home(tmp, extra_tasks=(), extra_projects=(), config=None):
    """A sample Hermes home under `tmp`, optionally with more tasks/projects. Returns the home path."""
    home = Path(tmp) / 'home'
    (home / 'plugin-data' / 'chat-to-action-tracker').mkdir(parents=True)
    build_samples.build_kanban(home / 'kanban.db', tasks=list(build_samples.TASKS) + list(extra_tasks))
    build_samples.build_projects(home / 'projects.db', projects=list(build_samples.PROJECTS) + list(extra_projects))
    if config is not None:
        (home / 'plugin-data' / 'chat-to-action-tracker' / 'config.json').write_text(json.dumps(config))
    return home


def build(home, log_path=None, config=None, **kw):
    """Run the engine on a home. Returns (blocks, stderr text)."""
    state = Path(home) / 'plugin-data' / 'chat-to-action-tracker'
    cfg = build_front_door.load_config(state / 'config.json', state / 'projects.json')
    cfg.update(config or {})
    cfg['hermes_updates'] = dict(cfg.get('hermes_updates') or {}, fixture=str(ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker/updates-fixture.json'))
    safety.use_log(safety.RefusalLog(log_path))
    ctx = build_front_door.sources.make_context(cfg, home, now=NOW)
    kw.setdefault('ties_ok', True)      # structure tests look at the buttons; test_tie_routing covers the fail-closed default
    kw.setdefault('opens_ok', True)     # likewise: a drawing tool that can open chats; the unsupported case is tested explicitly
    kw.setdefault('in_chat', True)      # likewise; the sidebar path is tested with in_chat=False
    err = io.StringIO()
    with redirect_stderr(err):
        blocks, info = build_front_door.build_board(cfg, ctx, NOW, **kw)
    return blocks, err.getvalue()


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def tab(blocks, label):
    tabs = next(b for b in blocks if b['type'] == 'tabs')['tabs']
    return next(t for t in tabs if t['label'] == label)


def texts(node):
    """Every string value a reader could see (addresses and settings left out)."""
    out = []
    for n in walk(node):
        for k, v in n.items():
            if isinstance(v, str) and k not in safety.NONDISPLAY_KEYS:
                out.append(v)
    return out
