#!/usr/bin/env python3
"""Build a small, fictional Hermes home for the demo and the tests: a Kanban database, a Projects database and a few
setup files. Nothing here is real data.

    python3 samples/build_samples.py TARGET-FOLDER

The target folder is required; there is no default. The builder never deletes or overwrites anything: it writes only
into a folder that does not exist yet or is completely empty, and otherwise exits with a plain message."""
import json
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE_STATE = HERE / 'hermes-home' / 'plugin-data' / 'chat-to-action-tracker'   # the fictional notes, plans and weekly reads

SAMPLE_NOW = 1797120000          # the moment the sample data is "from" (the demo passes it as --now)
DAY, HOUR = 86400, 3600

# Shipped defaults, mirrored by cat_tracker/cat_settings.py. The sample home must start here: By hand ON,
# Live and Nightly OFF. A screenshot that wants the strip lit is an illustration and must ask for it explicitly
# (build_home(..., illustration_switches_on=True)) — never by changing these defaults.
SETTINGS_DEFAULTS = {'by_hand': True, 'live_listener': False, 'nightly_sweep': False, 'board_quotes': False}

HARBOR, GREEN, RECIPES = 'p_1a2b3c4d', 'p_2b3c4d5e', 'p_3c4d5e6f'

PROJECTS = [  # id, name, description, archived, parent_id
    (HARBOR, 'Harbor Workshops', 'Run a monthly workshop series for the neighbourhood.', 0, None),
    (GREEN, 'Greenhouse Build', 'Put up a small greenhouse behind the community garden.', 0, None),
    (RECIPES, 'Recipe Archive', 'Collect and scan the old recipe cards.', 0, None),
]

# id, title, project, status, block_kind, created ago, started ago, completed ago, routine key, payload reason
TASKS = [
    ('t_a0000001', 'Draft the workshop schedule', HARBOR, 'done', None, 6 * DAY, 5 * DAY, 1 * DAY, None, None),
    ('t_a0000002', 'Book the community hall', HARBOR, 'done', None, 9 * DAY, 8 * DAY, 3 * DAY, None, None),
    ('t_a0000003', 'Collect venue quotes', HARBOR, 'done', None, 14 * DAY, 13 * DAY, 10 * DAY, None, None),
    ('t_a0000004', 'Write the volunteer welcome pack', HARBOR, 'running', None, 2 * DAY, 3 * HOUR, None, None, None),
    ('t_a0000005', 'Print the sign-in sheets', HARBOR, 'ready', None, 1 * DAY, None, None, None, None),
    ('t_a0000006', 'Pick the pilot workshop topic', HARBOR, 'blocked', 'needs_input', 4 * DAY, 3 * DAY, None, None,
     'Two topics tie on interest. Which one should the pilot cover?'),
    ('t_b0000001', 'Order the frame kit', GREEN, 'done', None, 8 * DAY, 7 * DAY, 2 * DAY, None, None),
    ('t_b0000002', 'Level the ground for the base', GREEN, 'done', None, 9 * DAY, 8 * DAY, 5 * DAY, None, None),
    ('t_b0000003', 'Draw the plans', GREEN, 'done', None, 20 * DAY, 19 * DAY, 17 * DAY, None, None),
    ('t_b0000004', 'Cut the roof panels', GREEN, 'running', None, 1 * DAY, 2 * HOUR, None, None, None),
    ('t_b0000005', 'Check the door fit', GREEN, 'review', None, 2 * DAY, 1 * DAY, None, None, None),
    ('t_c0000001', 'Scan the old cookbook', RECIPES, 'blocked', 'capability', 12 * DAY, 11 * DAY, None, None,
     'Needs a scanner that this computer does not have.'),
    ('t_d0000001', 'Tidy the shared notes', None, 'done', None, 3 * DAY, 3 * DAY, 2 * DAY, None, None),
    ('t_d0000002', 'Send the nightly digest', None, 'ready', None, 1 * HOUR, None, None, 'nightly-digest-', None),
]

# task id -> [(profile, ended ago, minutes, outcome)]  (the last completed run ends when the job was completed)
RUNS = {
    't_a0000001': [('worker', 1 * DAY + 10 * HOUR, 41, 'completed'), ('reviewer', 1 * DAY, 9, 'completed')],
    't_a0000002': [('worker', 3 * DAY + 8 * HOUR, 25, 'completed'), ('reviewer', 3 * DAY, 6, 'completed')],
    't_a0000003': [('worker', 10 * DAY, 33, 'completed')],
    't_b0000001': [('worker', 2 * DAY + 6 * HOUR, 18, 'completed'), ('reviewer', 2 * DAY, 5, 'completed')],
    't_b0000002': [('worker', 6 * DAY, 52, 'completed'), ('reviewer', 5 * DAY + 20 * HOUR, 8, 'changes_requested'),
                   ('worker', 5 * DAY + 6 * HOUR, 30, 'completed'), ('reviewer', 5 * DAY, 7, 'completed')],
    't_b0000003': [('worker', 18 * DAY, 60, 'completed'), ('reviewer', 17 * DAY + 12 * HOUR, 8, 'changes_requested'),
                   ('worker', 17 * DAY, 20, 'completed')],
    't_d0000001': [('worker', 2 * DAY, 12, 'completed')],
}

# Finished jobs that have a result file attached: task id -> [(file name, fictional file text)]. The two finished jobs
# left out here ("Level the ground for the base", "Tidy the shared notes") keep the honest "no result attached" line.
RESULT_FILES = {
    't_a0000001': [('workshop-schedule.md', '# Workshop schedule (fictional sample)\n\nFirst Saturday of each month, 10:00 to 12:30, community hall.\n'
                    'Jan 3: pilot workshop. Feb 7: second session. Mar 7: third session.\n')],
    't_a0000002': [('hall-booking-confirmation.txt', 'Community hall booking (fictional sample)\nDates held: first Saturday, Jan to Mar.\nDeposit: paid.\n')],
    't_a0000003': [('venue-quotes.csv', 'venue,price,seats\nCommunity hall,120,40\nLibrary room,80,20\nChurch annex,150,60\n')],
    't_b0000001': [('frame-kit-order.txt', 'Frame kit order (fictional sample)\nKit: 3 m x 2 m aluminium frame, 12 panels.\nDelivery: Friday.\n')],
}
# what each finished job reported when it was marked done (task id -> one line)
COMPLETED_SUMMARY = {
    't_a0000001': 'Schedule drafted for three monthly sessions.',
    't_a0000002': 'Hall held for the first Saturday of Jan, Feb and Mar.',
    't_a0000003': 'Three venues compared; the hall is the best fit.',
    't_b0000001': 'Frame kit ordered; delivery on Friday.',
    't_b0000002': 'Ground levelled and checked with a spirit level.',
    't_d0000001': 'Shared notes tidied.',
}

SCHEMA = """
CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT, assignee TEXT, status TEXT NOT NULL,
  priority INTEGER DEFAULT 0, created_by TEXT, created_at INTEGER NOT NULL, started_at INTEGER, completed_at INTEGER,
  workspace_kind TEXT NOT NULL DEFAULT 'scratch', workspace_path TEXT, project_id TEXT, idempotency_key TEXT, block_kind TEXT);
CREATE TABLE task_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, profile TEXT, status TEXT NOT NULL,
  started_at INTEGER NOT NULL, ended_at INTEGER, outcome TEXT, summary TEXT);
CREATE TABLE task_events (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, run_id INTEGER, kind TEXT NOT NULL,
  payload TEXT, created_at INTEGER NOT NULL);
"""
PROJECT_SCHEMA = """
CREATE TABLE projects (id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, description TEXT, icon TEXT,
  color TEXT, board_slug TEXT, primary_path TEXT, created_at INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0, parent_id TEXT);
"""


def build_kanban(path, now=SAMPLE_NOW, tasks=TASKS, runs=RUNS, results_dir=None):
    db = sqlite3.connect(Path(path))
    db.executescript(SCHEMA)
    if results_dir is not None:      # only a sample that carries result files has the attachments table
        db.execute('CREATE TABLE task_attachments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, filename TEXT NOT NULL, stored_path TEXT)')
    for tid, title, pid, status, kind, created, started, completed, key, reason in tasks:
        db.execute('INSERT INTO tasks (id,title,status,created_at,started_at,completed_at,project_id,idempotency_key,block_kind,created_by)'
                   ' VALUES (?,?,?,?,?,?,?,?,?,?)',
                   (tid, title, status, now - created, now - started if started else None,
                    now - completed if completed is not None else None, pid, (key + tid) if key else None, kind,
                    'scheduler' if key else 'owner'))
        for profile, ended_ago, minutes, outcome in runs.get(tid, []):
            ended = now - ended_ago
            db.execute('INSERT INTO task_runs (task_id,profile,status,started_at,ended_at,outcome) VALUES (?,?,?,?,?,?)',
                       (tid, profile, 'done', ended - minutes * 60, ended, outcome))
        if status == 'done' and tid in COMPLETED_SUMMARY:
            db.execute('INSERT INTO task_events (task_id,kind,payload,created_at) VALUES (?,?,?,?)',
                       (tid, 'completed', json.dumps({'summary': COMPLETED_SUMMARY[tid]}), now - completed))
        if results_dir is not None and status == 'done':
            for name, text in RESULT_FILES.get(tid, []):
                Path(results_dir).mkdir(parents=True, exist_ok=True)
                (Path(results_dir) / name).write_text(text, encoding='utf-8')
                db.execute('INSERT INTO task_attachments (task_id,filename,stored_path) VALUES (?,?,?)',
                           (tid, name, str(Path(results_dir) / name)))
        if status in ('running', 'review'):
            db.execute('INSERT INTO task_runs (task_id,profile,status,started_at) VALUES (?,?,?,?)',
                       (tid, 'reviewer' if status == 'review' else 'worker', 'running', now - (started or 0)))
        if status == 'review':
            db.execute('INSERT INTO task_events (task_id,kind,payload,created_at) VALUES (?,?,?,?)',
                       (tid, 'review_requested', None, now - 20 * HOUR))
        if status == 'blocked':
            db.execute('INSERT INTO task_events (task_id,kind,payload,created_at) VALUES (?,?,?,?)',
                       (tid, 'blocked', json.dumps({'reason': reason}), now - (started or 0)))
    db.commit()
    db.close()


def build_projects(path, now=SAMPLE_NOW, projects=PROJECTS):
    db = sqlite3.connect(Path(path))
    db.executescript(PROJECT_SCHEMA)
    for pid, name, desc, archived, parent in projects:
        db.execute('INSERT INTO projects (id,slug,name,description,created_at,archived,parent_id) VALUES (?,?,?,?,?,?,?)',
                   (pid, name.lower().replace(' ', '-'), name, desc, now - 60 * DAY, archived, parent))
    db.commit()
    db.close()


class RefusedFolder(Exception):
    pass


def build_home(target, *, illustration_switches_on=False):
    """A complete sample Hermes home: kanban.db, projects.db, settings.json and plugin-data/chat-to-action-tracker/ setup files.
    Writes only into a folder that does not exist yet or is completely empty; anything else is refused untouched.

    illustration_switches_on=True is for a sample screenshot that needs the strip lit: it turns Live and Nightly ON
    for that throw-away home only. Product defaults stay By hand ON / Live and Nightly OFF (SETTINGS_DEFAULTS).
    """
    if target is None or str(target) == '':
        raise RefusedFolder('a target folder is required')
    home = Path(target)
    if home.exists() and (not home.is_dir() or any(home.iterdir())):
        raise RefusedFolder(f'{home} is not a new or empty folder. Pick a new or empty folder; nothing was changed.')
    home.mkdir(parents=True, exist_ok=True)
    state = home / 'plugin-data' / 'chat-to-action-tracker'
    (state / 'plans').mkdir(parents=True, exist_ok=True)
    settings = dict(SETTINGS_DEFAULTS)
    if illustration_switches_on:
        # Illustration only: a sample board shot may show all three switches on so the strip is visible.
        settings.update({'live_listener': True, 'nightly_sweep': True})
    (state / 'settings.json').write_text(json.dumps(settings, indent=2) + '\n', encoding='utf-8')
    build_kanban(home / 'kanban.db', results_dir=home / 'results')
    build_projects(home / 'projects.db')
    # the fictional notes, plans and weekly reads: a purpose, "step N of M" and a next step for two projects, a one-line
    # summary on each job in motion; Recipe Archive keeps no plan and no read, so its honest empty state still shows
    for f in sorted(SAMPLE_STATE.rglob('*.json')):
        dest = state / f.relative_to(SAMPLE_STATE)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(f, dest)
    return home


if __name__ == '__main__':
    illustration = '--illustration-switches' in sys.argv
    args = [a for a in sys.argv[1:] if a != '--illustration-switches']
    if len(args) != 1:
        sys.exit('usage: python3 samples/build_samples.py TARGET-FOLDER [--illustration-switches]\n'
                 '  --illustration-switches is for a sample screenshot only: it turns Live and Nightly ON\n'
                 '  in that throw-away home. Product defaults stay By hand ON / Live and Nightly OFF.')
    try:
        out = build_home(args[0], illustration_switches_on=illustration)
    except RefusedFolder as e:
        sys.exit(f'refused: {e}')
    print(f'sample Hermes home written to {out}')
