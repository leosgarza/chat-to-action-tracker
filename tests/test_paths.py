"""Which home CAT resolves for its own data: the active profile inside Hermes,
the environment outside it — and what the board's drawing-tool lookup does.

The bug this covers: on a multi-profile gateway $HERMES_HOME always points at
the gateway's own profile, so CAT read one profile's saved quotes and chat
list under another profile, and confirmed jobs could land in the wrong
profile. CAT's own data (saved quotes/state, confirmed jobs, Kanban,
Projects, plugin data) must resolve to the ACTIVE profile. The board's
GenUI-plugin lookup must not move: it keeps using the shared hermes_home().
"""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cat_tracker import paths, sources  # noqa: E402


class ProfileAwareCatDataTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR') or None)
        self.addCleanup(self._tmp.cleanup)
        self._saved_module = sys.modules.pop('hermes_constants', None)
        self._saved_path = sys.path[:]
        self._saved_env = {k: os.environ.get(k) for k in ('HERMES_HOME', 'HOME', 'HERMES_GENUI_PLUGIN')}
        self.addCleanup(self._restore)
        base = Path(self._tmp.name)
        self.gateway = base / 'gateway-profile'
        self.active = base / 'active-profile'
        self.explicit = base / 'explicit-home'
        for d in (self.gateway, self.active, self.explicit):
            d.mkdir()

    def _restore(self):
        sys.path[:] = self._saved_path
        if self._saved_module is None:
            sys.modules.pop('hermes_constants', None)
        else:
            sys.modules['hermes_constants'] = self._saved_module
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _host_api(self, active_home):
        """Make `import hermes_constants` work the way it does inside Hermes."""
        host = Path(self._tmp.name) / 'host-api'
        host.mkdir(exist_ok=True)
        (host / 'hermes_constants.py').write_text(
            'def get_hermes_home():\n    return %r\n' % str(active_home), encoding='utf-8')
        sys.path.insert(0, str(host))
        sys.modules.pop('hermes_constants', None)

    def _outside_hermes(self):
        """Remove the host API so only the environment decides, as outside Hermes."""
        sys.path[:] = self._saved_path
        sys.modules['hermes_constants'] = None

    def test_cat_data_resolves_to_active_profile(self):
        """HERMES_HOME = gateway profile, a different profile active: CAT's data
        follows the active profile (Teknium's multi-profile test)."""
        self._host_api(self.active)
        os.environ['HERMES_HOME'] = str(self.gateway)
        self.assertEqual(paths.cat_data_home(), self.active)
        self.assertEqual(paths.state_db(), self.active / 'state.db')
        self.assertEqual(paths.projects_db(), self.active / 'projects.db')
        self.assertEqual(paths.kanban_db(), self.active / 'kanban.db')
        self.assertEqual(paths.state_dir(),
                         self.active / 'plugin-data' / 'chat-to-action-tracker')

    def test_sources_context_resolves_to_active_profile(self):
        self._host_api(self.active)
        os.environ['HERMES_HOME'] = str(self.gateway)
        ctx = sources.make_context()
        self.assertEqual(ctx.hermes_home, self.active)
        self.assertEqual(ctx.kanban_path, self.active / 'kanban.db')
        self.assertEqual(ctx.projects_path, self.active / 'projects.db')
        self.assertEqual(ctx.state_dir,
                         self.active / 'plugin-data' / 'chat-to-action-tracker')

    def test_hermes_home_itself_is_unchanged_base_behavior(self):
        """hermes_home() is the shared folder the board uses: with HERMES_HOME
        set it still returns that folder, active profile or not."""
        self._host_api(self.active)
        os.environ['HERMES_HOME'] = str(self.gateway)
        self.assertEqual(paths.hermes_home(), self.gateway)
        self.assertEqual(paths.hermes_home(self.explicit), self.explicit)

    def test_explicit_home_wins_for_cat_data(self):
        self._host_api(self.active)
        os.environ['HERMES_HOME'] = str(self.gateway)
        self.assertEqual(paths.cat_data_home(self.explicit), self.explicit)
        self.assertEqual(paths.kanban_db(self.explicit), self.explicit / 'kanban.db')
        self.assertEqual(paths.state_db(self.explicit), self.explicit / 'state.db')
        self.assertEqual(paths.projects_db(self.explicit), self.explicit / 'projects.db')
        self.assertEqual(paths.state_dir(self.explicit),
                         self.explicit / 'plugin-data' / 'chat-to-action-tracker')

    def test_outside_hermes_falls_back_to_hermes_home_env(self):
        self._outside_hermes()
        os.environ['HERMES_HOME'] = str(self.gateway)
        self.assertEqual(paths.cat_data_home(), self.gateway)
        self.assertEqual(paths.state_db(), self.gateway / 'state.db')
        self.assertEqual(paths.kanban_db(), self.gateway / 'kanban.db')

    def test_outside_hermes_defaults_to_dot_hermes(self):
        self._outside_hermes()
        os.environ.pop('HERMES_HOME', None)
        os.environ['HOME'] = str(Path(self._tmp.name) / 'fake-home')
        self.assertEqual(paths.cat_data_home(), Path(self._tmp.name) / 'fake-home' / '.hermes')

    def _host_api_source(self, source):
        """Put a hermes_constants module with this exact source on the path,
        not yet imported, the way a present-but-unhealthy host API would sit."""
        host = Path(self._tmp.name) / 'host-api-broken'
        host.mkdir(exist_ok=True)
        (host / 'hermes_constants.py').write_text(source, encoding='utf-8')
        sys.path.insert(0, str(host))
        sys.modules.pop('hermes_constants', None)

    def test_present_host_missing_symbol_propagates(self):
        """A present host API without get_hermes_home must raise, never fall
        back to the gateway profile."""
        self._host_api_source('# no get_hermes_home here\n')
        os.environ['HERMES_HOME'] = str(self.gateway)
        with self.assertRaises(ImportError):
            paths.cat_data_home()
        with self.assertRaises(ImportError):
            paths.state_db()

    def test_present_host_raising_on_import_propagates(self):
        self._host_api_source("raise RuntimeError('host init failed')\n")
        os.environ['HERMES_HOME'] = str(self.gateway)
        with self.assertRaises(RuntimeError):
            paths.cat_data_home()

    def test_present_host_missing_nested_dependency_propagates(self):
        self._host_api_source("import no_such_nested_dependency_xyz\n")
        os.environ['HERMES_HOME'] = str(self.gateway)
        with self.assertRaises(ModuleNotFoundError):
            paths.cat_data_home()

    def test_present_host_raising_when_called_propagates(self):
        self._host_api_source(
            "def get_hermes_home():\n    raise RuntimeError('profile lookup failed')\n")
        os.environ['HERMES_HOME'] = str(self.gateway)
        with self.assertRaises(RuntimeError):
            paths.cat_data_home()
        with self.assertRaises(RuntimeError):
            paths.state_db()

    def test_cat_cli_home_env_points_at_active_profile(self):
        """Confirmed jobs run `hermes` with HERMES_HOME set from the data home:
        inside Hermes that must be the active profile, not the gateway's."""
        import shutil
        from unittest import mock
        from cat_tracker import cat_actions
        self._host_api(self.active)
        os.environ['HERMES_HOME'] = str(self.gateway)
        captured = {}

        def fake_run(argv, **kw):
            captured['env'] = kw.get('env') or {}
            return mock.Mock(returncode=0, stdout='', stderr='')

        with mock.patch.object(shutil, 'which', return_value='/fake/hermes'), \
             mock.patch.object(subprocess, 'run', fake_run):
            cat_actions.HermesCli().run(['kanban', 'create', 'x'])
        self.assertEqual(captured['env'].get('HERMES_HOME'), str(self.active))


class BoardGenuiRootUnchangedTest(unittest.TestCase):
    """The board's drawing-tool lookup is unchanged from base 3528b9cf: living_board.py is
    byte-identical, and build_front_door.py's GenUI root still comes from
    hermes_home() / $HERMES_GENUI_PLUGIN. (build_front_door.py itself gained plain
    project-tab titles in the 2026-12-23 fixes, so only its lookup lines are pinned.)"""

    BASE = '3528b9cf33dd4e0059e4ed5fd22aa34e8a392953'
    # SHA-256 of living_board.py at base 3528b9cf (unchanged). build_front_door.py is
    # pinned by its lookup lines below instead of a whole-file hash.
    BASE_SHA256 = {
        'cat_tracker/living_board.py':
            'bfb479e1924fbf56c902281ac7eb9de7eb05a0977e899fdc588892e8eed9a98c',
    }
    # The GenUI-root resolution lines in build_front_door.py, exactly as at base.
    LOOKUP_LINES = (
        "    root = Path(plugin_root or os.environ.get('HERMES_GENUI_PLUGIN') or paths.hermes_home() / 'plugins' / 'hermes-genui')",
        "    if not (root / 'core/store.py').is_file() or not (root / 'core/check.py').is_file():",
    )

    def _git(self, *args):
        """Run git in this repo; None when the base history is unavailable
        (source archive without .git, or git not installed)."""
        try:
            r = subprocess.run(['git', *args], cwd=str(ROOT),
                               capture_output=True, text=True)
        except OSError:
            return None
        return r if r.returncode == 0 else None

    def test_board_files_match_base(self):
        for rel, expected in self.BASE_SHA256.items():
            actual = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
            self.assertEqual(actual, expected, rel)
        text = (ROOT / 'cat_tracker/build_front_door.py').read_text(encoding='utf-8')
        for line in self.LOOKUP_LINES:
            self.assertIn(line, text)

    def test_board_files_match_base_blob_hashes(self):
        """The embedded proof above is also checked against git when the
        history is present; in a source archive this proof skips cleanly."""
        if self._git('rev-parse', '--verify', f'{self.BASE}^{{commit}}') is None:
            self.skipTest('git history for base 3528b9cf unavailable '
                          '(source archive without .git); embedded proof '
                          'in test_board_files_match_base still applies')
        base_blob = self._git('rev-parse', f'{self.BASE}:cat_tracker/living_board.py').stdout.strip()
        head_blob = self._git('rev-parse', 'HEAD:cat_tracker/living_board.py').stdout.strip()
        self.assertEqual(head_blob, base_blob, 'cat_tracker/living_board.py')

    def test_genui_root_resolution_matches_base(self):
        """With HERMES_HOME at the gateway profile and no explicit GenUI root,
        the capability probe reads <gateway>/plugins/hermes-genui — the base
        behavior — even though CAT data resolves to the active profile."""
        from cat_tracker import living_board
        with tempfile.TemporaryDirectory() as tmp:
            gateway = Path(tmp) / 'gateway'
            genui = gateway / 'plugins' / 'hermes-genui'
            genui.mkdir(parents=True)
            (genui / 'capabilities.json').write_text(
                '{"action_project_tie": true, "action_session_open": true}', encoding='utf-8')
            saved = {k: os.environ.get(k) for k in ('HERMES_HOME', 'HERMES_GENUI_PLUGIN')}
            saved_module = sys.modules.get('hermes_constants')
            try:
                os.environ['HERMES_HOME'] = str(gateway)
                os.environ.pop('HERMES_GENUI_PLUGIN', None)
                # Host API absent here: hermes_home() is $HERMES_HOME, as in base.
                sys.modules['hermes_constants'] = None
                self.assertTrue(living_board.renderer_honours_ties())
                self.assertTrue(living_board.renderer_honours_session_open())
                # An explicit root still wins, exactly as in base.
                other = Path(tmp) / 'other-genui'
                other.mkdir()
                (other / 'capabilities.json').write_text('{}', encoding='utf-8')
                self.assertFalse(living_board.renderer_honours_ties(str(other)))
            finally:
                for k, v in saved.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
                if saved_module is None:
                    sys.modules.pop('hermes_constants', None)
                else:
                    sys.modules['hermes_constants'] = saved_module


if __name__ == '__main__':
    unittest.main()
