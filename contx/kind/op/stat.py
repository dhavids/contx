import json
import os
import time
from datetime import datetime
from pathlib import Path

from . import Op
from ...ctx.dispatch import read_opencode_status_detail
from ...utils.session.resolver import (
    _parse as _parse_session, session_files, session_label,
)
from ...utils.log import context_jobs
from ...utils.paths import (
    DAEMON_PID_FILE, RUNTIME_LOG, SESSIONS_DIR, SESSION_DIR,
)
from ...utils.parser.text import age_str
from ...utils.process import is_alive


def _idle_budget(log_path: str, started: float):
    """
    This job's current kill deadline, in seconds since `started` --
    read from the heartbeat `Terminal.run` keeps next to the log,
    or None if the job hasn't produced output yet (or isn't ctx).
    """
    idle_path = Path(log_path).parent / "work" / "idle.json"
    if not idle_path.exists():
        return None
    try:
        heartbeat = json.loads(idle_path.read_text())
        return max(
            0,
            (heartbeat["last_data_time"] - started)
            + heartbeat["active_idle_timeout"],
        )
    except (OSError, ValueError, KeyError):
        return None


def _model_note(job: dict) -> str:
    """
    "<model> [<n>/<total>] . <state>" for a job's current model attempt,
    with the count shown from the second attempt on. The one state
    word comes from the tail of its log (the last dispatch) and its
    work dir. Empty if the job has no model yet.
    """
    model = job.get("model")
    log_path = job.get("log_path", "")
    if not model or not log_path:
        return ""
    note = model.split("/")[-1]
    if job.get("attempts") and job.get("attempt", 1) > 1:
        note += f" {job['attempt']}/{job['attempts']}"
    log = Path(log_path)
    try:
        segment = log.read_text().rsplit("dispatching opencode", 1)[-1]
    except OSError:
        return note
    if (log.parent / "work" / "output.md").exists():
        state = "output written"
    elif "Error:" in segment:
        error = segment.split("Error:", 1)[1].splitlines()[0].strip()
        state = "subscription required" if "subscription" in error else error[:30]
    elif "no output.md produced" in segment:
        state = "no output"
    elif "Read transcript.txt" in segment:
        state = "transcript read"
    elif "Read input.md" in segment:
        state = "input read"
    else:
        state = "starting"
    return f"{note} · {state}"


def _print_context_jobs(jobs, show_session: bool = True) -> None:
    for job in jobs:
        status = job.get("status", "unknown")
        pid = job.get("pid")
        if status in ("queued", "running"):
            recent = time.time() - job.get("queued", 0) < 5
            if not recent and (not pid or not is_alive(pid)):
                status = "stale/crashed"
        stage = job.get("stage", "")
        note = _model_note(job) if stage in ("", "running model") else ""
        if status in ("queued", "running") and (note or stage):
            status = f"{status} ({note or stage})"
        if status == "succeeded":
            status = "done(ok)"
        elif status == "failed":
            status = f"failed(rc={job.get('rc', '?')})"
            if note:
                status += f" ({note})"
        started = job.get("started") or job.get("queued") or time.time()
        ended = job.get("finished") or time.time()
        elapsed = max(0, ended - started)
        kind = job.get("kind", "ctx")
        sid = job.get("session_id", "?")
        job_id = job.get("job_id", "?")
        session = f"[{session_label(sid)}]  " if show_session else ""
        age = f"  {age_str(job['finished'])} ago" if job.get("finished") else ""
        log_path = job.get("log_path", "")
        budget = (
            _idle_budget(log_path, started)
            if log_path and not job.get("finished") else None
        )
        clock = f"{elapsed:.0f}s"
        if budget is not None:
            clock += f"/{budget:.0f}s"
        print(f"  {kind}  {session}{job_id}  {status}{age}  {clock}")
        if log_path:
            print(f"    output: {log_path}")
        transcript = job.get("transcript_path", "")
        if transcript:
            print(f"    transcript: {transcript}")


def _print_identity(data: dict) -> None:
    kind = data.get("target_kind", "")
    if kind == "project":
        print(f"    project:  {data.get('project_id', '?')}")
        subproject = data.get("subproject_id", "")
        if subproject:
            print(f"    sub:      {subproject}")
        return
    if kind == "repository":
        print(f"    repo:     {data.get('repository_id', '?')}")


class Stat(Op):
    """
    Reports on contx as a whole -- daemon state, context jobs, and
    every known session's identity -- the `contx stat` command. `do`
    is the full report, `get` narrows it to one session's context
    jobs.
    """

    kind = "stat"

    usage = {
        "do": {
            "usage": "", "args": [], "examples": [""],
            "purpose": "Show the daemon, context jobs and sessions",
            "group": "session",
        },
        "get": {
            "usage": "<session_id>",
            "args": [("session_id", "filter to one session's context jobs")],
            "examples": ["abc123"],
        },
    }


    # Public Methods

    def do(self) -> None:
        """
        Full daemon, context job and session report.
        """
        print("=== CONTX STATS ===")
        self._print_daemon_status()
        jobs = context_jobs.recent(None)
        if jobs:
            print("context jobs:")
            _print_context_jobs(jobs)
            print()
        self._print_sessions(os.environ.get("SESSION_ID", ""))

    def get(self, session_id: str = None) -> None:
        """
        One session's context jobs.
        """
        if session_id is None:
            self._usage("get")
        jobs = context_jobs.recent(session_id)
        print(f"context jobs [{session_label(session_id)}]:")
        if jobs:
            _print_context_jobs(jobs, show_session=False)
        else:
            print("  (no running or recent context jobs)")
        print()


    # Private Methods

    def _print_sessions(self, current_id: str) -> None:
        metadata_files = []
        if SESSIONS_DIR.exists():
            metadata_files = sorted(
                session_files(), key=lambda p: p.stat().st_mtime, reverse=True,
            )

        if metadata_files:
            n = len(metadata_files)
            label = "session:" if n == 1 else f"sessions ({n}):"
            print(label)
            for sf in metadata_files:
                data = _parse_session(sf)
                sid = data.get("session_id") or sf.parent.name
                marker = "  [current]" if sid == current_id else ""
                age = age_str(sf.stat().st_mtime)
                print(f"  {sid}{marker}")
                print(f"    type:     {data.get('session_mode') or 'normal'}")
                _print_identity(data)
                print(f"    age:      {age}")
                print()
        else:
            print("  (no scoped sessions found)\n")

        global_session = SESSION_DIR / "session"
        if global_session.exists():
            data = _parse_session(global_session)
            age = age_str(global_session.stat().st_mtime)
            print("global (~/.contx/session):")
            print(f"    session:  {data.get('session_id', '?')}")
            _print_identity(data)
            print(f"    age:      {age}")

    def _print_daemon_status(self) -> None:
        pid = None
        if DAEMON_PID_FILE.exists():
            try:
                pid = int(DAEMON_PID_FILE.read_text().strip())
            except (ValueError, OSError):
                pid = None
        if pid and is_alive(pid):
            print(f"  daemon: pid={pid} running{self._opencode_down_note()}")
        else:
            print("  daemon: stopped")
        if RUNTIME_LOG.exists():
            size = RUNTIME_LOG.stat().st_size
            print(f"  rtlog: {RUNTIME_LOG} ({size // 1024} KB)")
        else:
            print(f"  rtlog: {RUNTIME_LOG} (empty)")
        print()

    def _opencode_down_note(self) -> str:
        """
        "  opencode: down <age>" while the shared health flag says down;
        empty when opencode is up.
        """
        info = read_opencode_status_detail()
        if info["status"] != "down":
            return ""
        try:
            since = datetime.fromisoformat(info["since"]).timestamp()
        except (TypeError, ValueError):
            return "  opencode: down"
        return f"  opencode: down {age_str(since)}"
