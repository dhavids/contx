import shutil
import time
from datetime import datetime
from pathlib import Path

from ..constants import TRASH_RETENTION_DAYS
from ..paths import (
    TRASH_DIR, SESSIONS_DIR, RUNTIME_DIR, DOCS_DIR,
    session_dir, _read_config,
)

BARE_SESSION_AGE_S = 30 * 60
ORPHAN_AGE_S = 600


def move_to_trash(session_id: str) -> Path:
    """
    Move a session's .session file, docs tree, runtime tree, and context
    files into .trash/[session_id]/. Returns the trash directory path.
    Moves whichever pieces exist.
    """
    trash_dir = TRASH_DIR / session_id
    trash_dir.mkdir(parents=True, exist_ok=True)

    sdir = session_dir(session_id)
    if sdir.exists():
        shutil.move(str(sdir), str(trash_dir / "docs_sessions"))

    runtime = RUNTIME_DIR / session_id
    if runtime.exists():
        shutil.move(str(runtime), str(trash_dir / "runtime"))

    context_dest = trash_dir / "context"
    for suffix in (".md", ".lock"):
        p = DOCS_DIR / f"context_{session_id}{suffix}"
        if p.exists():
            context_dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(context_dest / p.name))

    (trash_dir / "trashed_at").write_text(datetime.now().isoformat())
    return trash_dir


def restore_from_trash(session_id: str) -> None:
    """
    Move a trashed session's files back to their live locations.
    Raises FileNotFoundError if no such trashed session exists.
    """
    trash_dir = TRASH_DIR / session_id
    if not trash_dir.exists():
        raise FileNotFoundError(f"no trashed session '{session_id}' found in {TRASH_DIR}")

    from .resolver import _parse, project_sessions, taken_message
    for record in (trash_dir / "docs_sessions" / ".session", trash_dir / "session"):
        if record.exists():
            project_id = _parse(record).get("project_id")
            taken = project_sessions(project_id) if project_id else []
            if taken:
                raise ValueError(taken_message(project_id, taken))

    session_file = trash_dir / "session"
    if session_file.exists():
        target = SESSIONS_DIR / session_id / ".session"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(session_file), str(target))

    docs_src = trash_dir / "docs_sessions"
    if docs_src.exists():
        target = SESSIONS_DIR / session_id
        if target.exists():
            for source in docs_src.iterdir():
                shutil.move(str(source), str(target / source.name))
            docs_src.rmdir()
        else:
            shutil.move(str(docs_src), str(target))

    runtime_src = trash_dir / "runtime"
    if runtime_src.exists():
        shutil.move(str(runtime_src), str(RUNTIME_DIR / session_id))

    context_src = trash_dir / "context"
    if context_src.exists():
        for f in context_src.iterdir():
            shutil.move(str(f), str(DOCS_DIR / f.name))

    shutil.rmtree(trash_dir, ignore_errors=True)


def sweep_trash(retention_days: float | None = None) -> int:
    """
    Permanently delete trashed sessions older than retention_days (config key
    'trash_retention_days', default TRASH_RETENTION_DAYS). Returns count removed.
    """
    if not TRASH_DIR.exists():
        return 0
    if retention_days is None:
        retention_days = float(
            _read_config().get("trash_retention_days", TRASH_RETENTION_DAYS)
        )
    cutoff = time.time() - (retention_days * 86400)
    removed = 0
    for entry in TRASH_DIR.iterdir():
        if not entry.is_dir():
            continue
        marker = entry / "trashed_at"
        trashed_at = None
        if marker.exists():
            try:
                trashed_at = datetime.fromisoformat(
                    marker.read_text().strip()
                ).timestamp()
            except Exception:
                trashed_at = None
        if trashed_at is None:
            trashed_at = entry.stat().st_mtime
        if trashed_at < cutoff:
            shutil.rmtree(entry, ignore_errors=True)
            removed += 1
    return removed


# Housekeeping

def housekeeping() -> None:
    """
    Remove session folders that no `.session` file owns, trash bare
    sessions (no target) older than `BARE_SESSION_AGE_S`, and sweep
    expired trash.
    """
    from .resolver import _parse, session_files

    if SESSIONS_DIR.exists():
        active = set()
        for sf in session_files():
            try:
                sid = _parse(sf).get("session_id")
            except Exception:
                continue
            if sid:
                active.add(sid)
        now = time.time()
        for folder in SESSIONS_DIR.iterdir() if active else ():
            managed = folder.name not in {"_index", "f"}
            # A new session's folder exists before its .session file.
            settled = now - folder.stat().st_mtime > ORPHAN_AGE_S
            if folder.is_dir() and managed and settled and folder.name not in active:
                shutil.rmtree(folder, ignore_errors=True)
    _sweep_bare_sessions()
    try:
        sweep_trash()
    except Exception:
        pass


def _sweep_bare_sessions() -> None:
    from .resolver import (
        BY_CCSID_DIR, BY_OPENCODE_RUN_ID_DIR, _clear_anchor, _parse, session_files,
    )

    now = time.time()
    for sf in session_files():
        try:
            data = _parse(sf)
        except Exception:
            continue
        started = data.get("started", "")
        if data.get("target_kind") or not started:
            continue
        try:
            started_ts = datetime.strptime(started, "%Y-%m-%dT%H:%M:%S").timestamp()
        except ValueError:
            continue
        if now - started_ts < BARE_SESSION_AGE_S:
            continue
        sid = data.get("session_id", sf.stem)
        _clear_anchor(sid, BY_CCSID_DIR)
        _clear_anchor(sid, BY_OPENCODE_RUN_ID_DIR)
        try:
            move_to_trash(sid)
        except Exception:
            pass
