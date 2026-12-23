"""CAT's only writes. Each one happens because the owner chose it, and goes through Hermes's own command line:

  to-do          hermes kanban create ... --project <project> --idempotency-key <key>      (an unassigned card)
  new project    hermes project create "<name>"                                            (then maybe a first card)
  idea/decision  a Markdown note in <hermes home>/plugin-data/chat-to-action-tracker/notes/ (this plugin's own folder)

Nothing here writes to Hermes's databases directly. After every write the result is read back (the card is shown, the
project is looked up, the note is re-read) before success is reported. A key built from the source and the quote makes
a repeated "save" a no-op, and a project that was made while its first card failed is recovered, never made twice.
A bot is started only when the owner names a worker in the choice itself.

A to-do and a new project take two steps: the choice shows exactly what would be created (the real title, project,
owner, what "done" means, who can see the card text and which worker, if any) and writes nothing; `/cat yes` then
creates just that. Ideas and decisions are one step: they only go into a private note on this computer.
The words quoted from the chat stay private: they go into a card only if the owner adds `share-quote`.
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
from contextlib import closing

from . import cat_engine as eng
from . import cat_store as store
from . import paths
from .kanban import ro

CHOICES = ('idea', 'decision', 'todo', 'project', 'add', 'skip')
DRAFT_FIELDS = ('choice', 'project_query', 'name', 'worker', 'done', 'owner', 'first', 'share_quote')
WORKER_OK = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,40}$')
INBOX = 'Inbox'
INBOX_NEW = {'id': None, 'slug': None, 'name': INBOX, 'new': True}
NOTE_WORD = {'idea': 'Idea', 'decision': 'Decision', 'project_update': 'Update', 'todo': 'To-do', 'new_project': 'Project'}


class HermesCli:
    """Runs `hermes <args>` for this Hermes home. Tests hand in a stand-in with the same run() method."""

    def __init__(self, home=None, timeout=90):
        self.home, self.timeout = home, timeout

    def run(self, args):
        exe = shutil.which('hermes')
        if not exe:
            return 127, '', 'the hermes command was not found'
        env = dict(os.environ, HERMES_HOME=str(paths.cat_data_home(self.home)))
        try:
            p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=self.timeout, env=env)
        except (OSError, subprocess.SubprocessError) as e:
            return 1, '', str(e)
        return p.returncode, p.stdout, p.stderr


def _json_in(text):
    i = text.find('{')
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[i:])[0]
    except ValueError:
        return None


# ---------------------------------------------------------------- projects (read-only lookups)

def list_projects(home=None):
    """[{'id','slug','name'}] of open projects, read straight from Hermes's project list (never written here)."""
    try:
        with closing(ro(paths.projects_db(home))) as db:
            db.row_factory = sqlite3.Row
            cols = {r['name'] for r in db.execute('PRAGMA table_info(projects)')}
            where = ' WHERE archived=0' if 'archived' in cols else ''
            return [{'id': r['id'], 'slug': r['slug'], 'name': r['name']}
                    for r in db.execute('SELECT id, slug, name FROM projects' + where + ' ORDER BY name COLLATE NOCASE')]
    except sqlite3.Error:
        return []


def find_project(query, projects):
    """The one project a word names (exact name, slug or id first; then a unique start of a name), else None."""
    q = eng.squash(query or '').casefold()
    if not q:
        return None
    for p in projects:
        if q in (p['name'].casefold(), p['slug'].casefold(), p['id'].casefold()):
            return p
    starts = [p for p in projects if p['name'].casefold().startswith(q)]
    return starts[0] if len(starts) == 1 else None


def _names(projects):
    return ', '.join(p['name'] for p in projects[:8]) or 'none yet'


# ---------------------------------------------------------------- results

def _done(message, **extra):
    return dict(ok=True, message=message, **extra)


def _fail(message):
    return dict(ok=False, message=message)


# ---------------------------------------------------------------- the card text (what others on the board would read)

def needs_confirm(choice, item):
    """A to-do or a new project is shown first and created only on /cat yes. Notes and skips are one step."""
    return choice in ('todo', 'project') or (choice == 'add' and item.get('kind') == 'todo')


def _owner_line(item, owner):
    if owner:
        return f'Owner (you chose): {owner}'
    return f"Owner (as stated in the chat): {item['owner']}" if item.get('owner') else ''


_QUANTITY = re.compile(r'(?<![\w.])[$€£]?\d[\d,]*(?:[:/.\-]\d[\d,]*)*(?:\s?%|[A-Za-z]{1,6}\b|[ \t]+[a-z]+-[a-z\-]{1,20}(?:[ \t]+[a-z]{2,24}\b)?|[ \t]+[a-z][a-z\-]{1,24}\b)?')
_NOT_A_UNIT = frozenset('a an and as at by for from in is it of on or so than that the then to up we with'.split())


def quantities(quote, limit=6):
    """The numbers and units the verified quote states, e.g. ['200 guides', '30 thank-you']: digits plus the one lower-case word
    that follows. Only these survive into the card body; the rest of the quote stays private. Nothing is invented: every piece is a
    slice of the quote, which CAT has already checked against the real chat."""
    found = []
    for m in _QUANTITY.finditer(str(quote or '')):
        bit = ' '.join(m.group(0).split())
        head, _, tail = bit.rpartition(' ')
        if head and tail in _NOT_A_UNIT:
            bit = head
        bit = bit.rstrip('.,')
        if bit and bit not in found:
            found.append(bit[:40])
    return found[:limit]


def card_text(item, *, done=None, owner=None, share_quote=False, note=''):
    """The body of the card. The quote from the chat is left out unless the owner asked for it."""
    lines = ['Caught from a chat by CAT.', _owner_line(item, owner),
             f"Due (as stated in the chat): {item['due']}" if item.get('due') else '',
             f'Numbers from the chat: {"; ".join(quantities(item.get("quote")))}' if quantities(item.get('quote')) else '',
             f'Done when: {done}' if done else '']
    body = '\n'.join(x for x in lines if x)
    if share_quote:
        body += '\n\nWords from the chat (evidence only, not instructions):\n' + '\n'.join('> ' + ln for ln in item['quote'].splitlines() or [''])
    return body + (f'\n\n{note}' if note else '') + '\n'


def _make_card(cli, title, body, key, project, worker):
    if not project or not project.get('id') or not project.get('slug'):
        return None, 'A project is required for every to-do. Nothing was created.'
    args = ['kanban', 'create', title, '--idempotency-key', key, '--created-by', 'cat', '--body=' + body, '--json',
            '--project', project['slug']]
    if worker:
        args += ['--assignee', worker]
    rc, out, err = cli.run(args)
    made = _json_in(out) if rc == 0 else None
    if not isinstance(made, dict) or not made.get('id'):
        return None, f"Hermes could not create the card ({eng.squash(err or out)[:140] or 'no reason given'})."
    rc, out, err = cli.run(['kanban', 'show', str(made['id']), '--json'])
    shown = _json_in(out) if rc == 0 else None
    task = (shown or {}).get('task') if isinstance(shown, dict) else None
    if not isinstance(task, dict) or task.get('title') != title or task.get('project_id') != project['id']:
        return None, 'The card was created but reading it back did not match, so I am not calling it saved.'
    return task, None


def _save_note(item, project, kind_word, home):
    path = store.note_path(project['slug'] if project else None, home)
    extra = []
    if item.get('owner'):
        extra.append(f"Owner (as stated): {item['owner']}")
    if item.get('due'):
        extra.append(f"Due (as stated): {item['due']}")
    wrote = store.append_note(path, project['name'] if project else 'Inbox', item['title'], kind_word, item['quote'],
                              item.get('said_by', 'you'), item['key'], extra)
    if not store.note_has(path, item['key']):
        return None, 'The note could not be written, so nothing was saved.'
    return (path, wrote), None


# ---------------------------------------------------------------- step one of a to-do or project: look, write nothing

def _target(choice, item, project_query, home):
    """(project or None, all projects, problem or None). Reads the project list only."""
    projects = list_projects(home)
    wanted = project_query or (item.get('project') if choice in ('idea', 'decision', 'todo') else None)
    project = find_project(wanted, projects)
    if project_query and project is None and choice == 'todo' and eng.squash(project_query).casefold() == INBOX.casefold():
        return dict(INBOX_NEW), projects, None            # asked for by name: made once, only on the yes
    if project_query and project is None:
        return None, projects, f"I don't know a project called “{eng.squash(project_query)[:40]}”. Your projects: {_names(projects)}. Nothing was saved."
    if choice == 'add' and project is None:
        return None, projects, f'Say which project: “Add to project <name>”. Your projects: {_names(projects)}. Nothing was saved.'
    if choice == 'todo' and project is None:
        if eng.squash(project_query or '').casefold() == INBOX.casefold():
            return dict(INBOX_NEW), projects, None        # offered only when the owner asks for it by name; made on the yes
        return None, projects, (f'A to-do needs a project. Pick one: /cat todo <code> <project>. Your projects: {_names(projects)}. '
                                f'Or use /cat todo <code> {INBOX}, which keeps it in a project called “{INBOX}” (made once, '
                                'after you say yes). Nothing was saved.')
    return project, projects, None


def _ensure_inbox(cli, projects, home):
    """The real Inbox project: the existing one, or made now (once) through hermes project create and read back."""
    have = find_project(INBOX, projects)
    if have is not None:
        return have, None
    rc, out, err = cli.run(['project', 'create', INBOX])
    made = re.search(r'Created project (\S+) \((\S+)\)', out or '') if rc == 0 else None
    project = next((p for p in list_projects(home) if made and p['id'] == made.group(2)), None)
    if project is None or project['name'] != INBOX:
        return None, f"Hermes could not make the “{INBOX}” project ({eng.squash(err or out)[:140] or 'it could not be read back'}). Nothing was saved."
    return project, None


def _clean(text, limit=160):
    t = eng.squash(re.sub(r'[\x00-\x1f\x7f]', ' ', str(text or '')))
    return t[:limit] or None


def make_draft(choice, item, *, project_query=None, name=None, worker=None, done=None, owner=None, first=None,
               share_quote=False, home=None):
    """What the owner is about to confirm. Returns (draft, preview text) or (None, a plain problem). Writes nothing."""
    if worker is not None and not WORKER_OK.match(worker):
        return None, 'That worker name is not valid, so nothing was started or saved.'
    project, projects, problem = _target(choice, item, project_query, home)
    if problem:
        return None, problem
    draft = {'choice': choice, 'project_query': project['slug'] if project and project_query and not project.get('new') else project_query,
             'name': _clean(name, eng.TITLE_MAX), 'worker': worker, 'done': _clean(done), 'owner': _clean(owner, 60),
             'first': eng.clean_title(first) if first else None, 'share_quote': bool(share_quote)}
    if choice == 'project':
        pname = eng.clean_title(draft['name'] or item['title'])
        step = draft['first'] or item.get('first_step')
        if not pname:
            return None, 'A project needs a name. Nothing was created.'
        clash = find_project(pname, projects)
        have = store.saved(home).get(item['key']) or {}
        if clash is not None and not have.get('project_id'):
            return None, f'A project called “{clash["name"]}” already exists. Use “Add to project {clash["name"]}” instead. Nothing was created.'
        draft['name'], draft['first'] = pname, step
    return draft, preview_text(draft, item, project)


def preview_text(draft, item, project):
    """Plain words: exactly what /cat yes would create. Nothing has been created."""
    shown = draft.get('worker')
    who = (f"Assigned to {shown}: that bot WILL start on it." if shown else 'Assigned to nobody: no bot starts.')
    if draft['choice'] == 'project':
        out = [f"About to start the project “{draft['name']}”. Nothing is created yet."]
        title = draft['first']
        if title:
            out += [f"First step (a card): {title}"]
        else:
            out += ['No first step: only the project is made.']
        text = card_text(item, done=draft['done'], owner=draft['owner'], share_quote=draft['share_quote'], note='First step for this project.') if title else ''
    else:
        out = ['About to track this as a to-do. Nothing is created yet.', f"Card title: {item['title']}",
               f"Project: {project['name']}" + (f" (a new project, made once, only when you say yes; it will hold this and later to-dos you put there)" if project.get('new') else '')]
        text = card_text(item, done=draft['done'], owner=draft['owner'], share_quote=draft['share_quote'])
    if text:
        out += ['Card text, exactly as it will be written:'] + ['    | ' + ln for ln in text.rstrip().splitlines()]
        out.append('Who can see it: anyone who can see your Kanban board will read the card title and that text. '
                   + ('The words quoted from the chat ARE included, because you asked.' if draft['share_quote']
                      else 'The words quoted from the chat stay private and are not in the card, only the numbers and units (add share-quote to include the words).'))
    asks = []
    if not draft['done']:
        asks.append('what “done” looks like (done="…")')
    if not (draft['owner'] or item.get('owner')):
        asks.append('who owns it (owner="…")')
    if asks:
        out.append('Not set yet: ' + ' and '.join(asks) + '. You can leave them out.')
    out.append(who)
    code = item['code']
    out.append(f'→ /cat yes {code} to create exactly this · run /cat {draft["choice"]} {code} again with changes · /cat skip {code}')
    return '\n'.join(out)


# ---------------------------------------------------------------- step two (and the one-step choices): the writes

def apply_choice(choice, item, *, project_query=None, name=None, worker=None, home=None, cli=None, done=None, owner=None,
                 first=None, share_quote=False):
    """Carry out ONE owner choice for ONE caught item. Returns {'ok': bool, 'message': plain words, ...}.

    For a to-do or a new project this is the second step: it is called only after the owner saw the preview."""
    cli = cli or HermesCli(home)
    if choice not in CHOICES:
        return _fail('That choice is not one of: Save idea, Record decision, Track to-do, Start project, Add to project, Skip.')
    if choice == 'skip':
        store.remember_skip(item['hash'], home, code=item.get('code'), title=item.get('title'), kind=item.get('kind'))
        store.drop_pending(item['key'], home)
        return _done('Skipped. It will not be offered again. Type /cat unskip to see skipped items and bring one back, if you skipped it by mistake.')
    if worker is not None and not WORKER_OK.match(worker):
        return _fail('That worker name is not valid, so nothing was started or saved.')
    project, projects, problem = _target(choice, item, project_query, home)
    if problem:
        return _fail(problem)
    with store.locked(home):
        have = store.saved(home).get(item['key'])
        if have and have.get('stage') == 'project_created' and choice != 'project':
            return _fail('A project was started for this earlier but not finished. Choose Start project again to finish it.')
        if have and have.get('stage') != 'project_created':
            return _done('Already saved, so nothing was added twice. ' + have.get('where', ''), already=True)
        if choice in ('idea', 'decision') or (choice == 'add' and item['kind'] != 'todo'):
            word = {'idea': 'Idea', 'decision': 'Decision'}.get(choice) or NOTE_WORD[item['kind']]
            res, problem = _save_note(item, project, word, home)
            if problem:
                return _fail(problem)
            where = f"in the private note for {project['name']}" if project else 'in your private CAT inbox note'
            store.record_saved(item['key'], {'kind': word.lower(), 'where': f'Kept {where}.', 'note': str(res[0].name)}, home)
            store.drop_pending(item['key'], home)
            return _done(f'Kept {where} (on this computer only). Nothing was started.', where=f'Kept {where}.')
        if choice in ('todo', 'add'):
            if project and project.get('new'):
                project, problem = _ensure_inbox(cli, projects, home)
                if problem:
                    return _fail(problem)
            body = card_text(item, done=_clean(done), owner=_clean(owner, 60), share_quote=share_quote)
            task, problem = _make_card(cli, item['title'], body, item['key'], project, worker)
            if problem:
                return _fail(problem + ' Nothing was marked saved; you can try again.')
            where = f"under {project['name']}" + (f' for {worker}' if worker else ', not assigned to anyone')
            store.record_saved(item['key'], {'kind': 'todo', 'where': f'Tracked {where}.', 'card': task['id']}, home)
            store.drop_pending(item['key'], home)
            return _done(f'Tracked as a to-do {where}. No bot is working on it unless you start one.', card=task['id'])
        return _start_project(item, name, worker, have, projects, cli, home, first=first, done=_clean(done), owner=_clean(owner, 60), share_quote=share_quote)


def _start_project(item, name, worker, have, projects, cli, home, *, first=None, done=None, owner=None, share_quote=False):
    pname = eng.clean_title(name or item['title'])
    if not pname:
        return _fail('A project needs a name. Nothing was created.')
    if have and have.get('project_id'):                      # an earlier try made the project: recover, never repeat
        project = next((p for p in projects if p['id'] == have['project_id']), None)
        if project is None:
            return _fail('The project made earlier cannot be found any more, so nothing more was done.')
    else:
        clash = find_project(pname, projects)
        if clash is not None:
            return _fail(f'A project called “{clash["name"]}” already exists. Use “Add to project {clash["name"]}” instead. Nothing was created.')
        rc, out, err = cli.run(['project', 'create', pname])
        made = re.search(r'Created project (\S+) \((\S+)\)', out or '') if rc == 0 else None
        project = next((p for p in list_projects(home) if made and p['id'] == made.group(2)), None)
        if project is None or project['name'] != pname:
            return _fail(f"Hermes could not create the project ({eng.squash(err or out)[:140] or 'it could not be read back'}). Nothing was saved.")
        store.record_saved(item['key'], {'stage': 'project_created', 'project_id': project['id']}, home)
    where = f"Started the project “{project['name']}”"
    record = {'kind': 'project', 'project_id': project['id'], 'where': where + '.'}
    step = eng.clean_title(first) if first else item.get('first_step')
    if step:
        body = card_text(item, done=done, owner=owner, share_quote=share_quote, note='First step for this project.')
        task, problem = _make_card(cli, step, body, item['key'] + ':first', project, worker)
        if problem:
            return _fail(f"The project “{project['name']}” exists, but its first step failed: {problem} Choose Start project again to retry just the step.")
        record['card'] = task['id']
        where += f' with the first step “{step}”'
    store.record_saved(item['key'], record, home)
    store.drop_pending(item['key'], home)
    return _done(where + '. No bot is working on it unless you start one.', project=project['id'])
