import json
import tempfile
import unittest
from pathlib import Path

import helpers
from helpers import NOW, make_home
from cat_tracker import sources, story_numbers

HARBOR, GREEN, RECIPES = 'p_1a2b3c4d', 'p_2b3c4d5e', 'p_3c4d5e6f'


class Numbers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = make_home(self.tmp.name)
        ctx = sources.make_context({}, self.home, now=NOW)
        self.projects = sources.HermesSource().projects(ctx)

    def collect(self, **kw):
        return story_numbers.collect(self.home / 'kanban.db', self.projects, NOW, **kw)

    def test_weeks_and_projects(self):
        n = self.collect()
        self.assertEqual(len(n['weeks']), 8)
        self.assertEqual(n['weeks'][-1]['finished'], 5)
        self.assertEqual(n['weeks'][-1]['sent_back'], 1)
        by = {p['project_id']: p for p in n['projects']}
        self.assertEqual(by[HARBOR]['finished_7d'], 2)
        self.assertEqual(by[GREEN]['finished_30d'], 3)
        self.assertEqual(by[GREEN]['sent_back_30d'], 2)
        self.assertEqual(by[RECIPES]['finished_7d'], 0)
        self.assertEqual(by[RECIPES]['status'], 'active')
        self.assertEqual(n['unlinked']['finished_7d'], 1)

    def test_average_job_time_is_measured_from_runs(self):
        by = {p['project_id']: p for p in self.collect()['projects']}
        jobs = by[HARBOR]['metrics']['jobs']
        self.assertEqual(jobs['finished'], 3)
        self.assertAlmostEqual(jobs['average_seconds'], ((41 + 9) + (25 + 6) + 33) * 60 / 3)   # work plus review, per job
        self.assertIsNone(by[RECIPES]['metrics']['jobs']['average_seconds'])   # unknown, not zero

    def test_plan_progress_from_an_optional_plan_folder(self):
        plans = Path(self.tmp.name) / 'plans'
        plans.mkdir()
        (plans / f'{GREEN}.json').write_text(json.dumps({'steps': [
            {'name': 'Draw the plans', 'card_ids': ['t_b0000003']}, {'name': 'Order the kit', 'card_ids': ['t_b0000001']},
            {'name': 'Raise the frame', 'card_ids': ['t_b0000004']}]}))
        by = {p['project_id']: p for p in self.collect(plans_dir=plans)['projects']}
        plan = by[GREEN]['metrics']['plan']
        self.assertEqual((plan['state'], plan['step'], plan['total'], plan['percent']), ('current', 3, 3, 67))
        self.assertEqual([s['state'] for s in by[GREEN]['metrics']['plan_steps']], ['done', 'done', 'doing'])
        self.assertEqual(by[HARBOR]['metrics']['plan'], {'state': 'missing'})

    def test_unreadable_kanban_is_reported_not_guessed(self):
        n = story_numbers.collect(self.home / 'nothing.db', self.projects, NOW)
        self.assertEqual(n['error']['source'], 'kanban')
        self.assertIsNone(n['projects'])


if __name__ == '__main__':
    unittest.main()
