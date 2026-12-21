"""Project pages take you back to your chat: the home-chat guard, the real homes on the board, and the Continue /
New chat / recent-chat controls.

Every id here is fictional: two sample projects (Harbor, Greenhouse) and made-up chat ids."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from helpers import NOW, ROOT, build, make_home, tab, texts, walk
import build_samples as bs
from cat_tracker import build_front_door, home_guard, living_board, paths, pm_board
from cat_tracker.detail_safety import is_project_tie

HARBOR, GREEN, RECIPES = bs.HARBOR, bs.GREEN, bs.RECIPES
NO_HOME = 'This project has no live home chat. Nothing was sent.'

# chat id: (project, title, archived, hidden, source, messages, parent)
CHATS = {
    'chat_harbor_home': (HARBOR, 'Harbor planning', 0, 0, 'desktop', 4, None),
    'chat_harbor_two': (HARBOR, 'Venue quotes', 0, 0, 'desktop', 3, None),
    'chat_harbor_old': (HARBOR, 'Old brainstorm', 1, 0, 'desktop', 3, None),
    'chat_harbor_hid': (HARBOR, 'Hidden scratch', 0, 1, 'desktop', 3, None),
    'chat_harbor_job': (HARBOR, 'A scheduled run', 0, 0, 'cron', 3, None),
    'chat_harbor_empty': (HARBOR, 'Never used', 0, 0, 'desktop', 0, None),
    'chat_green_home': (GREEN, 'Greenhouse build', 0, 0, 'desktop', 5, None),
    'chat_green_two': (GREEN, 'Glass or plastic', 0, 0, 'desktop', 2, None),
    'chat_green_archived': (GREEN, 'Finished idea', 1, 0, 'desktop', 2, None),
    'chat_loose': (None, 'A chat with no project', 0, 0, 'desktop', 2, None),
}


def make_state(home, chats=CHATS):
    """A stand-in Hermes chat list with only the columns CAT reads."""
    with closing(sqlite3.connect(Path(home) / 'state.db')) as db:
        db.execute('''CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT, started_at REAL NOT NULL,
                      last_activity_at REAL, message_count INTEGER DEFAULT 0, parent_session_id TEXT,
                      archived INTEGER NOT NULL DEFAULT 0, hidden INTEGER NOT NULL DEFAULT 0, project_id TEXT)''')
        for i, (sid, (pid, title, arch, hid, src, n, parent)) in enumerate(chats.items()):
            db.execute('INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?)', (sid, src, title, NOW - 1000 - i, NOW - 100 * (i + 1), n, parent, arch, hid, pid))
        db.commit()


def save_homes(home, homes):
    (Path(home) / 'plugin-data' / 'chat-to-action-tracker' / 'project_homes.json').write_text(json.dumps(homes))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def chat_section(blocks, label):
    return next(n for n in walk(tab(blocks, label)) if n.get('type') == 'section' and n.get('title') == 'Chats')


def buttons(node):
    return [n for n in walk(node) if 'open' in n]


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state.db'
        make_state(self.tmp.name)
        self.state = Path(self.tmp.name) / 'state.db'

    def v(self, sid, pid=HARBOR):
        return home_guard.home_verdict(sid, pid, self.state)

    def test_every_verdict(self):
        self.assertEqual(self.v('chat_harbor_home'), 'live')
        self.assertEqual(self.v(None), 'none')
        self.assertEqual(self.v(''), 'none')
        self.assertEqual(self.v('chat_does_not_exist'), 'missing')
        self.assertEqual(self.v('chat_harbor_old'), 'archived')
        self.assertEqual(self.v('chat_harbor_hid'), 'hidden')
        self.assertEqual(self.v('chat_loose'), 'unfiled')
        self.assertEqual(self.v('chat_green_home'), 'wrong_project')       # filed under the other project
        self.assertEqual(self.v('chat_green_home', GREEN), 'live')

    def test_swapped_homes_are_both_refused(self):
        swapped = {HARBOR: {'home_session': 'chat_green_home'}, GREEN: {'home_session': 'chat_harbor_home'}}
        self.assertEqual(home_guard.live_homes(swapped, self.state), {})
        right = {HARBOR: {'home_session': 'chat_harbor_home'}, GREEN: {'home_session': 'chat_green_home'}}
        self.assertEqual(home_guard.live_homes(right, self.state), right)

    def test_one_bad_pointer_does_not_take_the_good_one_with_it(self):
        mixed = {HARBOR: {'home_session': 'chat_harbor_old'}, GREEN: {'home_session': 'chat_green_home'}}
        self.assertEqual(home_guard.live_homes(mixed, self.state), {GREEN: {'home_session': 'chat_green_home'}})

    def test_anything_unreadable_means_no_home(self):
        homes = {HARBOR: {'home_session': 'chat_harbor_home'}}
        self.assertEqual(home_guard.live_homes(homes, Path(self.tmp.name) / 'nope.db'), {})        # no chat list
        junk = Path(self.tmp.name) / 'junk.db'
        junk.write_bytes(b'this is not a database' * 50)
        self.assertEqual(home_guard.live_homes(homes, junk), {})                                    # damaged
        old = Path(self.tmp.name) / 'old.db'                                                        # no project column
        with closing(sqlite3.connect(old)) as db:
            db.execute('CREATE TABLE sessions (id TEXT, archived INTEGER, hidden INTEGER)')
            db.execute("INSERT INTO sessions VALUES ('chat_harbor_home', 0, 0)")
            db.commit()
        self.assertEqual(home_guard.live_homes(homes, old), {})
        self.assertIsNone(home_guard.recent_chats(junk, [HARBOR]))

    def test_the_guard_never_writes(self):
        before = digest(self.state)
        home_guard.live_homes({HARBOR: {'home_session': 'chat_harbor_old'}, GREEN: {'home_session': 'chat_harbor_home'}}, self.state)
        home_guard.recent_chats(self.state, [HARBOR, GREEN])
        self.assertEqual(digest(self.state), before)
        self.assertFalse(list(Path(self.tmp.name).glob('state.db-*')))     # no journal or wal left behind
        self.assertFalse((Path(self.tmp.name) / 'missing.db').exists())
        home_guard.live_homes({HARBOR: {'home_session': 'x'}}, Path(self.tmp.name) / 'missing.db')
        self.assertFalse((Path(self.tmp.name) / 'missing.db').exists())     # a missing database is never created

    def test_recent_chats_are_the_projects_own_live_human_chats(self):
        got = home_guard.recent_chats(self.state, [HARBOR])
        self.assertEqual([sid for _, sid, _ in got], ['chat_harbor_home', 'chat_harbor_two'])
        self.assertEqual([sid for _, sid, _ in home_guard.recent_chats(self.state, [GREEN])], ['chat_green_home', 'chat_green_two'])
        self.assertEqual(home_guard.recent_chats(self.state, ['not-a-project']), [])

    def test_reading_the_saved_homes(self):
        f = Path(self.tmp.name) / 'homes.json'
        f.write_text(json.dumps({HARBOR: {'home_session': 'chat_a'}, GREEN: 'chat_b', 'junk': {'home_session': 'chat_c'},
                                 RECIPES: {'home_session': ''}, 'p_9z9z9z9z': {'home_session': 'two words'}, 'p_8y8y8y8y': 7}))
        self.assertEqual(home_guard.read_homes(f), {HARBOR: {'home_session': 'chat_a'}, GREEN: {'home_session': 'chat_b'}})
        for bad in ('[]', 'not json', ''):
            f.write_text(bad)
            self.assertEqual(home_guard.read_homes(f), {})
        self.assertEqual(home_guard.read_homes(Path(self.tmp.name) / 'gone.json'), {})

    def test_paths_come_from_cat_helpers(self):
        home = Path(self.tmp.name)
        self.assertEqual(home_guard.homes_path({}, home), paths.state_dir(home) / 'project_homes.json')
        self.assertEqual(paths.state_db(home), home / 'state.db')
        self.assertEqual(home_guard.homes_path({'project_homes_path': str(home / 'x.json')}, home), home / 'x.json')


class Board(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = make_home(self.tmp.name)
        make_state(self.home)

    def homes(self, **by_project):
        save_homes(self.home, {pid: {'home_session': sid} for pid, sid in by_project.items()})

    def controls(self, label):
        sec = chat_section(build(self.home)[0], label)
        return sec, buttons(sec)

    def test_two_projects_each_continue_their_own_chat(self):
        self.homes(**{HARBOR: 'chat_harbor_home', GREEN: 'chat_green_home'})
        blocks = build(self.home)[0]
        for label, own, other in (('Harbor Workshops', 'chat_harbor_home', 'chat_green_home'),
                                  ('Greenhouse Build', 'chat_green_home', 'chat_harbor_home')):
            sec = chat_section(blocks, label)
            cont = next(b for b in buttons(sec) if b['label'] == 'Continue chat')
            self.assertEqual((cont['open'], cont['session']), ('session', own))
            self.assertNotIn(other, json.dumps(sec))
            self.assertNotIn(NO_HOME, texts(sec))
            new = next(b for b in buttons(sec) if b['label'] == 'New chat')
            self.assertEqual(new['open'], 'new')
            self.assertEqual(new['project_id'], HARBOR if label.startswith('Harbor') else GREEN)

    def test_swapped_homes_say_there_is_no_home_chat(self):
        self.homes(**{HARBOR: 'chat_green_home', GREEN: 'chat_harbor_home'})
        blocks = build(self.home)[0]
        for label in ('Harbor Workshops', 'Greenhouse Build'):
            sec = chat_section(blocks, label)
            self.assertIn(NO_HOME, texts(sec))
            self.assertEqual([b['label'] for b in buttons(sec) if b.get('open') != 'session' or b['label'] == 'Continue chat'], ['New chat'])
        self.assertNotIn('Continue chat', json.dumps(blocks))

    def test_archived_hidden_missing_unfiled_and_unsaved_homes_say_the_same(self):
        for sid in ('chat_harbor_old', 'chat_harbor_hid', 'chat_not_there', 'chat_loose', None):
            with self.subTest(home=sid):
                save_homes(self.home, {HARBOR: {'home_session': sid}} if sid else {})
                sec = chat_section(build(self.home)[0], 'Harbor Workshops')
                self.assertIn(NO_HOME, texts(sec))
                self.assertNotIn('Continue chat', [b['label'] for b in buttons(sec)])
                self.assertNotIn('chat_harbor_old', json.dumps(sec).replace('Old brainstorm', ''))

    def test_no_home_file_at_all_is_no_home(self):
        sec, btns = self.controls('Harbor Workshops')
        self.assertIn(NO_HOME, texts(sec))
        self.assertEqual([b['label'] for b in btns if b['open'] == 'new'], ['New chat'])

    def test_a_tap_with_no_home_sends_nothing(self):
        """Nothing on the project page carries a message to send: every chat control only opens a chat."""
        self.homes(**{HARBOR: 'chat_green_home'})
        sec, btns = self.controls('Harbor Workshops')
        self.assertTrue(btns)
        for b in btns:
            self.assertIn(b['open'], ('session', 'new'))
            self.assertNotIn('draft', b)
        self.assertEqual(pm_board.route_problems([sec]), [])

    def test_recent_chats_are_listed_without_the_home_chat_or_bad_chats(self):
        self.homes(**{HARBOR: 'chat_harbor_home', GREEN: 'chat_green_home'})
        sec, btns = self.controls('Harbor Workshops')
        self.assertEqual([b['label'] for b in btns if b['label'] not in ('Continue chat', 'New chat')], ['Venue quotes'])
        flat = json.dumps(sec)
        for gone in ('Old brainstorm', 'Hidden scratch', 'A scheduled run', 'Never used', 'chat_green', 'Glass or plastic'):
            self.assertNotIn(gone, flat)
        sec, btns = self.controls('Greenhouse Build')
        self.assertEqual([b['session'] for b in btns if b['label'] not in ('Continue chat', 'New chat')], ['chat_green_two'])

    def test_no_other_chats_and_unreadable_chat_list_are_said_plainly(self):
        self.homes(**{GREEN: 'chat_green_home'})
        make_only = {k: v for k, v in CHATS.items() if k == 'chat_green_home'}
        (self.home / 'state.db').unlink()
        make_state(self.home, make_only)
        self.assertIn('No other chats are filed under this project yet.', texts(chat_section(build(self.home)[0], 'Greenhouse Build')))
        (self.home / 'state.db').write_bytes(b'damaged' * 40)
        sec = chat_section(build(self.home)[0], 'Greenhouse Build')
        self.assertIn('Recent chats are not available right now.', texts(sec))
        self.assertIn(NO_HOME, texts(sec))                     # unreadable means no home, never a guess
        self.assertNotIn('Continue chat', json.dumps(sec))
        (self.home / 'state.db').unlink()
        self.assertIn(NO_HOME, texts(chat_section(build(self.home)[0], 'Greenhouse Build')))
        self.assertFalse((self.home / 'state.db').exists())    # CAT never creates the chat list

    def test_portfolio_rows_draft_only_into_live_homes(self):
        self.homes(**{HARBOR: 'chat_harbor_home', GREEN: 'chat_harbor_old'})       # Greenhouse's saved home is not live
        blocks = build(self.home)[0]
        sessions = {n['draft']['session'] for n in walk(tab(blocks, 'Portfolio')) if isinstance(n.get('draft'), dict) and n['draft'].get('session')}
        self.assertEqual(sessions, {'chat_harbor_home'})

    def test_the_state_db_is_not_touched_by_a_build(self):
        self.homes(**{HARBOR: 'chat_harbor_home'})
        before = digest(self.home / 'state.db')
        build(self.home)
        self.assertEqual(digest(self.home / 'state.db'), before)

    def test_a_setup_file_can_name_the_homes_file(self):
        other = self.home / 'elsewhere.json'
        other.write_text(json.dumps({GREEN: {'home_session': 'chat_green_home'}}))
        sec = chat_section(build(self.home, config={'project_homes_path': str(other)})[0], 'Greenhouse Build')
        self.assertEqual([b['session'] for b in buttons(sec) if b['label'] == 'Continue chat'], ['chat_green_home'])
        state = self.home / 'plugin-data' / 'chat-to-action-tracker'
        (state / 'config.json').write_text(json.dumps({'project_homes_path': 'rel-homes.json'}))      # next to the setup file
        (state / 'rel-homes.json').write_text(json.dumps({HARBOR: {'home_session': 'chat_harbor_home'}}))
        cfg = build_front_door.load_config(state / 'config.json', state / 'projects.json')
        self.assertEqual(Path(cfg['project_homes_path']), (state / 'rel-homes.json').resolve())

    def test_a_failing_chat_section_never_stops_the_tab(self):
        real = home_guard.recent_chats
        home_guard.recent_chats = lambda *a, **k: 1 / 0
        try:
            sec = chat_section(build(self.home)[0], 'Harbor Workshops')
        finally:
            home_guard.recent_chats = real
        self.assertIn('Chat controls are not available right now.', texts(sec))

    def test_every_tab_has_the_controls_first(self):
        self.homes(**{HARBOR: 'chat_harbor_home', GREEN: 'chat_green_home'})
        tabs = next(b for b in build(self.home)[0] if b['type'] == 'tabs')['tabs']
        names = [t['label'] for t in tabs if t['label'] not in ('Portfolio', 'Hermes updates')]
        self.assertGreaterEqual(len(names), 2)
        for t in tabs:
            if t['label'] in names:
                self.assertEqual(t['children'][2].get('title'), 'Chats', t['label'])


class Surfaces(unittest.TestCase):
    """The same board drawn out of a chat on a drawing tool that cannot carry project ties (public 0.4.0), and in a chat."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = make_home(self.tmp.name)
        make_state(self.home)
        save_homes(self.home, {HARBOR: {'home_session': 'chat_harbor_home'}, GREEN: {'home_session': 'chat_harbor_two'}})   # Greenhouse's is swapped

    def test_sidebar_without_tie_support_keeps_only_opens_of_a_named_chat(self):
        blocks = build(self.home, ties_ok=False, in_chat=False)[0]
        harbor, green = chat_section(blocks, 'Harbor Workshops'), chat_section(blocks, 'Greenhouse Build')
        self.assertEqual([b['session'] for b in buttons(harbor) if b['label'] == 'Continue chat'], ['chat_harbor_home'])
        self.assertEqual([b for b in buttons(green) if b['label'] == 'Continue chat'], [])
        for sec in (harbor, green):
            self.assertEqual([b for b in buttons(sec) if b['open'] in ('home', 'new')], [])   # New chat becomes words, never a general chat
            self.assertIn('New chat' + living_board.UNHONOURED_NOTE, texts(sec))
        self.assertIn(NO_HOME, texts(green))

    def test_in_a_chat_a_project_button_opens_its_live_home_or_says_there_is_none(self):
        blocks = [{'type': 'actions', 'items': [{'label': 'Ask Harbor', 'run': 'hi', 'project_id': HARBOR},
                                                {'label': 'Ask Green', 'run': 'hi', 'project_id': GREEN},
                                                {'label': 'Ask Recipes', 'run': 'hi', 'project_id': RECIPES}]}]
        homes = home_guard.live_homes(home_guard.read_homes(home_guard.homes_path({}, self.home)), self.home / 'state.db')
        out = living_board.conversation_only(blocks, homes)
        opens = [n for n in walk(out) if n.get('open')]
        self.assertEqual([(n['open'], n['session']) for n in opens], [('session', 'chat_harbor_home')])
        self.assertEqual(sorted(t for t in texts(out) if NO_HOME in t), [f'Ask Green — {NO_HOME}', f'Ask Recipes — {NO_HOME}'])
        self.assertTrue(all('run' not in n or n.get('open') for n in walk(out) if n.get('type') != 'text'))

    def test_without_homes_the_chat_board_is_unchanged(self):
        blocks = [{'type': 'actions', 'items': [{'label': 'Ask', 'run': 'hi', 'project_id': HARBOR}]}]
        out = living_board.conversation_only(blocks)
        self.assertEqual(out[0]['items'][0]['open'], 'home')

    def test_for_chat_command_line_uses_the_real_homes(self):
        import contextlib, io
        out = io.StringIO()
        plug = Path(self.tmp.name) / 'capable-plugin'      # a drawing tool that declares it can open chats
        plug.mkdir()
        (plug / 'capabilities.json').write_text('{"action_session_open": true}')
        with contextlib.redirect_stdout(out):
            rc = build_front_door.main(['--hermes-home', str(self.home), '--now', str(NOW), '--for-chat', '--plugin-root', str(plug),
                                        '--updates-fixture', str(ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker/updates-fixture.json')])
        self.assertEqual(rc, 0)
        blocks = json.loads(out.getvalue())['blocks']
        self.assertIn('chat_harbor_home', json.dumps(blocks))
        self.assertEqual([n for n in walk(blocks) if n.get('open') == 'home'], [])
        self.assertTrue(all(is_project_tie(n.get('project_id')) for n in walk(blocks) if n.get('open') == 'new'))


SESSION_IDS = ('chat_harbor_home', 'chat_harbor_two', 'chat_green_home', 'chat_green_two')


def public_reader_taps(blocks):
    """What public hermes-genui 0.4.0 does with every button: it keeps only label and run and sends the run text.
    A button that has no run text sends nothing (it is not drawn as a working button). Returns the labels that send."""
    return [n['label'] for n in walk(blocks) if isinstance(n.get('items'), list) and False] + \
           [i['label'] for n in walk(blocks) if n.get('type') == 'actions' for i in n['items'] if i.get('run')]


class NullState(unittest.TestCase):
    """Archived / hidden that are unknown (NULL or odd) are never "not archived / not hidden"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = make_home(self.tmp.name)
        with closing(sqlite3.connect(Path(self.home) / 'state.db')) as db:
            db.execute('CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, title TEXT, started_at REAL, last_activity_at REAL, '
                       'message_count INTEGER, parent_session_id TEXT, archived INTEGER, hidden INTEGER, project_id TEXT)')
            for sid, arch, hid in (('chat_ok', 0, 0), ('chat_na', None, 0), ('chat_nh', 0, None), ('chat_nn', None, None),
                                   ('chat_odd', 'maybe', 0), ('chat_two', 2, 0)):
                db.execute('INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?)', (sid, 'desktop', 'T ' + sid, NOW - 5, NOW - 5, 3, None, arch, hid, HARBOR))
            db.commit()

    def test_direct_verdicts(self):
        db = Path(self.home) / 'state.db'
        self.assertEqual(home_guard.home_verdict('chat_ok', HARBOR, db), 'live')
        for sid in ('chat_na', 'chat_nh', 'chat_nn', 'chat_odd', 'chat_two'):
            self.assertNotEqual(home_guard.home_verdict(sid, HARBOR, db), 'live', sid)
        self.assertEqual(home_guard.live_homes({HARBOR: {'home_session': 'chat_nn'}}, db), {})

    def test_the_board_shows_no_continue_for_an_unknown_state(self):
        for sid in ('chat_na', 'chat_nh', 'chat_nn', 'chat_odd'):
            save_homes(self.home, {HARBOR: {'home_session': sid}})
            sec = chat_section(build(self.home)[0], 'Harbor Workshops')
            self.assertEqual([b for b in buttons(sec) if b['label'] == 'Continue chat'], [], sid)
            self.assertIn(NO_HOME, texts(sec))


class Unsupported(unittest.TestCase):
    """A drawing tool that cannot open a chat without sending text (public 0.4.0): no chat-opening button anywhere."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = make_home(self.tmp.name)
        make_state(self.home)
        save_homes(self.home, {HARBOR: {'home_session': 'chat_harbor_home'}, GREEN: {'home_session': 'chat_green_home'}})

    def boards(self, opens_ok):
        return {'sidebar, ties': build(self.home, ties_ok=True, in_chat=False, opens_ok=opens_ok)[0],
                'sidebar, no ties': build(self.home, ties_ok=False, in_chat=False, opens_ok=opens_ok)[0],
                'in chat': build(self.home, ties_ok=True, in_chat=True, opens_ok=opens_ok)[0]}

    def test_supported_keeps_every_control_type(self):
        for where, blocks in self.boards(True).items():
            if where == 'sidebar, no ties':
                continue
            sec = chat_section(blocks, 'Harbor Workshops')
            labels = [b['label'] for b in buttons(sec)]
            self.assertIn('Continue chat', labels, where)
            self.assertIn('New chat', labels, where)
            self.assertIn('Venue quotes', labels, where)

    def test_unsupported_has_no_open_button_and_no_send_shaped_fallback(self):
        for where, blocks in self.boards(False).items():
            self.assertEqual([n for n in walk(blocks) if n.get('open') in ('session', 'new')], [], where)
            for label in ('Harbor Workshops', 'Greenhouse Build'):
                sec = chat_section(blocks, label)
                self.assertEqual([n for n in walk(sec) if n.get('type') == 'actions'], [], where)
                self.assertEqual(public_reader_taps(sec), [], where)         # a tap would send text into the wrong chat
                self.assertEqual([t for t in texts(sec) if t != 'Chats'],
                                 [f'Your project chats are in the sidebar under {label}.'], where)

    def test_all_four_combinations_on_both_surfaces(self):
        """Supported or not, live home or none: the exact words, sidebar and in chat."""
        for in_chat in (False, True):
            for opens_ok in (False, True):
                for live in (True, False):
                    save_homes(self.home, {HARBOR: {'home_session': 'chat_harbor_home' if live else 'chat_green_home'}})
                    sec = chat_section(build(self.home, ties_ok=True, in_chat=in_chat, opens_ok=opens_ok)[0], 'Harbor Workshops')
                    t = [x for x in texts(sec) if x != 'Chats']
                    where = (in_chat, opens_ok, live)
                    side = 'Your project chats are in the sidebar under Harbor Workshops.'
                    if not opens_ok:
                        self.assertEqual(t, [side] if live else [NO_HOME, side], where)
                        self.assertEqual([n for n in walk(sec) if n.get('type') == 'actions'], [], where)
                    else:
                        self.assertEqual(NO_HOME in t, not live, where)
                        self.assertNotIn(side, t, where)
                        self.assertEqual('Continue chat' in [b['label'] for b in buttons(sec)], live, where)
            # green has no saved home at all: still the same plain sentence
            save_homes(self.home, {})
            sec = chat_section(build(self.home, in_chat=in_chat, opens_ok=False)[0], 'Greenhouse Build')
            self.assertEqual(NO_HOME in texts(sec), True)

    def test_in_chat_project_button_with_no_home_says_so_when_unsupported(self):
        blocks = [{'type': 'actions', 'items': [{'label': 'Ask Harbor', 'run': 'hi', 'project_id': HARBOR}]}]
        out = living_board.conversation_only(blocks, {}, opens_ok=False)
        self.assertIn('Ask Harbor — ' + NO_HOME, texts(out))
        self.assertEqual([n for n in walk(out) if n.get('open') or n.get('run')], [])

    def test_no_session_id_or_chat_title_appears_in_the_words(self):
        for where, blocks in self.boards(False).items():
            for label in ('Harbor Workshops', 'Greenhouse Build'):
                text = json.dumps(chat_section(blocks, label))
                for sid in SESSION_IDS + ('chat_',):
                    self.assertNotIn(sid, text, where)
                for title in ('Venue quotes', 'Glass or plastic'):
                    self.assertNotIn(title, text, where)

    def test_the_words_fit_the_measured_limit(self):
        for name in ('Harbor', 'x' * 150, 'a/b', '', None, 'weird <tag> `code`'):
            out = living_board.sidebar_chats_text(name)
            self.assertLessEqual(len(out), living_board.SUBTITLE_LIMIT)
            self.assertTrue(out.startswith('Your project chats are in the sidebar'))
            self.assertNotIn('chat_', out)
        self.assertEqual(living_board.sidebar_chats_text('x' * 150), 'Your project chats are in the sidebar.')
        self.assertEqual(living_board.sidebar_chats_text('Harbor'), 'Your project chats are in the sidebar under Harbor.')

    def test_in_chat_project_buttons_become_the_same_words_when_unsupported(self):
        blocks = [{'type': 'actions', 'items': [{'label': 'Ask Harbor', 'run': 'hi', 'project_id': HARBOR},
                                                {'label': 'Ask Green', 'run': 'hi', 'project_id': GREEN}]}]
        homes = home_guard.live_homes(home_guard.read_homes(home_guard.homes_path({}, self.home)), self.home / 'state.db')
        out = living_board.conversation_only(blocks, homes, opens_ok=False)
        self.assertEqual([n for n in walk(out) if n.get('open') or n.get('run') or n.get('session')], [])
        self.assertNotIn('chat_', json.dumps(out))
        self.assertTrue(all(len(t) <= living_board.SUBTITLE_LIMIT for t in texts(out)))
        self.assertTrue(any(n.get('open') == 'session' for n in walk(living_board.conversation_only(blocks, homes, opens_ok=True))))

    def test_the_safety_net_removes_a_stray_open_button(self):
        raw = [{'type': 'actions', 'items': [{'label': 'Continue chat', 'run': 'Open it', 'open': 'session', 'session': 'chat_harbor_home'},
                                              {'label': 'New chat', 'run': 'Start', 'project_id': HARBOR, 'open': 'new'}]}]
        out = living_board.drop_bare_actions(raw, True, True, opens_ok=False)
        self.assertEqual(out, [{'type': 'text', 'text': living_board.sidebar_chats_text()}])
        kept = living_board.drop_bare_actions(raw, True, True, opens_ok=True)
        self.assertEqual(len(kept[0]['items']), 2)

    def test_capability_is_read_from_its_own_flag(self):
        for content, want in (('{"action_session_open": true}', True), ('{"action_project_tie": true}', False), ('{"action_session_open": "yes"}', False),
                              ('{"action_session_open": false}', False), ('not json', False), (None, False)):
            d = Path(self.tmp.name) / 'plug'
            d.mkdir(exist_ok=True)
            f = d / 'capabilities.json'
            f.unlink() if f.exists() else None
            if content is not None:
                f.write_text(content)
            self.assertEqual(living_board.renderer_honours_session_open(d), want, content)
        self.assertFalse(living_board.renderer_honours_session_open(Path(self.tmp.name) / 'nowhere'))

    def test_default_with_no_capability_file_draws_no_open_buttons(self):
        plug = Path(self.tmp.name) / 'empty-plugin'
        plug.mkdir()
        blocks = build(self.home, ties_ok=True, in_chat=False, opens_ok=None, plugin_root=plug)[0]
        self.assertEqual([n for n in walk(blocks) if n.get('open') in ('session', 'new')], [])

    def test_for_chat_command_line_defaults_to_words(self):
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = build_front_door.main(['--hermes-home', str(self.home), '--now', str(NOW), '--for-chat',
                                        '--plugin-root', str(Path(self.tmp.name) / 'empty'),
                                        '--updates-fixture', str(ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker/updates-fixture.json')])
        self.assertEqual(rc, 0)
        blocks = json.loads(out.getvalue())['blocks']
        self.assertEqual([n for n in walk(blocks) if n.get('open') in ('session', 'new')], [])
        self.assertNotIn('chat_harbor_home', json.dumps(blocks))


if __name__ == '__main__':
    unittest.main()
