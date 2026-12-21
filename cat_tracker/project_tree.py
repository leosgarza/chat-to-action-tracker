"""Project hierarchy from Hermes Projects (projects.parent_id). Pure: takes rows, returns families."""
from dataclasses import dataclass

CLOSED = {'done', 'archived'}


@dataclass
class Tree:
    names: dict      # project id -> name
    status: dict     # project id -> active | parked | done | archived
    parent: dict     # project id -> parent id or None
    order: list      # ids in the order given

    def root_of(self, pid):
        seen = set()
        while self.parent.get(pid) in self.names and pid not in seen:
            seen.add(pid)
            pid = self.parent[pid]
        return pid

    def families(self):
        """{root id: [root, then its descendants]}: a sub-project's numbers belong on its parent's tab."""
        out = {}
        for pid in self.order:
            out.setdefault(self.root_of(pid), []).append(pid)
        return {root: sorted(ids, key=lambda i: (i != root, self.order.index(i))) for root, ids in out.items()}


def build(projects):
    names = {p['project_id']: p.get('name') for p in projects}
    return Tree(names=names, status={p['project_id']: p.get('status') or 'active' for p in projects},
                parent={p['project_id']: p.get('parent_id') for p in projects},
                order=[p['project_id'] for p in projects])
