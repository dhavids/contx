import json
import os
from pathlib import Path

from .checkout import is_development

CONTX_ROOT = Path(__file__).resolve().parents[2]

CONTX_HOME_POINTER_FILE = Path.home() / ".contx_home"


def caller_path(value: str) -> Path:
    """
    Resolve a path the user typed against the directory they ran contx
    from, which the launcher passes as `CONTX_CALLER_CWD`.
    """
    path = Path(value).expanduser()
    base = os.environ.get("CONTX_CALLER_CWD", "").strip()
    return (Path(base) / path if base else path).resolve()


_env_home = os.environ.get("CONTX_HOME", "").strip()
if is_development(CONTX_ROOT):
    dev_files = (CONTX_ROOT / "files").resolve()
    if not dev_files.is_relative_to(CONTX_ROOT):
        raise RuntimeError("Development files directory leaves the checkout")
    CONTX_HOME = Path(_env_home).expanduser() if _env_home else dev_files / "state"
    CONTX_HOME = CONTX_HOME.resolve()
    if not CONTX_HOME.is_relative_to(dev_files):
        raise RuntimeError(f"Development CONTX_HOME must be under {dev_files}")
elif _env_home:
    CONTX_HOME = Path(_env_home).expanduser()
elif CONTX_HOME_POINTER_FILE.exists():
    try:
        _ptr = CONTX_HOME_POINTER_FILE.read_text().strip()
        CONTX_HOME = Path(_ptr).expanduser() if _ptr else Path.home() / ".contx"
    except OSError:
        CONTX_HOME = Path.home() / ".contx"
else:
    CONTX_HOME = Path.home() / ".contx"
del _env_home
RUNTIME_HOME = CONTX_HOME
RUNTIME_DIR = RUNTIME_HOME / "runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR = RUNTIME_HOME / "docs"
SESSIONS_DIR = RUNTIME_HOME / "sessions"
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
LOCKS_DIR = RUNTIME_HOME / "locks"
LOCKS_DIR.mkdir(parents=True, exist_ok=True)
BACKUPS_DIR = RUNTIME_HOME / "backups"
DOCS_COPY_DIR = RUNTIME_HOME / ".docs"
BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR = CONTX_ROOT / "templates"
CONFIGS_DIR = RUNTIME_HOME / "configs"
BASE_CONFIG_FILE = CONFIGS_DIR / "base.json"


# Session-scoped paths
SESSION_DIR = CONTX_HOME
TRASH_DIR = CONTX_HOME / ".trash"

LOGS_DIR = RUNTIME_HOME / "logs"
RUNTIME_LOG = RUNTIME_DIR / "runtime.log"
TALLY_FILE = RUNTIME_DIR / "tally.json"
TALLY_LOCK_FILE = RUNTIME_DIR / "tally.lock"
RUNTIME_LOG_MAX_BYTES = 5 * 1024 * 1024
RUNTIME_LOG_GENERATIONS = 3

LOGS_DIR.mkdir(parents=True, exist_ok=True)


DAEMON_PID_FILE = RUNTIME_DIR / "daemon.pid"
DAEMON_STATE_FILE = RUNTIME_DIR / "daemon.state"
DAEMON_LOCK_FILE = RUNTIME_DIR / "daemon.lock"
OPENCODE_STATUS_FILE = RUNTIME_DIR / "opencode_status.json"

_config_cache: dict | None = None
_config_cache_stat: tuple | None = None


def _resolve_contx_home() -> Path:
    """
    Resolve the CONTX_HOME directory: $CONTX_HOME env var >
    ~/.contx_home pointer file > ~/.contx default.

    The pointer file lives at a fixed location outside the relocatable
    directory itself, and is what `contx update-home` rewrites when
    relocating.
    """
    if is_development(CONTX_ROOT):
        return CONTX_HOME
    env_val = os.environ.get("CONTX_HOME", "").strip()
    if env_val:
        return Path(env_val).expanduser()
    if CONTX_HOME_POINTER_FILE.exists():
        try:
            pointer_val = CONTX_HOME_POINTER_FILE.read_text().strip()
            if pointer_val:
                return Path(pointer_val).expanduser()
        except OSError:
            pass
    return Path.home() / ".contx"


def session_dir(session_id: str) -> Path:
    return SESSIONS_DIR / session_id


def session_ctx_counters_path(session_id: str, harness_id: str) -> Path:
    return (
        session_dir(session_id) / "ctx" / "windows" / harness_id
        / "counters.json"
    )


def session_ctx_root(session_id: str) -> Path:
    """
    Return the session's context workspace root.
    """
    return session_dir(session_id) / "ctx"


def session_ctx_dir(session_id: str, ccsid: str) -> Path:
    """
    Return the per-window context-manager state directory.
    """
    return session_ctx_root(session_id) / "windows" / ccsid


def session_ctx_jobs_dir(session_id: str) -> Path:
    """
    Return the session-wide context job directory.
    """
    return session_ctx_root(session_id) / "jobs"


def session_ctx_transcript_path(session_id: str, ccsid: str) -> Path:
    return session_ctx_dir(session_id, ccsid) / "transcript.txt"


def session_ctx_touched_path(session_id: str, ccsid: str) -> Path:
    """
    Per-window pending-paths file (item 14): paths the planner explicitly
    reported touching, queued here until the next context-manager dispatch
    picks them up.
    """
    return session_ctx_dir(session_id, ccsid) / "touched.json"


def _read_config(workspace_name: str = None) -> dict:
    """
    Read base config merged with a workspace config: `workspace_name`
    if given, else base's own `default_workspace`. Base keys are
    overridden by workspace keys.
    """
    global _config_cache, _config_cache_stat
    if not BASE_CONFIG_FILE.exists():
        return {}
    use_cache = workspace_name is None
    # Only the no-arg result is cached, keyed on both files it is built from
    stat_tuple = _stat_pair(BASE_CONFIG_FILE) if use_cache else None
    if use_cache and _config_cache is not None:
        base_name = _config_cache.get("default_workspace", "")
        if _config_cache_stat == stat_tuple + _stat_pair(
            CONFIGS_DIR / f"{base_name}.json",
        ):
            return _config_cache
    with open(BASE_CONFIG_FILE) as f:
        base = json.load(f)
    ws_name = base.get("default_workspace", "") if use_cache else workspace_name
    merged = {**base, **get_workspace_config(ws_name)} if ws_name else base
    if use_cache:
        _config_cache = merged
        _config_cache_stat = stat_tuple + _stat_pair(CONFIGS_DIR / f"{ws_name}.json")
    return merged


def _stat_pair(path) -> tuple:
    """
    A file's (mtime, size), or (0, 0) when it does not exist.
    """
    try:
        st = os.stat(path)
    except OSError:
        return (0, 0)
    return (st.st_mtime, st.st_size)


def path_may_exist(path) -> bool:
    """
    False only when `path` is known to be missing; a path behind an
    unreadable directory counts as present.
    """
    try:
        return Path(path).exists()
    except PermissionError:
        return True


def get_workspace_config(workspace_name: str) -> dict:
    """
    Read workspace-scoped config from
    ~/.contx/configs/<workspace_name>.json.

    Returns {} if missing.
    """
    if not workspace_name:
        return {}
    p = CONFIGS_DIR / f"{workspace_name}.json"
    if p.exists():
        with open(p) as f:
            return json.load(f)
    return {}


def get_project_config(project_name: str) -> dict:
    """
    Read per-project config from ~/.contx/configs/<project_name>.json.

    Returns {} if missing.
    """
    if not project_name:
        return {}
    p = CONFIGS_DIR / f"{project_name}.json"
    if p.exists():
        with open(p) as f:
            return json.load(f)
    return {}


def project_config_path(project_name: str):
    return CONFIGS_DIR / f"{project_name}.json"


def get_model_chain(config: dict, key: str = "context_manager_model") -> list:
    """
    Ordered, deduplicated list of models to try for a background
    context-manager task: config[key] -> config["context_fallback_model"].
    Empty if none are configured.
    """
    candidates = [config.get(key), config.get("context_fallback_model")]
    seen = set()
    chain = []
    for m in candidates:
        if m and m not in seen:
            seen.add(m)
            chain.append(m)
    return chain


def staged_dir(project_name: str):
    return RUNTIME_DIR / "staged" / project_name


def get_self_path() -> Path:
    """
    Return the staged self.md for the configured workspace.
    """
    config = _read_config()
    ws_name = config.get("default_workspace", "")
    if ws_name:
        return staged_dir(ws_name) / "self.md"
    return staged_dir("_workspace") / "self.md"


def resolve_general_instruction_path(session_id: str | None) -> Path | None:
    """
    The workspace instruction file of the calling window's harness, else of
    the harness the session last recorded a window for, else None.
    """
    from ..harness import HARNESSES, current
    from .session.resolver import _parse, session_file

    harness, _ = current()
    if harness is None and session_id:
        data = _parse(session_file(session_id))
        harness = next((h for h in HARNESSES if data.get(h.session_key)), None)
    ws_name = _read_config().get("default_workspace", "")
    workspace = get_workspace_config(ws_name).get("workspace") if ws_name else None
    if harness is None or not harness.instruction_file or not workspace:
        return None
    return Path(workspace) / harness.instruction_file


def get_workspace_path() -> Path:
    """
    Return workspace from workspace config, else fall back to
    documentation root parent or CONTX_HOME.
    """
    config = _read_config()
    default_ws = config.get("default_workspace")
    if default_ws:
        ws_config = get_workspace_config(default_ws)
        v = ws_config.get("workspace")
        if v:
            return Path(v)
    v = config.get("docs_root")
    if v:
        return Path(v).parent
    return DOCS_DIR.parent


def _resolve_docs_root() -> str | None:
    config = _read_config()
    ws_name = config.get("default_workspace", "")
    root = None
    if ws_name:
        workspace = get_workspace_config(ws_name)
        root = workspace.get("docs_root")
    if not root:
        root = config.get("docs_root")
    return root


def context_path(session_id: str) -> Path:
    """
    Return session-scoped context file path.
    """
    return session_dir(session_id) / "context.md"


def context_lock_path(session_id: str) -> Path:
    """
    Return session-scoped context lock file path.
    """
    return session_dir(session_id) / "context.lock"


def session_ctx_state_path(session_id: str) -> Path:
    """
    Return the session-scoped context-manager state file: ctx_status,
    last dispatch result, per-target sync timestamps, and the per-window
    transcript cursor/touched-entries map. It is guarded by its own lock
    (ctx_state_lock_path).
    """
    return session_dir(session_id) / "ctx_state.json"


def ctx_state_lock_path(session_id: str) -> Path:
    """
    Return the session-scoped ctx_state.json lock file path, separate
    from context.md's own lock (context_lock_path).
    """
    return session_dir(session_id) / "ctx_state.lock"
