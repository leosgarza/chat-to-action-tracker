#!/usr/bin/env python3
"""One-command demo: builds the fictional sample data, draws the whole Chat-to-Action Tracker board from it and writes
the block JSON.

    python3 demo.py              # writes into a fresh temporary folder and prints its path
    python3 demo.py --out PATH   # writes into the folder you name instead

Nothing is written into this repository or your Hermes folder, and nothing is read from them; no network is used.
If you have the hermes-genui plugin, set HERMES_GENUI_PLUGIN to its folder and the demo also runs GenUI's own checker
over the result."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'samples'))

import build_samples  # noqa: E402
from cat_tracker import build_front_door  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description='Draw the Chat-to-Action Tracker board from fictional sample data.')
    ap.add_argument('--out', help='folder to write into (default: a new temporary folder)')
    args = ap.parse_args(argv)
    folder = Path(args.out).expanduser() if args.out else Path(tempfile.mkdtemp(prefix='cat-demo-'))
    try:
        home = build_samples.build_home(folder / 'hermes-home')
    except build_samples.RefusedFolder as e:
        print(f'refused: {e}', file=sys.stderr)
        return 2
    out = folder / 'board.json'
    rc = build_front_door.main(['--hermes-home', str(home), '--now', str(build_samples.SAMPLE_NOW),
                                '--out', str(out), '--summary-only'])
    if rc:
        return rc
    blocks = json.loads(out.read_text(encoding='utf-8'))
    print(f'{len(blocks)} top-level blocks, {build_front_door._count(blocks)} blocks in all')
    plugin = os.environ.get('HERMES_GENUI_PLUGIN')
    rc = 0
    if plugin:
        store, check = build_front_door.load_genui(plugin)
        problems = check.check_blocks(blocks)
        print(f'GenUI checker: {len(problems)} problems')
        rc = 1 if problems else 0
    print(f'demo output is in: {folder}')
    return rc


if __name__ == '__main__':
    sys.exit(main())
