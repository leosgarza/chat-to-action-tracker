"""The finishing layer between the built blocks and the reader: plain words everywhere, and failures contained.

  plain_board        sweeps every reader-visible string, never an action address
  conversation_only  makes a board safe to show inside a chat (an ordinary action must not submit there)
  drop_bare_actions  turns any button with no project tie into plain words (never a blank-chat tap)
  renderer_honours_ties  the one switch: does the installed drawing tool carry a button's project to its chat?
  notice_tab         the one-line tab drawn in place of a part that could not be built
  isolate_bad_tabs   when the GenUI checker refuses one tab, swap in a notice for that tab only and keep the rest
"""
import json
import os
import re
from pathlib import Path
from typing import Any

from . import paths, safety
from .detail_safety import is_project_tie
from .home_guard import NO_HOME

INTERNAL_ADDRESS = re.compile(r'\b(?:[pt]_[0-9a-z]{6,}|(?:local-)?[a-f0-9]{4,}(?:-[a-f0-9]{4,}){2,4}|local-[a-f0-9]{8,}|[a-f0-9]{8,})\b', re.I)
AUTO_CHAT_TITLE = re.compile(r'(?:\s*[—–·]\s*)?\bchat [A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d\d(?::\d\d)?(?:\s*[AP]M)?\b', re.I)
# Keys whose values are addresses, not prose: the sweep must never touch them.
NONDISPLAY = {'session', 'project_id', 'key', 'id', 'draft', 'url', 'href', 'src', 'image', 'type', 'color',
              'family_key', 'move', 'tab', 'run', 'open', 'kind', 'unit', 'state', 'tone', 'icon', 'style'}


def plain_words(text, fallback='Details'):
    cleaned = AUTO_CHAT_TITLE.sub('', INTERNAL_ADDRESS.sub('', text))
    if cleaned == text:
        return text
    cleaned = re.sub(r'\s*[—–·](?:\s*[—–·])+\s*', ' ', cleaned)
    cleaned = re.sub(r'^[\s—–·]+|[\s—–·]+$', '', cleaned)
    return re.sub(r'\s+', ' ', cleaned).strip() or fallback


def plain_board(value: Any) -> Any:
    """Sweep nested prose, including tables and folded sections, without changing action addresses."""
    if isinstance(value, dict):
        return {k: (v if k in NONDISPLAY else plain_board(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [plain_board(v) for v in value]
    return plain_words(value) if isinstance(value, str) else value


def _text(value):
    return {'type': 'text', 'text': value}


def _action_rows(buttons):
    return [{'type': 'actions', 'items': buttons[i:i + 3]} for i in range(0, len(buttons), 3)]


def _clip(text, limit):
    data = text.encode('utf-16-le')
    return text if len(data) <= limit * 2 else data[:(limit - 1) * 2].decode('utf-16-le', 'ignore').rstrip() + '…'


def conversation_only(blocks, homes=None, opens_ok=True):
    """A saved board can render inside a chat: an ordinary action must not submit there. Routed buttons
    (open a chat, draft into one) stay; the rest become a plain line telling the reader to ask in chat.
    With `homes` (project id -> live home chat, see home_guard), a project button opens that chat directly, and one
    whose project has no live home chat says so and sends nothing."""
    result = []
    for block in blocks:
        if block['type'] == 'actions':
            routed, guidance = [], []
            for item in block['items']:
                if not opens_ok and (item.get('open') in ('session', 'home', 'new') or item.get('project_id')):
                    if item.get('project_id') and homes is not None and not (homes.get(item['project_id']) or {}).get('home_session'):
                        guidance.append(_text(item['label'] + ' — ' + NO_HOME))
                    if not any(g.get('text') == sidebar_chats_text() for g in guidance):
                        guidance.append(_text(sidebar_chats_text()))
                elif item.get('move') or item.get('open') in ('session', 'home', 'new') or (
                        isinstance(item.get('draft'), dict) and item['draft'].get('session')):
                    routed.append(item)
                elif item.get('project_id') and homes is not None and not (homes.get(item['project_id']) or {}).get('home_session'):
                    guidance.append(_text(item['label'] + ' — ' + NO_HOME))
                elif item.get('project_id') and homes is not None:
                    routed.append(dict(label=_clip('Open chat: ' + item['label'], 40), run='Open chat',
                                       open='session', session=homes[item['project_id']]['home_session']))
                elif item.get('project_id'):
                    routed.append(dict(label=_clip('Open chat: ' + item['label'], 40), run='Open chat',
                                       project_id=item['project_id'], open='home'))
                else:
                    guidance.append(_text(item['label'] + ' — ask Hermes in a chat.'))
            result.extend([*_action_rows(routed), *guidance])
        elif 'children' in block:
            result.append(dict(block, children=conversation_only(block['children'], homes, opens_ok)))
        elif block['type'] == 'tabs':
            result.append(dict(block, tabs=[dict(t, children=conversation_only(t['children'], homes, opens_ok)) for t in block['tabs']]))
        else:
            result.append(block)
    return result


TIE_CAPABILITY = 'action_project_tie'
UNHONOURED_NOTE = ' — ask in your project\'s chat.'


OPEN_CAPABILITY = 'action_session_open'
SIDEBAR_CHATS = 'Your project chats are in the sidebar'


def sidebar_chats_text(name=None):
    """Fixed words for a chat control the renderer cannot honour. Only the project's own tab name may be added, and
    it is dropped when the sentence would be longer than the measured 0.4.0 limit. No ids, no commands."""
    name = ' '.join(str(name or '').split())
    if name and re.fullmatch(r'[\w .&\-]{1,60}', name):
        out = f'{SIDEBAR_CHATS} under {name}.'
        if len(out) <= SUBTITLE_LIMIT:
            return out
    return SIDEBAR_CHATS + '.'


def renderer_honours_session_open(plugin_root=None):
    """True only when the installed drawing tool says a button can open an existing chat or start a chat filed under a
    project without sending any text. Its own capability, separate from project ties: public hermes-genui 0.4.0 keeps
    only a button's label and message, so there such a tap would send text into the current chat. Declared as true under
    "action_session_open" in <plugin folder>/capabilities.json. Missing, unreadable or unclear means no."""
    try:
        root = Path(plugin_root or os.environ.get('HERMES_GENUI_PLUGIN') or paths.hermes_home() / 'plugins' / 'hermes-genui')
        data = json.loads((root / 'capabilities.json').read_text(encoding='utf-8'))
        return isinstance(data, dict) and data.get(OPEN_CAPABILITY) is True
    except (OSError, ValueError, TypeError):
        return False


def renderer_honours_ties(plugin_root=None):
    """True only when the installed drawing tool says it carries an action's project to its chat.

    A capability, never a version number: public hermes-genui 0.4.0 keeps only a button's label and message and
    drops its project, so a tap there opens a general chat. The tool declares the capability by listing
    "action_project_tie" as true in <plugin folder>/capabilities.json. Anything missing, unreadable or unclear
    means no. This is the one place to change when a public GenUI carries project ties."""
    try:
        root = Path(plugin_root or os.environ.get('HERMES_GENUI_PLUGIN') or paths.hermes_home() / 'plugins' / 'hermes-genui')
        data = json.loads((root / 'capabilities.json').read_text(encoding='utf-8'))
        return isinstance(data, dict) and data.get(TIE_CAPABILITY) is True
    except (OSError, ValueError, TypeError):
        return False


def _unhonoured(node):
    """Outside a chat, with a renderer that drops project ties: a tap that would send, fill or open by project
    (not an existing chat) could land in a general chat. Tied or not, it must become plain words."""
    if not isinstance(node, dict) or not any(k in node for k in ('run', 'draft', 'open')):
        return False
    if node.get('open') == 'session' and node.get('session'):
        return False
    if isinstance(node.get('draft'), dict) and node['draft'].get('session') and 'run' not in node and 'open' not in node:
        return False
    return True


def _untied_draft(node):
    """A draft that names neither a chat nor a project: filling it from the sidebar would open a general chat."""
    d = node.get('draft') if isinstance(node, dict) else None
    return isinstance(d, dict) and not (d.get('session') or is_project_tie(d.get('project')))


OPEN_RESULT = re.compile(r'^/cat open (\d{1,2})$')


def _open_result_n(node):
    """The row number when this node is a Finished row's "open the result" control (a draft of /cat open <n>), else None."""
    d = node.get('draft') if isinstance(node, dict) and isinstance(node.get('draft'), dict) else {}
    m = OPEN_RESULT.match(str(d.get('text') or '').strip())
    return int(m.group(1)) if m else None


def _bare(node, ties_ok=True, in_chat=True, opens_ok=True):
    """True when a tappable node has no destination (see pm_board.route_problems): it would open a blank chat.
    With ties_ok False, a tie the renderer cannot carry counts as no destination too. Out of a chat (in_chat False)
    a draft with no chat and no project is bare even when the renderer carries ties: a tie capability cannot
    carry a tie that is not there."""
    if _open_result_n(node) is not None:
        return not opens_ok      # the open-result control is drawn only when the renderer says it can open (the one capability)
    if not opens_ok and isinstance(node, dict) and (node.get('open') in ('session', 'new') or (
            isinstance(node.get('draft'), dict) and node['draft'].get('session'))):
        return True      # a chat-opening control the renderer cannot honour: no button, no chat id left behind
    if not ties_ok and _unhonoured(node):
        return True
    if not isinstance(node, dict) or not any(k in node for k in ('run', 'draft', 'open')):
        return False
    if not in_chat and 'draft' in node and _untied_draft(node):
        return True
    if node.get('open') in ('home', 'new'):
        return not is_project_tie(node.get('project_id'))
    if node.get('open') == 'session':
        return not node.get('session')
    if 'run' in node:
        return not is_project_tie(node.get('project_id'))
    d = node.get('draft') if isinstance(node.get('draft'), dict) else {}
    return 'draft' in node and not (d.get('session') or is_project_tie(d.get('project')) or str(d.get('text') or '').strip())


GUIDANCE = {  # the whole set: short fixed sentences. The only command is /cat status; no ids, no names, nothing from hidden fields
    'result': 'Ask about this result in {where}.',
    'choice': '{kind}needs your choice \u00b7 type /cat status',
    'night': 'needs your choice \u00b7 type /cat status',
    'switch': 'type /cat status to change',
    'other': 'Ask about this in {where}.',
}
OPEN_SENTENCE = ' \u00b7 type /cat open {n}'     # after the file name: the action that really works in CAT (cat_chat: /cat open <row number>)
SUBTITLE_LIMIT = 160   # what public hermes-genui 0.4.0 shows of a row subtitle before cutting it
_PENDING_SUBTITLE = re.compile(r'^([a-z][a-z \-]{0,30}) \u00b7 needs your choice$')


def _guidance(node):
    """Truthful words for a control that is no longer tappable. Picks one fixed sentence by the kind of control;
    the draft text is only read to choose, never copied (it can hold a command, a code or a job id). Only the row's
    own already-visible kind word (idea, decision ...) is reused. Too long: drop 'needs your choice', keep the command."""
    d = node.get('draft') if isinstance(node.get('draft'), dict) else {}
    text = str(d.get('text') or '').strip().lower()
    n = _open_result_n(node)
    if n is not None:      # the file name already on the row, then one fixed sentence; no ids, no folder
        tail = OPEN_SENTENCE.format(n=n)
        name = ' '.join(str(node.get('subtitle') or '').split())
        return _clip(name, SUBTITLE_LIMIT - len(tail)) + tail if name else tail.lstrip(' \u00b7')
    tied = is_project_tie(node.get('project_id')) or is_project_tie(d.get('project'))
    where = 'your project chat' if tied else 'any chat'
    kind = ''
    if text.startswith('open the result'):
        which = 'result'
    elif text.startswith(('/cat keep', '/cat skip')):
        which = 'night'
    elif text.startswith(('/cat add', '/cat idea', '/cat decision', '/cat todo', '/cat project')):
        which = 'choice'
        m = _PENDING_SUBTITLE.match(str(node.get('subtitle') or ''))
        kind = m.group(1) + ' \u00b7 ' if m else ''
    elif text.startswith('/cat'):
        which = 'switch'
    else:
        which = 'other'
    out = GUIDANCE[which].format(where=where, kind=kind)
    if len(out) > SUBTITLE_LIMIT:
        out = 'type /cat status'
    return out


def _split_actions(block, ties_ok=True, in_chat=True, opens_ok=True):
    """An actions block, as [the block with its tied buttons] + [one plain line per bare button].
    A chat-opening button the renderer cannot honour becomes one fixed sentence (never its label or ids)."""
    items = block['items']
    keep = [drop_bare_actions(i, ties_ok, in_chat, opens_ok) for i in items if not _bare(i, ties_ok, in_chat, opens_ok)]
    plain, said = [], False
    for i in items:
        if not _bare(i, ties_ok, in_chat, opens_ok):
            continue
        if not opens_ok and i.get('open') in ('session', 'new'):
            if not said:
                plain.append(_text(sidebar_chats_text())); said = True
        elif str(i.get('label') or '').strip():
            plain.append(_text(str(i['label']).strip() + ('' if _bare(i, True, in_chat) else UNHONOURED_NOTE)))
    return ([dict(block, items=keep)] if keep else []) + plain


def drop_bare_actions(value, ties_ok=True, in_chat=True, opens_ok=True):
    """Last guard before the reader: an action button with no project tie (or, when ties_ok is False, one the renderer would not carry to its
    project) becomes its plain label, and any other untied send or open is removed from its row, with the row's
    wording rewritten so nothing promises a tap. Out of a chat (in_chat False) an untied draft is removed too, even
    with ties_ok. Fail closed: the words stay, the blank-chat tap goes."""
    if isinstance(value, list):
        out = []
        for v in value:
            if isinstance(v, dict) and v.get('type') == 'actions' and isinstance(v.get('items'), list):
                out.extend(_split_actions(v, ties_ok, in_chat, opens_ok))
            else:
                out.append(drop_bare_actions(v, ties_ok, in_chat, opens_ok))
        return out
    if not isinstance(value, dict):
        return value
    node = {k: drop_bare_actions(v, ties_ok, in_chat, opens_ok) for k, v in value.items()}
    if _bare(node, ties_ok, in_chat, opens_ok):
        if 'title' in node and 'draft' in node:
            node['subtitle'] = _guidance(node)
        node = {k: v for k, v in node.items() if k not in ('run', 'draft', 'open', 'project_id')}
    return node


def notice_tab(label, text=safety.FALLBACK_TAB):
    return {'label': label, 'children': [{'type': 'heading', 'text': label}, _text(text)]}


_TAB_PATH = re.compile(r'^(\d+)\.tabs\.(\d+)(?:\.|:)')


def isolate_bad_tabs(blocks, checker, rounds=8):
    """Run the checker; for each problem inside one tab, replace just that tab with a notice and check again.
    Returns (blocks, problems left). Problems outside any tab are returned untouched for the caller."""
    blocks = [dict(b) for b in blocks]
    for _ in range(rounds):
        problems = list(checker(blocks))
        if not problems:
            return blocks, []
        hit = False
        for p in problems:
            m = _TAB_PATH.match(str(p))
            if not m:
                continue
            bi, ti = int(m.group(1)), int(m.group(2))
            tabs = blocks[bi].get('tabs') or []
            if ti < len(tabs) and tabs[ti].get('children') != notice_tab(tabs[ti].get('label', 'Tab'))['children']:
                safety.log_once('genui checker', str(p))
                blocks[bi] = dict(blocks[bi], tabs=[*tabs[:ti], notice_tab(tabs[ti].get('label') or 'Tab'), *tabs[ti + 1:]])
                hit = True
        if not hit:
            return blocks, problems
    return blocks, list(checker(blocks))
