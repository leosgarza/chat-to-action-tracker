"""CAT last fix round (2026-12-23). Fictional data only, in a temporary Hermes home.

1. Layout: no columns block holds more than three children, at any list
   length; the ENTIRE built board goes through the installed drawing tool's own
   checker and reader (skipped honestly when the tool or node is absent).
2. Un-skip: any displayed code works exactly as shown (even all digits, even an
   old hash-only entry); a list position never does; shared codes show longer
   codes that work when typed.
4. Stored wording: the README and the un-skip list say plainly what is kept.
5. Same words in two chats: separate items; un-skip returns one item to how it
   was before the skip (integration test).
"""
import json
import random
import re
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
from helpers import make_home, build, walk
import build_samples as bs
import genui_proof as gp
from cat_tracker import cat_chat, cat_store as store, metrics_blocks as mb, pm_board, safety

REPO = Path(__file__).resolve().parent.parent
COUNTS = (0, 1, 12, 13, 16, 24, 25, 30, 60)
RESCUE_TASK = 't_a0000006'          # the one waiting row the stock sample carries


def home_with_waiting(tmp, n):
    """A sample home whose Portfolio has exactly n waiting rows (the sample's own is swapped out)."""
    extra = [(f't_x{i:07d}', f'Decide fictional thing {i}', bs.HARBOR, 'blocked', 'needs_input',
              3 * bs.DAY, 2 * bs.DAY, None, None, f'Which option {i}?') for i in range(n)]
    home = Path(tmp) / 'home'
    (home / 'plugin-data' / 'chat-to-action-tracker').mkdir(parents=True)
    bs.build_kanban(home / 'kanban.db', tasks=[t for t in bs.TASKS if t[0] != RESCUE_TASK] + extra)
    bs.build_projects(home / 'projects.db', projects=list(bs.PROJECTS))
    return home


def all_columns(blocks):
    return [n for n in walk(blocks) if n.get('type') == 'columns']


def waiting_titles(lists):
    return [x for x in lists if x['title'].startswith(('Waiting on you', 'More waiting on you'))]


class LayoutFitsTheDrawingTool(unittest.TestCase):

    def board(self, n):
        with tempfile.TemporaryDirectory() as tmp:
            blocks, _err = build(home_with_waiting(tmp, n))
        return blocks

    def test_no_columns_block_holds_more_than_three_children_at_any_length(self):
        for n in COUNTS + (100,):
            blocks = self.board(n)
            for col in all_columns(blocks):
                self.assertLessEqual(len(col['children']), 3, f'{n} waiting: {len(col["children"])} children')

    def test_portfolio_row_is_exactly_waiting_work_hold_and_extras_follow(self):
        # drive pm_board.build directly with n waiting rows
        from tests.test_cat_round2_20261223 import face_with_waiting
        face = face_with_waiting(16)
        self.assertFalse(face['repaired'], face['problems'])
        blocks = face['blocks']
        row = blocks[1]
        self.assertEqual([c['title'].split(' ·')[0] for c in row['children']],
                         ['Waiting on you', 'Work in motion', 'On hold, not on you'])
        # the note and the extra list come straight after, outside the columns block
        self.assertEqual(blocks[2]['type'], 'text')
        self.assertIn(' no “Why does this need me?” help', blocks[2]['text'])
        self.assertTrue(str(blocks[3].get('title', '')).startswith('More waiting on you'))

    def test_installed_checker_and_reader_keep_the_whole_board(self):
        if gp.plugin_dir() is None:
            self.skipTest('needs the installed hermes-genui')
        for n in COUNTS:
            blocks = self.board(n)
            problems = gp.check_board(blocks)
            if problems is None:
                self.skipTest('installed checker needs Python 3.10+')
            self.assertEqual(problems, [], f'{n} waiting')
            got = gp.read_board(blocks)
            if got is None:
                self.skipTest('needs node and a readable installed plugin.js')
            kept = [d for d in got['drops'] if 'kept the first' in d]
            self.assertEqual(kept, [], f'{n} waiting: {got["drops"]}')
            rows = [r for lst in waiting_titles(got['lists']) for r in lst['rows']]
            self.assertEqual(len(rows), max(n, 1), f'{n} waiting')   # 0 -> one quiet "nothing waits" line
            titles = [x['title'] for x in got['lists']]
            work = next(x for x in got['lists'] if x['title'].startswith('Work in motion'))
            hold = next(x for x in got['lists'] if x['title'].startswith('On hold'))
            self.assertEqual(len(work['rows']), 5, f'{n} waiting: Work in motion lost rows')
            self.assertEqual(len(hold['rows']), 1, f'{n} waiting: On hold lost rows')
            note = [t for t in got['texts'] if ' no “Why does this need me?” help' in t and 'waiting row' in t]
            if n <= pm_board.MAX_WAITING_INFO:
                self.assertEqual(note, [], f'{n} waiting: no cut-short note under the limit')
            else:
                self.assertEqual(len(note), 1, f'{n} waiting: {titles}')
                self.assertIn(f'{n - 12} of the {n} waiting row', note[0])
                self.assertIn(f'of the {n} waiting row', note[0])

    def test_past_the_page_limit_it_says_how_many_are_not_drawn(self):
        blocks = self.board(100)
        texts = [x['text'] for x in walk(blocks) if x.get('type') == 'text']
        lists = [x for x in walk(blocks) if x.get('type') == 'list'
                 and x.get('title', '').startswith(('Waiting on you', 'More waiting on you'))]
        drawn = sum(len(x['items']) for x in lists)
        self.assertEqual(drawn, 84)
        note = next(t for t in texts if ' no “Why does this need me?” help' in t)
        self.assertIn('16 waiting rows are not drawn at all', note)
        self.assertIn('88 of the 100 waiting rows', note)
        if gp.plugin_dir() is not None:
            problems = gp.check_board(blocks)
            self.assertEqual(problems or [], [])


class UnskipExactCodes(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = make_home(self._tmp.name)
        self.cat = cat_chat.Cat(home=self.home)

    def test_an_all_digit_code_can_be_brought_back(self):
        store.remember_skip('aa1001aa', self.home, code='123456', title='Fictional sample', kind='idea')
        listed = self.cat.command('unskip')
        self.assertIn('[123456]', listed)
        out = self.cat.command('unskip 123456')
        self.assertIn('brought back', out.lower())
        self.assertEqual(store.skips(self.home), set())
        again = self.cat.command('unskip 123456')          # repeating is a harmless no-op
        self.assertIn('nothing', again.lower())
        self.assertEqual(store.skips(self.home), set())

    def test_an_old_hash_only_entry_with_digits_first_can_be_brought_back(self):
        old_hash = '123456abcdef0000123456abcdef0000'
        path = Path(self.home) / 'plugin-data/chat-to-action-tracker/skips.json'
        path.write_text(json.dumps({'hashes': [old_hash]}))
        self.assertIn('[123456]', self.cat.command('unskip'))
        self.assertIn('brought back', self.cat.command('unskip 123456').lower())
        self.assertEqual(store.skips(self.home), set())

    def test_a_list_position_is_never_a_code(self):
        store.remember_skip('aa1001aa', self.home, code='aa1001', title='One', kind='idea')
        store.remember_skip('bb2002bb', self.home, code='bb2002', title='Two', kind='idea')
        store.remember_skip('cc3003cc', self.home, code='123456', title='Three', kind='idea')
        for typed in ('1', '2', '3', '12', '#2'):
            out = self.cat.command(f'unskip {typed}')
            self.assertIn('nothing', out.lower(), typed)
        self.assertEqual(len(store.skips(self.home)), 3)

    def test_typed_case_and_hash_sign_are_forgiven(self):
        store.remember_skip('aa1001aa', self.home, code='AbC123', title='One', kind='idea')
        self.assertIn('brought back', self.cat.command('unskip #abc123').lower())

    def test_shared_code_shows_a_longer_code_for_each_and_each_works_when_typed(self):
        store.remember_skip('dd4004ddaaaa', self.home, code='dup999', title='Fictional dup one', kind='idea')
        store.remember_skip('dd4004ddbbbb', self.home, code='dup999', title='Fictional dup two', kind='idea')
        listed = self.cat.command('unskip')
        shown = re.findall(r'\[([0-9a-z]+)\]', listed)
        self.assertEqual(len(shown), 2)
        self.assertEqual(len(set(shown)), 2, listed)
        self.assertTrue(all(len(c) > 6 for c in shown), listed)
        out = self.cat.command('unskip dup999')
        self.assertIn('nothing was brought back', out.lower())
        for c in shown:                                     # the refusal itself names usable codes
            self.assertIn(c, out)
        self.assertNotIn('hash prefix', out.lower())
        for c in shown:
            self.assertIn('brought back', self.cat.command(f'unskip {c}').lower(), c)
        self.assertEqual(store.skips(self.home), set())

    def test_short_text_that_is_not_a_shown_code_names_nothing(self):
        store.remember_skip('aa1001aa', self.home, code='zz9999', title='One', kind='idea')
        self.assertIn('nothing', self.cat.command('unskip aa10').lower())
        self.assertEqual(len(store.skips(self.home)), 1)


class StoredWordingIsHonest(unittest.TestCase):

    QUOTE = 'Maybe add a photo example later please.'

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = make_home(self._tmp.name)
        self.cat = cat_chat.Cat(home=self.home)
        self.cat.allow('s1')
        from test_cat import cat_sessions_db
        cat_sessions_db(self.home, 's1', [('user', self.QUOTE)])

    def test_a_skipped_title_can_repeat_the_whole_quote_and_that_is_disclosed(self):
        _text, result = self.cat.propose([{'kind': 'idea', 'title': self.QUOTE, 'quote': self.QUOTE}], 's1')
        item = result['items'][0]
        self.cat.choose('skip', item['code'])
        stored = (Path(self.home) / 'plugin-data/chat-to-action-tracker/skips.json').read_text()
        self.assertIn(self.QUOTE.rstrip('.'), stored)          # what is stored, stated truthfully below
        readme = (REPO / 'README.md').read_text()
        self.assertNotIn('the words themselves are not kept', readme)
        self.assertNotIn('not by the words', readme)
        self.assertIn('may repeat some or all of the original wording', readme)
        self.assertIn('skips.json', readme)
        listed = self.cat.command('unskip')
        self.assertIn('may repeat some or all of the original wording', listed)
        self.assertNotIn('keeps only a short title', listed)


class SameWordsInTwoChats(unittest.TestCase):
    """Items from different chats are separate items; un-skip returns one item to how it was."""

    QUOTE = 'Maybe add a photo example later please.'

    def test_save_a_skip_b_unskip_b_capture_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            cat = cat_chat.Cat(home=home)
            from test_cat import cat_sessions_db
            for sid in ('sA', 'sB'):
                cat.allow(sid)
                cat_sessions_db(home, sid, [('user', self.QUOTE)])
            prop = [{'kind': 'idea', 'title': 'Photo example later', 'quote': self.QUOTE}]

            _t, a = cat.propose(prop, 'sA')
            item_a = a['items'][0]
            cat.choose('idea', item_a['code'])                       # A is saved
            self.assertIn(item_a['key'], store.saved(home))

            _t, b = cat.propose(prop, 'sB')                          # same words, other chat: its own item
            item_b = b['items'][0]
            self.assertNotEqual(item_a['key'], item_b['key'])
            cat.choose('skip', item_b['code'])                       # B is skipped
            _t, b2 = cat.propose(prop, 'sB')
            self.assertEqual(b2['items'], [])                        # B is suppressed while skipped

            out = cat.command(f"unskip {item_b['code']}")            # B goes back to how it was
            self.assertIn('brought back', out.lower())

            _t, a2 = cat.propose(prop, 'sA')
            self.assertEqual(a2['items'], [], 'A stays saved, so it stays suppressed')
            self.assertIn(item_a['key'], store.saved(home))
            _t, b3 = cat.propose(prop, 'sB')
            self.assertEqual([i['key'] for i in b3['items']], [item_b['key']], 'B is offered again')


if __name__ == '__main__':
    unittest.main()
