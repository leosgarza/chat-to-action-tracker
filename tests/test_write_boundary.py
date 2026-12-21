"""Chat-to-Action Tracker writes only (a) the hermes-genui page store and (b) its own plugin-data folder; CAT's saves go there too
(plus Hermes's own command line, for a to-do card or a new project, and only after the owner's choice).

Runs a normal refresh plus a refusal inside a temporary Hermes home and lists every file that appeared or changed.
Needs HERMES_GENUI_PLUGIN (a hermes-genui folder) for the refresh; skipped otherwise, never faked."""
import hashlib
import io
import sys
from contextlib import redirect_stderr
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import GENUI, NOW, make_home
from cat_tracker import build_front_door, hermes_updates, safety

ALLOWED = ('plugin-data/hermes-genui/', 'plugin-data/chat-to-action-tracker/')
RELEASE = {'tag_name': 'v9.9.9', 'name': 'Sample', 'published_at': '2026-01-01T00:00:00Z',
           'html_url': 'https://example.invalid/release', 'body': '## Highlights\n\n- **Something**\n'}


def snapshot(root):
    out = {}
    for p in Path(root).rglob('*'):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


@unittest.skipUnless(GENUI, 'set HERMES_GENUI_PLUGIN to a hermes-genui folder')
class WriteBoundary(unittest.TestCase):
    def test_refresh_and_refusal_write_only_the_two_allowed_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            before = snapshot(tmp)
            fake_version = subprocess.CompletedProcess([], 0, stdout='Hermes Agent v1.0.3 (2026.9.24)\n', stderr='')
            with mock.patch.object(hermes_updates, '_fetch_release', lambda: dict(RELEASE)), \
                    mock.patch.object(hermes_updates.subprocess, 'run', return_value=fake_version):
                blocks, _ = build_front_door.build_for_home(home, GENUI, now=NOW)
                # a refusal: a part of the board fails and is logged once
                with redirect_stderr(io.StringIO()):
                    safety.contain('probe', lambda: 1 / 0, lambda: None)
            self.assertTrue(blocks)
            after = snapshot(tmp)
            changed = sorted(k for k, v in after.items() if before.get(k) != v)
            self.assertTrue(any(k.endswith('hermes-updates.json') for k in changed), changed)
            self.assertTrue(any(k.endswith('refusals.json') for k in changed), changed)
            outside = [k for k in changed if not k.startswith('home/' + ALLOWED[0]) and not k.startswith('home/' + ALLOWED[1])]
            self.assertEqual(outside, [])
            self.assertEqual([k for k in before if k not in after], [])   # nothing deleted either
            self.assertEqual([k for k in changed if k.endswith(('settings.json', 'pending.json', 'saved.json', 'skips.json')) or '/notes/' in k], [])   # drawing the board never writes CAT's files
            for k in changed:
                self.assertTrue(k.startswith('home/'), k)                 # nothing outside the Hermes home


class CatWriteBoundary(unittest.TestCase):
    """Catching and choosing write only inside CAT's own folder (settings, waiting list, skips, saved, notes); the chat
    store, the job board and the project list are read-only to it, and the command line is called only after a choice."""

    def test_every_cat_write_stays_in_its_own_folder_and_the_stores_are_untouched(self):
        import test_cat
        from cat_tracker import cat_chat
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp)
            test_cat.cat_sessions_db(home, 's1', test_cat.PASSAGE)
            cli = test_cat.FakeCli(home)
            cat = cat_chat.Cat(home=home, cli=cli)
            before = snapshot(tmp)
            cat.command('live on')
            cat.allow()
            cat.begin(None, 's1')
            cat.propose(test_cat.THREE, 's1')
            self.assertEqual(cli.calls, [])                                       # before any choice: no command-line call at all
            codes = {i['kind']: i['code'] for i in test_cat.store.pending(home)}
            self.assertTrue(cat.choose('idea', codes['idea'])['ok'])
            self.assertTrue(cat.choose('decision', codes['decision'], project='Recipe Archive')['ok'])
            self.assertTrue(cat.choose('skip', codes['todo'])['ok'])
            self.assertEqual(cli.calls, [])                                       # ideas, decisions and skips never call it
            after = snapshot(tmp)
            changed = sorted(k for k, v in after.items() if before.get(k) != v)
            self.assertEqual([k for k in changed if not k.startswith('home/' + ALLOWED[1])], [])
            self.assertEqual([k for k in before if k not in after], [])           # nothing deleted
            self.assertEqual([k for k in changed if k.endswith('.db')], [])       # chat store, jobs and projects untouched
            self.assertTrue(any(k.endswith('notes/inbox.md') for k in changed), changed)
            self.assertTrue(any(k.endswith('notes/recipe-archive.md') for k in changed), changed)


ROOT = Path(__file__).resolve().parent.parent


def run_script(args, tmp, env_extra=None):
    """Run a repo script with HOME and HERMES_HOME pointing into tmp; cwd is tmp too (never the repo)."""
    fake_home = Path(tmp) / 'fakehome'
    fake_hermes = fake_home / '.hermes'
    fake_hermes.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, HOME=str(fake_home), HERMES_HOME=str(fake_hermes), TMPDIR=str(Path(tmp) / 'tmpdir'))
    env.pop('HERMES_GENUI_PLUGIN', None)
    env.update(env_extra or {})
    Path(env['TMPDIR']).mkdir(exist_ok=True)
    return subprocess.run([sys.executable, '-B'] + [str(a) for a in args], cwd=tmp, env=env, capture_output=True, text=True)


def repo_files():
    return snapshot(ROOT)


class DemoAndSamplesWriteBoundary(unittest.TestCase):
    def test_demo_default_writes_only_to_a_new_temp_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_before = repo_files()
            before = snapshot(tmp)
            r = run_script([ROOT / 'demo.py'], tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(repo_files(), repo_before)                       # nothing written into the repo
            after = snapshot(tmp)
            changed = sorted(k for k, v in after.items() if before.get(k) != v)
            self.assertTrue(changed)
            self.assertEqual([k for k in changed if not k.startswith('tmpdir/cat-demo-')], [])
            self.assertEqual([k for k in changed if k.startswith('fakehome/')], [])   # nothing in HOME / HERMES_HOME
            printed = [l for l in r.stdout.splitlines() if l.startswith('demo output is in: ')]
            self.assertEqual(len(printed), 1, r.stdout)
            folder = Path(printed[0].split(': ', 1)[1])
            self.assertTrue((folder / 'board.json').is_file())
            self.assertTrue(str(folder.resolve()).startswith(str((Path(tmp) / 'tmpdir').resolve())))

    def test_demo_out_writes_only_to_the_named_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_before = repo_files()
            out = Path(tmp) / 'named'
            r = run_script([ROOT / 'demo.py', '--out', out], tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(repo_files(), repo_before)
            changed = sorted(k for k in snapshot(tmp))
            self.assertEqual([k for k in changed if not k.startswith('named/')], [])
            self.assertTrue((out / 'board.json').is_file())

    def test_builder_requires_a_folder_and_writes_only_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_before = repo_files()
            r = run_script([ROOT / 'samples/build_samples.py'], tmp)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(snapshot(tmp), {})                                # no default location was written
            target = Path(tmp) / 'target'
            r = run_script([ROOT / 'samples/build_samples.py', target], tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(repo_files(), repo_before)
            self.assertEqual([k for k in snapshot(tmp) if not k.startswith('target/')], [])
            # its own earlier output is not empty: a second run is refused and changes nothing
            before = snapshot(target)
            r = run_script([ROOT / 'samples/build_samples.py', target], tmp)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('refused', r.stderr)
            self.assertEqual(snapshot(target), before)

    def test_builder_refuses_any_non_empty_folder_and_leaves_it_byte_identical(self):
        cases = {
            'foreign_kanban_db': {'kanban.db': b'not mine'},
            'foreign_projects_db': {'projects.db': b'not mine'},
            'stray_file': {'notes.txt': b'keep me'},
        }
        for case, files in cases.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / 'precious'
                target.mkdir()
                for name, data in files.items():
                    (target / name).write_bytes(data)
                before = snapshot(target)
                r = run_script([ROOT / 'samples/build_samples.py', target], tmp)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('refused', r.stderr)
                self.assertEqual(snapshot(target), before)                     # byte-identical, nothing added


if __name__ == '__main__':
    unittest.main()
