import argparse
import os
import json
import sys
from pathlib import Path

from . import Dispatch
from ...actions.run.wait import Wait
from ...ctx import manual
from ...ctx.dispatch import (
    hook_run, reminder_text, run, run_manual, wait_for_job,
)
from ...ctx.state import (
    ctx_dispatch_status, format_last_dispatch, queue_touched_paths,
)
from ...utils.paths import context_path
from ...utils.parser.text import preview_lines


def main():
    """
    Entry point for a background context-manager worker process --
    replaces `python -m contx.runner ctx-worker --input <path>` as the
    subprocess target `run_manual`/`hook_run` spawn.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    args = parser.parse_args()
    sys.exit(run(input_path=Path(args.input)))


class Ctx(Dispatch, Wait):
    """
    Dispatches an Update Context task for the window's attached session.
    """

    kind = "ctx"

    usage = {
        "start": {
            "usage": "", "args": [], "examples": [],
            "purpose": "Queue a session context update",
            "group": "record",
        },
        "template": {
            "usage": "[subproject]",
            "args": [
                ("subproject", "report this subproject's files instead of "
                               "the session's current target"),
            ],
            "examples": ["", "docs"],
        },
        "get": {
            "usage": "[template [subproject]|transcript|export [<target>] [update]|"
                     "hook|remind]",
            "args": [
                ("export", "print the context in a portable form for a web "
                           "chat or another harness, ending with how to reply "
                           "with an update; `update` prints only that request. "
                           "<target> is a session id or project, defaulting "
                           "to this window's session"),
                ("transcript", "write transcript.txt (since the ctx mark) "
                               "next to context.md and print its path"),
                ("template", "same as `contx ctx template` -- the manual "
                             "opencode-down fallback instructions"),
                ("hook", "Harness's PreCompact hook entry point -- "
                         "reads hook payload JSON from stdin, plumbing only"),
                ("remind", "Harness's prompt hook entry point -- prints a "
                           "reminder to update by hand when opencode is "
                           "unavailable, plumbing only"),
            ],
            "examples": ["", "template", "template docs", "export",
                         "export demo", "export demo update"],
        },
        "done": {
            "usage": "[--error <reason>] [--force]",
            "args": [
                ("error", "report the manual update failed, with this "
                          "reason, instead of marking it done"),
                ("force", "skip the missing branch-tag check on new "
                          "repository facts"),
            ],
            "examples": ["", "--error 'opencode down'", "--force"],
        },
        "add": {
            "usage": "<path> [path...] [--note <text>]",
            "args": [
                ("path", "a file path touched this window"),
                ("note", "optional one-line note, applied to every path"),
            ],
            "examples": ["contx", "contx contx/cli.py"],
        },
        "wait": {
            "usage": "<job_id> [<timeout>]",
            "args": [
                ("job_id", "the job id `start` printed"),
                ("timeout", "seconds to wait; defaults to 300"),
            ],
            "examples": ["7f67b3760d", "7f67b3760d 60"],
        },
    }

    messages = {
        "add": "TOUCHED {count} path{plural} queued for the next context update",
        "get": "{text}",
        "wait": "{message}",
    }


    # Public Methods

    def start(self) -> None:
        """
        Queue a background Update Context dispatch for this window.
        """
        run_manual(mode="ctx")

    def template(self, subproject: str = None) -> None:
        """
        Print the Context/Project/Repository update instructions and
        real file paths for the manual (opencode-down) fallback --
        the planner edits them directly, then runs `done`.
        """
        manual.template(subproject, "ctx")

    def done(self, error: str = None, force: bool = False) -> None:
        """
        Mark this window's manual (opencode-down) context update as
        complete, or failed if `error` is given.
        """
        manual.done(error=error, force=force)

    def add(self, *paths, note: str = None) -> None:
        """
        Queue one or more touched file paths for the next context
        update, each with the same optional one-line `note`.
        """
        if not paths:
            self._usage("add")
        count = self._edit(queue_touched_paths, paths, note=note)
        self._ok("add", count=count, plural="s" if count != 1 else "")

    def get(self, what: str = None, *args) -> None:
        """
        Run a plumbing facet by name: `template` (the manual
        opencode-down fallback instructions, forwarding any
        subproject arg) or `hook` (Claude/Codex's PreCompact entry
        point).
        """
        if what == "template":
            self.template(*args)
        elif what == "transcript":
            manual.get_transcript("ctx")
        elif what == "export":
            self._export(*args)
        elif what == "hook":
            self._hook()
        elif what == "remind":
            self._remind()
        else:
            self._usage("get")


    # Private Methods

    def _export(self, *args) -> None:
        """
        Print the portable context, or only the update request, for the
        named session or project, else for this window's session.
        """
        from ...ctx.export import render, update_request
        from ...utils.session.resolver import resolve, resolve_session_or_exit

        only_update = "update" in args
        targets = [arg for arg in args if arg != "update"]
        if len(targets) > 1:
            self._usage("get")
        if targets:
            session_id = resolve_session_or_exit(targets[0])
        else:
            session_id, _, _ = resolve(mode="refresh")
            if session_id is None:
                self._fail("no session for this window; name a session or project")
        print(update_request(session_id) if only_update else render(session_id), end="")

    def _hook(self) -> None:
        """
        Run the PreCompact hook and print "{}".
        """
        # Compaction must never be blocked by this hook's own outcome.
        try:
            hook_run()
        except Exception:
            pass
        print("{}")

    def _remind(self) -> None:
        """
        Run the prompt and tool hook: print a reminder to update context
        by hand when one is due, never failing the call.
        """
        try:
            hook_data = json.load(sys.stdin)
            text = reminder_text(hook_data)
        except Exception:
            return
        if text and hook_data.get("hook_event_name") == "PreToolUse":
            # Plain stdout is only read as context on a prompt hook.
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "additionalContext": text,
            }}))
        elif text:
            print(text)

    def _default_get(self) -> None:
        """
        Report this session's context.md path, its last ctx/updr
        dispatch status (plus when it last ran, if it's finished),
        and -- unless one is still running -- a preview of context.md.
        """
        sid = os.environ.get("SESSION_ID", "").strip()
        if not sid:
            self._fail("no SESSION_ID — run this from an attached window")
        path = context_path(sid)
        status = ctx_dispatch_status(sid)
        if status == "running":
            self._ok("get", text=f"{path}\nstatus: {status}")
            return
        last_run = format_last_dispatch(sid)
        last_line = f"\n{last_run}" if last_run else ""
        content = path.read_text() if path.exists() else "(no context yet)"
        self._ok(
            "get",
            text=f"{path}\nstatus: {status}{last_line}\n\n{preview_lines(content)}",
        )

    def _on_wait(self, job_id: str = None, timeout: int = None) -> dict:
        """
        Block until `job_id` (as `start` printed it) finishes.
        """
        if job_id is None:
            self._usage("wait")
        job = self._edit(wait_for_job, job_id, timeout)
        return {"message": f"{job.get('status')} (rc={job.get('rc')})"}


if __name__ == "__main__":
    main()
