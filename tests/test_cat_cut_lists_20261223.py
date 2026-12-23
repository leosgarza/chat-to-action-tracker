"""CAT (2026-12-23): Work in motion and On hold say when they are cut short.

The drawing tool keeps 12 rows per list. Past 12, the list title carries the true
total and the page says, in words, how many rows are not shown and where to see them.
Fictional data only, in a temporary Hermes home. The whole built board also goes
through the installed checker and reader (tests/genui_proof.py; skipped honestly
when the tool or node is absent).
"""
import re
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
from helpers import NOW, build, walk
import build_samples as bs
import genui_proof as gp
from test_cat_fixes_20261223 import blocked, pm_facts
from cat_tracker import pm_board

COUNTS = (0, 12, 13, 30)
DROP = {'running', 'review', 'ready', 'scheduled', 'blocked'}


def home_with(tmp, waiting=0, work=0, hold=0):
    """A sample home with exactly this many waiting, work-in-motion and on-hold rows."""
    keep = [t for t in bs.TASKS if t[3] not in DROP]
    extra = [(f't_x{i:07d}', f'Decide fictional thing {i}', bs.HARBOR, 'blocked', 'needs_input',
              3 * bs.DAY, 2 * bs.DAY, None, None, f'Which option {i}?') for i in range(waiting)]
    # running first in the list, queued after: half and half (running gets the extra one)
    extra += [(f't_r{i:07d}', f'Fictional work job {i}', bs.HARBOR, 'running' if i % 2 == 0 else 'ready', None,
               2 * bs.DAY, (i + 1) * 600 if i % 2 == 0 else None, None, None, None) for i in range(work)]
    extra += [(f't_h{i:07d}', f'Fictional held job {i}', bs.HARBOR, 'blocked', 'capability',
               3 * bs.DAY, 2 * bs.DAY, None, None, f'Needs fictional thing {i}.') for i in range(hold)]
    home = Path(tmp) / 'home'
    (home / 'plugin-data' / 'chat-to-action-tracker').mkdir(parents=True)
    bs.build_kanban(home / 'kanban.db', tasks=keep + extra)
    bs.build_projects(home / 'projects.db', projects=list(bs.PROJECTS))
    return home


def board(waiting=0, work=0, hold=0):
    with tempfile.TemporaryDirectory() as tmp:
        blocks, _err = build(home_with(tmp, waiting, work, hold))
    return blocks


def the_list(blocks, prefix):
    found = [n for n in walk(blocks) if n.get('type') == 'list' and str(n.get('title', '')).startswith(prefix)]
    assert len(found) == 1, (prefix, [x['title'] for x in found])
    return found[0]


def count_in(title):
    return int(re.search(r'· (\d+)\s*$', title).group(1))


def said(blocks, name):
    """(total, not shown) the page states for a list, or None."""
    for n in walk(blocks):
        if n.get('type') == 'text':
            for nm, total, hidden in pm_board.CUT_LIST_RE.findall(str(n.get('text', ''))):
                if nm == name:
                    return int(total), int(hidden)
    return None


class CutListsAreSaid(unittest.TestCase):

    def check_one(self, name, prefix, kw, n):
        blocks = board(**{kw: n})
        lst = the_list(blocks, prefix)
        rows = [r for r in lst['items'] if r['title'] not in pm_board.QUIET_ROWS]
        total = count_in(lst['title'])
        self.assertLessEqual(len(rows), 12)
        self.assertEqual(total, n, f'{name} {n}: title must carry the true total')
        if n <= 12:
            self.assertIsNone(said(blocks, name), f'{name} {n}: nothing cut, nothing said')
            self.assertEqual(len(rows), n)
        else:
            self.assertEqual(len(rows), 12)
            self.assertEqual(said(blocks, name), (n, n - 12), f'{name} {n}')
        return blocks

    def test_work_in_motion_at_each_length(self):
        for n in COUNTS:
            self.check_one('Work in motion', 'Work in motion', 'work', n)

    def test_on_hold_at_each_length(self):
        for n in COUNTS:
            self.check_one('On hold', 'On hold', 'hold', n)

    def test_running_rows_are_kept_before_queued(self):
        lst = the_list(board(work=30), 'Work in motion')
        subs = [r['subtitle'] for r in lst['items']]
        self.assertEqual(sum(1 for s in subs if s.startswith('running')), 12)    # 15 run; 12 fit; queued are the ones cut
        self.assertFalse(any(s.startswith('queued') for s in subs))
        lst = the_list(board(work=13), 'Work in motion')                          # 7 running + 6 queued: 5 queued shown
        subs = [r['subtitle'] for r in lst['items']]
        self.assertEqual([s.startswith('running') for s in subs], [True] * 7 + [False] * 5)

    def test_on_hold_keeps_the_present_order(self):
        small = the_list(board(hold=12), 'On hold')['items']
        big = the_list(board(hold=30), 'On hold')['items']
        self.assertEqual([r['title'] for r in small], [r['title'] for r in big])

    def test_the_message_says_where_to_look(self):
        blocks = board(work=30, hold=30)
        text = ' '.join(n['text'] for n in walk(blocks) if n.get('type') == 'text' and 'not shown' in n.get('text', ''))
        self.assertIn('Work in motion has 30 rows; 18 are not shown', text)
        self.assertIn('On hold has 30 rows; 18 are not shown', text)
        self.assertIn('job board', text)

    def test_verdict_and_shelves_use_the_true_numbers(self):
        # 13 running jobs: the 13th is queued behind none; shelves count all of them
        tasks = [{'id': f't_r{i:07d}', 'title': f'Fictional job {i}', 'status': 'running', 'project_id': 'p_1',
                  'created_at': NOW - 9000, 'started_at': NOW - 100 * (i + 1)} for i in range(13)]
        tasks += [{'id': f't_q{i:07d}', 'title': f'Fictional queued {i}', 'status': 'ready', 'project_id': 'p_1',
                   'created_at': NOW - 8000 + i} for i in range(30)]
        face = pm_board.build(pm_facts(tasks=tasks))
        self.assertFalse(face['repaired'], face['problems'])
        c = face['computed']
        self.assertEqual((c['work'], c['running'], c['queued']), (43, 13, 30))
        self.assertIn('Bots are running, more are queued', face['blocks'][0]['text'])
        lst = the_list(face['blocks'], 'Work in motion')
        self.assertEqual((len(lst['items']), count_in(lst['title'])), (12, 43))

    def test_a_queued_only_work_list_still_says_the_verdict_truth(self):
        tasks = [{'id': f't_q{i:07d}', 'title': f'Fictional queued {i}', 'status': 'ready', 'project_id': 'p_1',
                  'created_at': NOW - 8000 + i} for i in range(20)]
        face = pm_board.build(pm_facts(tasks=tasks))
        self.assertFalse(face['repaired'], face['problems'])
        self.assertEqual(face['computed']['running'], 0)
        self.assertEqual(face['computed']['queued'], 20)

    def test_check_of_titles_accepts_a_true_total_only_with_the_matching_message(self):
        tasks = [{'id': f't_q{i:07d}', 'title': f'Fictional queued {i}', 'status': 'ready', 'project_id': 'p_1',
                  'created_at': NOW - 8000 + i} for i in range(20)]
        face = pm_board.build(pm_facts(tasks=tasks))
        blocks = face['blocks']
        self.assertEqual(pm_board.validate(blocks, pm_facts(tasks=tasks)), [])
        # message missing -> refused
        stripped = [dict(b) for b in blocks]
        stripped = [b for b in stripped if not (b.get('type') == 'text' and 'not shown' in b.get('text', ''))]
        self.assertTrue(any('Work in motion' in p for p in pm_board.validate(stripped, pm_facts(tasks=tasks))))
        # message with the wrong number -> refused
        wrong = []
        for b in blocks:
            b = dict(b)
            if b.get('type') == 'text' and 'not shown' in b.get('text', ''):
                b['text'] = b['text'].replace('8 are not shown', '7 are not shown')
            wrong.append(b)
        self.assertTrue(pm_board.validate(wrong, pm_facts(tasks=tasks)))
        # the old check still bites: a title that matches neither rows nor message
        bad = [dict(b) for b in blocks]
        for b in bad:
            for n in walk(b):
                if n.get('type') == 'list' and str(n.get('title', '')).startswith('Work in motion'):
                    n['title'] = 'Work in motion · 99'
        self.assertTrue(pm_board.validate(bad, pm_facts(tasks=tasks)))

    def test_message_joins_the_waiting_cut_note_and_the_face_keeps_eight_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocks, _ = build(home_with(tmp, waiting=100, work=30, hold=30))
        notes = [n['text'] for n in walk(blocks) if n.get('type') == 'text' and ' no “Why does this need me?” help' in n.get('text', '')]
        self.assertEqual(len(notes), 1)
        self.assertIn('Work in motion has 30 rows', notes[0])
        self.assertIn('On hold has 30 rows', notes[0])
        self.assertIn('16 waiting rows are not drawn', notes[0])
        # the Portfolio face itself (pm_board.build) at the same lengths
        tasks = [blocked(f't_w{i:07d}', f'Decide thing {i}', i) for i in range(100)]
        tasks += [{'id': f't_r{i:07d}', 'title': f'Fictional job {i}', 'status': 'running', 'project_id': 'p_1',
                   'created_at': NOW - 9000, 'started_at': NOW - 100 * (i + 1)} for i in range(30)]
        tasks += [{'id': f't_h{i:07d}', 'title': f'Fictional hold {i}', 'status': 'blocked', 'block_kind': 'dependency',
                   'project_id': 'p_1', 'created_at': NOW - 9000, 'started_at': NOW - 100 * (i + 1)} for i in range(30)]
        face = pm_board.build(pm_facts(tasks=tasks))
        self.assertFalse(face['repaired'], face['problems'])
        self.assertLessEqual(len(face['blocks']), pm_board.FACE_BLOCK_CAP)

    def test_old_waiting_note_and_short_lists_are_unchanged(self):
        blocks = board(waiting=13, work=5, hold=2)
        self.assertEqual(count_in(the_list(blocks, 'Work in motion')['title']), 5)
        self.assertEqual(count_in(the_list(blocks, 'On hold')['title']), 2)
        texts = [n['text'] for n in walk(blocks) if n.get('type') == 'text']
        self.assertFalse(any('not shown' in t for t in texts))
        self.assertTrue(any(' no “Why does this need me?” help' in t for t in texts))


class WholeBoardThroughTheInstalledTool(unittest.TestCase):
    """The entire board through the installed checker and reader: rows, titles and message agree."""

    def combos(self):
        out = [(0, n, 0) for n in COUNTS] + [(0, 0, n) for n in COUNTS if n]
        out.append((100, 30, 30))
        return out

    def test_every_length_and_the_big_one(self):
        if gp.plugin_dir() is None:
            self.skipTest('needs the installed hermes-genui')
        for waiting, work, hold in self.combos():
            tag = f'waiting {waiting} work {work} hold {hold}'
            blocks = board(waiting, work, hold)
            problems = gp.check_board(blocks)
            if problems is None:
                self.skipTest('installed checker needs Python 3.10+')
            self.assertEqual(problems, [], tag)
            got = gp.read_board(blocks)
            if got is None:
                self.skipTest('needs node and a readable installed plugin.js')
            self.assertEqual(got['drops'], [], f'{tag}: the tool dropped something silently: {got["drops"]}')
            for name, n in (('Work in motion', work), ('On hold', hold)):
                lst = next(x for x in got['lists'] if x['title'].startswith(name))
                drawn = len(lst['rows']) - (1 if n == 0 else 0)          # 0 -> one quiet line
                self.assertEqual(count_in(lst['title']), n, tag)
                self.assertEqual(drawn, min(n, 12), tag)
                texts = ' '.join(got['texts'])
                m = [x for x in pm_board.CUT_LIST_RE.findall(texts) if x[0] == name]
                if n > 12:
                    self.assertEqual([(int(a), int(b)) for _, a, b in m], [(n, n - 12)], tag)
                    self.assertEqual(int(m[0][1]) - int(m[0][2]), drawn, tag)    # drawn + not shown = total
                else:
                    self.assertEqual(m, [], tag)

class EveryWordReachesTheScreen(unittest.TestCase):
    """The installed reader keeps at most 600 characters of a text block and cuts the end WITHOUT
    listing it as a drop. So compare the full text of every text block built with what it keeps."""

    SIZES = [(w, k, h) for w in (0, 12, 13, 30) for k in (0, 12, 13, 30) for h in (0, 12, 13, 30)
             if len({w, k, h}) == 1 or (w, k, h) in ((0, 0, 13), (13, 0, 0), (0, 13, 0), (0, 30, 30), (30, 0, 30))]

    def test_every_text_block_arrives_whole(self):
        if gp.plugin_dir() is None:
            self.skipTest('needs the installed hermes-genui')
        for sizes in self.SIZES + [(100, 30, 30), (1000, 1000, 1000)]:
            blocks = board(*sizes)
            built = [n['text'].strip() for n in walk(blocks) if n.get('type') == 'text']
            got = gp.read_board(blocks)
            if got is None:
                self.skipTest('needs node and a readable installed plugin.js')
            self.assertEqual(sorted(got['texts']), sorted(built), f'{sizes}: the reader kept different words')
            longest = max([len(t) for t in built] or [0])
            self.assertLessEqual(longest, 500, f'{sizes}: no room to spare ({longest})')

    def test_the_longest_note_has_room_to_spare(self):
        for sizes in ((100, 30, 30), (1000, 1000, 1000), (99999, 99999, 99999)):
            with tempfile.TemporaryDirectory() as tmp:
                blocks, _ = build(home_with(tmp, *sizes)) if sizes[0] < 2000 else (None, None)
            if blocks is None:
                continue
            notes = [n['text'] for n in walk(blocks) if n.get('type') == 'text' and 'not shown' in n['text']]
            self.assertEqual(len(notes), 1)
            self.assertLess(len(notes[0]), 400, sizes)
            self.assertEqual(notes[0].count('job board'), 1, 'the place to look is said once')

    def test_a_note_that_could_exceed_the_reader_limit_is_refused(self):
        tasks = [{'id': f't_q{i:07d}', 'title': f'Fictional queued {i}', 'status': 'ready', 'project_id': 'p_1',
                  'created_at': NOW - 8000 + i} for i in range(20)]
        facts = pm_facts(tasks=tasks)
        blocks = pm_board.build(facts)['blocks']
        self.assertEqual(pm_board.validate(blocks, facts), [])
        long_blocks = []
        for b in blocks:
            b = dict(b)
            if b.get('type') == 'text' and 'not shown' in b.get('text', ''):
                b['text'] = b['text'] + ' x' * 300
            long_blocks.append(b)
        problems = pm_board.validate(long_blocks, facts)
        self.assertTrue(any('keeps 600' in p for p in problems), problems)


class ReaderImportsAreStubbed(unittest.TestCase):
    """reader_module must remove every static import, one-line or spanning lines, and never eat code."""

    SOURCE = (
        'import * as sdk from "@x/sdk";\n'
        'import { one, two as second } from "pkg-one";\n'
        'const between = 1;\n'
        'import {\n  alpha,\n  beta as gamma,\n  delta\n} from "pkg-two";\n'
        'import Dflt, { eps } from "pkg-three";\n'
        'var keep = "import { nope } from \\"x\\"";\n'
        'function readBlocksNoted(b) { return { blocks: b, dropped: [] }; }\n'
        'var plugin_default = {};\n'
        'export { plugin_default as default };\n')

    def make(self, source):
        tmp = Path(tempfile.mkdtemp())
        plugin = tmp / 'plug'
        (plugin / 'desktop').mkdir(parents=True)
        (plugin / 'desktop' / 'plugin.js').write_text(source)
        self.addCleanup(__import__('shutil').rmtree, tmp, True)
        return plugin, tmp

    def test_one_line_multi_line_and_star_imports_are_stubbed(self):
        plugin, tmp = self.make(self.SOURCE)
        out = gp.reader_module(plugin, tmp)
        text = out.read_text()
        self.assertNotRegex(text, r'(?m)^import\s')
        for name in ('sdk', 'one', 'second', 'alpha', 'gamma', 'delta', 'Dflt', 'eps'):
            self.assertIn(f'const {name} = stub;', text)
        for gone in ('beta', 'two'):
            self.assertNotIn(f'const {gone} = stub;', text)
        self.assertIn('const between = 1;', text)                   # code between imports survives
        self.assertIn('function readBlocksNoted', text)
        self.assertIn('var keep = "import { nope }', text)         # an import inside a string is left alone

    def test_a_static_import_that_cannot_be_stubbed_is_an_error(self):
        plugin, tmp = self.make('import "side-effect-only";\n' + self.SOURCE)
        with self.assertRaises(ValueError) as caught:
            gp.reader_module(plugin, tmp)
        self.assertIn('static import', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
