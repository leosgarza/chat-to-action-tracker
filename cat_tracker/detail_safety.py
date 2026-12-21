"""Shared sanitizer for producer-created GenUI detail items.
Caps mirror blocks/common.py in the live GenUI plugin; run safety mirrors acts_before_the_model.
"""
import re
import unicodedata

DETAIL_LABEL_MAX = 80
DETAIL_NOTE_MAX = 120
DETAIL_RUN_MAX = 300
AT_REFERENCE = re.compile(r"@\w[\w-]*:|@(?:diff|staged)\b")


def _clip(text, limit):
    text = re.sub(r'\s+', ' ', str(text)).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    if ' ' in cut:
        cut = cut.rsplit(' ', 1)[0]
    return cut.rstrip(' ·—–') + '…'


def _safe_run(value):
    text = ''.join(c for c in str(value) if unicodedata.category(c) not in ('Cf', 'Cc') or c in '\n\t').strip()
    # Replace potentially actionable markers, including references anywhere in the prompt.
    text = AT_REFERENCE.sub('at reference', text)
    if text[:1] in ('/', '@', '!'):
        text = 'Ask about: ' + text.lstrip('/@! ')
    return _clip(text.replace('@', ' at '), DETAIL_RUN_MAX)


# A CAT project id: the user's own Hermes project id, e.g. p_1a2b3c4d. Nothing else is a valid tie.
PROJECT_TIE = re.compile(r'^p_[0-9A-Za-z]{4,64}$')


def is_project_tie(value):
    return isinstance(value, str) and bool(PROJECT_TIE.fullmatch(value))


def sanitize_detail(label, note=None, run=None, project_id=None):
    """Return a valid detail object, or None when its label is empty.

    A detail `run` is a send. It is kept only with its own project tie (`project_id`, a p_… id), so it opens that
    project's chat. A run without a valid tie is dropped and the detail stays as plain text (fail closed: a bare
    run lands in a fresh blank chat)."""
    label = _clip(label or '', DETAIL_LABEL_MAX)
    if not label:
        return None
    out = {'label': label, 'note': _clip(note or '', DETAIL_NOTE_MAX)}
    if run is not None and is_project_tie(project_id):
        out['run'] = _safe_run(run)
        out['project_id'] = project_id
    return out
