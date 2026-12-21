"""The public repository holds no machine-specific paths, email addresses or secrets.

This test is generic on purpose: it knows no private names. (The maintainer runs a separate private scan.)"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {'.git', '__pycache__', 'node_modules'}
BINARY = {'.png', '.jpg', '.jpeg', '.gif', '.db', '.ico', '.woff', '.woff2'}
PATTERNS = {
    'absolute home or volume path': re.compile(r'/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|/Volumes/[A-Za-z0-9._ -]+/|[A-Za-z]:\\\\?Users\\\\?'),
    'email address': re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+'),
    'token-like string': re.compile(r'\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}'
                                    r'|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,})\b|-----BEGIN [A-Z ]*PRIVATE KEY-----'),
}
# Emails that are fine to publish: reserved example domains and the GitHub no-reply privacy address.
OK_EMAIL = re.compile(r'@(?:example\.(?:com|org|net)|users\.noreply\.github\.com)$|@[^@]*\.invalid$')


def files():
    for p in ROOT.rglob('*'):
        if p.is_file() and p.suffix.lower() not in BINARY and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS):
            yield p


class Clean(unittest.TestCase):
    def test_no_machine_paths_emails_or_tokens(self):
        hits = []
        for p in files():
            text = p.read_text(encoding='utf-8', errors='replace')
            for label, rx in PATTERNS.items():
                for m in rx.finditer(text):
                    if label == 'email address' and OK_EMAIL.search(m.group(0)):
                        continue
                    hits.append(f'{p.relative_to(ROOT).as_posix()}: {label}')
        self.assertEqual(hits, [])

    def test_no_private_record_ids_or_live_session_ids(self):
        """Mission Control's private record ids (PJ-…) and live chat session ids must never be published. Looks at
        every file git would publish (tracked, or untracked and not ignored)."""
        import subprocess
        out = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard'], cwd=ROOT, capture_output=True, text=True)
        names = out.stdout.split('\n') if out.returncode == 0 else [p.relative_to(ROOT).as_posix() for p in files()]
        rx = re.compile(r'\bP' + r'J-\d{8}-\d{3}\b|\b(?:local-)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b')
        hits = []
        for n in filter(None, names):
            p = ROOT / n
            if p.is_file() and p.suffix.lower() not in BINARY and rx.search(p.read_text(encoding='utf-8', errors='replace')):
                hits.append(n)
        self.assertEqual(hits, [])

    def test_no_hard_coded_locations_in_the_engine(self):
        """The engine finds the home chats, the chat list and its own folder through paths.py only, never a literal path."""
        rx = re.compile(r"Path\(\s*['\"]/|['\"]/(?:Users|Volumes|home|private|var|tmp)/|['\"]~/")
        hits = [p.name for p in (ROOT / 'cat_tracker').glob('*.py') if rx.search(p.read_text(encoding='utf-8'))]
        self.assertEqual(hits, [])

    def test_licence_and_notice(self):
        self.assertIn('MIT License', (ROOT / 'LICENSE').read_text())
        notice = (ROOT / 'NOTICE').read_text()
        self.assertIn('hermes-genui', notice)
        self.assertIn('MIT', notice)


if __name__ == '__main__':
    unittest.main()
