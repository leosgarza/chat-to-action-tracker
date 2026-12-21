"""One bad line must never freeze the whole board (a live defect: one blocked job whose reason held machine wording
made the plain-language check refuse the entire refresh)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers
from helpers import NOW, build, make_home, tab, texts
from cat_tracker import build_front_door, pm_board, safety

DAY = 86400
BAD_REASON = 'Waiting on t_9f8e7d6c5b4a1234 to finish the json schema branch.'
BAD_CARD = ('t_e0000001', 'Approve the paint colour', 'p_2b3c4d5e', 'blocked', 'needs_input',
            1 * DAY, 1 * DAY, None, None, BAD_REASON)
FALLBACK = 'A job is paused, open it for details'


class OneBadCard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = make_home(self.tmp.name, extra_tasks=[BAD_CARD])
        self.log = Path(self.tmp.name) / 'refusals.json'

    def test_board_still_draws_with_a_plain_fallback(self):
        blocks, err = build(self.home, self.log)
        labels = [t['label'] for t in blocks[0]['tabs']]
        self.assertEqual(labels, ['Portfolio', 'Greenhouse Build', 'Harbor Workshops', 'Recipe Archive', 'Hermes updates'])
        portfolio = json.dumps(tab(blocks, 'Portfolio'))
        self.assertIn(FALLBACK, portfolio)                    # the one bad line was replaced...
        self.assertNotIn('t_9f8e7d6c5b4a1234', json.dumps(blocks))
        self.assertIn('Approve the paint colour', portfolio)  # ...and the card itself is still on the board
        self.assertIn('Cut the roof panels', portfolio)       # the rest of the Portfolio is intact
        for t in blocks[0]['tabs']:
            self.assertNotIn('could not be drawn', json.dumps(t['children']))

    def test_refusal_is_logged_once_not_every_cycle(self):
        _, first = build(self.home, self.log)
        _, second = build(self.home, self.log)      # a fresh log object reading the same state file = the next cycle
        _, third = build(self.home, self.log)
        self.assertEqual(first.count('NOTE (first time seen)'), 1)
        self.assertEqual(second, '')
        self.assertEqual(third, '')
        entry = next(iter(json.loads(self.log.read_text()).values()))
        self.assertEqual(entry['count'], 3)

    def test_the_face_check_repairs_instead_of_refusing(self):
        # machine wording in an owner note, past the ingestion filter: the final check replaces just that line
        notes = {'holds': {'p_3c4d5e6f': {'waiting_on': 'outside party', 'why': 'Blocked by t_deadbeef1234 today.'}}}
        facts = {'now': NOW, 'projects': [{'project_id': 'p_3c4d5e6f', 'name': 'Recipe Archive', 'status': 'parked'}],
                 'tasks': [], 'names': {'p_3c4d5e6f': 'Recipe Archive'}, 'notes': notes, 'stats': {}}
        safety.use_log(safety.RefusalLog())
        face = pm_board.build(facts)
        self.assertTrue(face['repaired'])
        self.assertIn(FALLBACK, json.dumps(face['blocks']))
        self.assertNotIn('t_deadbeef1234', json.dumps(face['blocks']))

    def test_a_face_that_cannot_be_repaired_never_stops_the_other_tabs(self):
        with mock.patch.object(pm_board, 'validate', return_value=['made-up structural problem']):
            blocks, err = build(self.home, self.log)
        self.assertIn('could not be drawn this time', json.dumps(tab(blocks, 'Portfolio')))
        self.assertIn('Approve the paint colour', json.dumps(tab(blocks, 'Greenhouse Build')))   # the card still shows on its tab
        self.assertEqual(len(blocks[0]['tabs']), 5)

    def test_a_tab_that_raises_becomes_a_notice_and_the_rest_draws(self):
        real = build_front_door.project_tab
        def boom(tab_, *a, **k):
            if tab_['label'] == 'Harbor Workshops':
                raise RuntimeError('boom')
            return real(tab_, *a, **k)
        with mock.patch.object(build_front_door, 'project_tab', boom):
            blocks, err = build(self.home, self.log)
        self.assertIn('could not be drawn', json.dumps(tab(blocks, 'Harbor Workshops')))
        self.assertIn('Cut the roof panels', json.dumps(tab(blocks, 'Portfolio')))
        self.assertIn('Greenhouse Build', [t['label'] for t in blocks[0]['tabs']])
        self.assertEqual(sum('boom' in line for line in err.splitlines()), 1)

    def test_jargon_in_a_project_name_is_the_owners_own_word(self):
        extra = [('p_4d5e6f7a', 'Plugin Studio', 'A place to try things.', 0, None)]
        home = make_home(Path(self.tmp.name) / 'second', extra_projects=extra)
        blocks, _ = build(home, None)
        self.assertIn('Plugin Studio', json.dumps(tab(blocks, 'Portfolio')))
        self.assertNotIn('could not be drawn', json.dumps(blocks))

    def test_the_genui_checker_refusing_one_tab_isolates_that_tab(self):
        from cat_tracker import living_board
        blocks, _ = build(self.home, None)
        def checker(bs):
            tabs = bs[0]['tabs']
            return [f'0.tabs.{i}.children.0: nope' for i, t in enumerate(tabs)
                    if t['label'] == 'Recipe Archive' and 'could not be drawn' not in json.dumps(t)]
        fixed, left = living_board.isolate_bad_tabs(blocks, checker)
        self.assertEqual(left, [])
        self.assertIn('could not be drawn', json.dumps(tab(fixed, 'Recipe Archive')))
        self.assertEqual(json.dumps(tab(fixed, 'Greenhouse Build')), json.dumps(tab(blocks, 'Greenhouse Build')))

    def test_a_broken_source_add_on_is_skipped(self):
        from cat_tracker import sources
        class Broken(sources.ProjectSource):
            name = 'broken'
            def projects(self, ctx):
                raise RuntimeError('add-on down')
        ctx = sources.make_context({}, self.home, now=NOW)
        projects, notes, reads, problems = sources.gather([sources.HermesSource(), Broken()], ctx)
        self.assertEqual(len(projects), 3)
        self.assertEqual(problems[0][0], 'broken')


class GenuiTooNewForThisPython(unittest.TestCase):
    """hermes-genui 0.4.0 and dev use syntax only Python 3.12+ reads. On an older Python the board must say so plainly, not crash."""

    def test_a_syntax_error_in_genui_becomes_a_plain_message(self):
        import tempfile
        from pathlib import Path
        from cat_tracker import build_front_door as bf
        with tempfile.TemporaryDirectory() as d:
            core = Path(d) / 'genui' / 'core'
            core.mkdir(parents=True)
            (core / '__init__.py').write_text('')
            (core / 'store.py').write_text('STORE_DIR = "x"\n')
            (core / 'check.py').write_text("x = f'{a['b']}'\nthis is not python (")        # never parses
            with self.assertRaises(bf.Refused) as caught:
                bf.load_genui(Path(d) / 'genui')
            self.assertIn('could not be loaded by the Python that runs Hermes', str(caught.exception))
            self.assertIn('3.12 or newer', str(caught.exception))
            self.assertIn('Check the interpreter and the error', str(caught.exception))


if __name__ == '__main__':
    unittest.main()


class EmptyHermes(unittest.TestCase):
    """A brand-new Hermes (no projects, no jobs) must draw a friendly board, never a 'could not be drawn' notice."""

    def test_empty_board_says_something_friendly(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / 'home'
            (home / 'plugin-data' / 'chat-to-action-tracker').mkdir(parents=True)
            import build_samples
            build_samples.build_kanban(home / 'kanban.db', tasks=[])
            build_samples.build_projects(home / 'projects.db', projects=[])
            blocks, _ = build(home, Path(tmp) / 'refusals.json')
            text = json.dumps(tab(blocks, 'Portfolio'))
            self.assertNotIn('could not be drawn', text)
            self.assertIn('Your Kanban is ready, but it has no jobs yet.', text)
            portfolio = tab(blocks, 'Portfolio')['children']
            # one message: no zero cards or chart; only CAT's own switch strip (text, actions, button) comes with it
            self.assertEqual({b['type'] for b in portfolio}, {'text', 'callout', 'list'})
            self.assertNotIn('Waiting on you', text)
            self.assertIn('Hermes updates', [t['label'] for t in blocks[0]['tabs']])
