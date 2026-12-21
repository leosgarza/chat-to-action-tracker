"""The three empty boards (no Kanban / no jobs / no linked jobs), the waiting-item detail, and the board's honest captions."""
import json
import tempfile
import unittest
from pathlib import Path

import helpers
from helpers import GENUI, NOW, build, make_home, tab, walk
import build_samples
from cat_tracker import brand, first_project, pm_board, safety


def empty_home(tmp, *, kanban=True, tasks=(), projects=()):
    home = Path(tmp) / 'home'
    (home / 'plugin-data' / 'chat-to-action-tracker').mkdir(parents=True)
    if kanban:
        build_samples.build_kanban(home / 'kanban.db', tasks=list(tasks))
    build_samples.build_projects(home / 'projects.db', projects=list(projects))
    return home


def portfolio_text(blocks):
    return json.dumps(tab(blocks, 'Portfolio'))


UNLINKED = ('t_e0000001', 'A job with no project', None, 'ready', None, 3600, None, None, None, None)


class EmptyCases(unittest.TestCase):
    def check(self, blocks, must, must_not=()):
        text = portfolio_text(blocks)
        for m in must:
            self.assertIn(m, text)
        for m in must_not:
            self.assertNotIn(m, text)
        self.assertNotIn('could not be drawn', text)
        self.assertIn(brand.README_FIRST_TEN, text)           # each message points at the README section
        return text

    def test_no_kanban_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = empty_home(tmp, kanban=False)
            blocks, _ = build(home, Path(tmp) / 'r.json')
            self.check(blocks, ['no Kanban yet', 'hermes kanban init', '/cat todo <code> Inbox', '/cat yes <code>'])
            self.assertFalse((home / 'kanban.db').exists())     # reading never creates a store

    def test_store_with_no_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocks, _ = build(empty_home(tmp), Path(tmp) / 'r.json')
            self.check(blocks, ['it has no jobs yet', 'hermes project create', '/cat todo <code> My first project',
                               '/cat yes <code>'],
                       must_not=['hermes kanban init', 'none is linked', 'hermes kanban create'])

    def test_jobs_but_none_linked_to_a_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocks, _ = build(empty_home(tmp, tasks=[UNLINKED]), Path(tmp) / 'r.json')
            self.check(blocks, ['none is linked to a project', '/cat todo <code> My first project', '/cat yes <code>',
                               "Hermes's Kanban"],
                       must_not=['hermes kanban init', 'has no jobs yet', 'hermes kanban create'])

    def test_projects_with_unlinked_jobs_still_show_the_projects_and_the_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocks, _ = build(empty_home(tmp, tasks=[UNLINKED], projects=build_samples.PROJECTS), Path(tmp) / 'r.json')
            self.check(blocks, ['none is linked to a project', 'Harbor Workshops'])


class FirstMinutePath(unittest.TestCase):
    """The board must lead with one journey: catch, only what is missing, choose, confirm, redraw."""

    def test_catch_then_choose_then_confirm_then_redraw(self):
        for case, m in first_project.MESSAGES.items():
            cmds = [cmd for _, cmd in m['steps']]
            self.assertEqual(cmds[0], '/cat catch', case)
            todo = next(i for i, c in enumerate(cmds) if c.startswith('/cat todo '))
            yes = next(i for i, c in enumerate(cmds) if c.startswith('/cat yes '))
            redraw = next(i for i, c in enumerate(cmds) if c.startswith('Press CAT'))
            self.assertLess(todo, yes, case)
            self.assertLess(yes, redraw, case)
            # the only terminal lines sit between the catch and the choice, and they start setup, not a job
            for c in cmds[1:todo]:
                self.assertTrue(c.startswith('hermes '), (case, c))
                self.assertNotIn('kanban create', c, case)

    def test_each_case_is_catch_then_only_what_is_missing_then_choose_confirm_redraw(self):
        """The numbered list is one journey per case, with exactly one setup line and no example job."""
        for case, m in first_project.MESSAGES.items():
            cmds = [cmd for _, cmd in m['steps']]
            self.assertEqual(len(cmds), 5, (case, cmds))
            self.assertEqual(cmds[0], '/cat catch', case)
            self.assertTrue(cmds[2].startswith('/cat '), (case, cmds[2]))       # choose
            self.assertTrue(cmds[3].startswith('/cat '), (case, cmds[3]))       # confirm
            self.assertTrue(cmds[4].startswith('Press CAT'), (case, cmds[4]))
            setup = cmds[1]
            self.assertTrue(setup.startswith('hermes '), (case, setup))
            self.assertNotIn('kanban create', setup, case)
            if case == first_project.NO_STORE:
                self.assertEqual(setup, 'hermes kanban init', case)   # nothing to create yet
                self.assertNotIn('project create', setup, case)
            else:
                self.assertIn('project create', setup, case)           # a project is the only missing piece
                self.assertNotIn('kanban init', setup, case)

    def test_no_compulsory_example_job(self):
        for case, m in first_project.MESSAGES.items():
            for _, cmd in m['steps']:
                self.assertNotIn('hermes kanban create', cmd, case)
                self.assertNotIn('"My first job"', cmd, case)

    def test_no_dummy_job_anywhere_in_the_rendered_board(self):
        """The board itself must not offer a second, unrelated job, in any case."""
        for label, tasks in (('no_store', None), ('no_jobs', []), ('no_linked', [UNLINKED])):
            with tempfile.TemporaryDirectory() as tmp:
                blocks, _ = build(empty_home(tmp, kanban=(tasks is not None), tasks=tasks or []), Path(tmp) / 'r.json')
                text = portfolio_text(blocks)
                self.assertNotIn('My first job', text, label)
                self.assertNotIn('hermes kanban create', text, label)
                self.assertNotIn('--project my-first-project', text, label)

    def test_no_jobs_with_an_existing_project_skips_creating_one(self):
        """A project already exists: the journey skips creating one and asks for that project instead."""
        with tempfile.TemporaryDirectory() as tmp:
            home = empty_home(tmp, tasks=[], projects=build_samples.PROJECTS)
            blocks, _ = build(home, Path(tmp) / 'r.json')
            text = portfolio_text(blocks)
            self.assertIn('has no jobs yet', text)
            self.assertIn('/cat catch', text)
            self.assertIn('/cat todo <code> <project>', text)
            self.assertIn('no new project is needed', text)
            self.assertNotIn('hermes project create', text)
            self.assertNotIn('My first project', text)
            # the message still leads, ahead of the switches strip
            self.assertLess(text.index('What to do next'), text.index('Catching: Live'))

    def test_no_jobs_without_a_project_still_offers_creating_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = empty_home(tmp, tasks=[])
            blocks, _ = build(home, Path(tmp) / 'r.json')
            text = portfolio_text(blocks)
            self.assertIn('has no jobs yet', text)
            self.assertIn('hermes project create', text)
            self.assertIn('/cat todo <code> My first project', text)

    def test_no_linked_with_an_existing_project_skips_creating_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = empty_home(tmp, tasks=[UNLINKED], projects=build_samples.PROJECTS)
            blocks, _ = build(home, Path(tmp) / 'r.json')
            text = portfolio_text(blocks)
            self.assertIn('none is linked to a project', text)
            self.assertIn('/cat todo <code> <project>', text)
            self.assertIn('no new project is needed', text)
            self.assertNotIn('hermes project create', text)
            self.assertNotIn('My first project', text)

    def test_the_choice_names_a_real_project_or_inbox(self):
        for case, m in first_project.MESSAGES.items():
            todo = next(c for _, c in m['steps'] if c.startswith('/cat todo '))
            self.assertTrue(todo.endswith(' Inbox') or 'My first project' in todo, (case, todo))

    def test_the_code_placeholder_is_explained(self):
        for case, m in first_project.MESSAGES.items():
            help_text = ' '.join(str(x) for x in (m.get('help') or []))
            self.assertIn('<code> is the short code', help_text, case)

    def test_the_commands_in_the_messages_are_the_checked_ones(self):
        steps = ' '.join(cmd for m in first_project.MESSAGES.values() for _, cmd in m['steps'])
        for want in ('hermes kanban init', 'hermes project create "My first project"', '/cat todo <code>', '/cat yes <code>'):
            self.assertIn(want, steps)
        self.assertNotIn('hermes kanban create', steps)

    def test_a_board_with_linked_jobs_has_no_empty_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocks, _ = build(make_home(tmp), Path(tmp) / 'r.json')
            text = portfolio_text(blocks)
            self.assertNotIn('What to do next', text)

    def test_classify_and_unreadable_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(first_project.classify(Path(tmp) / 'nope.db'), first_project.NO_STORE)
            bad = Path(tmp) / 'bad.db'
            bad.write_bytes(b'not a database' * 100)
            with self.assertRaises(Exception):
                first_project.classify(bad)


class WaitingDetail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = make_home(self.tmp.name)

    def waiting_items(self, blocks):
        lists = [n for n in walk(tab(blocks, 'Portfolio')) if n.get('type') == 'list' and str(n.get('title', '')).startswith('Waiting on you')]
        return lists[0]['items']

    def test_every_waiting_item_explains_itself(self):
        blocks, _ = build(self.home, Path(self.tmp.name) / 'r.json')
        items = self.waiting_items(blocks)
        self.assertTrue(items)
        for item in items:
            labels = [d['label'] for d in item['details']]
            for need in ('Project', 'Behind it', 'What it asks', 'Waiting', 'Where to respond'):
                self.assertIn(need, labels, item['title'])

    def test_a_recorded_question_and_the_wait_are_shown(self):
        blocks, _ = build(self.home, Path(self.tmp.name) / 'r.json')
        item = next(i for i in self.waiting_items(blocks) if 'pilot workshop' in i['title'].lower())
        by = {d['label']: d['note'] for d in item['details']}
        self.assertEqual(by['Project'], 'Harbor Workshops')
        self.assertIn('Pick the pilot workshop topic', by['Behind it'])
        self.assertIn('Which one should the pilot cover?', by['What it asks'])
        self.assertEqual(by['Waiting'], 'Waiting 3 days.')
        self.assertIn('job board', by['Where to respond'])

    def test_no_recorded_reason_says_so(self):
        job = ('t_f0000001', 'Choose the tablecloths', build_samples.HARBOR, 'blocked', 'needs_input', 2 * 86400, 2 * 86400, None, None, None)
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp, extra_tasks=[job])
            blocks, _ = build(home, Path(tmp) / 'r.json')
            item = next(i for i in self.waiting_items(blocks) if 'tablecloths' in i['title'].lower())
            by = {d['label']: d['note'] for d in item['details']}
            self.assertEqual(by['What it asks'], 'No reason was recorded.')

    def test_waiting_rows_use_upstream_info_and_a_plain_fallback_section_says_the_same(self):
        blocks, _ = build(self.home, Path(self.tmp.name) / 'r.json')
        for item in self.waiting_items(blocks):
            self.assertEqual(item['info_title'], 'Why does this need me?')
            self.assertEqual([b['type'] for b in item['info']], ['table'])
            self.assertEqual(item['info'][0]['rows'], [[d['label'], d['note']] for d in item['details']])
        fallback = [n for n in walk(tab(blocks, 'Portfolio')) if n.get('type') == 'section' and n.get('title') == 'Why does this need me?']
        self.assertEqual(len(fallback), 1)
        self.assertIn('Pick the pilot workshop topic', json.dumps(fallback))

    def test_info_stays_inside_the_upstream_limit(self):
        many = [('t_g%07d' % i, f'Decide thing {i}', build_samples.HARBOR, 'blocked', 'needs_input', 2 * 86400, 2 * 86400, None, None, f'Question {i}?')
                for i in range(20)]
        with tempfile.TemporaryDirectory() as tmp:
            blocks, err = build(make_home(tmp, extra_tasks=many), Path(tmp) / 'r.json')
            lst = [n for n in walk(tab(blocks, 'Portfolio')) if n.get('type') == 'list' and str(n.get('title', '')).startswith('Waiting on you')][0]
            self.assertLessEqual(sum(1 for i in lst['items'] if 'info' in i), pm_board.MAX_WAITING_INFO)

    def test_only_upstream_detail_fields_and_the_plain_words_check_passes(self):
        blocks, err = build(self.home, Path(self.tmp.name) / 'r.json')
        self.assertEqual(err, '')
        for item in self.waiting_items(blocks):
            for d in item['details']:
                self.assertEqual(set(d) - {'label', 'note', 'run'}, set())
                self.assertLessEqual(len(d['label']), 80)
                self.assertLessEqual(len(d['note']), 120)

    def test_a_plan_step_decision_has_the_same_detail_shape(self):
        p = {'project_id': 'p_1', 'name': 'Harbor Workshops', 'status': 'active', 'last_moved': NOW,
             'steps': [{'n': 1, 'label': 'Choose the venue (your call)', 'state': 'doing'}]}
        safety.use_log(safety.RefusalLog())
        face = pm_board.build({'now': NOW, 'projects': [p], 'tasks': [], 'names': {'p_1': 'Harbor Workshops'}, 'notes': {}, 'stats': {}})
        item = next(n for n in walk(face['blocks']) if n.get('type') == 'list' and n.get('title', '').startswith('Waiting'))['items'][0]
        by = {d['label']: d['note'] for d in item['details']}
        self.assertIn('Plan step 1 of 1', by['Behind it'])
        self.assertEqual(by['Waiting'], 'Not recorded.')
        self.assertFalse(face['repaired'], face['problems'])


class HonestCaptions(unittest.TestCase):
    def test_header_freshness_and_limits_are_on_the_board(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocks, _ = build(make_home(tmp), Path(tmp) / 'r.json')
            text = portfolio_text(blocks)
            self.assertIn(brand.SUBTITLE, text)
            self.assertIn('Redraw: press CAT in the sidebar.', text)
            self.assertIn('up to 4', text)
            self.assertIn('up to 30 open projects', text)
            self.assertIn('From your jobs', text)
            self.assertIn('recorded plan or update', text)

    def test_name_lives_in_one_place_and_matches_the_other_files(self):
        root = helpers.ROOT
        self.assertEqual(json.loads((root / 'desktop-src/config.json').read_text())['name'], brand.SHORT)
        self.assertIn(brand.TITLE, (root / 'README.md').read_text().splitlines()[0])
        self.assertIn(brand.SUBTITLE, (root / 'plugin.yaml').read_text())
        self.assertEqual(json.loads((root / 'dashboard/manifest.json').read_text())['label'], brand.FULL_NAME)


class ChatFirstPath(unittest.TestCase):
    def test_catch_is_step_one_on_every_empty_case(self):
        for case, m in first_project.MESSAGES.items():
            self.assertEqual(m['steps'][0], (first_project.CATCH_LABEL, first_project.CATCH_CMD), case)

    def test_every_message_defines_kanban_job_and_project_once(self):
        for case, m in first_project.MESSAGES.items():
            words = ' '.join(m['words'])
            for term in ('Kanban:', 'job:', 'project:'):
                self.assertIn(term, words, case)

    def test_setup_commands_come_after_the_chat_step(self):
        for case, m in first_project.MESSAGES.items():
            cmds = [cmd for _, cmd in m['steps']]
            self.assertEqual(cmds[0], '/cat catch', case)
            self.assertGreaterEqual(len(cmds), 3)

    def test_the_switch_help_states_the_defaults(self):
        for case, m in first_project.MESSAGES.items():
            help_text = ' '.join(str(x) for x in (m.get('help') or []))
            self.assertIn('By hand is on from the start', help_text, case)
            self.assertIn('Live and Nightly are off', help_text, case)


class EmptyBoardOrder(unittest.TestCase):
    def _render(self, tmp, *, kanban_tasks, projects):
        """Build a Portfolio for one empty-board case, with or without existing projects."""
        home = Path(tmp) / 'home'
        (home / 'plugin-data' / 'chat-to-action-tracker').mkdir(parents=True)
        if kanban_tasks is not None:
            build_samples.build_kanban(home / 'kanban.db', tasks=list(kanban_tasks))
        build_samples.build_projects(home / 'projects.db', projects=list(projects))
        blocks, _ = build(home, Path(tmp) / 'r.json')
        return blocks

    def _assert_message_before_switches(self, blocks):
        kids = tab(blocks, 'Portfolio')['children']
        texts = [b.get('text', '') for b in kids]
        message_at = next(i for i, t in enumerate(texts)
                          if 'no Kanban yet' in str(t) or 'no jobs yet' in str(t)
                          or 'none is linked to a project' in str(t))
        strip_at = next(i for i, t in enumerate(texts) if str(t).startswith('Catching:'))
        self.assertLess(message_at, strip_at)          # the switches card is below the first-minute message
        first_list = next(b for b in kids if b.get('type') == 'list' and b.get('title') == 'What to do next')
        self.assertEqual(first_list['items'][0]['subtitle'], '/cat catch')

    def test_the_chat_path_comes_before_the_switches_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocks = self._render(tmp, kanban_tasks=None, projects=[])
            self._assert_message_before_switches(blocks)

    def test_setup_before_switches_with_or_without_projects(self):
        """All three cases, with and without existing projects: the message must lead, not the switches."""
        for label, tasks in (('no_store', None), ('no_jobs', []), ('no_linked', [UNLINKED])):
            for with_projects in (False, True):
                with self.subTest(case=label, projects=with_projects):
                    with tempfile.TemporaryDirectory() as tmp:
                        blocks = self._render(tmp, kanban_tasks=tasks,
                                              projects=build_samples.PROJECTS if with_projects else [])
                        self._assert_message_before_switches(blocks)


if __name__ == '__main__':
    unittest.main()
