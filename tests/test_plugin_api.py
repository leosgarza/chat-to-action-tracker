"""The sidebar backend (dashboard/plugin_api.py): reads this Hermes home only, keeps the board as a hermes-genui page.

Needs fastapi (it is in every Hermes install) and, for the board itself, HERMES_GENUI_PLUGIN pointing at a hermes-genui
folder. Without them the matching tests are skipped, never faked."""
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, GENUI, make_home

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
except Exception:  # noqa: BLE001 - fastapi absent: the HTTP tests skip
    TestClient = None

API = ROOT / 'dashboard' / 'plugin_api.py'
UPDATES = str(ROOT / 'samples/hermes-home/plugin-data/chat-to-action-tracker/updates-fixture.json')


def load_api():
    spec = importlib.util.spec_from_file_location('mc_plugin_api_under_test', API)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Source(unittest.TestCase):
    def test_reads_no_server_and_makes_no_network_call(self):
        text = API.read_text()
        for needle in ('urllib', 'http.client', 'requests', 'httpx', 'socket', 'subprocess', '127.0.0.1', 'localhost'):
            self.assertNotIn(needle, text)
        self.assertNotRegex(text, r':\d{4,5}\b')

    def test_manifest_points_at_the_backend(self):
        manifest = json.loads((ROOT / 'dashboard' / 'manifest.json').read_text())
        self.assertEqual(manifest['api'], 'plugin_api.py')
        self.assertEqual(manifest['name'], 'chat-to-action-tracker')


@unittest.skipIf(TestClient is None, 'fastapi is not installed')
class Backend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = {k: os.environ.get(k) for k in ('HERMES_HOME', 'HERMES_GENUI_PLUGIN')}
        self.addCleanup(self.restore)
        self.home = make_home(self.tmp.name, config={'hermes_updates': {'enabled': True, 'fixture': UPDATES}})
        os.environ['HERMES_HOME'] = str(self.home)
        if GENUI:
            os.environ['HERMES_GENUI_PLUGIN'] = GENUI
        self.api = load_api()
        app = FastAPI()
        app.include_router(self.api.router, prefix='/api/plugins/chat-to-action-tracker')
        self.client = TestClient(app)
        self.base = '/api/plugins/chat-to-action-tracker'

    def restore(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def page_file(self):
        return self.home / 'plugin-data/hermes-genui/pages/chat-to-action-tracker.json'

    def test_health_reports_what_it_sees(self):
        body = self.client.get(self.base + '/health').json()
        self.assertTrue(body['ok'])
        self.assertTrue(body['kanban_found'] and body['projects_found'])
        self.assertEqual(body['genui_found'], bool(GENUI))

    def test_refresh_without_genui_says_so_plainly(self):
        os.environ['HERMES_GENUI_PLUGIN'] = str(Path(self.tmp.name) / 'no-genui-here')
        r = self.client.post(self.base + '/refresh')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['error'], 'genui-missing')
        self.assertIn('hermes-genui', r.json()['message'])
        self.assertFalse(self.page_file().exists())

    @unittest.skipUnless(GENUI, 'set HERMES_GENUI_PLUGIN to a hermes-genui folder')
    def test_refresh_draws_the_board_and_keeps_it_as_a_page(self):
        r = self.client.post(self.base + '/refresh')
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['page_path'], '/genui-board/chat-to-action-tracker')
        self.assertEqual(body['tabs'][0], 'Portfolio')
        self.assertIn('Hermes updates', body['tabs'])
        page = json.loads(self.page_file().read_text())
        self.assertEqual((page['slug'], page['title'], page['kind']), ('chat-to-action-tracker', 'Chat-to-Action Tracker (CAT)', 'dashboard'))
        self.assertEqual(len(page['snapshot']['blocks']), body['top_level_blocks'])
        # hermes-genui's own page store lists and loads it, and its own checker accepts every block
        store = self.api.build_front_door.genui_module('core.pages.store', GENUI)
        root = self.home / 'plugin-data/hermes-genui/blocks'
        self.assertEqual([p['slug'] for p in store.list_pages(root)], ['chat-to-action-tracker'])
        check = self.api.build_front_door.load_genui(GENUI)[1]
        self.assertEqual(list(check.check_blocks(page['snapshot']['blocks'])), [])
        # a second refresh keeps the first snapshot as "previous"
        self.assertEqual(self.client.post(self.base + '/refresh').status_code, 200)
        again = json.loads(self.page_file().read_text())
        self.assertEqual(again['previous']['at'], page['snapshot']['at'])

    @unittest.skipUnless(GENUI, 'set HERMES_GENUI_PLUGIN to a hermes-genui folder')
    def test_no_kanban_draws_the_first_project_message_and_creates_no_store(self):
        (self.home / 'kanban.db').unlink()
        r = self.client.post(self.base + '/refresh')
        self.assertEqual(r.status_code, 200)
        self.assertIn('hermes kanban init', self.page_file().read_text())
        self.assertFalse((self.home / 'kanban.db').exists())

    @unittest.skipUnless(GENUI, 'set HERMES_GENUI_PLUGIN to a hermes-genui folder')
    def test_an_unreadable_kanban_is_a_plain_refusal_not_a_crash(self):
        (self.home / 'kanban.db').write_bytes(b'this is not a database' * 50)
        r = self.client.post(self.base + '/refresh')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()['error'], 'cannot-draw')
        self.assertFalse(self.page_file().exists())

    @unittest.skipUnless(GENUI, 'set HERMES_GENUI_PLUGIN to a hermes-genui folder')
    def test_board_has_no_private_wording(self):
        self.client.post(self.base + '/refresh')
        text = self.page_file().read_text()
        self.assertNotRegex(text, r'/Users/|/Volumes/|' + '87' + '65')


if __name__ == '__main__':
    unittest.main()
