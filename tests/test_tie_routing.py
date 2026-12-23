"""No button opens a blank chat: every tap is tied to its own project (p_… id) or stays plain text.

All ids are fictional (the sample projects and the made-up ones below)."""
import json
import sqlite3
from contextlib import closing
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import helpers
from helpers import NOW, ROOT, build, make_home, tab, walk
import build_samples
from cat_tracker import build_front_door, living_board, pm_board, safety
from cat_tracker.detail_safety import PROJECT_TIE, is_project_tie, sanitize_detail

PRIVATE_RECORD_ID = 'P' + 'J-' + '20260101-001'     # Mission Control's private record id shape, built so the repo never holds one
OWN_ID = 'p_1a2b3c4d'
KNOWN = {p[0] for p in build_samples.PROJECTS}
CHILD = 'p_5e6f7a8b'


def taps(blocks):
    return [n for n in walk(blocks) if any(k in n for k in ('run', 'draft', 'open'))]


class DetailTie(unittest.TestCase):
    def test_a_run_tied_to_a_project_is_kept_with_its_tie(self):
        d = sanitize_detail('Tidy the notes', 'Harbor', 'Ask about the finished job: Tidy the notes', project_id=OWN_ID)
        self.assertEqual(d['project_id'], OWN_ID)
        self.assertIn('Ask about the finished job', d['run'])

    def test_a_run_without_a_valid_tie_is_dropped_and_the_words_stay(self):
        for bad in (None, '', 'p_', 'p_1', 'x1', PRIVATE_RECORD_ID, 'p_1a2b3c4d extra', 'P_1a2b3c4d', ['p_1a2b3c4d'], 42):
            d = sanitize_detail('Tidy the notes', 'Harbor', 'Ask about it', project_id=bad)
            self.assertEqual(d, {'label': 'Tidy the notes', 'note': 'Harbor'}, bad)
        self.assertEqual(sanitize_detail('Tidy the notes', 'Harbor', 'Ask about it'), {'label': 'Tidy the notes', 'note': 'Harbor'})

    def test_no_run_means_no_tie_is_added(self):
        self.assertEqual(sanitize_detail('Just words', None, project_id=OWN_ID), {'label': 'Just words', 'note': ''})

    def test_a_tied_run_still_gets_the_safe_text_rules(self):
        d = sanitize_detail('x', None, '/delete @file:secret', project_id=OWN_ID)
        self.assertNotIn('@', d['run'])
        self.assertTrue(d['run'].startswith('Ask about'))

    def test_the_tie_shape_is_a_cat_project_id_only(self):
        self.assertTrue(is_project_tie('p_1a2b3c4d'))
        self.assertFalse(is_project_tie(PRIVATE_RECORD_ID))
        self.assertFalse(PROJECT_TIE.pattern.startswith('^PJ'))


class RouteProblems(unittest.TestCase):
    def test_a_bare_button_is_refused(self):
        self.assertEqual(pm_board.route_problems([{'type': 'actions', 'items': [{'label': 'Go', 'run': 'hello'}]}]),
                         ['run has no project tie: “Go”'])
        self.assertTrue(pm_board.route_problems([{'label': 'Chat', 'open': 'home'}]))
        self.assertTrue(pm_board.route_problems([{'label': 'Chat', 'open': 'new', 'project_id': PRIVATE_RECORD_ID}]))
        self.assertTrue(pm_board.route_problems([{'label': 'Chat', 'open': 'session'}]))
        self.assertTrue(pm_board.route_problems([{'label': 'Draft', 'draft': {}}]))

    def test_tied_buttons_pass(self):
        ok = [{'label': 'Go', 'run': 'hello', 'project_id': OWN_ID}, {'label': 'Chat', 'open': 'home', 'project_id': OWN_ID},
              {'label': 'Old', 'open': 'session', 'session': 's1'}, {'label': 'Draft', 'draft': {'text': '/cat live on'}},
              {'label': 'Filed', 'draft': {'text': 'x', 'project': OWN_ID}}]
        self.assertEqual(pm_board.route_problems(ok), [])

    def test_a_pop_out_run_inside_details_is_checked_too(self):
        row = {'type': 'kpis', 'items': [{'label': 'n', 'value': 1, 'details': [{'label': 'a', 'run': 'ask'}]}]}
        self.assertTrue(pm_board.route_problems([row]))

    def test_validate_refuses_a_bare_button_on_the_face(self):
        problems = pm_board.validate([{'type': 'actions', 'items': [{'label': 'Go', 'run': 'hello'}]}], {})
        self.assertTrue(any('no project tie' in p for p in problems), problems)

    def test_drop_bare_actions_keeps_the_words_and_the_tied_buttons(self):
        blocks = [{'type': 'section', 'title': 's', 'children': [
            {'type': 'actions', 'items': [{'label': 'Bare', 'run': 'x'}, {'label': 'Tied', 'run': 'y', 'project_id': OWN_ID}]},
            {'type': 'actions', 'items': [{'label': 'Also bare', 'open': 'home'}]},
            {'type': 'kpis', 'items': [{'label': 'n', 'value': 1, 'details': [{'label': 'a', 'note': 'b', 'run': 'ask'}]}]}]}]
        out = living_board.drop_bare_actions(blocks)
        self.assertEqual(pm_board.route_problems(out), [])
        kids = out[0]['children']
        self.assertEqual(kids[0]['items'], [{'label': 'Tied', 'run': 'y', 'project_id': OWN_ID}])
        self.assertIn({'type': 'text', 'text': 'Bare'}, kids)
        self.assertIn({'type': 'text', 'text': 'Also bare'}, kids)
        self.assertEqual(kids[-1]['items'][0]['details'], [{'label': 'a', 'note': 'b'}])


class SampleSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name) / 'h'
        import build_samples as bs
        bs.build_home(home)
        for name in ('config.json', 'notes.json', 'reads.json', 'updates-fixture.json'):
            (home / 'plugin-data' / 'chat-to-action-tracker' / name).write_text(
                (ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker' / name).read_text())
        (home / 'plugin-data' / 'chat-to-action-tracker' / 'plans').mkdir(exist_ok=True)
        for p in (ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker/plans').glob('*.json'):
            (home / 'plugin-data' / 'chat-to-action-tracker' / 'plans' / p.name).write_text(p.read_text())
        cls.blocks, _ = build(home, None)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_zero_untied_destinations_on_the_sample_board(self):
        self.assertEqual(pm_board.route_problems(self.blocks), [])
        self.assertEqual([n.get('label') for n in taps(self.blocks) if living_board._bare(n)], [])

    def test_every_run_names_one_known_sample_project(self):
        runs = [n for n in walk(self.blocks) if 'run' in n]
        self.assertTrue(runs)           # the sweep is not vacuous
        for n in runs:
            self.assertIn(n.get('project_id'), KNOWN, n)

    def test_finished_job_pop_outs_are_tied_to_their_own_job(self):
        owner = {t[1]: t[2] for t in build_samples.TASKS}
        seen = 0
        for n in walk(self.blocks):
            for d in n.get('details') or []:
                if isinstance(d, dict) and d.get('run', '').startswith('Ask about the finished job: '):
                    title = d['run'].split(': ', 1)[1]
                    self.assertEqual(d['project_id'], owner[title], d)
                    seen += 1
        self.assertGreater(seen, 0)

    def test_the_sample_board_adds_no_private_id_shape(self):
        self.assertNotIn(PRIVATE_RECORD_ID[:3], json.dumps(self.blocks))


class MergedAndOddRows(unittest.TestCase):
    def _board(self, tasks, projects=()):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = make_home(tmp.name, extra_tasks=tasks, extra_projects=projects)
        return build(home, None)[0]

    def test_a_merged_tab_ties_each_job_to_its_own_project_never_the_lead(self):
        child = [(CHILD, 'Hall Decorations', 'Make the hall feel welcoming.', 0, OWN_ID)]
        tasks = [('t_f0000001', 'Hang the bunting', CHILD, 'done', None, 3 * 86400, 3 * 86400, 1 * 86400, None, None),
                 ('t_f0000002', 'Pick the bunting colours', CHILD, 'blocked', 'needs_input', 2 * 86400, 1 * 86400, None, None,
                  'Which colours?')]
        blocks = self._board(tasks, child)
        harbor = tab(blocks, 'Harbor Workshops')
        self.assertEqual(pm_board.route_problems(harbor['children']), [])
        runs = [n for n in walk(harbor) if 'run' in n]
        bunting = [n for n in runs if 'bunting' in n['run'].lower()]
        self.assertEqual(len(bunting), 2)
        self.assertEqual({n['project_id'] for n in bunting}, {CHILD})
        lead_runs = [n for n in runs if 'bunting' not in n['run'].lower()]
        self.assertTrue(all(n['project_id'] == OWN_ID for n in lead_runs))

    def test_a_merged_tab_has_no_stock_buttons_that_guess_a_project(self):
        child = [(CHILD, 'Hall Decorations', 'Make the hall feel welcoming.', 0, OWN_ID)]
        merged = tab(self._board((), child), 'Harbor Workshops')
        labels = [i['label'] for n in walk(merged) if n.get('type') == 'actions' for i in n['items']]
        self.assertNotIn("What's next?", labels)
        self.assertNotIn('Go deeper', labels)
        alone = tab(self._board(()), 'Harbor Workshops')
        labels = [i['label'] for n in walk(alone) if n.get('type') == 'actions' for i in n['items']]
        self.assertIn("What's next?", labels)

    def test_a_job_whose_project_id_is_not_a_cat_id_gets_words_not_a_button(self):
        tasks = [('t_f0000003', 'Fix the old thing', 'legacy-7', 'done', None, 3 * 86400, 3 * 86400, 1 * 86400, None, None),
                 ('t_f0000004', 'Decide about the old thing', 'legacy-7', 'blocked', 'needs_input', 2 * 86400, 1 * 86400,
                  None, None, 'Which?')]
        blocks = self._board(tasks)
        self.assertEqual(pm_board.route_problems(blocks), [])
        for n in walk(blocks):
            if 'run' in n:
                self.assertTrue(is_project_tie(n.get('project_id')), n)


class Hygiene(unittest.TestCase):
    def test_the_review_notes_file_is_ignored(self):
        out = subprocess.run(['git', 'check-ignore', 'CAT-REVIEW-2026-12-17.md'], cwd=ROOT, capture_output=True, text=True)
        if out.returncode == 128:
            self.skipTest('not a git checkout')
        self.assertEqual(out.returncode, 0, 'CAT-REVIEW-2026-12-17.md must be in .gitignore')
        self.assertIn('CAT-REVIEW-2026-12-17.md', (ROOT / '.gitignore').read_text())


if __name__ == '__main__':
    unittest.main()


def general_chat_taps(blocks):
    """What public hermes-genui 0.4.0 would turn into a general chat. Its reader keeps only a button's label and
    message and drops project_id, so any run, session-less draft or home/new open lands in a general chat."""
    out = []
    for n in walk(blocks):
        if 'run' in n or n.get('open') in ('home', 'new') or (isinstance(n.get('draft'), dict) and not n['draft'].get('session')):
            out.append(n.get('label') or n)
    return out


class FailClosedOutsideAChat(unittest.TestCase):
    """Out-of-chat board + a renderer that cannot carry project ties (public 0.4.0): words, never buttons."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.tmp.name) / 'h'
        import build_samples as bs
        bs.build_home(cls.home)
        with closing(sqlite3.connect(cls.home / 'kanban.db')) as db:      # this check is about the sidebar's drafts without a result-file control
            db.execute('DELETE FROM task_attachments')
            db.commit()
        src = ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker'
        dst = cls.home / 'plugin-data' / 'chat-to-action-tracker'
        for name in ('config.json', 'notes.json', 'reads.json', 'updates-fixture.json'):
            (dst / name).write_text((src / name).read_text())
        (dst / 'plans').mkdir(exist_ok=True)
        for p in (src / 'plans').glob('*.json'):
            (dst / 'plans' / p.name).write_text(p.read_text())
        cls.plain, _ = build(cls.home, None, ties_ok=False, in_chat=False)
        cls.tied, _ = build(cls.home, None, ties_ok=True, in_chat=False)      # capability present, still the sidebar

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_capability_defaults_to_no(self):
        empty = tempfile.TemporaryDirectory()
        self.addCleanup(empty.cleanup)
        self.assertFalse(living_board.renderer_honours_ties(empty.name))              # no declaration
        (Path(empty.name) / 'capabilities.json').write_text('{"version": "0.4.0"}')
        self.assertFalse(living_board.renderer_honours_ties(empty.name))              # a version is not a capability
        (Path(empty.name) / 'capabilities.json').write_text('not json')
        self.assertFalse(living_board.renderer_honours_ties(empty.name))
        (Path(empty.name) / 'capabilities.json').write_text('{"action_project_tie": "yes"}')
        self.assertFalse(living_board.renderer_honours_ties(empty.name))
        (Path(empty.name) / 'capabilities.json').write_text('{"action_project_tie": true}')
        self.assertTrue(living_board.renderer_honours_ties(empty.name))

    def test_the_default_board_has_no_tap_that_could_open_a_general_chat(self):
        self.assertTrue(general_chat_taps(self.tied))        # the check is not vacuous
        self.assertEqual(general_chat_taps(self.plain), [])

    def test_normal_actions_and_finished_job_pop_outs_keep_their_words(self):
        for label in ('Go deeper', "What's next?"):
            self.assertIn(label, json.dumps(self.tied))
            self.assertIn(label + living_board.UNHONOURED_NOTE, json.dumps(self.plain, ensure_ascii=False))
        pops = [d for n in walk(self.tied) for d in n.get('details') or [] if isinstance(d, dict) and d.get('run', '').startswith('Ask about the finished job')]
        self.assertTrue(pops)
        for d in pops:
            twins = [x for n in walk(self.plain) for x in n.get('details') or [] if isinstance(x, dict) and x.get('label') == d['label'] and x.get('note') == d.get('note')]
            self.assertTrue(twins)
            self.assertTrue(all('run' not in x and 'project_id' not in x for x in twins))

    def test_the_tied_board_keeps_tied_buttons_when_the_capability_is_there(self):
        self.assertEqual(pm_board.route_problems(self.tied, out_of_chat=True), [])
        self.assertTrue([n for n in walk(self.tied) if 'run' in n])

    def test_untied_drafts_stay_plain_in_both_capability_states(self):
        for board in (self.plain, self.tied):
            drafts = [n for n in walk(board) if isinstance(n.get('draft'), dict) and not n['draft'].get('session') and not n['draft'].get('project')]
            self.assertEqual(drafts, [])
            self.assertEqual(pm_board.route_problems(board, out_of_chat=True), [])

    def test_the_sweep_exposes_untied_sidebar_drafts(self):
        raw = [{'type': 'list', 'items': [{'title': 'Live: turn on', 'draft': {'text': '/cat live on'}}]}]
        self.assertEqual(pm_board.route_problems(raw), [])                       # fine inside a chat
        self.assertTrue(pm_board.route_problems(raw, out_of_chat=True))          # a sidebar problem

    def test_disabled_switch_and_choice_rows_say_what_to_do_not_tap(self):
        for board in (self.plain, self.tied):
            text = json.dumps(board, ensure_ascii=False)
            for dead in ('puts /cat', 'you press Enter', 'tap to keep'):
                self.assertNotIn(dead, text)
            rows = [n for n in walk(board) if str(n.get('title', '')).startswith(('Live', 'Nightly', 'By hand'))]
            self.assertTrue(rows)
            for r in rows:
                self.assertEqual(r.get('subtitle'), 'type /cat status to change')

    def test_pending_choices_keep_and_skip_become_instructions(self):
        blocks = [{'type': 'list', 'items': [
            {'title': 'Idea X', 'subtitle': 'idea · overnight · tap to keep', 'draft': {'text': '/cat keep a1b2'}},
            {'title': 'Skip: Idea X', 'subtitle': 'never offered again', 'draft': {'text': '/cat skip a1b2'}}]}]
        for ties in (False, True):
            out = living_board.drop_bare_actions(blocks, ties, in_chat=False)
            rows = out[0]['items']
            self.assertTrue(all('draft' not in r for r in rows))
            for r in rows:
                self.assertEqual(r['subtitle'], 'needs your choice \u00b7 type /cat status')
            self.assertNotIn('a1b2', json.dumps(out))
            self.assertNotIn('tap to keep', json.dumps(out))
        kept = living_board.drop_bare_actions(blocks, True, in_chat=True)           # inside a chat they stay
        self.assertTrue(all('draft' in r for r in kept[0]['items']))

    def test_existing_chat_buttons_survive(self):
        blocks = [{'type': 'actions', 'items': [{'label': 'Back to chat', 'open': 'session', 'session': 's1'},
                                                {'label': 'Ask', 'run': 'hi', 'project_id': OWN_ID}]}]
        out = living_board.drop_bare_actions(blocks, False)
        self.assertEqual(out[0]['items'], [{'label': 'Back to chat', 'open': 'session', 'session': 's1'}])
        self.assertIn({'type': 'text', 'text': 'Ask' + living_board.UNHONOURED_NOTE}, out)

    def test_the_board_for_a_chat_still_gets_its_tied_buttons(self):
        chat = living_board.conversation_only(self.tied)
        self.assertTrue([n for n in walk(chat) if n.get('open') == 'home' and is_project_tie(n.get('project_id'))])

    def test_build_for_home_asks_the_installed_tool(self):
        calls = []
        real = living_board.renderer_honours_ties
        living_board.renderer_honours_ties = lambda root=None: calls.append(root) or False
        try:
            state = self.home / 'plugin-data' / 'chat-to-action-tracker'
            cfg = build_front_door.load_config(state / 'config.json', state / 'projects.json')
            ctx = build_front_door.sources.make_context(cfg, self.home, now=NOW)
            blocks, _ = build_front_door.build_board(cfg, ctx, NOW)
        finally:
            living_board.renderer_honours_ties = real
        self.assertEqual(len(calls), 1)
        self.assertEqual(general_chat_taps(blocks), [])


def renderer_subtitle_limit():
    """The row-subtitle limit of the installed drawing tool, read from its source (firstWords(..., N) on the
    subtitle line); the documented public 0.4.0 value when no copy is installed."""
    for root in (os.environ.get('HERMES_GENUI_PLUGIN'), str(Path.home() / '.hermes/plugins/hermes-genui')):
        f = Path(root or '/nonexistent') / 'web/src/blocks/list/read.ts'
        if f.is_file():
            m = re.search(r'subtitle:\s*firstWords\(\[[^\]]*\],\s*(\d+)\)', f.read_text(encoding='utf-8'))
            if m:
                return int(m.group(1))
    return 160


class FixedGuidanceSentences(unittest.TestCase):
    """The fallback is a short fixed sentence: no command, no id, nothing copied from a hidden field, no cut."""

    LONG = 'Greenhouse ' + 'Project and Coordination ' * 9
    JOB = 't_12345678'

    def rows(self, tied=False):
        extra = {'project_id': OWN_ID} if tied else {}
        blocks = [{'type': 'list', 'items': [
            dict(title='Tidy the notes', subtitle='result attached',
                 draft={'text': f'Open the result of the finished job \u201cTidy the notes\u201d (job {self.JOB}) for me'}, **extra),
            dict(title='Idea X', subtitle='needs your choice', draft={'text': '/cat add a1b2 ' + self.LONG}),
            dict(title='Idea Y', subtitle='x', draft={'text': '/cat keep a1b2'}),
            dict(title='Live: turn on', subtitle='x', draft={'text': '/cat live on'}),
            dict(title='Other', subtitle='x', draft={'text': 'hello there'})]}]
        return living_board.drop_bare_actions(blocks, False, in_chat=False)[0]['items']

    def test_sentences_are_fixed_and_hold_no_hidden_text(self):
        got = [r['subtitle'] for r in self.rows()]
        self.assertEqual(got, ['Ask about this result in any chat.', 'needs your choice \u00b7 type /cat status',
                               'needs your choice \u00b7 type /cat status', 'type /cat status to change',
                               'Ask about this in any chat.'])
        text = json.dumps(got)
        for hidden in (self.JOB, 'a1b2', 'Greenhouse', 'Coordination'):
            self.assertNotIn(hidden, text)

    def test_tied_rows_name_the_project_chat(self):
        self.assertEqual(self.rows(tied=True)[0]['subtitle'], 'Ask about this result in your project chat.')

    def test_no_machine_id_reaches_the_reader_and_none_fit_badly(self):
        limit = renderer_subtitle_limit()
        for tied in (False, True):
            for r in self.rows(tied):
                self.assertFalse(safety.has_id(r['subtitle']), r['subtitle'])
                self.assertLessEqual(len(r['subtitle']), limit)          # shown whole, never cut with an ellipsis
                self.assertNotIn('draft', r)

    def test_a_real_finished_row_with_a_file_in_a_sidebar_build(self):
        from unittest import mock
        from cat_tracker import cat_board
        task = {'id': self.JOB, 'title': 'Tidy the notes', 'status': 'done', 'completed_at': NOW - 3600}
        found = {self.JOB: {'files': ['notes.md'], 'missing': [], 'summary': ''}}
        with mock.patch.object(cat_board, 'deliverables', return_value=found):
            sec = cat_board.finished_section([task], {}, {}, NOW, '/nonexistent')
        out = living_board.drop_bare_actions(sec, False, in_chat=False, opens_ok=False)
        lst = next(b for b in out if b.get('type') == 'list')
        row = lst['items'][0]
        self.assertEqual(row['subtitle'], 'notes.md \u00b7 type /cat open 1')
        self.assertNotIn(self.JOB, json.dumps(living_board.plain_board(out)))

    def test_a_long_pending_project_name_never_gets_cut(self):
        row = self.rows()[1]
        self.assertNotIn('\u2026', row['subtitle'])
        self.assertLessEqual(len(row['subtitle']), renderer_subtitle_limit())


class RealPendingRows(unittest.TestCase):
    """Fallback words on rows made by the real pending_section / catching_strip, one per kind."""
    KINDS = {'idea': 'idea', 'decision': 'decision', 'todo': 'to-do', 'project_update': 'project update', 'new_project': 'new project'}

    def build(self, origin):
        from cat_tracker import cat_board, cat_store
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            items = [{'key': f'k{i}', 'code': f'c{i}a1', 'kind': k, 'title': f'Thing {k}', 'quote': 'fictional words said once',
                      'said_by': 'you', 'origin': origin, 'project': 'Greenhouse Build ' * 6 if k == 'project_update' else '',
                      **({'expires_at': NOW + 86400, 'day': '2026-12-19'} if origin == 'nightly' else {})}
                     for i, k in enumerate(self.KINDS)]
            cat_store.add_pending(items, home, NOW)
            return living_board.drop_bare_actions(cat_board.pending_section(home, NOW), True, in_chat=False)

    def rows(self, blocks):
        return [r for b in blocks if b.get('type') == 'list' for r in b['items']]

    def test_every_waiting_kind_says_a_choice_is_waiting_and_names_the_one_command(self):
        rows = self.rows(self.build('live'))
        self.assertEqual([r['subtitle'] for r in rows],
                         [f'{w} \u00b7 needs your choice \u00b7 type /cat status' for w in list(self.KINDS.values())[::-1]])
        for r in rows:
            self.assertNotIn('draft', r)
            self.assertLessEqual(len(r['subtitle']), renderer_subtitle_limit())
        text = json.dumps([r['subtitle'] for r in rows])
        for hidden in ('c0a1', 'c4a1', 'Greenhouse', '/cat add', '/cat idea', '/cat keep'):
            self.assertNotIn(hidden, text)

    def test_overnight_keep_and_skip_rows(self):
        rows = self.rows(self.build('nightly'))
        self.assertEqual(len(rows), 10)
        self.assertEqual({r['subtitle'] for r in rows}, {'needs your choice \u00b7 type /cat status'})
        self.assertNotIn('tap to keep', json.dumps(rows))
        self.assertTrue(all('draft' not in r for r in rows))

    def test_real_switch_rows(self):
        from cat_tracker import cat_board
        with tempfile.TemporaryDirectory() as d:
            blocks = living_board.drop_bare_actions(cat_board.catching_strip(Path(d), NOW), True, in_chat=False)
        subs = [r['subtitle'] for r in self.rows(blocks) if r['title'] != 'Catch this chat']
        self.assertEqual(subs, ['type /cat status to change'] * 3)

    def test_over_long_sentence_keeps_the_command(self):
        node = {'title': 'x', 'subtitle': 'a ' * 200 + ' \u00b7 needs your choice', 'draft': {'text': '/cat add c1'}}
        self.assertEqual(living_board._guidance(node), 'needs your choice \u00b7 type /cat status')
