"""Run a whole built board through the INSTALLED drawing tool (hermes-genui).

Two proofs, both on the entire board with its enclosing containers:

* checker: the tool's own Python checker (core.check.check_blocks), run in a
  child process with the plugin folder on its path.
* reader: the tool's own browser reader (readBlocksNoted, cut out of the
  installed desktop/plugin.js with its imports stubbed) run under node. It
  reports what it kept and every drop it made ("kept the first 3 of 5", ...).

Nothing here installs or changes the tool. Everything returns None when the
tool or node is not present, so callers can skip honestly.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def plugin_dir():
    folder = os.environ.get('HERMES_GENUI_PLUGIN')
    for base in ([Path(folder)] if folder else []) + [Path.home() / '.hermes' / 'plugins' / 'hermes-genui']:
        if (base / 'desktop' / 'plugin.js').exists() and (base / 'core' / 'check.py').exists():
            return base
    return None


def _modern_python():
    """The installed checker uses 3.10+ syntax; the interpreter running the tests may be older."""
    if sys.version_info >= (3, 10):
        return sys.executable
    for name in ('python3.14', 'python3.13', 'python3.12', 'python3.11', 'python3.10'):
        found = shutil.which(name) or (shutil.which(name, path='/opt/homebrew/bin'))
        if found:
            return found
    return None


def check_board(blocks, plugin=None):
    """The installed checker's problems for the whole board, or None when it is not installed."""
    plugin = plugin or plugin_dir()
    py = _modern_python()
    if plugin is None or py is None:
        return None
    code = ("import importlib.util, json, sys\n"
            "spec = importlib.util.spec_from_file_location('genui_installed', sys.argv[1] + '/__init__.py',"
            " submodule_search_locations=[sys.argv[1]])\n"
            "pkg = importlib.util.module_from_spec(spec); sys.modules['genui_installed'] = pkg\n"
            "from genui_installed.core.check import check_blocks\n"
            "print(json.dumps(check_blocks(json.load(open(sys.argv[2])))))\n")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / 'board.json'
        f.write_text(json.dumps(blocks))
        ran = subprocess.run([py, '-c', code, str(plugin), str(f)],
                             capture_output=True, text=True, timeout=120, cwd=tmp)
    if ran.returncode != 0:
        raise RuntimeError(ran.stderr[-1500:])
    return json.loads(ran.stdout.strip().splitlines()[-1])


def reader_module(plugin, folder):
    """Write reader.mjs into `folder`: the installed plugin.js with its imports stubbed and only
    readBlocksNoted exported. Returns the path, or None when the layout is not recognised."""
    src = (plugin / 'desktop' / 'plugin.js').read_text(encoding='utf-8', errors='replace')
    names = set()
    # A static import is `import`, then only names, braces, commas, `*` and `as`, then `from "x"`. Nothing
    # else may sit between `import` and `from`, so a match can span lines but never runs into code.
    pattern = re.compile(r'^import\s+([\w\s{},*$]*?)\s*from\s*"[^"\n]+"\s*;?[ \t]*$', re.M)

    def stub_import(m):
        clause = m.group(1)
        for group in re.findall(r'\{([^}]*)\}', clause):
            for part in group.split(','):
                if part.strip():
                    names.add(part.split(' as ')[-1].strip())
        for ns in re.findall(r'\*\s*as\s+(\w+)', clause):
            names.add(ns)
        for dflt in re.findall(r'^\s*(\w+)\s*(?:,|$)', clause):
            names.add(dflt)
        return '\n' * m.group(0).count('\n')            # keep line numbers
    body = pattern.sub(stub_import, src)
    left = re.search(r'^import\s*[\w{*"\']', body, re.M)
    if left:
        raise ValueError('reader_module: a static import is still in the source after stubbing: '
                         + body[left.start():left.start() + 80].splitlines()[0])
    body, n = re.subn(r'\nexport \{\s*plugin_default as default\s*\};\s*$', '\n', body)
    if n != 1 or 'function readBlocksNoted' not in body:
        return None
    pre = ('const stub = new Proxy(function(){}, {get:(t,k)=>k===Symbol.toPrimitive?undefined:stub,'
           ' apply:()=>stub, construct:()=>stub});\n' + ''.join(f'const {x} = stub;\n' for x in sorted(names)))
    out = Path(folder) / 'reader.mjs'
    out.write_text(pre + body + '\nexport { readBlocksNoted };\n')
    return out


_PROBE = r'''
import { readFileSync } from 'node:fs';
import { readBlocksNoted } from './reader.mjs';
const board = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const noted = readBlocksNoted(board);
const lists = [];
const texts = [];
const details = [];
function walk(n) {
  if (Array.isArray(n)) return n.forEach(walk);
  if (!n || typeof n !== 'object') return;
  if (n.type === 'list') lists.push({ title: n.title || '', rows: (n.items || []).map((i) => i.title || '') });
  if (n.type === 'text') texts.push(n.text || '');
  if (Array.isArray(n.details)) n.details.forEach((d) => details.push(typeof d === 'string' ? d : d.label));
  for (const k of ['children', 'blocks', 'items', 'tabs']) if (Array.isArray(n[k])) walk(n[k]);
}
walk(noted.blocks);
console.log(JSON.stringify({ lists, texts, details, drops: noted.dropped.map((d) => (typeof d === 'string' ? d : JSON.stringify(d))) }));
'''


def read_board(blocks, plugin=None):
    """What the installed reader keeps of the whole board: {'lists': [{title, rows}], 'texts': [...],
    'drops': [...]}, or None when node or the tool is not available."""
    plugin = plugin or plugin_dir()
    node = shutil.which('node')
    if plugin is None or node is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        if reader_module(plugin, tmp) is None:
            return None
        Path(tmp, 'probe.mjs').write_text(_PROBE)
        Path(tmp, 'board.json').write_text(json.dumps(blocks))
        ran = subprocess.run([node, str(Path(tmp, 'probe.mjs')), str(Path(tmp, 'board.json'))],
                             capture_output=True, text=True, timeout=180, cwd=tmp)
    if ran.returncode != 0:
        raise RuntimeError(ran.stderr[-1500:])
    return json.loads(ran.stdout.strip().splitlines()[-1])
