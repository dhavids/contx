"""
Import an owrap home into the contx home: workspace configs without the
runner's keys, sessions with their context and window marks, and window
pointers. Copies only, so owrap keeps working; records in each workspace's
docs root are shared and need no import.
"""
import json
import os
import shutil
from pathlib import Path

from .paths import BASE_CONFIG_FILE, CONFIGS_DIR, SESSIONS_DIR

# owrap config keys contx has no use for
DROPPED_KEYS = {
    "owrap_runner_enabled", "runner_allow_all", "runner_use_oread",
    "permit_bypass_all", "context_injection_enabled", "use_multiple_servers",
    "max_servers", "min_servers", "max_requests_per_server", "idle_shutdown_s",
    "runner_model", "daemon_default_model", "stall_notify_s", "watchdog_poll_s",
    "msg_kill_s", "task_kill_s", "exec_kill_s", "role_files",
}
RENAMED_KEYS = {"owrap_context_manager_enabled": "contx_context_manager_enabled"}
# Session files and folders worth keeping; the rest belonged to the runner
SESSION_ITEMS = (".session", "context.md", "ctx_state.json", "transcript.txt")
WINDOW_DIRS = ("claude", "codex", "opencode")


def owrap_home(path: str = None) -> Path:
    """
    The owrap home to import: `path`, else `$OWRAP_HOME`, else the path in
    `~/.owrap_home`, else `~/.owrap`.
    """
    if path:
        return Path(path).expanduser()
    if os.environ.get("OWRAP_HOME"):
        return Path(os.environ["OWRAP_HOME"]).expanduser()
    pointer = Path.home() / ".owrap_home"
    if pointer.is_file() and pointer.read_text().strip():
        return Path(pointer.read_text().strip()).expanduser()
    return Path.home() / ".owrap"


def import_owrap(home: Path, check: bool = False) -> list:
    """
    Copy `home`'s configs, sessions and window pointers into the contx
    home, skipping anything contx already has; with `check`, only report.
    Returns the report lines.
    """
    if not (home / "configs").is_dir() and not (home / "sessions").is_dir():
        raise ValueError(f"no owrap home at {home}")
    lines = [f"owrap home: {home}"]
    lines += _import_configs(home / "configs", check)
    lines += _import_sessions(home / "sessions", check)
    lines += _import_windows(home / "sessions" / "_index", check)
    return lines


def convert_config(data: dict) -> dict:
    """
    An owrap workspace or base config as contx reads it: runner keys
    dropped, renamed keys moved, the planner harnesses as `harnesses`.
    """
    result = {}
    for key, value in data.items():
        if key in DROPPED_KEYS:
            continue
        result[RENAMED_KEYS.get(key, key)] = value
    planners = (result.pop("role_harnesses", None) or {}).get("planner")
    if planners and "harnesses" not in result:
        result["harnesses"] = planners
    return result


def _import_configs(source: Path, check: bool) -> list:
    lines = []
    for path in sorted(source.glob("*.json")) if source.is_dir() else ():
        if path.stem.endswith("_permit"):
            continue
        base = path.name == "base.json"
        dest = BASE_CONFIG_FILE if base else CONFIGS_DIR / path.name
        try:
            converted = convert_config(json.loads(path.read_text()))
        except (OSError, ValueError) as exc:
            lines.append(f"config {path.name}: skipped, unreadable ({exc})")
            continue
        current = json.loads(dest.read_text()) if dest.exists() else {}
        added = {k: v for k, v in converted.items() if k not in current}
        if not added:
            lines.append(f"config {path.name}: nothing new")
            continue
        lines.append(f"config {path.name}: {len(added)} key(s) -> {dest}")
        if not check:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps({**current, **added}, indent=2))
    return lines


def _import_sessions(source: Path, check: bool) -> list:
    from ..ctx.context import create_context

    imported, skipped = [], []
    for folder in sorted(source.iterdir()) if source.is_dir() else ():
        if not (folder / ".session").is_file():
            continue
        dest = SESSIONS_DIR / folder.name
        if dest.exists():
            skipped.append(folder.name)
            continue
        imported.append(folder.name)
        if check:
            continue
        dest.mkdir(parents=True)
        for name in SESSION_ITEMS:
            if (folder / name).is_file():
                shutil.copy2(folder / name, dest / name)
        if (folder / "ctx" / "windows").is_dir():
            shutil.copytree(folder / "ctx" / "windows", dest / "ctx" / "windows")
        create_context(folder.name)
    lines = [f"sessions: {len(imported)} imported" + (
        f" ({', '.join(imported)})" if imported else ""
    )]
    if skipped:
        lines.append(f"sessions already in contx, left alone: {', '.join(skipped)}")
    return lines


def _import_windows(source: Path, check: bool) -> list:
    count = 0
    for harness in WINDOW_DIRS:
        directory = source / harness
        for pointer in sorted(directory.iterdir()) if directory.is_dir() else ():
            dest = SESSIONS_DIR / "_index" / harness / pointer.name
            sid = pointer.read_text().strip() if pointer.is_file() else ""
            if not sid or dest.exists():
                continue
            # A check run imports no sessions, so their folders may not exist yet
            if not check and not (SESSIONS_DIR / sid).is_dir():
                continue
            count += 1
            if not check:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(sid)
    return [f"window pointers: {count} imported"]
