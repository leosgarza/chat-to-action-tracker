import json
import unittest

import helpers
from helpers import NOW
from cat_tracker import pm_board, safety

P = {'project_id': 'p_1', 'name': 'Harbor Workshops', 'status': 'active', 'last_moved': NOW - 86400, 'steps': []}


def facts(tasks=(), projects=(P,), **kw):
    safety.use_log(safety.RefusalLog())
    return dict({'now': NOW, 'projects': [dict(p) for p in projects], 'tasks': [dict(t) for t in tasks],
                 'names': {p['project_id']: p['name'] for p in projects}, 'notes': {}, 'stats': {}}, **kw)


def task(tid, status, **kw):
    return dict({'id': tid, 'title': 'Print the sign-in sheets', 'status': status, 'project_id': 'p_1',
                 'created_at': NOW - 1000, 'started_at': NOW - 4000}, **kw)


class Face(unittest.TestCase):
    def test_empty_board_reads_calmly(self):
        face = pm_board.build(facts(projects=()))
        self.assertEqual(face['computed']['waiting'], 0)
        self.assertIn('Nothing waits on you.', face['blocks'][0]['text'])
        self.assertEqual(pm_board.validate(face['blocks'], {}), [])

    def test_verdict_matches_the_rows(self):
        blocked = task('t_aaaaaaaa1', 'blocked', block_kind='needs_input', payload=json.dumps({'reason': 'Which colour should it be?'}))
        face = pm_board.build(facts(tasks=[blocked, task('t_bbbbbbbb1', 'running')]))
        self.assertEqual((face['computed']['waiting'], face['computed']['running']), (1, 1))
        self.assertTrue(face['blocks'][0]['text'].startswith('Something waits on you'))
        self.assertEqual(pm_board.validate(face['blocks'], {}), [])

    def test_validate_catches_a_wrong_verdict(self):
        face = pm_board.build(facts())
        wrong = [dict(face['blocks'][0], text='Something waits on you — see the first list.'), *face['blocks'][1:]]
        self.assertTrue(any('list is empty' in p for p in pm_board.validate(wrong, {})))

    def test_a_blocked_reason_with_machine_wording_becomes_the_fallback(self):
        bad = task('t_cccccccc1', 'blocked', block_kind='needs_input',
                   payload=json.dumps({'reason': 'Wait until t_9f8e7d6c5b4a for the api schema.'}))
        face = pm_board.build(facts(tasks=[bad]))
        text = json.dumps(face['blocks'])
        self.assertIn(safety.FALLBACK_LINE, text)
        self.assertNotIn('t_9f8e7d6c5b4a', text)
        self.assertFalse(face['repaired'])        # fixed at the source, nothing left for the final check to repair

    def test_a_plain_reason_is_kept(self):
        ok = task('t_dddddddd1', 'blocked', block_kind='capability', payload=json.dumps({'reason': 'Needs a scanner we do not have.'}))
        text = json.dumps(pm_board.build(facts(tasks=[ok]))['blocks'])
        self.assertIn('Needs a scanner we do not have.', text)

    def test_a_quantity_in_a_job_title_survives_to_the_board(self):
        # Regression: the plain title used to drop numbers, so "Print 200 guides" showed as "Print guides".
        j = task('t_200000001', 'blocked', title='Print 200 guides for the pilot', block_kind='needs_input',
                 payload=json.dumps({'reason': 'Which paper size?'}))
        text = json.dumps(pm_board.build(facts(tasks=[j]))['blocks'], ensure_ascii=False)
        self.assertIn('Print 200 guides', text)
        self.assertNotIn('Print guides', text)

    def test_a_six_digit_quantity_survives_to_the_board(self):
        # The hex-id filter used to match six-digit pure decimals ("100000" is not an id).
        j = task('t_300000001', 'blocked', title='Print 100000 guides for the pilot', block_kind='needs_input',
                 payload=json.dumps({'reason': 'Which paper size?'}))
        text = json.dumps(pm_board.build(facts(tasks=[j]))['blocks'], ensure_ascii=False)
        self.assertIn('Print 100000 guides', text)
        self.assertNotIn('Print guides', text)

    def test_a_quantity_before_a_colon_survives_to_the_board(self):
        # The old generic prefix strip discarded everything before the first colon.
        j = task('t_400000001', 'blocked', title='Print 200 guides: send to Dana', block_kind='needs_input',
                 payload=json.dumps({'reason': 'Which paper size?'}))
        text = json.dumps(pm_board.build(facts(tasks=[j]))['blocks'], ensure_ascii=False)
        self.assertIn('Print 200 guides: send to Dana', text)
        self.assertIn('send to Dana', text)

    def test_a_nine_digit_quantity_survives_to_the_board(self):
        # The id filter used to treat any long pure decimal as an id; "123456789" is a quantity, not an id.
        j = task('t_500000001', 'blocked', title='Print 123456789 guides for the pilot', block_kind='needs_input',
                 payload=json.dumps({'reason': 'Which paper size?'}))
        text = json.dumps(pm_board.build(facts(tasks=[j]))['blocks'], ensure_ascii=False)
        self.assertIn('Print 123456789 guides', text)
        self.assertNotIn('Print guides', text)

    def test_id_like_tokens_are_still_dropped_from_a_plain_title(self):
        j = task('t_200000002', 'blocked', title='Fix a0000001 today', block_kind='needs_input',
                 payload=json.dumps({'reason': 'Need the link.'}))
        text = json.dumps(pm_board.build(facts(tasks=[j]))['blocks'], ensure_ascii=False)
        self.assertIn('Fix today', text)
        self.assertNotIn('a0000001', text)

    def test_closed_projects_never_appear(self):
        gone = dict(P, project_id='p_2', name='Finished Thing', status='done')
        text = json.dumps(pm_board.build(facts(projects=(P, gone)))['blocks'])
        self.assertNotIn('Finished Thing', text)

    def test_owner_decision_step_becomes_a_waiting_row(self):
        p = dict(P, steps=[{'n': 1, 'label': 'Choose the venue (your call)', 'state': 'doing'}])
        face = pm_board.build(facts(projects=(p,)))
        self.assertEqual(face['computed']['waiting'], 1)
        self.assertIn('Choose the venue', json.dumps(face['blocks']))

    def test_clip_never_splits_a_character(self):
        s = pm_board.clip('a' + '\U0001F600' * 30, 10)
        self.assertLessEqual(pm_board.U16(s), 10)
        s.encode('utf-16-le').decode('utf-16-le')


class FindingsFixed(unittest.TestCase):
    def test_a_big_portfolio_stays_inside_the_upstream_table_limit(self):
        many = [dict(P, project_id=f'p_{i:04d}x', name=f'Project number {i}') for i in range(45)]
        face = pm_board.build(facts(projects=many))
        table = next(n for b in face['blocks'] for n in pm_board._deep(b) if n.get('type') == 'table')
        self.assertEqual(len(table['rows']), 30)
        self.assertEqual(table['caption'], 'Projects · 30')
        self.assertFalse(face['repaired'], face['problems'])


    def test_many_jobs_finished_today_do_not_break_the_counts(self):
        # regression: a sixth finished job today adds a "N more finished today" row; the list title counts it
        done = [dict(task(f't_done{i:04d}', 'done'), completed_at=NOW - 600 - i) for i in range(6)]
        stats = {'done_today': [(t['id'], t['title'], 'p_1', t['completed_at']) for t in done]}
        face = pm_board.build(facts(stats=stats))
        self.assertFalse(face['repaired'], face['problems'])
        self.assertIn('Work in motion · 5', json.dumps(face['blocks'], ensure_ascii=False))

    def test_a_job_titled_like_a_placeholder_cannot_unbalance_the_counts(self):
        sneaky = task('t_eeeeeeee1', 'running', title='Ask Hermes about nothing waits on you right now.')
        face = pm_board.build(facts(tasks=[sneaky]))
        self.assertFalse(face['repaired'], face['problems'])


    def test_review_stats_read_the_sent_back_runs(self):
        # regression: the factory strip query once selected the wrong column name and silently returned nothing
        import tempfile
        from helpers import make_home
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            stats = pm_board.run_stats(home / 'kanban.db', NOW)
            self.assertEqual(stats['rework']['sent'], 1)
            self.assertEqual(stats['rework']['runs'], 5)
            self.assertEqual(sorted(stats['finished'], key=str), [None, 'p_1a2b3c4d', 'p_2b3c4d5e'])


class OneAskNotTwo(unittest.TestCase):
    """A plan step that is the owner's call and a stopped job asking the same thing show as ONE item."""
    STEP = [{'n': 1, 'label': 'Choose the pilot topic (your call)', 'state': 'doing'}]

    def blocked(self, tid='t_ffffffff1', title='Pick the pilot workshop topic', project='p_1'):
        return task(tid, 'blocked', title=title, project_id=project, block_kind='needs_input',
                    payload=json.dumps({'reason': 'Two topics tie. Which one?'}))

    def rows(self, face):
        waiting = next(n for b in face['blocks'] for n in pm_board._deep(b) if str(n.get('title', '')).startswith('Waiting on you'))
        return waiting['items']

    def test_same_project_same_decision_is_one_row_and_the_job_becomes_its_detail(self):
        face = pm_board.build(facts(projects=(dict(P, steps=self.STEP),), tasks=[self.blocked()]))
        items = self.rows(face)
        self.assertEqual(len(items), 1)
        self.assertEqual(face['computed']['waiting'], 1)
        self.assertIn('Choose the pilot topic', items[0]['title'])          # the plan step's wording is kept
        self.assertNotIn('Pick the pilot', json.dumps(face['blocks']))
        self.assertIn('Two topics tie. Which one?', json.dumps(items[0]['details']))
        self.assertFalse(face['repaired'], face['problems'])

    def test_a_job_the_step_lists_merges_even_when_the_words_differ(self):
        p = dict(P, steps=self.STEP)
        face = pm_board.build(facts(projects=(p,), tasks=[self.blocked(title='Which one wins')],
                                    plans={'p_1': [{'name': 'Choose the pilot topic (your call)', 'card_ids': ['t_ffffffff1']}]}))
        self.assertEqual(len(self.rows(face)), 1)

    def test_never_merges_across_projects(self):
        other = dict(P, project_id='p_2', name='Other Project')
        face = pm_board.build(facts(projects=(dict(P, steps=self.STEP), other),
                                    tasks=[self.blocked(project='p_2')]))
        self.assertEqual(len(self.rows(face)), 2)

    def test_a_different_question_in_the_same_project_stays_separate(self):
        face = pm_board.build(facts(projects=(dict(P, steps=self.STEP),),
                                    tasks=[self.blocked(title='Approve the printing budget')]))
        self.assertEqual(len(self.rows(face)), 2)

    def test_same_decision_is_conservative(self):
        self.assertTrue(pm_board.same_decision('Choose the pilot topic', 'Pick the pilot workshop topic'))
        self.assertFalse(pm_board.same_decision('Choose the venue', 'Choose the caterer'))
        self.assertFalse(pm_board.same_decision('Choose the pilot topic', 'Pilot the new menu'))


if __name__ == '__main__':
    unittest.main()
