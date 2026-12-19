import json
from pathlib import Path

from . import Op
from ...utils.checkout import is_development
from ...utils.opencode.model_catalog import discover_free_model
from ...utils.paths import (
    BASE_CONFIG_FILE, CONFIGS_DIR, CONTX_HOME, CONTX_ROOT, caller_path,
    project_config_path,
)
from ...utils.staging import resolve_harnesses, stage_all


class Setup(Op):
    """
    Configure a workspace -- its config file, docs root and harnesses --
    and stage its instructions.
    """

    kind = "setup"
    bare_args = True

    usage = {
        "do": {
            "usage": "<path> | --name <n> --workspace <path> [options]",
            "args": [
                ("path", "workspace directory (derives name from basename)"),
                ("docs_root", "path to project/repository records"),
                ("harness", "--harness <harness>[,<harness>]: claude, codex, "
                            "opencode (default claude; --planner also works)"),
            ],
            "examples": [
                "/path/to/workspace",
                "/path/to/workspace --harness claude,codex",
            ],
        },
    }

    messages = {"do": "{message}"}


    # Public Methods

    def do(
        self, path: str = None, docs_root: str = None, name: str = None,
        workspace: str = None, harness: str = None, planner: str = None,
    ) -> None:
        selected = harness or planner
        harnesses = selected.split(",") if selected else None
        workspace, project_name = self._resolve_setup_target(path, name, workspace)
        self._check_not_checkout(Path(workspace))
        record_root, cfg_path, cfg = self._resolve_docs_root(
            workspace, docs_root, project_name,
        )
        self._write_workspace_config(
            cfg, cfg_path, workspace, record_root, harnesses,
        )
        self._write_base_config(project_name)
        staged = stage_all(project_name)

        lines = [
            "", "=== contx setup ===", "",
            f"  workspace name: {project_name}",
            f"  config:         {cfg_path}",
            f"  workspace:      {cfg['workspace']}",
            f"  docs root:      {cfg['docs_root']}",
            f"  staged:         {staged}", "",
        ]
        names = ", ".join(h.name for h in resolve_harnesses(cfg))
        lines.append(f"  harnesses:      {names}")
        lines.append(
            "\nNext: start or attach a session, then run `contx sync` to "
            "install the instructions and hooks."
        )
        self._ok("do", message="\n".join(lines))


    # Private Methods

    def _resolve_setup_target(self, path, project_name, workspace) -> tuple:
        if path:
            if workspace:
                self._fail("use either <path> or --workspace, not both.")
            ws = caller_path(path)
            if not ws.is_dir():
                self._fail(f"workspace path '{ws}' is not a directory.")
            workspace = str(ws)
            if project_name is None:
                project_name = ws.name
        elif project_name and workspace:
            ws = caller_path(workspace)
            if not ws.is_dir():
                self._fail(f"workspace '{ws}' is not a directory.")
            workspace = str(ws)
        else:
            self._fail(
                "positional <path> required (`.` for the current directory), "
                "or --name <n> --workspace <path>."
            )
        return workspace, project_name

    def _resolve_docs_root(self, workspace, docs_root, project_name) -> tuple:
        ws = Path(workspace)
        record_root = (
            caller_path(docs_root) if docs_root
            else ws / "docs" / "research"
        )
        cfg_path = project_config_path(project_name)
        cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
        configured_root = cfg.get("docs_root") or cfg.get("research_root")
        if not docs_root and configured_root:
            record_root = Path(configured_root).expanduser().resolve()
        self._check_dev_paths(ws, record_root, cfg_path)
        return record_root, cfg_path, cfg

    def _check_not_checkout(self, workspace: Path) -> None:
        if not is_development(CONTX_ROOT) and workspace.is_relative_to(CONTX_ROOT):
            self._fail(
                f"workspace '{workspace}' is inside the contx checkout "
                f"({CONTX_ROOT}); pass the directory your projects live in."
            )

    def _check_dev_paths(
        self, workspace: Path, docs_root: Path, config_path: Path,
    ) -> None:
        if not is_development(CONTX_ROOT):
            return
        dev_files = (CONTX_ROOT / "files").resolve()
        destinations = (
            workspace, docs_root, config_path, BASE_CONFIG_FILE,
            CONFIGS_DIR, CONTX_HOME,
        )
        if all(p.resolve().is_relative_to(dev_files) for p in destinations):
            return
        self._fail(f"development setup may write only under {dev_files}.")

    def _write_workspace_config(
        self, cfg, cfg_path, workspace, record_root, harnesses,
    ) -> None:
        CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
        cfg["workspace"] = workspace
        cfg["docs_root"] = str(record_root)
        cfg.pop("research_root", None)
        if harnesses is not None:
            try:
                resolve_harnesses({"harnesses": harnesses})
            except ValueError as exc:
                self._fail(str(exc))
            cfg["harnesses"] = list(dict.fromkeys(harnesses))
        free_model = discover_free_model()
        if free_model:
            cfg.setdefault("context_manager_model", free_model)
            cfg.setdefault("context_fallback_model", free_model)
        cfg_path.write_text(json.dumps(cfg, indent=2))

    def _write_base_config(self, project_name: str) -> None:
        base = (
            json.loads(BASE_CONFIG_FILE.read_text())
            if BASE_CONFIG_FILE.exists() else {}
        )
        base.setdefault("default_workspace", project_name)
        launcher_dir = (
            CONTX_ROOT / "files" / "bin" if is_development(CONTX_ROOT)
            else Path.home() / "bin"
        )
        if is_development(CONTX_ROOT):
            base["bin_dir"] = str(launcher_dir)
        else:
            base.setdefault("bin_dir", str(launcher_dir))
        CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
        BASE_CONFIG_FILE.write_text(json.dumps(base, indent=2))
