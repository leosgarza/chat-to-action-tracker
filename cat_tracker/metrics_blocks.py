"""Plain-words metric lines and blocks for the board (plan step, % done, jobs, job time).

Input is the numbers dict that story_numbers.py builds. Nothing here reads a store. A figure that cannot be
measured is shown as "unknown"; it is never shown as 0. plain_text() strips identifier-shaped tokens and
project_labels() guarantees a human-readable name even when the owner never chose one: no ids or hashes
reach the board.
"""

import datetime as dt
import re

UNKNOWN = 'unknown'
EFFORT_TITLE = 'Effort this week'

# Identifier shapes used anywhere in this system: project ids, kanban task ids, session ids,
# and bare hex runs (board ids, commit hashes, digests).
_ID_PATTERNS = (
    re.compile(r'\b[pt]_[0-9a-z]{6,}\b'),
    re.compile(r'\blocal-[0-9a-f]{6,}\b'),
    re.compile(r'\b[0-9a-f]{7,}\b'),
)


def plain_text(text):
    """Board-safe words from any text: identifier-shaped tokens are removed and the punctuation tidied.
    May return '' when nothing readable is left — the caller then picks its own fallback."""
    t = text if isinstance(text, str) else ('' if text is None else str(text))

    def clean(seg):
        for pat in _ID_PATTERNS:
            seg = pat.sub(' ', seg)
        seg = re.sub(r'\(\s*\)', '', seg)
        seg = re.sub(r'\[\s*\]', '', seg)
        seg = re.sub(r'\s+([).,;:!?\]])', r'\1', seg)
        seg = re.sub(r'([( [])\s+', r'\1', seg)
        seg = re.sub(r'\s+', ' ', seg).strip(' ·—–-,;:')
        return seg.strip()

    parts = [c for c in (clean(s) for s in t.split(' · ')) if c]
    return ' · '.join(parts)


UNLABELED = 'Unlabeled project'


def project_labels(rows, display_names=None):
    """One visible, human-readable label per project — config display name, then the board's own display_name,
    then the project's name (all identifier-sanitized), then a plain fallback. A raw project id is
    never a visible label, and only the unlabeled fallbacks are numbered for uniqueness."""
    disp = display_names or {}
    labels = {}
    for p in rows:
        pid = p.get('project_id')
        if pid is None or pid in labels:
            continue
        for cand in (disp.get(pid), p.get('display_name'), p.get('name')):
            if cand is not None and plain_text(cand):
                labels[pid] = plain_text(cand)
                break
        else:
            labels[pid] = UNLABELED
    # Deterministically number repeated fallbacks (never owner-chosen names).
    fallbacks = {}
    for pid in sorted(labels):
        if labels[pid].startswith(UNLABELED):
            fallbacks.setdefault(labels[pid], []).append(pid)
    for name, pids in fallbacks.items():
        if len(pids) > 1:
            for i, pid in enumerate(pids, 1):
                labels[pid] = f'{name} {i}'
    return labels


def duration(seconds):
    """'under 1 min', '12 min', '1 h', '1 h 5 min'. None stays None."""
    if seconds is None:
        return None
    if seconds < 60:
        return 'under 1 min'
    minutes = round(seconds / 60)
    if minutes < 60:
        return f'{minutes} min'
    hours, rest = divmod(minutes, 60)
    return f'{hours} h' if not rest else f'{hours} h {rest} min'


def plan_line(plan):
    """Project tab: 'Step 1 of 9 · 0% done', 'All 9 steps done · 100% done', 'No plan steps yet'."""
    state = (plan or {}).get('state')
    if state == 'current':
        return f"Step {plan['step']} of {plan['total']} · {plan['percent']}% done"
    if state == 'complete':
        return f"All {plan['total']} steps done · 100% done"
    if state == 'missing':
        return 'No plan steps yet'
    return 'Plan unknown'


def plan_cell(plan):
    """Portfolio table: 'Step 1 of 9 · 0%', or a dash when there are no plan steps."""
    state = (plan or {}).get('state')
    if state == 'current':
        return f"Step {plan['step']} of {plan['total']} · {plan['percent']}%"
    if state == 'complete':
        return f"All {plan['total']} steps done · 100%"
    if state == 'missing':
        return '—'
    return UNKNOWN


def finished_phrase(jobs):
    if not jobs or jobs.get('finished') is None:
        return UNKNOWN
    return str(jobs['finished'])


def average_phrase(jobs):
    if not jobs or jobs.get('finished') is None:
        return UNKNOWN
    if jobs['finished'] == 0:
        return 'no finished jobs yet'
    return duration(jobs.get('average_seconds')) or UNKNOWN


def jobs_line(metrics):
    """Project tab, all time: 'All time: jobs finished 3 · average job time 12 min'."""
    m = metrics or {}
    return f"All time: jobs finished {finished_phrase(m.get('jobs'))} · average job time {average_phrase(m.get('jobs'))}"


def effort_items(effort):
    e = effort or {}
    jobs = e.get('jobs') or {}
    return [
        {'label': 'Jobs run this week', 'value': UNKNOWN if jobs.get('count') is None else jobs['count']},
        {'label': 'Average job time', 'value': average_phrase(e.get('jobs'))},
    ]


def effort_notes(effort):
    """Plain sentences saying why a figure is unknown. Empty when every figure is measured."""
    if effort is None:
        return ['Effort figures were not calculated for this read.']
    if effort.get('reason'):
        return [f"Effort this week is unknown: {effort['reason']}."]
    return []


def where_line(plan):
    """Project tab, 'Where it is': plan_line, except a project with no plan reads 'No plan yet'."""
    if (plan or {}).get('state') == 'missing':
        return 'No plan yet'
    return plan_line(plan)


def step_path(steps):
    """The plan as a path: each step is Done, Now, Next (only the first step after now) or Later."""
    out, next_taken = [], False
    for s in steps or []:
        state = s.get('state')
        if state == 'done':
            word = 'Done'
        elif state == 'doing':
            word = 'Now'
        elif not next_taken:
            word, next_taken = 'Next', True
        else:
            word = 'Later'
        out.append({'n': s['n'], 'label': s['label'], 'word': word, 'state': state})
    return out


def path_list(metrics):
    """Compact plan path for a project tab (one row per step with its word), or None."""
    steps = step_path((metrics or {}).get('plan_steps'))
    if not steps:
        return None
    return {'type': 'list', 'items': [{'title': f"{s['n']}. {plain_text(s['label']) or 'Untitled step'}",
                                       'value': s['word']} for s in steps]}


def combine_jobs(metrics_rows):
    """Job totals summed across one or more projects. Unknown when any project's figures are unknown; never a partial total."""
    jobs = [(m or {}).get('jobs') or {} for m in metrics_rows]
    if not jobs or any(j.get('finished') is None for j in jobs):
        return {'finished': None, 'average_seconds': None}
    finished = sum(j['finished'] for j in jobs)
    if any(j['finished'] and j.get('average_seconds') is None for j in jobs):
        return {'finished': finished, 'average_seconds': None}
    seconds = sum(j['finished'] * (j.get('average_seconds') or 0) for j in jobs)
    return {'finished': finished, 'average_seconds': seconds / finished if finished else None}


def effort_blocks(effort):
    """The second Portfolio figure row: a heading, then a top-level KPI row (the first KPI row is not touched)."""
    blocks = [{'type': 'heading', 'text': EFFORT_TITLE}, {'type': 'kpis', 'items': effort_items(effort)}]
    notes = effort_notes(effort)
    if notes:
        blocks.append({'type': 'text', 'text': ' '.join(notes)})
    return blocks
