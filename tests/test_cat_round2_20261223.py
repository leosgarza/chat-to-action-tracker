"""CAT round 2 (2026-12-23): faults Hermes found in the first build.

3. The cut-short note lived in a list field the drawing tool drops, and the
   tool keeps only 12 rows per list, so waiting rows past 12 never drew.
4. /cat unskip accepted the skipped-list position, so repeating it brought
   back whatever had moved into that place.

Fictional data only, in a temporary Hermes home. The reader proof drives the
installed drawing tool's real list/text readers (extracted verbatim from its
plugin.js at runtime) under node; it skips honestly when node or the plugin
is absent.
"""
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
from helpers import NOW, make_home, walk
from tests.test_cat_fixes_20261223 import blocked, pm_facts  # noqa: F401  (shared fictional builders)
from cat_tracker import cat_chat, cat_store as store, metrics_blocks as mb, pm_board, safety

def waiting_lists(blocks):
    return [n for n in walk(blocks) if n.get('type') == 'list'
            and str(n.get('title', '')).startswith(('Waiting on you', 'More waiting on you'))]


def cut_note(blocks):
    """The cut-short note as a drawn block sibling, or None.

    The folded "not explained here" text is a different message and must not
    be mistaken for the waiting-list note."""
    for n in walk(blocks):
        if n.get('type') == 'text' and ' no “Why does this need me?” help' in str(n.get('text', '')) and 'waiting row' in str(n.get('text', '')):
            return n['text']
    return None


def face_with_waiting(n):
    safety.use_log(safety.RefusalLog())
    tasks = [blocked(f't_w{i:07d}', f'Decide thing {i}', i) for i in range(n)]
    return pm_board.build(pm_facts(tasks=tasks))


class WaitingListsAllDrawn(unittest.TestCase):
    """Fault 3 (structure): the drawing tool keeps 12 rows per list, so split."""

    def test_thirty_waiting_rows_split_into_lists_of_at_most_twelve(self):
        face = face_with_waiting(30)
        self.assertFalse(face['repaired'], face['problems'])
        lists = waiting_lists(face['blocks'])
        self.assertEqual([len(x['items']) for x in lists], [12, 12, 6])
        self.assertEqual([x['title'].rsplit('·', 1)[-1].strip() for x in lists], ['12', '12', '6'])
        self.assertEqual(sum(len(x['items']) for x in lists), 30)
        for x in lists:
            self.assertNotIn('note', x)   # the drawing tool drops unknown list fields

    def test_cut_note_is_a_drawn_text_block_next_to_the_lists(self):
        face = face_with_waiting(15)
        self.assertFalse(face['repaired'], face['problems'])
        note = cut_note(face['blocks'])
        self.assertIsNotNone(note, 'cut-short note must be in a block that is drawn')
        self.assertIn('3', note)
        self.assertIn('15', note)
        self.assertIn('job board', note.lower())

    def test_thirteen_waiting_splits_and_notes(self):
        face = face_with_waiting(13)
        self.assertFalse(face['repaired'], face['problems'])
        self.assertEqual([len(x['items']) for x in waiting_lists(face['blocks'])], [12, 1])
        self.assertIn('1 of the 13 waiting rows has no', cut_note(face['blocks']))

    def test_at_the_limit_one_list_and_no_note(self):
        face = face_with_waiting(12)
        self.assertFalse(face['repaired'], face['problems'])
        self.assertEqual([len(x['items']) for x in waiting_lists(face['blocks'])], [12])
        self.assertIsNone(cut_note(face['blocks']))


def genui_plugin_js():
    folder = os.environ.get('HERMES_GENUI_PLUGIN')
    candidates = ([Path(folder)] if folder else []) + [
        Path.home() / '.hermes' / 'plugins' / 'hermes-genui']
    for base in candidates:
        js = base / 'desktop' / 'plugin.js'
        if js.exists():
            return js
    return None


_READERS_JS = r'''
const { readFileSync, writeFileSync } = require('fs');
// (filled in by the test; see _extract_readers)
'''


def _extract_readers(src):
    """The installed drawing tool's real list/text readers, cut verbatim out of
    its plugin.js by stable markers. Returns JS module text or None."""
    def seg(start, end, extra=''):
        try:
            i = src.index(start)
            j = src.index(end, i)
        except ValueError:
            return None
        return src[i:j] + extra
    parts = [
        # slices stop before their closing line; re-append it as the terminator
        seg('var ICON_NAMES', '];\n', '];\n'),
        seg('var INFO_TYPES', ']);\n', ']);\n'),
        seg('function num(v)', '\nvar AT_REFERENCE'),
        seg('var AT_REFERENCE', '\n// src/host/actions.ts'),
        seg('var MAX_BLOCKS', '\n// src/blocks/calendar/read.ts'),
        seg('function readDetailItems', '\nfunction DetailItems'),
        seg('function readExplicitAction', '\n// src/blocks/actions/read.ts'),
        seg('// src/blocks/list/read.ts', '\n// src/blocks/progress/'),
        seg('function readText(raw, here)', '\nfunction readDivider'),
    ]
    if any(p is None for p in parts):
        return None
    out = '\n'.join(parts) + '\nexport { readList3, readText, Trail };\n'
    # the list/read slice already carries valueOf2; nothing here may declare twice
    for name in ('function readList(', 'function readList3', 'function valueOf2', 'function readText('):
        if out.count(name) != 1:
            return None
    return out


class WaitingVisibleThroughRealReader(unittest.TestCase):
    """Fault 3 (proof): through the installed tool's own readers, the note text
    survives and every waiting row is read (no 'kept the first 12' drop)."""

    def test_reader_keeps_the_note_and_every_waiting_row(self):
        js_path = genui_plugin_js()
        node = shutil.which('node')
        if not js_path or not node:
            self.skipTest('needs node and the installed hermes-genui plugin.js')
        readers = _extract_readers(js_path.read_text(encoding='utf-8', errors='replace'))
        if readers is None:
            self.skipTest('installed reader layout changed; cannot extract the real readers')
        face = face_with_waiting(30)
        self.assertFalse(face['repaired'], face['problems'])
        probe = r'''
import { readFileSync } from 'node:fs';
import { readList3, readText, Trail } from './readers.mjs';
const board = JSON.parse(readFileSync(process.argv[2], 'utf8'));
function walkLists(nodes, out = []) {
  for (const n of (Array.isArray(nodes) ? nodes : [nodes])) {
    if (!n || typeof n !== 'object') continue;
    if (n.type === 'list' && String(n.title || '').startsWith('Waiting on you')) out.push(n);
    if (n.type === 'list' && String(n.title || '').startsWith('More waiting on you')) out.push(n);
    for (const v of Object.values(n)) walkLists(Array.isArray(v) ? v : [v], out);
  }
  return out;
}
let rows = 0; const drops = []; const texts = [];
for (const raw of walkLists(board)) {
  const read = readList3(raw, new Trail('', drops), 0, () => []);
  if (read) rows += read.items.length;
}
for (const b of board) {
  if (b && b.type === 'text') {
    const got = readText(b, new Trail('', drops));
    if (got) texts.push(got.text);
  }
  // the note rides inside the columns block next to the lists, not at top level
  if (b && b.type === 'columns') {
    for (const child of b.children || []) {
      if (child && child.type === 'text') {
        const got = readText(child, new Trail('', drops));
        if (got) texts.push(got.text);
      }
    }
  }
}
console.log(JSON.stringify({ rows, drops, noteSeen: texts.some(t => t.includes(' no “Why does this need me?” help')) }));
'''
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'readers.mjs').write_text(readers)
            Path(tmp, 'probe.mjs').write_text(probe)
            Path(tmp, 'board.json').write_text(json.dumps(face['blocks']))
            ran = subprocess.run([node, str(Path(tmp) / 'probe.mjs'), str(Path(tmp) / 'board.json')],
                                 capture_output=True, text=True, timeout=120)
        self.assertEqual(ran.returncode, 0, ran.stderr[-2000:])
        got = json.loads(ran.stdout.strip().splitlines()[-1])
        self.assertEqual(got['rows'], 30, got)
        self.assertTrue(got['noteSeen'], got)
        kept = [d for d in got['drops'] if str(d.get('why', '')).startswith('kept the first')]
        self.assertEqual(kept, [], got)


class UnskipCodesOnly(unittest.TestCase):
    """Fault 4: positions are not codes; repeating a code is a harmless no-op."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = make_home(self._tmp.name)
        self.cat = cat_chat.Cat(home=self.home)
        self.hashes = {'aa1001aa': 'aa1001', 'bb2002bb': 'bb2002', 'cc3003cc': 'cc3003'}
        for h, code in self.hashes.items():
            store.remember_skip(h, self.home, code=code, title=f'Fictional item {code}', kind='idea')

    def test_list_shows_codes_without_positions(self):
        listed = self.cat.command('unskip')
        for code in self.hashes.values():
            self.assertIn(code, listed)
        self.assertIsNone(re.search(r'•\s*\d+\.', listed), f'list must not number items:\n{listed}')

    def test_a_list_position_is_not_accepted(self):
        out = self.cat.command('unskip 2')
        self.assertIn('nothing', out.lower())
        self.assertEqual(store.skips(self.home), set(self.hashes))

    def test_repeating_a_code_never_brings_back_another_item(self):
        first = self.cat.command('unskip bb2002')
        self.assertIn('brought back', first.lower())
        again = self.cat.command('unskip bb2002')
        self.assertIn('nothing', again.lower())
        self.assertEqual(store.skips(self.home), {'aa1001aa', 'cc3003cc'})
        # and the position the item held is meaningless now too
        third = self.cat.command('unskip 2')
        self.assertIn('nothing', third.lower())
        self.assertEqual(store.skips(self.home), {'aa1001aa', 'cc3003cc'})

    def test_a_shared_code_brings_back_neither_and_says_so(self):
        store.remember_skip('dd4004dd', self.home, code='dup999', title='Fictional dup one', kind='idea')
        store.remember_skip('ee5005ee', self.home, code='dup999', title='Fictional dup two', kind='idea')
        out = self.cat.command('unskip dup999')
        self.assertTrue('more than one' in out.lower() or 'shares' in out.lower() or 'share' in out.lower(), out)
        self.assertIn('nothing was brought back', out.lower())
        self.assertTrue({'dd4004dd', 'ee5005ee'} <= store.skips(self.home))

    def test_a_long_hash_prefix_still_brings_one_back(self):
        out = self.cat.command('unskip cc3003cc99'.replace('99', ''))
        self.assertIn('brought back', out.lower())
        self.assertNotIn('cc3003cc', store.skips(self.home))


if __name__ == '__main__':
    unittest.main()
