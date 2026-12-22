"""The data-source seam.

The engine never reads project data directly. It asks a list of sources, each a ProjectSource, and merges what
they return. This repository ships one source (HermesSource: Hermes Projects + optional notes/reads files).
A separate add-on can supply more project data without touching the engine:

    # my_addon.py  (lives anywhere on disk, outside this repository)
    from cat_tracker.sources import ProjectSource
    class MySource(ProjectSource):
        name = 'mine'
        def projects(self, ctx): return [{'project_id': 'x1', 'name': 'Garden', 'status': 'active'}]
    def get_source(config): return MySource()

    # config.json
    {"source_paths": ["/path/to/addon/folder"], "source_modules": ["my_addon"]}

Contract (all methods optional; the base class returns nothing):
  projects(ctx) -> [{'project_id', 'name', 'status' (active|parked|done|archived), 'parent_id'?, 'purpose'?}]
  notes(ctx)    -> {'jobs': {task id: {...}}, 'holds': {id: {...}}, 'projects': {id: {...}}}   (owner one-liners)
  reads(ctx)    -> {'portfolio': {...}, 'projects': {project id: {...}}}                          (see reads.schema.json)
Later sources override earlier ones by project id; notes and reads are merged key by key.
"""
import importlib
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from . import paths
from .kanban import ro, read_json_file

STATUSES = ('active', 'parked', 'done', 'archived')


@dataclass
class SourceContext:
    hermes_home: Path
    kanban_path: Path
    projects_path: Path
    state_dir: Path
    config: dict = field(default_factory=dict)
    now: int = 0


def make_context(config=None, hermes_home=None, kanban_path=None, projects_path=None, now=0):
    home = paths.cat_data_home(hermes_home)
    return SourceContext(hermes_home=home,
                         kanban_path=Path(kanban_path) if kanban_path else paths.kanban_db(home),
                         projects_path=Path(projects_path) if projects_path else paths.projects_db(home),
                         state_dir=paths.state_dir(home), config=config or {}, now=now)


class ProjectSource:
    """Base class and interface for a data source. Override what you have; leave the rest."""
    name = 'source'

    def projects(self, ctx):
        return []

    def notes(self, ctx):
        return {}

    def reads(self, ctx):
        return {}


class HermesSource(ProjectSource):
    """Hermes's own Projects database (projects table, parent_id) plus optional owner notes and reads files."""
    name = 'hermes'

    def projects(self, ctx):
        try:
            with closing(ro(ctx.projects_path)) as db:
                db.row_factory = sqlite3.Row
                cols = {r['name'] for r in db.execute('PRAGMA table_info(projects)')}
                if not cols:
                    return []
                pick = lambda c, alt='NULL': c if c in cols else alt
                rows = db.execute(f'SELECT id, name, {pick("description")} AS description, '
                                  f'{pick("archived", "0")} AS archived, {pick("parent_id")} AS parent_id, '
                                  f'{pick("status")} AS status FROM projects ORDER BY name COLLATE NOCASE, id').fetchall()
        except sqlite3.Error:
            return []   # no Projects database yet: the board still draws, from Kanban alone
        out = []
        for r in rows:
            status = r['status'] if r['status'] in STATUSES else ('archived' if r['archived'] else 'active')
            out.append({'project_id': r['id'], 'name': r['name'], 'status': status,
                        'parent_id': r['parent_id'] or None, 'purpose': (r['description'] or '').strip() or None})
        return out

    def notes(self, ctx):
        path = ctx.config.get('notes_path') or ctx.state_dir / 'notes.json'
        data = read_json_file(Path(path).expanduser(), {})
        return data if isinstance(data, dict) else {}

    def reads(self, ctx):
        path = ctx.config.get('reads_path') or ctx.state_dir / 'reads.json'
        data = read_json_file(Path(path).expanduser(), {})
        return data if isinstance(data, dict) else {}


def _deep_merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = _deep_merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def load_sources(config):
    """The configured sources, Hermes first. Extra ones come from config['source_modules'] (importable names that
    expose get_source(config)), searched in config['source_paths'] first."""
    config = config or {}
    for p in config.get('source_paths') or []:
        p = str(Path(p).expanduser())
        if p not in sys.path:
            sys.path.insert(0, p)
    sources = [HermesSource()] if config.get('use_hermes_source', True) is not False else []
    for name in config.get('source_modules') or []:
        made = importlib.import_module(name).get_source(config)
        sources.extend(made if isinstance(made, (list, tuple)) else [made])
    return sources


def gather(sources, ctx):
    """Merge every source: (projects list in first-seen order, notes dict, reads dict).
    A source that fails is skipped and named in `problems`; the others still count."""
    projects, order, notes, reads, problems = {}, [], {}, {}, []
    for src in sources:
        try:
            for row in src.projects(ctx) or []:
                pid = row.get('project_id')
                if not pid:
                    continue
                if pid not in projects:
                    order.append(pid)
                projects[pid] = {**projects.get(pid, {}), **{k: v for k, v in row.items() if v is not None}}
            notes = _deep_merge(notes, src.notes(ctx) or {})
            reads = _deep_merge(reads, src.reads(ctx) or {})
        except Exception as e:  # one broken add-on never stops the board
            problems.append((getattr(src, 'name', 'source'), f'{type(e).__name__}: {e}'))
    return [projects[p] for p in order], notes, reads, problems
