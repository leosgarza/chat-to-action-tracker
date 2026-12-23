"""CAT fixes of 2026-12-23: cut-short notes and un-skip.

Fictional data only, in a temporary Hermes home."""
import json
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401
from helpers import NOW, build, make_home, tab, walk
import build_samples
from cat_tracker import build_front_door, cat_board, cat_chat, cat_store as store, metrics_blocks as mb, pm_board, safety


def pm_facts(tasks=(), projects=None, **kw):
    safety.use_log(safety.RefusalLog())
    if projects is None:
        projects = [{'project_id': 'p_1', 'name': 'Harbor Workshops', 'status': 'active',
                     'last_moved': NOW - 86400, 'steps': []}]
    base = {'now': NOW, 'projects': [dict(p) for p in projects], 'tasks': [dict(t) for t in tasks],
            'names': {p['project_id']: p['name'] for p in projects}, 'notes': {}, 'stats': {}}
    base.update(kw)
    return base


def blocked(tid, title, n=0):
    return {'id': tid, 'title': title, 'status': 'blocked', 'block_kind': 'needs_input',
            'project_id': 'p_1', 'created_at': NOW - 5000, 'started_at': NOW - 4000 - n,
            'payload': json.dumps({'reason': f'Question {n}?'})}


def waiting_list(blocks):
    for b in blocks:
        for node in walk(b):
            if node.get('type') == 'list' and str(node.get('title', '')).startswith('Waiting on you'):
                return node
    raise AssertionError('no waiting list')


def waiting_text_note(blocks):
    """The cut-short note as a drawn text block beside the waiting lists, or None.
    (Round 2: the note lived in a list field the drawing tool drops; it now sits
    in a text block. The folded "not explained here" text is a different message.)"""
    for b in blocks:
        for node in walk(b):
            if node.get('type') == 'text' and ' no “Why does this need me?” help' in str(node.get('text', '')) \
                    and 'waiting row' in str(node.get('text', '')):
                return node['text']
    return None


class CutShortWaiting(unittest.TestCase):
    def test_over_the_help_limit_the_board_says_how_many_have_no_help_and_where(self):
        tasks = [blocked(f't_w{i:07d}', f'Decide thing {i}', i) for i in range(15)]
        face = pm_board.build(pm_facts(tasks=tasks))
        self.assertFalse(face['repaired'], face['problems'])
        note = waiting_text_note(face['blocks'])
        self.assertIsNotNone(note, 'expected a cut-short note past the help limit')
        self.assertIn('3', note)                       # 15 rows, 12 with pop-out help
        self.assertIn('job board', note.lower())       # where the rest can be seen

    def test_under_the_limit_no_cut_short_note(self):
        tasks = [blocked('t_w0000001', 'Decide thing one', 1)]
        face = pm_board.build(pm_facts(tasks=tasks))
        self.assertIsNone(waiting_text_note(face['blocks']))

    def test_at_the_limit_no_cut_short_note(self):
        tasks = [blocked(f't_w{i:07d}', f'Decide thing {i}', i) for i in range(12)]
        face = pm_board.build(pm_facts(tasks=tasks))
        self.assertIsNone(waiting_text_note(face['blocks']))

    def test_the_folded_fallback_says_how_many_are_not_explained_there_too(self):
        # Past the folded-text cap (8) the folded section itself must say how many
        # waiting rows it does not explain, instead of silently stopping.
        tasks = [blocked(f't_w{i:07d}', f'Decide thing {i}', i) for i in range(15)]
        face = pm_board.build(pm_facts(tasks=tasks))
        sections = [n for n in walk(face['blocks']) if n.get('type') == 'section'
                    and n.get('title') == 'Why does this need me?']
        self.assertTrue(sections, 'expected the folded fallback section')
        blob = json.dumps(sections[0])
        self.assertIn('7', blob)  # 15 - 8 folded = 7 not explained in the folded text

    def test_rows_left_out_are_counted_at_the_upstream_list_cap(self):
        # The waiting list itself holds every row (validated against its title count);
        # only the per-row pop-out help is capped, so past the cap the note counts help,
        # not omitted rows. 30 waiting -> 18 without pop-out help.
        tasks = [blocked(f't_w{i:07d}', f'Decide thing {i}', i) for i in range(30)]
        face = pm_board.build(pm_facts(tasks=tasks))
        self.assertFalse(face['repaired'], face['problems'])
        note = waiting_text_note(face['blocks'])
        self.assertIsNotNone(note)
        self.assertIn('18', note)
        self.assertIn('30', note)


class FinishedDrawnAt(unittest.TestCase):
    def test_finished_list_shows_drawn_at_and_warns_numbers_belong_to_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            blocks, _ = build(home, Path(tmp) / 'r.json')
            kids = tab(blocks, 'Portfolio')['children']
            # finished_section lives in the Portfolio children (or nested); search walked nodes
            texts = [str(n.get('text', '')) + str(n.get('title', '')) for n in walk(blocks)]
            blob = '\n'.join(texts)
            self.assertIn('drawn at', blob.lower())
            self.assertIn('/cat open', blob)

    def test_finished_section_directly_carries_drawn_at(self):
        tasks = [{'id': 't_f0000001', 'title': 'Tidy the notes', 'status': 'done',
                  'completed_at': NOW - 86400, 'project_id': None}]
        sec = cat_board.finished_section(tasks, {}, {}, NOW, None, None)
        blob = json.dumps(sec)
        self.assertIn('drawn at', blob.lower())
        self.assertIn('/cat open', blob)


class UnskipLoop(unittest.TestCase):
    """Typed /cat unskip only; the assistant tool must still refuse."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = make_home(self._tmp.name)
        self.cat = cat_chat.Cat(home=self.home)
        self.cat.allow('s1')
        # catch three fictional items via the engine store directly
        from test_cat import cat_sessions_db
        cat_sessions_db(self.home, 's1', [('user', 'Maybe add a photo example later please.'),
                                          ('user', "We'll keep the current checklist.")])
        text, result = self.cat.propose(
            [{'kind': 'idea', 'title': 'Photo example later', 'quote': 'Maybe add a photo example later please.'},
             {'kind': 'decision', 'title': 'Keep checklist', 'quote': "We'll keep the current checklist."}], 's1')
        self.assertIsNotNone(result, text)
        self.items = {i['kind']: i for i in result['items']}

    def test_skip_then_list_then_unskip_offers_again_once(self):
        self.cat.choose('skip', self.items['idea']['code'])
        self.assertEqual(store.skips(self.home), {self.items['idea']['hash']})
        listed = self.cat.command('unskip')
        self.assertIn('Photo example', listed)
        self.assertIn(self.items['idea']['code'], listed.rsplit('\n', 1)[-1] + listed)
        back = self.cat.command(f"unskip {self.items['idea']['code']}")
        self.assertIn('brought back', back.lower())
        self.assertEqual(store.skips(self.home), set())
        # the same words are offered again on a fresh catch
        text, result = self.cat.propose(
            [{'kind': 'idea', 'title': 'Photo example later', 'quote': 'Maybe add a photo example later please.'}], 's1')
        self.assertEqual(len(result['items']), 1)

    def test_repeating_unskip_is_harmless_noop(self):
        self.cat.choose('skip', self.items['idea']['code'])
        self.cat.command(f"unskip {self.items['idea']['code']}")
        again = self.cat.command(f"unskip {self.items['idea']['code']}")
        self.assertIn('nothing', again.lower())
        self.assertEqual(store.skips(self.home), set())

    def test_tool_still_refuses_to_unskip(self):
        self.cat.choose('skip', self.items['idea']['code'])
        out = json.loads(self.cat.tool({'action': 'unskip', 'code': self.items['idea']['code']}, session_id='s1'))
        self.assertFalse(out['ok'])
        self.assertEqual(store.skips(self.home), {self.items['idea']['hash']})  # unchanged

    def test_saved_item_is_never_restored_as_pending(self):
        self.cat.choose('idea', self.items['idea']['code'])
        out = self.cat.command(f"unskip {self.items['idea']['code']}")
        self.assertIn('nothing', out.lower())
        self.assertNotIn(self.items['idea']['key'], {i['key'] for i in store.pending(self.home)})

    def test_hash_only_skip_is_listed_honestly_without_words(self):
        self.cat.choose('skip', self.items['idea']['code'])
        # simulate an older file: hash only, no words kept
        path = Path(self.home) / 'plugin-data/chat-to-action-tracker/skips.json'
        data = json.loads(path.read_text())
        path.write_text(json.dumps({'hashes': data['hashes']}))
        listed = self.cat.command('unskip')
        self.assertIn('older', listed.lower())
        self.assertIn('no words kept', listed.lower())


if __name__ == '__main__':
    unittest.main()
