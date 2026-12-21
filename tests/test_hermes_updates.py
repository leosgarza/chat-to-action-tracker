import unittest
from unittest import mock

import helpers
from cat_tracker import hermes_updates as hu

RELEASE = {'tag_name': 'v2.0.0', 'name': 'x', 'published_at': '2026-12-01T00:00:00Z',
           'html_url': 'https://example.com/releases/v2.0.0',
           'body': '## ✨ Highlights\n\n- **Quicker start** — it opens faster.\n- **Clearer logs** — read them easily.\n\n---\n'}
NOW = 1797120000


def facts(installed, release=RELEASE):
    return hu.build_facts(NOW, fixture={'installed_text': installed, 'release': release})


class Tile(unittest.TestCase):
    def test_newer_release(self):
        blocks = hu.section_for(facts('Hermes Agent v1.9.0'))
        self.assertEqual(blocks[0]['title'], 'Update when your work is done')

    def test_up_to_date(self):
        self.assertEqual(hu.section_for(facts('Hermes Agent v2.0.0'))[0]['title'], 'You are up to date')

    def test_unreadable_version_is_an_honest_warning(self):
        blocks = hu.section_for(facts('no version here'))
        self.assertEqual((blocks[0]['title'], blocks[0]['tone']), ('Wait for a good release check', 'warn'))

    def test_highlights_become_plain_lines(self):
        text = str(hu.section_for(facts('v1.0.0')))
        self.assertIn('Quicker start', text)
        self.assertIn('Clearer logs', text)

    def test_a_bad_release_response_is_refused_not_shown(self):
        blocks = hu.section_for(facts('v1.0.0', release={'tag_name': 'nonsense'}))
        self.assertEqual(blocks[0]['tone'], 'warn')

    def test_a_fixture_never_touches_the_network(self):
        with mock.patch('urllib.request.urlopen', side_effect=AssertionError('network used')), \
             mock.patch('subprocess.run', side_effect=AssertionError('process used')):
            hu.section_for(facts('v1.0.0'))

    def test_failed_fetch_is_a_warning_and_the_board_still_draws(self):
        with mock.patch('urllib.request.urlopen', side_effect=OSError('offline')), \
             mock.patch('subprocess.run', side_effect=OSError('no hermes')):
            blocks = hu.section_for(hu.build_facts(NOW))
        self.assertEqual(blocks[0]['tone'], 'warn')

    def test_cache_only_reads_nothing_outside(self):
        with mock.patch('urllib.request.urlopen', side_effect=AssertionError('network used')):
            self.assertEqual(hu.build_facts(NOW, cache_only=True)['release'], None)


if __name__ == '__main__':
    unittest.main()
