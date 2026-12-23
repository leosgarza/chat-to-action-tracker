"""CAT 0.3.2: a job name on a project page reads exactly as the public 0.3.1 build showed it (fictional data only).

The names go through the real project-page builder, then through the installed drawing tool's own reader, and are
checked in all three places a job name appears: the Finished list, the job details, and the Job log.
"""
import unittest

import helpers  # noqa: F401
import genui_proof as gp
from cat_tracker import build_front_door as bfd, safety

# (name as given, name as the public 0.3.1 build shows it)
NAMES = [
    ('Raise the ticket price 50%', 'Raise the ticket price 50%'),
    ('Pay the $40 deposit', 'Pay the $40 deposit'),
    ('Set the oven to -5 degrees', 'Set the oven to -5 degrees'),
    ('PR #12 v2 rebase: Update the sign-up page', 'PR #12 v2 rebase: Update the sign-up page'),
    ('Run the A/B poster trial', 'Run the A/B poster trial'),
    ('Send the flyer (draft) to Dana', 'Send the flyer (draft) to Dana'),
    ('t_a0000042 Print the handouts', 'Print the handouts'),
]


def project_page(titles):
    pid = 'p_1a2b3c4d'
    now = 1797120000
    jobs = [(f't_{i:08d}', t, 'done', now - 3600 - i) for i, t in enumerate(titles)]
    project = {'project_id': pid, 'name': 'Harbor', 'metrics': {}, 'finished_7d': len(jobs), 'sent_back_30d': 0,
               'recent_finished': [{'title': t, 'date': f'2026-12-{20 - i:02d}'} for i, t in enumerate(titles)]}
    tab = {'project_ids': [pid], 'label': 'Harbor', 'projects': [project]}
    return bfd.project_tab(tab, [project], lambda _pid: {}, {}, now, {pid: jobs}, {})


class JobNamesAsPublishedBefore(unittest.TestCase):

    def setUp(self):
        safety.use_log(safety.RefusalLog())

    def test_names_read_as_the_public_build_shows_them(self):
        given = [g for g, _ in NAMES]
        expected = [e for _, e in NAMES]
        read = gp.read_board(project_page(given))
        if read is None:
            self.skipTest('installed drawing tool or node not available')
        self.assertEqual(read['drops'], [])
        finished = [row for l in read['lists'] if l['title'] in ('Finished jobs · last 7 days', 'More finished jobs')
                    for row in l['rows']]
        details = [d for d in read['details'] if not d.startswith('+')]
        log = [l for l in read['lists'] if l['title'] == ''][-1]['rows']
        self.assertEqual(finished, expected, 'Finished list')
        self.assertEqual(details, expected, 'job details')
        self.assertEqual(log, expected, 'job log')


if __name__ == '__main__':
    unittest.main()
