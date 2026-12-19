import faulthandler
import json
import os
import signal
import subprocess
import sys
import threading
import time

from . import Run
from ...utils.session.resolver import _parse as _parse_session, session_files
from ...utils.checkout import is_development
from ...utils.io.atomic import write_atomic
from ...utils.io.filelock import file_lock
from ...utils.log import context_jobs, rtlog
from ...utils.process import is_alive
from ...utils.sandbox import enter_dev_sandbox
from ...utils.paths import (
    DAEMON_LOCK_FILE, DAEMON_PID_FILE, DAEMON_STATE_FILE, DOCS_DIR, CONTX_ROOT,
    SESSIONS_DIR, SESSION_DIR, _read_config,
)

DAEMON_REGISTRY_FILE = DAEMON_PID_FILE.with_name("daemons.json")
WORKER_RUNS_FILE = DAEMON_PID_FILE.with_name("worker_runs.json")


def _kill_pid(pid: int, signum: int = 15) -> bool:
    """
    Send a signal to a process and report whether it succeeded.
    """
    try:
        os.kill(pid, signum)
        return True
    except OSError:
        return False


def _wait_dead(pids: list, timeout: float = 3.0) -> list:
    """
    Wait up to `timeout` seconds for `pids` to exit, SIGKILL any that
    remain, and return whichever pids are still alive afterward.
    """
    deadline = time.time() + timeout
    remaining = list(pids)
    while remaining and time.time() < deadline:
        time.sleep(0.2)
        remaining = [p for p in remaining if is_alive(p)]
    for p in remaining:
        _kill_pid(p, 9)
    time.sleep(0.2)
    return [p for p in remaining if is_alive(p)]


def _read_registry() -> dict:
    try:
        return json.loads(DAEMON_REGISTRY_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _read_worker_runs() -> dict:
    """
    Each worker's last start time, as saved by the previous daemon.
    """
    try:
        return json.loads(WORKER_RUNS_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _write_registry(data: dict) -> None:
    DAEMON_REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(DAEMON_REGISTRY_FILE, json.dumps(data))


def _live_registry(registry: dict) -> dict:
    """
    The registry entries whose process is still alive, logging a
    `daemon.died` event for each one that exited without unregistering.
    """
    live = {}
    for p, ts in registry.items():
        if is_alive(int(p)):
            live[p] = ts
        else:
            rtlog.log("daemon.died", **_death_details(int(p), ts))
    return live


def _death_details(pid: int, started: float) -> dict:
    """
    What is known of a daemon found dead without a clean exit: how long it
    lived up to its last tick, how long ago that was, and the workers it
    was running then. Without a tick record, only the time since it started.
    """
    now = time.time()
    try:
        tick = json.loads(DAEMON_STATE_FILE.read_text())
    except (OSError, ValueError):
        tick = {}
    if tick.get("pid") != pid or "tick_ts" not in tick:
        return {"dead_pid": pid, "lived_s": round(now - started), "tick": False}
    return {
        "dead_pid": pid, "lived_s": round(tick["tick_ts"] - started),
        "gone_for_s": round(now - tick["tick_ts"]),
        "running": tick.get("running", []), "ppid": tick.get("ppid"),
        "tick": True,
    }


def _register_daemon(pid: int) -> None:
    """
    Record this pid in the shared daemon registry -- the source of
    truth for every daemon process this checkout has ever spawned,
    independent of (and more reliable than) the single-slot pid file.
    """
    with file_lock(DAEMON_LOCK_FILE):
        registry = _live_registry(_read_registry())
        registry[str(pid)] = time.time()
        _write_registry(registry)


def _unregister_daemon(pid: int) -> None:
    with file_lock(DAEMON_LOCK_FILE):
        registry = _read_registry()
        if registry.pop(str(pid), None) is not None:
            _write_registry(registry)


def _registered_daemon_pids(exclude_pid: int = None) -> list:
    """
    Every live pid in the registry except `exclude_pid`, pruning dead
    entries from the registry file as a side effect.
    """
    with file_lock(DAEMON_LOCK_FILE):
        registry = _read_registry()
        pruned = _live_registry(registry)
        alive = [int(p) for p in pruned if int(p) != exclude_pid]
        if pruned != registry:
            _write_registry(pruned)
        return alive


def _kill_other_daemons(keep_pid: int = None) -> int:
    """
    Kill every registered daemon process except `keep_pid`, waiting
    for each to actually exit before returning. Returns how many
    were actually killed.
    """
    stray = _registered_daemon_pids(exclude_pid=keep_pid)
    for pid in stray:
        _kill_pid(pid, signal.SIGTERM)
    still_alive = _wait_dead(stray)
    for pid in stray:
        # Stays registered so a pid that outlives SIGKILL gets retried, not lost.
        if pid not in still_alive:
            _unregister_daemon(pid)
    return len(stray) - len(still_alive)


def main():
    """
    Entry point for the contx daemon process.
    """
    Daemon().run()


class Daemon(Run):
    """
    The background context daemon: no stored record, just a process to
    start, stop, and restart, with its own PID file, lock, and signal
    handling. `ensure_daemon` is the static entry point that checks and
    starts the daemon outside verb dispatch, including the CLI's watchdog
    tick on every command. `run` is the loop the spawned process executes:
    each registered `WORKERS` entry's periodic check.
    """

    kind = "daemon"

    usage = {
        "start": {
            "usage": "", "args": [], "examples": [],
            "purpose": "Manage the background daemon process directly",
            "group": "server",
        },
        "stop": {
            "usage": "", "args": [], "examples": [],
            "purpose": "Manage the background daemon process directly",
            "group": "server",
        },
        "restart": {
            "usage": "", "args": [], "examples": [],
            "purpose": "Manage the background daemon process directly",
            "group": "server",
        },
        "get": {
            "usage": "", "args": [], "examples": [],
            "purpose": "Report whether the daemon is running (pid and active jobs)",
            "group": "server",
        },
        "kill": {
            "usage": "", "args": [], "examples": [],
            "purpose": "Kill the daemon process",
            "group": "server",
        },
        "clean": {
            "usage": "[<session_id>]",
            "args": [("session_id", "only remove files whose id starts with this")],
            "examples": ["", "abc123"],
            "purpose": "Remove stale session and context files",
            "group": "server",
        },
    }

    messages = {
        "start": "{status}",
        "stop": "{status}",
        "restart": "{status}",
        "get": "daemon: running (pid {pid}), active jobs: {jobs}",
        "kill": "{message}",
        "clean": "{message}",
    }

    TWO_HOURS = 2 * 3600
    DEV_LIFETIME_S = 300

    # (name, enabled key, interval key, default interval_s, check method) tuples.
    WORKERS = (
        (
            "ctx", "contx_context_manager_enabled", "ctx_check_interval_s",
            600.0, "_check_ctx",
        ),
        (
            "stale_detach", "contx_context_manager_enabled",
            "stale_detach_check_interval_s", 86400.0, "_check_stale_attachments",
        ),
        (
            "pending", "contx_context_manager_enabled",
            "pending_check_interval_s", 10.0, "_check_pending",
        ),
        (
            "housekeeping", "contx_context_manager_enabled",
            "housekeeping_interval_s", 60.0, "_check_housekeeping",
        ),
        (
            "docs_copy", "contx_context_manager_enabled",
            "docs_copy_interval_s", 60.0, "_check_docs_copy",
        ),
    )


    # Public Methods

    def run(self) -> None:
        """
        Run the daemon loop for as long as the process lives. Exits
        immediately if every worker's config flag is disabled.
        """
        config = _read_config()
        if not any(config.get(key, True) for _, key, *_ in self.WORKERS):
            print("daemon: all workers disabled, not starting")
            return

        my_pid = os.getpid()
        with file_lock(DAEMON_LOCK_FILE):
            existing_pid = Daemon._read_pid()
            if existing_pid is not None and existing_pid != my_pid:
                return
            write_atomic(DAEMON_PID_FILE, str(my_pid))
        _register_daemon(my_pid)
        rtlog.flush_tallies()
        # A signal must unwind through the finally block so the exit is logged
        exit_info = {"reason": "terminated"}

        def on_signal(signum, frame):
            exit_info["reason"] = f"signal {signal.Signals(signum).name}"
            rtlog.log(
                "daemon.signal", pid=my_pid, signal=signal.Signals(signum).name,
                ppid=os.getppid(),
            )
            sys.exit(0)

        for signum in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT, signal.SIGQUIT):
            signal.signal(signum, on_signal)
        # A hard crash (segfault, abort) leaves its traceback here
        fault_file = open(DAEMON_PID_FILE.with_name("daemon.fault"), "a")
        faulthandler.enable(file=fault_file)

        daemon_start_file = DAEMON_STATE_FILE.with_name("daemon.start")
        try:
            if not daemon_start_file.exists():
                write_atomic(daemon_start_file, str(time.time()))
        except OSError:
            pass

        daemon_interval_s = float(config.get("daemon_interval_s", 10))
        rtlog.log("daemon.start", pid=my_pid, interval_s=daemon_interval_s)
        saved = _read_worker_runs()
        last_run = {
            name: min(float(saved.get(name, 0.0)), time.time())
            for name, *_ in self.WORKERS
        }
        development = is_development(CONTX_ROOT)
        lifetime_s = float(config.get("daemon_lifetime_s", self.DEV_LIFETIME_S))
        started = time.time()
        threads = {}
        try:
            while True:
                # Re-confirm ownership every tick -- a loser of the startup race exits.
                if Daemon._read_pid() != my_pid:
                    exit_info["reason"] = "superseded"
                    rtlog.log("daemon.exit", pid=my_pid, reason="superseded")
                    return
                if development and time.time() - started >= lifetime_s:
                    exit_info["reason"] = "expired"
                    rtlog.log("daemon.expired", pid=my_pid)
                    return
                try:
                    tick_config = _read_config()
                    self._run_due_workers(tick_config, last_run, threads)
                    write_atomic(
                        DAEMON_STATE_FILE, json.dumps({
                            "pid": my_pid,
                            "tick_ts": time.time(), "ppid": os.getppid(),
                            "running": [
                                name for name, thread in threads.items()
                                if thread.is_alive()
                            ],
                        }),
                    )
                except Exception as e:
                    rtlog.log("daemon.tick_failed", pid=my_pid, error=str(e)[:300])
                time.sleep(daemon_interval_s)
        except BaseException as exc:
            if not isinstance(exc, SystemExit):
                exit_info["reason"] = f"error {type(exc).__name__}: {str(exc)[:200]}"
            raise
        finally:
            rtlog.flush_tallies()
            _unregister_daemon(my_pid)
            if Daemon._read_pid() == my_pid:
                rtlog.log("daemon.exit", pid=my_pid, reason=exit_info["reason"])
                DAEMON_PID_FILE.unlink(missing_ok=True)
                DAEMON_STATE_FILE.unlink(missing_ok=True)
                daemon_start_file.unlink(missing_ok=True)


    # Private Methods

    def _default_get(self) -> None:
        """
        Report the daemon's own pid and the ids of its active jobs.
        """
        with file_lock(DAEMON_LOCK_FILE):
            pid = Daemon._read_pid()
        if pid is None:
            self._fail("daemon: not running")
        active = [job["job_id"] for job in context_jobs.recent(None, limit=0)]
        self._ok("get", pid=pid, jobs=" ".join(active) or "none")

    def _on_start(self) -> dict:
        _kill_other_daemons()
        started = Daemon.ensure_daemon()
        status = "daemon: started" if started else "daemon: already running"
        return {"status": status}

    def _on_stop(self, timeout: float = 3.0) -> dict:
        stopped = self._stop_process(timeout)
        stopped = _kill_other_daemons() > 0 or stopped
        status = "daemon: stopped" if stopped else "daemon: not running"
        return {"status": status}

    def _on_restart(self) -> dict:
        self._stop_process()
        _kill_other_daemons()
        Daemon.ensure_daemon()
        return {"status": "daemon: restarted"}

    def _on_kill(self) -> dict:
        """
        Kill the daemon process.
        """
        killed = self._kill_daemon_process()
        return {"message": "killed daemon" if killed else "nothing running"}

    def _on_clean(self, session_id: str = None) -> dict:
        """
        Remove stale session files and orphaned context (optionally
        scoped to `session_id`'s prefix).
        """
        removed = []
        if session_id:
            self._clean_matching_sessions(session_id, removed)
        else:
            self._clean_stale_sessions(removed)
        self._clean_orphan_context(removed)
        if not removed:
            return {"message": "Nothing to clean up."}
        lines = [f"Cleaned up {len(removed)} item(s):"]
        lines.extend(f"  {name}" for name in removed)
        return {"message": "\n".join(lines)}

    def _stop_process(self, timeout: float = 3.0) -> bool:
        """
        Send the daemon SIGTERM and wait up to `timeout` seconds for it to
        exit, then SIGKILL it. The wait happens outside the daemon lock,
        which the exiting daemon needs to unregister itself.
        """
        with file_lock(DAEMON_LOCK_FILE):
            pid = Daemon._read_pid()
            if pid is None:
                return False
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                DAEMON_PID_FILE.unlink(missing_ok=True)
                return False
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except OSError:
                break
            time.sleep(0.1)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        with file_lock(DAEMON_LOCK_FILE):
            DAEMON_PID_FILE.unlink(missing_ok=True)
        return True

    def _run_worker(self, name: str, check_name: str) -> None:
        """
        Run one worker check, logging any exception it raises.
        """
        try:
            getattr(self, check_name)()
        except Exception as e:
            rtlog.log("daemon.worker_failed", worker=name, error=str(e)[:300])

    def _run_due_workers(self, config: dict, last_run: dict, threads: dict) -> None:
        """
        Start each registered worker whose interval has elapsed and
        isn't already running, in its own background thread.
        """
        now = time.time()
        development = is_development(CONTX_ROOT)
        for name, enabled_key, interval_key, default_interval, check_name in (
            self.WORKERS
        ):
            # Development daemons never dispatch context updates
            if development and name in (
                "ctx", "docs_copy", "housekeeping", "pending",
            ):
                continue
            if not config.get(enabled_key, True):
                continue
            interval_s = float(config.get(interval_key, default_interval))
            running = name in threads and threads[name].is_alive()
            if now - last_run[name] >= interval_s and not running:
                last_run[name] = now
                write_atomic(WORKER_RUNS_FILE, json.dumps(last_run))
                threads[name] = threading.Thread(
                    target=self._run_worker, args=(name, check_name), daemon=True,
                )
                threads[name].start()

    def _check_ctx(self) -> None:
        """
        Run the background trigger check for every attached window.
        """
        from ...ctx.dispatch import check_all_attached
        context_jobs.rebuild_index()
        check_all_attached()

    def _check_stale_attachments(self) -> None:
        """
        Detach every attached window whose transcript is stale or
        missing.
        """
        from ...ctx.dispatch import detach_stale_attached
        detach_stale_attached()

    def _check_pending(self) -> None:
        """
        Keep the pending-transcript results fresh for the reminder hook.
        """
        from ...ctx.dispatch import check_pending
        check_pending()

    def _check_housekeeping(self) -> None:
        """
        Trash bare sessions and orphan session folders.
        """
        from ...utils.session.trash import housekeeping
        housekeeping()

    def _check_docs_copy(self) -> None:
        """
        Refresh the local `.docs` copy of each workspace's docs root.
        """
        from ...utils.memory.records import mirror_docs
        changed = mirror_docs()
        if changed:
            rtlog.log("docs.copy", files=changed)

    def _kill_daemon_process(self) -> bool:
        if not DAEMON_PID_FILE.exists():
            return False
        killed = False
        try:
            daemon_pid = int(DAEMON_PID_FILE.read_text().strip())
            if is_alive(daemon_pid):
                _kill_pid(daemon_pid)
                _wait_dead([daemon_pid])
                killed = True
        except (ValueError, OSError):
            pass
        DAEMON_PID_FILE.unlink(missing_ok=True)
        return killed

    def _clean_matching_sessions(self, session_id: str, removed: list) -> None:
        global_session = SESSION_DIR / "session"
        if SESSIONS_DIR.exists():
            for sf in session_files():
                data = _parse_session(sf)
                sid_val = data.get("session_id", "")
                if sid_val.startswith(session_id) or sf.stem.startswith(session_id):
                    sf.unlink(missing_ok=True)
                    removed.append(sf.name)
                    self._clean_context_files(data.get("session_id", sf.stem), removed)
        if global_session.exists():
            data = _parse_session(global_session)
            if data.get("session_id", "").startswith(session_id):
                global_session.unlink(missing_ok=True)
                removed.append("session (global)")
                self._clean_context_files(data.get("session_id", ""), removed)

    def _clean_stale_sessions(self, removed: list) -> None:
        now = time.time()
        global_session = SESSION_DIR / "session"
        if SESSIONS_DIR.exists():
            for sf in session_files():
                age = now - sf.stat().st_mtime
                is_ppid = sf.stem.isdigit()
                if age > self.TWO_HOURS or is_ppid:
                    sf.unlink(missing_ok=True)
                    data = _parse_session(sf)
                    removed.append(sf.name)
                    self._clean_context_files(data.get("session_id", sf.stem), removed)
        if global_session.exists():
            age = now - global_session.stat().st_mtime
            if age > self.TWO_HOURS:
                global_session.unlink(missing_ok=True)
                data = _parse_session(global_session)
                removed.append("session (global)")
                self._clean_context_files(data.get("session_id", ""), removed)

    def _clean_context_files(self, session_id: str, removed: list) -> None:
        for suffix in (".md", ".lock"):
            p = DOCS_DIR / f"context_{session_id}{suffix}"
            if p.exists():
                p.unlink(missing_ok=True)
                removed.append(f"context_{session_id}{suffix}")

    def _clean_orphan_context(self, removed: list) -> None:
        active_sids = set()
        if SESSIONS_DIR.exists():
            for sf in session_files():
                sid = _parse_session(sf).get("session_id", "").strip()
                if sid:
                    active_sids.add(sid)
        if not DOCS_DIR.exists():
            return
        for suffix in (".md", ".lock"):
            for f in DOCS_DIR.glob(f"context_*{suffix}"):
                sid = f.stem.replace("context_", "")
                if sid not in active_sids:
                    f.unlink(missing_ok=True)
                    removed.append(f.name)



    # Static Methods

    @staticmethod
    def _read_pid() -> int:
        """
        Return the daemon's live pid from the pid file, cleaning up a
        stale file and returning None if it isn't actually running.
        Caller holds `DAEMON_LOCK_FILE`.
        """
        if not DAEMON_PID_FILE.exists():
            return None
        try:
            pid = int(DAEMON_PID_FILE.read_text().strip())
            os.kill(pid, 0)
            return pid
        except (ValueError, OSError):
            DAEMON_PID_FILE.unlink(missing_ok=True)
            return None

    @staticmethod
    def ensure_daemon() -> bool:
        """
        Start the daemon if it isn't already running and either the
        runner or context manager is enabled, returning whether a new
        daemon was actually spawned. Safe to call unconditionally
        (e.g. from the CLI's watchdog tick): a disabled config or an
        already-live daemon both make this a cheap no-op.
        """
        config = _read_config()
        if not (
            config.get("contx_runner_enabled", True)
            or config.get("contx_context_manager_enabled", True)
        ):
            return False
        with file_lock(DAEMON_LOCK_FILE):
            if Daemon._read_pid() is not None:
                return False
            proc = subprocess.Popen(
                [sys.executable, "-m", "contx.kind.run.daemon"],
                start_new_session=True,
                cwd=str(CONTX_ROOT),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            write_atomic(DAEMON_PID_FILE, str(proc.pid))
            return True


if __name__ == "__main__":
    enter_dev_sandbox("contx.kind.run.daemon")
    main()
