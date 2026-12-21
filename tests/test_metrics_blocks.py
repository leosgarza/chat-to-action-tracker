import unittest

import helpers
from cat_tracker import metrics_blocks as mb


class Words(unittest.TestCase):
    def test_plain_text_strips_identifiers(self):
        self.assertEqual(mb.plain_text('Fix it (t_1a2b3c4d5e) · p_9f8e7d6c now'), 'Fix it · now')
        self.assertEqual(mb.plain_text('t_1a2b3c4d5e'), '')

    def test_labels_never_show_an_id(self):
        rows = [{'project_id': 'p_1', 'name': None}, {'project_id': 'p_2', 'name': 'p_9f8e7d6c'}, {'project_id': 'p_3', 'name': 'Orchard'}]
        labels = mb.project_labels(rows, {})
        self.assertEqual(labels['p_3'], 'Orchard')
        self.assertEqual(sorted([labels['p_1'], labels['p_2']]), ['Unlabeled project 1', 'Unlabeled project 2'])

    def test_plan_lines(self):
        self.assertEqual(mb.plan_line({'state': 'current', 'step': 2, 'total': 4, 'percent': 25}), 'Step 2 of 4 · 25% done')
        self.assertEqual(mb.where_line({'state': 'missing'}), 'No plan yet')
        self.assertEqual(mb.plan_cell({'state': 'complete', 'total': 3}), 'All 3 steps done · 100%')
        self.assertEqual(mb.plan_cell({'state': 'unknown'}), 'unknown')

    def test_unknown_is_never_zero(self):
        self.assertEqual(mb.average_phrase({'finished': None}), 'unknown')
        self.assertEqual(mb.average_phrase({'finished': 0}), 'no finished jobs yet')
        self.assertEqual(mb.duration(30), 'under 1 min')
        self.assertEqual(mb.duration(3900), '1 h 5 min')

    def test_combine_jobs_is_unknown_when_any_part_is(self):
        self.assertIsNone(mb.combine_jobs([{'jobs': {'finished': 1, 'average_seconds': 60}}, {'jobs': {'finished': None}}])['finished'])
        c = mb.combine_jobs([{'jobs': {'finished': 1, 'average_seconds': 60}}, {'jobs': {'finished': 3, 'average_seconds': 120}}])
        self.assertEqual((c['finished'], c['average_seconds']), (4, 105))

    def test_path_list_words(self):
        steps = [{'n': 1, 'label': 'A', 'state': 'done'}, {'n': 2, 'label': 'B', 'state': 'doing'},
                 {'n': 3, 'label': 'C', 'state': 'next'}, {'n': 4, 'label': 'D', 'state': 'next'}]
        self.assertEqual([i['value'] for i in mb.path_list({'plan_steps': steps})['items']], ['Done', 'Now', 'Next', 'Later'])


if __name__ == '__main__':
    unittest.main()
