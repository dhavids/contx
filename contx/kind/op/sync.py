from pathlib import Path

from . import Op
from ...utils.memory.names import name_notices
from ...utils.paths import _read_config, get_workspace_config
from ...utils.staging import resolve_harnesses, stage_all
from ...utils.session.resolver import _parse as _parse_session, resolve as resolve_session


class Sync(Op):
    """
    Re-stage the active session's workspace instructions and install them,
    with each configured harness's hooks, into the workspace.
    """

    kind = "sync"

    usage = {
        "do": {
            "usage": "", "args": [], "examples": [""],
            "purpose": "Stage and install workspace instructions and hooks",
            "group": "record",
        },
    }

    messages = {"do": "{message}"}


    # Public Methods

    def do(self) -> None:
        workspace_name = self._active_workspace()
        if not workspace_name:
            self._fail("no active session. Run `contx session start <name>` first.")
        config = get_workspace_config(workspace_name)
        if not config.get("workspace"):
            self._fail(
                f"~/.contx/configs/{workspace_name}.json missing `workspace`. "
                f"Run `contx setup` first."
            )
        try:
            harnesses = resolve_harnesses(config)
        except ValueError as exc:
            self._fail(str(exc))
        staged = stage_all(workspace_name)
        workspace = Path(config["workspace"])
        written = []
        for harness in harnesses:
            written += harness.install(workspace, staged)
        lines = [
            f"staged: {staged}", f"workspace: {workspace}",
            f"harnesses: {', '.join(h.name for h in harnesses)}",
        ]
        lines += [f"installed: {path}" for path in dict.fromkeys(written)]
        lines += [f"⚠ {text}" for h in harnesses for text in h.notices(workspace)]
        lines += [""] + self._name_notices(workspace_name)
        lines.append("sync complete — reread the instruction file if it changed")
        self._ok("do", message="\n".join(lines))


    # Private Methods

    def _name_notices(self, workspace_name: str) -> list:
        """
        Warnings for project/subproject names that are reserved or
        used twice; never fails the sync.
        """
        try:
            notices = name_notices(workspace_name)
        except Exception:
            return []
        return [f"⚠ {notice}" for notice in notices] + ([""] if notices else [])

    def _active_workspace(self) -> str | None:
        session_id, session_path, source = resolve_session(mode="refresh")
        if session_id is None:
            return None
        data = _parse_session(session_path)
        workspace_name = (
            data.get("workspace") or _read_config().get("default_workspace", "")
        )
        return workspace_name or None
