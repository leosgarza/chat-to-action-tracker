"""The Hermes updates tile: the installed Hermes version next to the latest public release, in plain words.

Read-only. The only network call is one GET of the public release page (8-second timeout, cached for an hour).
It never installs, updates or changes anything. With a fixture (tests, the demo) it makes no network call at all.
"""
import datetime as dt
import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

TITLE = 'Hermes updates'
RELEASE_API = 'https://api.github.com/repos/NousResearch/hermes-agent/releases/latest'
RELEASE_PAGE = 'https://github.com/NousResearch/hermes-agent/releases/latest'
CACHE_TTL = 3600
FETCH_TIMEOUT = 8
MAX_HIGHLIGHTS = 4

VERSION_RE = re.compile(r'\b(?:Hermes Agent\s+)?v?(\d+\.\d+(?:\.\d+)?)(?:\+(\d+)(?:\.[0-9A-Za-z-]+)?)?\b', re.I)
RELEASE_VERSION_RE = re.compile(r'v?(\d+\.\d+(?:\.\d+)?)', re.I)


def _as_datetime(now):
    if isinstance(now, dt.datetime):
        return now if now.tzinfo else now.replace(tzinfo=dt.timezone.utc)
    return dt.datetime.fromtimestamp(float(now), dt.timezone.utc)


def _stamp(value):
    try:
        return dt.datetime.fromtimestamp(float(value), dt.timezone.utc).strftime('%b %-d')
    except (TypeError, ValueError, OverflowError, OSError):
        return 'date not recorded'


def _read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _write_json(path, value):
    """Best-effort atomic cache write; the board still draws if it fails."""
    try:
        target = Path(path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + '.tmp')
        temp.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True), encoding='utf-8')
        os.replace(str(temp), str(target))
    except (OSError, TypeError, ValueError):
        pass


def _version_parts(value):
    match = RELEASE_VERSION_RE.search(value or '')
    if not match:
        return None
    parts = tuple(int(part) for part in match.group(1).split('.'))
    return (parts + (0, 0, 0))[:3]


def _installed(opts, cache, now):
    """The installed Hermes version from `hermes --version` (or a fixture's text). Cached on failure."""
    record = cache.get('installed') if isinstance(cache.get('installed'), dict) else {}
    saved = record.get('data') if isinstance(record.get('data'), dict) else None
    if opts.get('cache_only'):
        return saved, {'checked_at': record.get('checked_at'), 'stale': bool(saved)}
    try:
        text = opts.get('version_text')
        if not isinstance(text, str):
            result = subprocess.run(['hermes', '--version'], capture_output=True, text=True, timeout=5, check=False)
            if result.returncode != 0:
                raise OSError('version command failed')
            text = (result.stdout or '') + '\n' + (result.stderr or '')
        match = VERSION_RE.search(text)
        if not match:
            raise ValueError('installed Hermes version is unreadable')
        installed = {'version': match.group(1), 'build_distance': int(match.group(2) or 0)}
        cache['installed'] = {'data': installed, 'checked_at': now.timestamp()}
        return installed, {'checked_at': now.timestamp(), 'stale': False}
    except Exception:  # noqa: BLE001  the tile must never stop the board
        return saved, {'checked_at': record.get('checked_at'), 'stale': bool(saved)}


def _validate_release(data):
    if not isinstance(data, dict) or not isinstance(data.get('tag_name'), str) or not _version_parts(data['tag_name']):
        raise ValueError('release response has no usable version')
    if not isinstance(data.get('body'), str) or not str(data.get('html_url', '')).startswith('https://'):
        raise ValueError('release response is incomplete')
    return {key: data.get(key) for key in ('tag_name', 'name', 'published_at', 'html_url', 'body')}


def _fetch_release():
    request = urllib.request.Request(RELEASE_API, headers={'Accept': 'application/vnd.github+json',
                                                            'User-Agent': 'chat-to-action-tracker-hermes-updates'})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
        return _validate_release(json.loads(response.read().decode('utf-8')))


def _release_record(cache, now, opts):
    record = cache.get('release') if isinstance(cache.get('release'), dict) else {}
    data = record.get('data') if isinstance(record.get('data'), dict) else None
    try:
        recent = 0 <= now.timestamp() - float(record.get('attempted_at')) < CACHE_TTL
    except (TypeError, ValueError):
        recent = False
    if data and recent:
        return data, {'fetched_at': record.get('fetched_at'), 'stale': bool(record.get('error'))}
    if opts.get('cache_only'):
        return data, {'fetched_at': record.get('fetched_at'), 'stale': bool(data)}
    fetcher = opts.get('release_fetcher')
    try:
        fresh = _validate_release(fetcher() if callable(fetcher) else _fetch_release())
        stamp = now.timestamp()
        cache['release'] = {'data': fresh, 'fetched_at': stamp, 'attempted_at': stamp}
        return fresh, {'fetched_at': stamp, 'stale': False}
    except Exception as exc:  # noqa: BLE001
        cache['release'] = {'data': data, 'fetched_at': record.get('fetched_at'), 'attempted_at': now.timestamp(),
                            'error': type(exc).__name__}
        return data, {'fetched_at': record.get('fetched_at'), 'stale': bool(data)}


def _extract_highlights(release):
    """The bold headings of the release notes' Highlights list, as plain lines."""
    body = (release or {}).get('body') or ''
    region = body.split('## ✨ Highlights', 1)[-1].split('\n---', 1)[0] if '## ✨ Highlights' in body else ''
    out = []
    for line in region.splitlines():
        match = re.match(r'\s*[-*]\s*\*\*(.+?)\*\*', line)
        if match:
            text = re.sub(r'[`*_#\[\]]', '', match.group(1)).strip()
            if text:
                out.append(text[:120])
        if len(out) >= MAX_HIGHLIGHTS:
            break
    return out


def _newer_release(installed, release):
    if not (installed or {}).get('version') or not isinstance(release, dict):
        return None
    current, latest = _version_parts(installed['version']), _version_parts(release.get('tag_name'))
    return None if current is None or latest is None else latest > current


def build_facts(now, state_dir=None, fixture=None, cache_only=False):
    """Read the allowed sources once. `fixture` ({'installed_text', 'release'}) replaces every outside read."""
    now = _as_datetime(now)
    opts = {'cache_only': cache_only}
    if isinstance(fixture, dict):
        opts['version_text'] = fixture.get('installed_text') or ''
        opts['release_fetcher'] = lambda: fixture.get('release')
    cache_path = Path(state_dir).expanduser() / 'hermes-updates.json' if state_dir and not fixture else None
    cache = (_read_json(cache_path) or {}) if cache_path else {}
    release, release_status = _release_record(cache, now, opts)
    installed, installed_status = _installed(opts, cache, now)
    if cache_path and not cache_only:
        _write_json(cache_path, cache)
    return {'as_of': now.isoformat(), 'release': release, 'release_status': release_status,
            'installed': installed, 'installed_status': installed_status}


def section_for(facts):
    """The tab's blocks, from supplied facts only; never rereads a source."""
    facts = facts if isinstance(facts, dict) else {}
    release = facts.get('release') if isinstance(facts.get('release'), dict) else None
    installed = facts.get('installed') if isinstance(facts.get('installed'), dict) else {}
    release_status = facts.get('release_status') or {}
    newer = _newer_release(installed, release)
    if newer is None:
        title, text, tone = ('Wait for a good release check',
                             'The installed Hermes could not be compared with the latest release. Try again later.', 'warn')
    elif newer:
        title, text, tone = ('Update when your work is done',
                             'A newer Hermes release is available. This board only reports it and never installs anything.', 'info')
    else:
        title, text, tone = ('You are up to date', 'Your installed Hermes already matches the latest published release.', 'ok')
    blocks = [{'type': 'callout', 'title': title, 'text': text, 'tone': tone}]
    if release_status.get('stale') and release:
        blocks.append({'type': 'text', 'text': 'Showing the saved release notes; the last good read time is listed below.'})
    items = [{'label': 'Installed Hermes', 'value': 'v' + str(installed['version']) if installed.get('version') else 'unknown'},
             {'label': 'Latest release', 'value': str(release.get('tag_name')) if release else 'unknown'}]
    blocks.append({'type': 'kpis', 'items': items})
    highlights = _extract_highlights(release)
    changed = [{'type': 'text', 'text': '• ' + h} for h in highlights] or [
        {'type': 'text', 'text': 'No highlights were saved for this release; open the linked notes for the full list.'}]
    blocks.append({'type': 'section', 'title': 'What changed in Hermes', 'children': changed})
    if release:
        read = _stamp(release_status.get('fetched_at'))
        blocks.append({'type': 'section', 'title': 'Sources', 'collapsed': True, 'children': [{'type': 'source', 'items': [
            {'label': 'Latest Hermes release notes', 'url': release.get('html_url') or RELEASE_PAGE, 'kind': 'web',
             'accessed': read, 'note': f"{release.get('tag_name')}; read {read}"}]}]})
    return blocks


__all__ = ['TITLE', 'build_facts', 'section_for']
