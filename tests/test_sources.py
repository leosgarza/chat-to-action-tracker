import tempfile
import textwrap
import unittest
from pathlib import Path

import helpers
from helpers import NOW, make_home
from cat_tracker import project_tree, sources


class Seam(unittest.TestCase):
    def test_hermes_source_reads_projects_with_parents(self):
        with tempfile.TemporaryDirectory() as tmp:
            extra = [('p_5e6f7a8b', 'Hall Decorations', None, 0, 'p_1a2b3c4d'), ('p_6f7a8b9c', 'Old Idea', None, 1, None)]
            ctx = sources.make_context({}, make_home(tmp, extra_projects=extra), now=NOW)
            rows = {r['project_id']: r for r in sources.HermesSource().projects(ctx)}
            self.assertEqual(rows['p_5e6f7a8b']['parent_id'], 'p_1a2b3c4d')
            self.assertEqual(rows['p_6f7a8b9c']['status'], 'archived')
            self.assertEqual(rows['p_1a2b3c4d']['status'], 'active')
            tree = project_tree.build(list(rows.values()))
            self.assertEqual(tree.families()['p_1a2b3c4d'], ['p_1a2b3c4d', 'p_5e6f7a8b'])

    def test_no_projects_database_is_an_empty_list_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = sources.make_context({}, tmp, now=NOW)
            self.assertEqual(sources.HermesSource().projects(ctx), [])

    def test_private_add_on_supplies_extra_projects_without_touching_the_engine(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as addon:
            (Path(addon) / 'extra_source_demo.py').write_text(textwrap.dedent('''
                from cat_tracker.sources import ProjectSource
                class Extra(ProjectSource):
                    name = 'extra'
                    def projects(self, ctx):
                        return [{'project_id': 'x_1', 'name': 'Extra Garden', 'status': 'active'},
                                {'project_id': 'p_1a2b3c4d', 'purpose': 'Overridden purpose'}]
                    def notes(self, ctx):
                        return {'holds': {'x_1': {'waiting_on': 'you', 'why': 'Pick a start date.'}}}
                def get_source(config):
                    return Extra()
            '''))
            config = {'source_paths': [addon], 'source_modules': ['extra_source_demo']}
            home = make_home(tmp)
            ctx = sources.make_context(config, home, now=NOW)
            projects, notes, reads, problems = sources.gather(sources.load_sources(config), ctx)
            by = {p['project_id']: p for p in projects}
            self.assertEqual(problems, [])
            self.assertIn('x_1', by)
            self.assertEqual(by['p_1a2b3c4d']['purpose'], 'Overridden purpose')
            self.assertEqual(by['p_1a2b3c4d']['name'], 'Harbor Workshops')      # later sources add to, not replace, a row
            self.assertEqual(notes['holds']['x_1']['why'], 'Pick a start date.')

    def test_notes_and_reads_files_are_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = sources.make_context({}, make_home(tmp), now=NOW)
            self.assertEqual(sources.HermesSource().notes(ctx), {})
            self.assertEqual(sources.HermesSource().reads(ctx), {})


class StateFolderMigrationTest(unittest.TestCase):
    """The folder used before the rename (mission-control-board) is moved to chat-to-action-tracker, never overwriting."""

    def test_old_folder_moves_once_with_its_files(self):
        import tempfile
        from cat_tracker import paths
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / 'plugin-data' / 'mission-control-board'
            old.mkdir(parents=True)
            (old / 'settings.json').write_text('{"by_hand": true}')
            new = paths.state_dir(d)
            self.assertEqual(new, Path(d) / 'plugin-data' / 'chat-to-action-tracker')
            self.assertEqual((new / 'settings.json').read_text(), '{"by_hand": true}')
            self.assertFalse(old.exists())
            self.assertEqual(paths.state_dir(d), new)             # second call: nothing more to move

    def test_new_folder_wins_and_old_is_left_alone(self):
        import tempfile
        from cat_tracker import paths
        with tempfile.TemporaryDirectory() as d:
            for name in ('mission-control-board', 'chat-to-action-tracker'):
                (Path(d) / 'plugin-data' / name).mkdir(parents=True)
                (Path(d) / 'plugin-data' / name / 'f.txt').write_text(name)
            new = paths.state_dir(d)
            self.assertEqual((new / 'f.txt').read_text(), 'chat-to-action-tracker')
            self.assertTrue((Path(d) / 'plugin-data' / 'mission-control-board' / 'f.txt').exists())


if __name__ == '__main__':
    unittest.main()
