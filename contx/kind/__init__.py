# Imported last -- each kind module imports its base class from this package.
from ..actions import Actions, added, supports
from ..actions.modify import Modify
from .run import Run
from .dispatch.ctx import Ctx
from .dispatch.pctx import Pctx
from .dispatch.request import Request
from .entry.decision import Decision
from .entry.todo import Todo
from .op.config import Config
from .op.migrate import Import
from .op.model import Model
from .op.self import Self
from .op.setup import Setup
from .op.stat import Stat
from .op.sync import Sync
from .op.update import Update
from .record.backup import Backup
from .record.branch import Branch
from .record.repository import Repository
from .record.subproject import Subproject
from .run.daemon import Daemon
from .run.project import Project
from .run.session import Session

KIND_REGISTRY = {
    "todo": Todo,
    "decision": Decision,
    "project": Project,
    "session": Session,
    "daemon": Daemon,
    "ctx": Ctx,
    "pctx": Pctx,
    "request": Request,
    "stat": Stat,
    "setup": Setup,
    "import": Import,
    "sync": Sync,
    "update": Update,
    "model": Model,
    "config": Config,
    "self": Self,
    "backup": Backup,
    "repository": Repository,
    "subproject": Subproject,
    "branch": Branch,
}

KIND_ALIASES = {}

MODIFY_VERBS = added(Modify, Actions)
RUN_VERBS = added(Run, Modify)


def _build_action_registry() -> dict:
    """
    Map each resolvable action to every kind that supports it:
    every shared `Modify`/`Run` verb, plus any other action a kind
    documents in its own `usage` dict (e.g. `do`, `Ctx.template`).
    """
    registry = {}
    for kind_name, cls in KIND_REGISTRY.items():
        for action in MODIFY_VERBS | RUN_VERBS:
            base = Run if action in RUN_VERBS else Modify
            if supports(cls, action, base):
                registry.setdefault(action, []).append(kind_name)
        for action in getattr(cls, "usage", {}):
            if action not in MODIFY_VERBS | RUN_VERBS:
                registry.setdefault(action, []).append(kind_name)
    return registry


ACTION_REGISTRY = _build_action_registry()
