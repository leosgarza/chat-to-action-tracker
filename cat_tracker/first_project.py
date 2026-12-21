"""The "see your first project" path: three different empty boards, each with a plain next step.

  no_store     this Hermes has no Kanban store yet
  no_jobs      a Kanban store exists but holds no jobs
  no_linked    jobs exist, but none is linked to a Hermes Project

The first step on every one of these boards is the same chat-first path: catch your own promise in a chat
(`/cat catch`). Nothing is created by a catch; it only suggests. Then, only if something is missing, the one
terminal setup line, then the choice (`/cat todo ...` shows the card) and the confirmation (`/cat yes ...`
creates exactly that one job). The switches card (Live/Nightly/By hand) is drawn below this message by the
board, so a newcomer meets the chat path before any switch.

Every case is one journey: catch, set up only what is missing, choose the exact card, confirm it, redraw.
There is no "make an example job" step — the only job that ever appears is the one the owner confirms.

Commands below were checked against `hermes kanban --help`, `hermes project --help` and a real run in an
isolated Hermes home: `hermes kanban init`, `hermes project create "<name>"`.
Nothing here ever writes to a Kanban store: no sample jobs are added to a real board, and CAT never runs the
commands it shows.
"""
import sqlite3
from contextlib import closing

from . import brand
from .kanban import ro

NO_STORE, NO_JOBS, NO_LINKED = 'no_store', 'no_jobs', 'no_linked'

# One short line each, where the word is first used on an empty board.
WORDS = (
    "Kanban: Hermes's list of jobs.",
    "job: one piece of work, with a project and a state (ready, running, done or blocked).",
    "project: the group of related jobs the board shows in one tab.",
)

CATCH_LABEL = 'Catch your own promise in chat (type it in a Hermes chat, not a terminal)'
CATCH_CMD = '/cat catch'
CATCH_HELP = ('If the chat is very short, paste the words after the command: `/cat catch <your text>`. '
              'If CAT asks you to agree once, type `/cat allow`, then `/cat catch` again. '
              'If it says "say \'catch this chat\'", send `catch this chat` as your next message. '
              'A catch only suggests: nothing is created until you choose.')

CHOOSE_HELP = ('The next two chat steps are the whole job: `/cat todo <code> <project>` only shows the exact card '
               'that would be made, and `/cat yes <code>` is the only thing that creates it. '
               '`/cat todo` never creates anything. The <code> is the short code shown beside each item in '
               'the catch list. Use the name of a project you already have instead of My first project '
               'when you have one.')

CHOOSE_HELP_PROJECTS = ('The next two chat steps are the whole job: `/cat todo <code> <project>` only shows the exact card '
                       'that would be made, and `/cat yes <code>` is the only thing that creates it. '
                       '`/cat todo` never creates anything. The <code> is the short code shown beside each item in '
                       'the catch list, and <project> is the name of a project you already have.')

SWITCH_HELP = ('The switches are on the board below (Live, Nightly, By hand). By hand is on from the start; '
               'Live and Nightly are off until you turn them on. Turning one on does not catch anything by itself.')

REDRAW_STEP = ('Redraw the board', f'Press {brand.SHORT} in the Hermes Desktop sidebar again.')

MESSAGES = {
    NO_STORE: {
        'headline': 'This Hermes has no Kanban yet, so there is nothing to show.',
        'why': f'{brand.NAME} reads the jobs in your Hermes Kanban. Nothing is wrong; it just has not been started.',
        'words': WORDS,
        'steps': [(CATCH_LABEL, CATCH_CMD),
                  ('Start the Kanban (type this in a terminal, not in chat)', 'hermes kanban init'),
                  ('Choose the caught promise (type this in the same chat)', '/cat todo <code> Inbox'),
                  ('Confirm it (type this in the same chat)', '/cat yes <code>'),
                  REDRAW_STEP],
        # Inbox is a real project, made once, only when you confirm. No example job is created here.
        'help': [CATCH_HELP, CHOOSE_HELP,
                 'Inbox is a real project CAT makes once, when you confirm. If you already have a project, '
                 'use its name instead: /cat todo <code> <project>.',
                 SWITCH_HELP],
    },
    NO_JOBS: {
        'headline': 'Your Kanban is ready, but it has no jobs yet.',
        'why': f'{brand.NAME} draws a project once it has at least one job. Nothing is wrong.',
        'words': WORDS,
        'steps': [(CATCH_LABEL, CATCH_CMD),
                  ('Make a project (type this in a terminal, not in chat)', 'hermes project create "My first project"'),
                  ('Choose the caught promise (type this in the same chat)', '/cat todo <code> My first project'),
                  ('Confirm it (type this in the same chat)', '/cat yes <code>'),
                  REDRAW_STEP],
        'help': [CATCH_HELP, CHOOSE_HELP,
                 'If you already have a project, use its name instead of My first project: /cat todo <code> <project>.',
                 SWITCH_HELP],
    },
    NO_LINKED: {
        'headline': 'You have jobs, but none is linked to a project yet.',
        'why': f'{brand.NAME} shows work under the project it belongs to. A job with no project stays out of any project tab.',
        'words': WORDS,
        'steps': [(CATCH_LABEL, CATCH_CMD),
                  ('Make a project if you have none (type this in a terminal)', 'hermes project create "My first project"'),
                  ('Choose the caught promise (type this in the same chat)', '/cat todo <code> My first project'),
                  ('Confirm it (type this in the same chat)', '/cat yes <code>'),
                  REDRAW_STEP],
        'help': [CATCH_HELP, CHOOSE_HELP,
                 "CAT does not move jobs that have no project. To link an old job, open it in Hermes's Kanban "
                 'and set its project there; then it appears under that project.',
                 SWITCH_HELP],
    },
}


def classify(kanban_path):
    """None when the board has linked jobs; else one of NO_STORE / NO_JOBS / NO_LINKED. Raises sqlite3.Error for a
    store that exists but cannot be read (the caller treats that as a real failure, not an empty board)."""
    path = str(kanban_path)
    import os
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        return NO_STORE
    with closing(ro(path)) as db:
        has = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone()
        if not has:
            return NO_STORE
        total, linked = db.execute("SELECT count(*), sum(CASE WHEN project_id IS NOT NULL AND project_id!='' THEN 1 ELSE 0 END) "
                                  'FROM tasks').fetchone()
    if not total:
        return NO_JOBS
    return None if linked else NO_LINKED


def _tailored(case, has_project):
    """The same journey with only the setup that is actually missing. When a project already exists, skip creating
    one and ask for that project instead — never file the first job under an unintended extra project."""
    if not has_project:
        return MESSAGES[case]
    if case == NO_JOBS:
        return dict(MESSAGES[NO_JOBS],
                    steps=[(CATCH_LABEL, CATCH_CMD),
                           ('Choose the project the job belongs to (type this in the same chat)',
                            '/cat todo <code> <project>'),
                           ('Confirm it (type this in the same chat)', '/cat yes <code>'),
                           REDRAW_STEP],
                    help=[CATCH_HELP, CHOOSE_HELP_PROJECTS,
                          'You already have projects, so no new project is needed. Use the name of one of them: '
                          '/cat todo <code> <project>.',
                          SWITCH_HELP])
    if case == NO_LINKED:
        return dict(MESSAGES[NO_LINKED],
                    steps=[(CATCH_LABEL, CATCH_CMD),
                           ('Choose the project the job belongs to (type this in the same chat)',
                            '/cat todo <code> <project>'),
                           ('Confirm it (type this in the same chat)', '/cat yes <code>'),
                           REDRAW_STEP],
                    help=[CATCH_HELP, CHOOSE_HELP_PROJECTS,
                          'You already have projects, so no new project is needed; use the name of one of them: '
                          '/cat todo <code> <project>. '
                          "CAT does not move jobs that have no project. To link an old job, open it in Hermes's Kanban "
                          'and set its project there; then it appears under that project.',
                          SWITCH_HELP])
    return MESSAGES[case]


def blocks(case, has_project=False):
    """The Portfolio message: one callout, the words one line each, numbered steps (chat first), then plain help.

    `has_project` is True when the home already has Hermes projects; then the no-jobs/no-linked journey skips the
    "make a project" line and asks for a project the owner already has."""
    m = _tailored(case, has_project)
    out = [
        {'type': 'callout', 'tone': 'info', 'text': m['headline']},
        {'type': 'text', 'text': m['why']},
    ]
    if m.get('words'):
        for line in m['words']:
            out.append({'type': 'text', 'text': line})
    out.append({'type': 'list', 'title': 'What to do next',
                'items': [{'title': f'{i}. {label}', 'subtitle': cmd} for i, (label, cmd) in enumerate(m['steps'], 1)]})
    for text in m.get('help') or []:
        out.append({'type': 'text', 'text': text})
    out.append({'type': 'text', 'text': f'More help: the README section “{brand.README_FIRST_TEN}”. '
                                       'CAT does not run these commands and changes nothing by showing them.'})
    return out