"""The whole board, drawn from the fictional sample data."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import helpers
from helpers import GENUI, NOW, ROOT, build, make_home, tab, texts, walk
from cat_tracker import build_front_door, safety

# GenUI block types that exist upstream and that the board may use
UPSTREAM_TYPES = {'heading', 'text', 'callout', 'kpis', 'chart', 'table', 'list', 'section', 'columns', 'grid', 'row',
                  'tabs', 'actions', 'button', 'badge', 'checklist', 'source'}
FORK_ONLY = {'pha' + 'ses', 'ta' + 'sks', 'car' + 'ds', 'res' + 'ult', 'sugge' + 'stions'}


class SampleBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name) / 'h'
        import build_samples
        build_samples.build_home(home)
        for name in ('config.json', 'notes.json', 'reads.json', 'updates-fixture.json'):
            (home / 'plugin-data' / 'chat-to-action-tracker' / name).write_text((ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker' / name).read_text())
        (home / 'plugin-data' / 'chat-to-action-tracker' / 'plans').mkdir(exist_ok=True)
        for p in (ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker/plans').glob('*.json'):
            (home / 'plugin-data' / 'chat-to-action-tracker' / 'plans' / p.name).write_text(p.read_text())
        cls.blocks, cls.err = build(home, None)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_tabs(self):
        self.assertEqual([t['label'] for t in self.blocks[0]['tabs']],
                         ['Portfolio', 'Greenhouse Build', 'Harbor Workshops', 'Recipe Archive', 'Hermes updates'])
        self.assertEqual([b['type'] for b in self.blocks], ['tabs'])      # the page title is the only heading

    def test_only_upstream_block_types(self):
        kinds = {n['type'] for n in walk(self.blocks) if isinstance(n.get('type'), str)}
        self.assertFalse(kinds & FORK_ONLY, kinds & FORK_ONLY)
        self.assertLessEqual(kinds, UPSTREAM_TYPES, kinds - UPSTREAM_TYPES)

    def test_needs_you_and_numbers(self):
        portfolio = tab(self.blocks, 'Portfolio')
        text = json.dumps(portfolio, ensure_ascii=False)
        self.assertIn('Waiting on you · 1', text)
        self.assertIn('Choose the pilot topic', text)
        self.assertNotIn('Pick the pilot workshop topic', text)       # the job asking the same thing is not a second item
        kpis = next(b for b in walk(portfolio) if b.get('type') == 'kpis')
        self.assertEqual({i['label']: i['value'] for i in kpis['items']},
                         {'Jobs finished': 5, 'Sent back for fixes': 1, 'Waiting on you': 1, 'Bots running': 2})
        harbor = json.dumps(tab(self.blocks, 'Harbor Workshops'))
        self.assertIn('What needs you', harbor)
        self.assertIn('Choose the pilot workshop topic', harbor)
        self.assertNotIn('Pick the pilot workshop topic', harbor)

    def test_the_chart_number_has_its_label(self):
        chart = next(b for b in walk(tab(self.blocks, 'Portfolio')) if b.get('title', '').startswith('Output vs rework'))
        self.assertEqual(chart['series'][0]['name'], 'Jobs finished')
        self.assertTrue(chart['series'][0].get('unit'))

    def test_routine_jobs_stay_out_of_work_in_motion(self):
        self.assertNotIn('nightly digest', json.dumps(tab(self.blocks, 'Portfolio')).lower())   # the job; the CAT switch strip says "Nightly"

    def test_hermes_updates_tile(self):
        tile = json.dumps(tab(self.blocks, 'Hermes updates'))
        self.assertIn('Update when your work is done', tile)
        self.assertIn('v1.3.0', tile)
        self.assertIn('Faster project switching', tile)

    def test_no_ids_or_machine_wording_reach_the_reader(self):
        for s in texts(self.blocks):
            self.assertFalse(safety.has_id(s), s)

    def test_nothing_was_replaced_in_the_clean_sample(self):
        self.assertEqual(self.err, '')

    def test_every_tab_fits_the_upstream_limits(self):
        tabs = self.blocks[0]['tabs']
        self.assertTrue(2 <= len(tabs) <= 6)
        self.assertTrue(all(len(t['label']) <= 30 for t in tabs))

    @unittest.skipUnless(GENUI, 'set HERMES_GENUI_PLUGIN to a hermes-genui folder to run its own checker')
    def test_genui_checker_accepts_the_board(self):
        store, check = build_front_door.load_genui(GENUI)
        self.assertEqual(list(check.check_blocks(self.blocks)), [])


class SubProjects(unittest.TestCase):
    def test_a_sub_project_rides_on_its_parent_tab(self):
        with tempfile.TemporaryDirectory() as tmp:
            extra = [('p_5e6f7a8b', 'Hall Decorations', 'Make the hall feel welcoming.', 0, 'p_1a2b3c4d')]
            tasks = [('t_f0000001', 'Hang the bunting', 'p_5e6f7a8b', 'done', None, 3 * 86400, 3 * 86400, 1 * 86400, None, None)]
            home = make_home(tmp, extra_tasks=tasks, extra_projects=extra)
            blocks, _ = build(home, None)
            labels = [t['label'] for t in blocks[0]['tabs']]
            self.assertNotIn('Hall Decorations', labels)
            self.assertIn('Hang the bunting', json.dumps(tab(blocks, 'Harbor Workshops')))


class Chat(unittest.TestCase):
    def test_conversation_only_keeps_routed_buttons_and_turns_the_rest_into_guidance(self):
        from cat_tracker import living_board
        blocks = [{'type': 'actions', 'items': [{'label': 'Open it', 'run': 'x', 'open': 'session', 'session': 's1'},
                                                {'label': 'Do a thing', 'run': 'y'},
                                                {'label': 'Project thing', 'run': 'z', 'project_id': 'p_1'}]}]
        out = living_board.conversation_only(blocks)
        self.assertEqual(out[0]['type'], 'actions')
        self.assertEqual(len(out[0]['items']), 2)
        self.assertEqual(out[1], {'type': 'text', 'text': 'Do a thing — ask Hermes in a chat.'})


@unittest.skipUnless(GENUI, 'set HERMES_GENUI_PLUGIN to a hermes-genui folder to run the store round-trip')
class Store(unittest.TestCase):
    def test_update_in_place_refuses_a_missing_board_and_updates_an_existing_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            blocks, _ = build(home, None)
            store, _ = build_front_door.load_genui(GENUI)
            root = home / store.STORE_DIR
            with self.assertRaises(build_front_door.Refused):
                build_front_door.write_board(blocks, 'deadbeef', home, GENUI, dry_run=False)
            board = store.save([{'type': 'text', 'text': 'old'}], root)
            self.assertEqual(build_front_door.write_board(blocks, board, home, GENUI, dry_run=True)['action'], 'would_update')
            self.assertEqual(build_front_door.write_board(blocks, board, home, GENUI, dry_run=False)['action'], 'updated-in-place')
            self.assertEqual(build_front_door.write_board(blocks, board, home, GENUI, dry_run=False)['action'], 'unchanged')


class Cli(unittest.TestCase):
    def test_module_runs_and_writes_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            out = Path(tmp) / 'board.json'
            r = subprocess.run([sys.executable, '-m', 'cat_tracker', '--hermes-home', str(home), '--now', str(NOW),
                                '--out', str(out), '--summary-only', '--updates-fixture',
                                str(ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker/updates-fixture.json')],
                               cwd=ROOT, capture_output=True, text=True, env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(out.read_text())[0]['type'], 'tabs')
            self.assertEqual(json.loads(r.stdout)['top_level_blocks'], 1)

    def test_missing_kanban_draws_the_no_kanban_message_and_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, '-m', 'cat_tracker', '--hermes-home', tmp],
                               cwd=ROOT, capture_output=True, text=True, env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('hermes kanban init', r.stdout)
            self.assertFalse((Path(tmp) / 'kanban.db').exists() or (Path(tmp) / 'projects.db').exists())   # no database is created

    def test_unreadable_kanban_is_still_a_clean_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'kanban.db').write_bytes(b'this is not a database' * 50)
            r = subprocess.run([sys.executable, '-m', 'cat_tracker', '--hermes-home', tmp, '--summary-only'],
                               cwd=ROOT, capture_output=True, text=True, env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'})
            self.assertEqual(r.returncode, 2)
            self.assertIn('REFUSED', r.stderr)

    def test_hermes_home_comes_from_the_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            r = subprocess.run([sys.executable, '-m', 'cat_tracker', '--summary-only', '--now', str(NOW)], cwd=ROOT,
                               capture_output=True, text=True,
                               env={'PATH': '/usr/bin:/bin', 'HERMES_HOME': str(home), 'PYTHONDONTWRITEBYTECODE': '1'})
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('Portfolio', r.stdout)


class ShippedSamples(unittest.TestCase):
    def test_the_shipped_sample_workspace_uses_product_defaults(self):
        ws = json.loads((ROOT / 'samples/workspace.json').read_text())
        settings = ws.get('settings', {})
        self.assertEqual((settings.get('by_hand'), settings.get('live_listener'), settings.get('nightly_sweep')),
                         (True, False, False))
        self.assertNotIn('sample-model', json.dumps(ws))

    def test_a_built_sample_home_starts_on_defaults(self):
        import build_samples
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / 'h'
            build_samples.build_home(home)
            settings = json.loads((home / 'plugin-data/chat-to-action-tracker/settings.json').read_text())
            self.assertEqual((settings['by_hand'], settings['live_listener'], settings['nightly_sweep']), (True, False, False))

    def test_the_illustration_flag_turns_live_and_nightly_on_for_a_shot_only(self):
        import build_samples
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / 'h'
            build_samples.build_home(home, illustration_switches_on=True)
            settings = json.loads((home / 'plugin-data/chat-to-action-tracker/settings.json').read_text())
            self.assertEqual((settings['by_hand'], settings['live_listener'], settings['nightly_sweep']), (True, True, True))


if __name__ == '__main__':
    unittest.main()
