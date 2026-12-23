"""CAT card 4: the gaps the newcomer test found. A caught job keeps its numbers; a finished result can be found and
opened without typing a job ID. Exact strings are asserted, in both capability states (the renderer can open / cannot)."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401  (puts the repo on sys.path)
from helpers import NOW
from cat_tracker import cat_actions as act
from cat_tracker import cat_board, cat_chat, living_board, safety
from cat_tracker.kanban import result_paths

# the real example from the newcomer proof (job t_4e366297, fictional pantry)
PROOF_QUOTE = "Also, I'll print 200 guides by Friday so Dana can hand them out at the weekend shift."
PROOF_TITLE = 'Print 200 guides by Friday for Dana to hand out'
ROW_TITLE = 'Print 200 guides by Friday for Dana to'      # what the board shows (the board's own title cut, as in the proof)
JOB = 't_4e366297'


def proof_item(**extra):
    return dict(kind='todo', title=PROOF_TITLE, quote=PROOF_QUOTE, due='by Friday', said_by='you', **extra)


class JobBodyKeepsQuantities(unittest.TestCase):
    def test_the_proofs_body_keeps_200_guides_and_not_the_rest_of_the_quote(self):
        body = act.card_text(proof_item())
        self.assertEqual(body, 'Caught from a chat by CAT.\nDue (as stated in the chat): by Friday\nNumbers from the chat: 200 guides\n')
        self.assertNotIn('Dana', body)           # the words stay private unless share-quote is asked for

    def test_with_share_quote_the_words_come_too(self):
        body = act.card_text(proof_item(), share_quote=True)
        self.assertIn('Numbers from the chat: 200 guides\n', body)
        self.assertIn('> ' + PROOF_QUOTE, body)

    def test_units_and_hyphens_and_money_survive(self):
        self.assertEqual(act.quantities("I'll hand-write 30 thank-you notes and drop them by Monday."), ['30 thank-you notes'])
        self.assertEqual(act.quantities('Pay $1,200.50 by 5pm, 15% off, 10 am'), ['$1,200.50', '5pm', '15%', '10 am'])
        self.assertEqual(act.quantities('Nothing countable here.'), [])
        self.assertEqual(act.quantities('Be there by 4:30pm'), ['4:30pm'])
        self.assertEqual(act.quantities('Due on 12/18.'), ['12/18'])
        self.assertEqual(act.quantities('We need 10-12 volunteers'), ['10-12 volunteers'])
        self.assertEqual(act.quantities('Doors at 9:00'), ['9:00'])
        self.assertEqual(act.quantities('Print 200 guides'), ['200 guides'])
        self.assertNotIn('Numbers from the chat', act.card_text(dict(kind='todo', title='x', quote='Call Dana soon.')))

    def test_the_preview_shows_exactly_what_will_be_written_including_the_numbers(self):
        draft = dict(done=None, owner=None, share_quote=False)
        self.assertIn('Numbers from the chat: 200 guides', act.card_text(proof_item(), **draft))


def make_kanban(tmp, files):
    """A Kanban with one done job per entry of files: (id, title, [(name, path)] attached)."""
    path = Path(tmp) / 'kanban.db'
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE tasks (id TEXT PRIMARY KEY, project_id TEXT, title TEXT, status TEXT, block_kind TEXT, created_at INTEGER, started_at INTEGER, '
                   'completed_at INTEGER, created_by TEXT, idempotency_key TEXT, workspace_path TEXT, result TEXT)')
        db.execute('CREATE TABLE task_runs (id INTEGER PRIMARY KEY, task_id TEXT, status TEXT, outcome TEXT, started_at INTEGER, ended_at INTEGER)')
        db.execute('CREATE TABLE task_events (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, kind TEXT, payload TEXT, created_at INTEGER)')
        db.execute('CREATE TABLE task_attachments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, filename TEXT NOT NULL, '
                   'stored_path TEXT, content_type TEXT, size INTEGER DEFAULT 0, uploaded_by TEXT, created_at INTEGER DEFAULT 0)')
        for i, (tid, title, att) in enumerate(files):
            db.execute('INSERT INTO tasks (id, title, status, created_at, completed_at) VALUES (?,?,?,?,?)', (tid, title, 'done', NOW - 90000, NOW - 3600 * (i + 1)))
            for name, stored in att:
                db.execute('INSERT INTO task_attachments (task_id, filename, stored_path) VALUES (?,?,?)', (tid, name, stored))
        db.commit()
    return path


class FinishedRowsAreFindable(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        (self.tmp / 'private').mkdir()
        self.result = self.tmp / 'private' / 'guides-print-run.txt'
        self.result.write_text('Print run: 200 guides, delivered to Dana.\n')
        self.kanban = make_kanban(self.tmp, [(JOB, PROOF_TITLE, [('guides-print-run.txt', str(self.result))]),
                                             ('t_e3326f4b', 'Hand write 30 thank you notes', [])])
        self.tasks = cat_board.task_rows(self.kanban, NOW)

    def section(self):
        return cat_board.finished_section(self.tasks, {}, {}, NOW, self.kanban)

    def rows(self, opens_ok):
        out = living_board.drop_bare_actions(self.section(), False, in_chat=False, opens_ok=opens_ok)
        lst = next(b for b in out if b.get('type') == 'list')
        return {r['title']: r for r in lst['items']}

    def test_renderer_can_open_the_row_shows_the_file_name_and_an_open_button(self):
        row = self.rows(True)[ROW_TITLE]
        self.assertEqual(row['subtitle'], 'guides-print-run.txt')
        self.assertEqual(row['draft'], {'text': '/cat open 1'})

    def test_renderer_cannot_open_the_row_shows_the_name_and_the_one_fixed_sentence(self):
        rows = self.rows(False)
        row = rows[ROW_TITLE]
        self.assertEqual(row['subtitle'], 'guides-print-run.txt \u00b7 type /cat open 1')
        self.assertNotIn('draft', row)
        self.assertEqual(rows['Hand write 30 thank you notes']['subtitle'], 'Marked done; no result attached')   # unchanged

    def test_no_folder_no_job_id_and_within_the_subtitle_limit_in_both_states(self):
        for ok in (True, False):
            text = json.dumps(self.rows(ok))
            self.assertNotIn(str(self.tmp), text)
            self.assertNotIn('private', text)
            self.assertNotIn(JOB, text)
            for r in self.rows(ok).values():
                self.assertLessEqual(len(r['subtitle']), living_board.SUBTITLE_LIMIT)
                self.assertFalse(safety.has_id(r['subtitle']), r['subtitle'])

    def test_a_long_file_name_is_cut_so_the_sentence_still_fits(self):
        long_name = 'quarterly-' + 'volunteer-schedule-' * 12 + '.txt'
        sec = [{'type': 'list', 'items': [dict(title='T', subtitle=long_name, draft={'text': '/cat open 2'})]}]
        row = living_board.drop_bare_actions(sec, False, in_chat=False, opens_ok=False)[0]['items'][0]
        self.assertLessEqual(len(row['subtitle']), living_board.SUBTITLE_LIMIT)
        self.assertTrue(row['subtitle'].endswith(' \u00b7 type /cat open 2'))

    def test_a_full_path_in_an_attachment_name_shows_only_the_basename(self):
        (self.tmp / 'x').mkdir()
        kb = make_kanban(self.tmp / 'x', [('t_aaaa0001', 'Job', [('/srv/work/private/notes.md', str(self.result))])])
        sec = cat_board.finished_section(cat_board.task_rows(kb, NOW), {}, {}, NOW, kb)
        lst = next(b for b in sec if b.get('type') == 'list')
        self.assertEqual(lst['items'][0]['subtitle'], 'notes.md')

    def test_the_named_command_really_opens_the_result_by_row_number(self):
        cat = cat_chat.Cat(home=self.tmp)
        cat.clock = lambda: NOW
        with mock.patch.object(cat_board.paths, 'kanban_db', return_value=self.kanban):
            said = cat.command('open 1')
            self.assertIn('guides-print-run.txt:\nPrint run: 200 guides, delivered to Dana.', said)
            self.assertNotIn(str(self.tmp), said)
            self.assertNotIn(JOB, said)
            self.assertEqual(cat.command('open 2'), f'{cat_chat.MARK} Row 2 has no result file to open.')
            self.assertEqual(cat.command('open 9'), f'{cat_chat.MARK} There is no row 9 in Finished. Say a number from 1 to 2.')
            self.assertEqual(cat.command('open'), f'{cat_chat.MARK} Say which row of Finished, for example /cat open 1 (the newest). Nothing was opened.')

    def test_row_numbers_on_the_board_and_in_the_command_agree(self):
        lst = next(b for b in self.section() if b.get('type') == 'list')
        rows = [r for r in lst['items'] if 'draft' in r]
        self.assertEqual([r['draft']['text'] for r in rows], ['/cat open 1'])
        self.assertEqual(result_paths(self.kanban, [JOB])[JOB][0][0], 'guides-print-run.txt')

    def test_a_binary_result_is_named_not_dumped(self):
        (self.tmp / 'private' / 'x.bin').write_bytes(b'\x00\x01\x02' * 50)
        (self.tmp / 'y').mkdir()
        kb = make_kanban(self.tmp / 'y', [('t_bbbb0001', 'Bin', [('x.bin', str(self.tmp / 'private' / 'x.bin'))])])
        said = cat_board.open_result(1, self.tmp, NOW, kb)
        self.assertIn('x.bin: this is not a plain-text file, so CAT cannot show it here.', said)


if __name__ == '__main__':
    unittest.main()
