import os
import sys
import time

from ..ctx.context import create_context
from ..utils.paths import (
    _read_config, context_path, get_workspace_config, session_dir,
)
from ..utils.session.resolver import (
    resolve, update_session_field,
    session_file as _sf, ccsid_pointer, _write as _sr_write,
    BY_CCSID_DIR, BY_OPENCODE_RUN_ID_DIR,
    BY_CODEX_SESSION_ID_DIR, codex_session_id_pointer,
    list_sessions, _parse, mint_session_id, project_sessions, taken_message,
    opencode_run_id_pointer, _clear_anchor, set_session_identity,
)
from ..utils.session.resolver import attach as _attach_pointer
from ..utils.memory.records import ensure_project_exists, resolve_memory_target
from .orientation import print_orientation
from .stop import stop


def _orientation_target(session_id):
    data = _parse(_sf(session_id))
    if not data.get("target_kind"):
        return None
    try:
        return resolve_memory_target(data, allow_missing=True)
    except (OSError, ValueError):
        return None


def _mint_from(old_sid, parent_sid=None):
    """
    Detach the current window, mint a session, and write fresh pointers.

    Return the new session ID and path.
    """
    _clear_anchor(old_sid, BY_CCSID_DIR)
    _clear_anchor(old_sid, BY_OPENCODE_RUN_ID_DIR)
    _clear_anchor(old_sid, BY_CODEX_SESSION_ID_DIR)
    ccsid_env = os.environ.get(
        "CLAUDE_CODE_SESSION_ID", "",
    ).strip()
    oid_env = os.environ.get(
        "OPENCODE_RUN_ID", "",
    ).strip()
    cid_env = os.environ.get("CODEX_SESSION_ID", "").strip()
    new_sid = mint_session_id()
    new_path = _sf(new_sid)
    data = {
        "session_id": new_sid,
        "claude_session_id": ccsid_env,
        "opencode_run_id": oid_env,
        "codex_session_id": cid_env,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    if parent_sid is not None:
        data["parent_session_id"] = parent_sid
    _sr_write(new_path, data)
    if ccsid_env:
        BY_CCSID_DIR.mkdir(parents=True, exist_ok=True)
        ccsid_pointer(ccsid_env).write_text(new_sid)
    if oid_env:
        BY_OPENCODE_RUN_ID_DIR.mkdir(
            parents=True, exist_ok=True,
        )
        opencode_run_id_pointer(oid_env).write_text(new_sid)
    if cid_env:
        BY_CODEX_SESSION_ID_DIR.mkdir(parents=True, exist_ok=True)
        codex_session_id_pointer(cid_env).write_text(new_sid)
    return new_sid, new_path


def _start_session(project_id):
    """
    Resolve the session `start` runs in: this window's own if it is
    on `project_id`, else the project's one existing session, else a
    new one. Exits if several sessions already target the project.
    """
    session_id, session_path, _ = resolve(mode="lookup")
    held = _parse(session_path) if session_id else {}
    if project_id and held.get("project_id") != project_id:
        matches = project_sessions(project_id)
        if len(matches) > 1:
            print(f"Error: {taken_message(project_id, matches)}", file=sys.stderr)
            sys.exit(2)
        if matches:
            _attach_pointer(matches[0])
            print(f"Attached to the existing session {matches[0]} for '{project_id}'.")
            return matches[0], _sf(matches[0])
    if session_id is None:
        return resolve(mode="start")[:2]
    if project_id and held.get("project_id") != project_id and (
        held.get("project_id") or held.get("repository_id")
    ):
        return _mint_from(session_id)
    return session_id, session_path


def start(
    logger=None, shell_pid=None, session_file=None, project_name=None,
    session_id=None, subproject_name=None, project_id=None, subproject_id=None,
    repository_id=None, repositories=None, branch_parent=None,
    branch_repository=None, branch_ref=None,
) -> None:
    """
    Resolve/mint a session, bootstrap its workspace identity and
    directory, and print its orientation banner.
    """
    if project_name and (project_id or repository_id):
        print(
            "Error: a bare project name conflicts with --project/"
            "--repository — use one or the other", file=sys.stderr,
        )
        sys.exit(2)
    if project_name:
        # A bare name with no --project/--repository is always a project id.
        project_id = project_name
        subproject_id = subproject_name or subproject_id
    has_identity = project_id or repository_id
    if (subproject_id or branch_parent or branch_repository or
            branch_ref or repositories) and not has_identity:
        print(
            "Error: explicit identity fields require --project or "
            "--repository", file=sys.stderr,
        )
        sys.exit(2)

    if session_id is not None:
        sf_path = _sf(session_id)
        if sf_path.exists():
            session_path = sf_path
        else:
            ccsid = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
            cid = os.environ.get("CODEX_SESSION_ID", "").strip()
            _sr_write(sf_path, {
                "session_id": session_id,
                "claude_session_id": ccsid,
                "codex_session_id": cid,
                "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
            })
            if ccsid:
                BY_CCSID_DIR.mkdir(parents=True, exist_ok=True)
                ccsid_pointer(ccsid).write_text(session_id)
            if cid:
                BY_CODEX_SESSION_ID_DIR.mkdir(parents=True, exist_ok=True)
                codex_session_id_pointer(cid).write_text(session_id)
            session_path = sf_path
    else:
        session_id, session_path = _start_session(project_id)

    base = _read_config()
    workspace_name = base.get("default_workspace", "")

    if project_id or repository_id:
        try:
            if (
                get_workspace_config(workspace_name).get("docs_root")
                or base.get("docs_root")
            ):
                if project_id:
                    ensure_project_exists(
                        workspace_name, project_id, subproject_id or "",
                    )
                candidate = {
                    "target_kind": "project" if project_id else "repository",
                    "project_id": project_id or "",
                    "subproject_id": subproject_id or "",
                    "repository_id": repository_id or "",
                    "workspace": workspace_name,
                }
                record_target = resolve_memory_target(
                    candidate, allow_missing=True,
                )
                if project_id and repositories is None:
                    repositories = list(record_target.repository_ids)
                if record_target.branch_parent:
                    for field, supplied in (
                        ("branch_parent", branch_parent),
                        ("branch_repository", branch_repository),
                        ("branch_ref", branch_ref),
                    ):
                        expected = getattr(record_target, field)
                        if supplied and supplied != expected:
                            raise ValueError(
                                f"{field} disagrees with project record"
                            )
                    branch_parent = branch_parent or record_target.branch_parent
                    branch_repository = (
                        branch_repository or record_target.branch_repository
                    )
                    branch_ref = branch_ref or record_target.branch_ref
            set_session_identity(
                session_id, project_id=project_id,
                subproject_id=subproject_id,
                repository_id=repository_id,
                repositories=repositories,
                branch_parent=branch_parent,
                branch_repository=branch_repository,
                branch_ref=branch_ref,
            )
        except (ValueError, FileNotFoundError, FileExistsError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(2)
    if repository_id or project_id:
        for field in ("research", "area", "child"):
            update_session_field(session_id, field, "")

    if workspace_name:
        update_session_field(session_id, "workspace", workspace_name)

    session_dir(session_id).mkdir(parents=True, exist_ok=True)
    create_context(session_id)
    if logger:
        logger.info(
            "start session=%s project_id=%s", session_id, project_id or "none",
        )
    cp = context_path(session_id)
    print_orientation(
        session_id, context_path=cp, target=_orientation_target(session_id),
    )
    print(f"\n__CONTX_EXPORT__ SESSION_ID={session_id}")


def refresh(
    logger=None, shell_pid=None, session_file=None, project_name=None,
    session_id=None, subproject_name=None,
) -> None:
    """
    Refresh an existing session's context and print its orientation
    banner.
    """
    if session_id is not None:
        session_path = _sf(session_id)
        if not session_path.exists():
            print(f"ERROR: session '{session_id}' not found. "
                  "Use 'contx stat' to list sessions.")
            sys.exit(2)
    else:
        session_id, session_path, source = resolve(mode="refresh")
        if session_id is None:
            print("ERROR: cannot refresh — no SESSION_ID in env and "
                  "no Claude session anchor matched.")
            print()
            print("Known sessions:")
            for s in list_sessions():
                ccsid_val = s.get("claude_session_id", "-")
                _cc = ccsid_val[:8] if ccsid_val != "-" else "-"
                print(
                    f"  {s['session_id']}  project={s.get('project_id','-')}  "
                    f"started={s.get('started','-')}  ccsid={_cc}",
                )
            print()
            print("Either: export SESSION_ID=<id>  OR  "
                  "~/bin/contx attach <id>  OR  ~/bin/contx start <name>")
            sys.exit(2)

    data = _parse(session_path)
    existing_project_name = data.get("project_id") or None
    if project_name is None:
        project_name = existing_project_name

    if project_name is not None and project_name != existing_project_name:
        others = [sid for sid in project_sessions(project_name) if sid != session_id]
        if others:
            print(f"Error: {taken_message(project_name, others)}", file=sys.stderr)
            sys.exit(2)
        if data.get("target_kind") == "repository":
            print(
                "Error: a repository-only session cannot also name a "
                "project", file=sys.stderr,
            )
            sys.exit(2)
        subproject_id = (
            subproject_name if subproject_name is not None
            else data.get("subproject_id", "")
        )
        workspace_name = data.get("workspace", "")
        try:
            ensure_project_exists(workspace_name, project_name, subproject_id)
            target = resolve_memory_target({
                **data, "target_kind": "project", "project_id": project_name,
                "subproject_id": subproject_id,
            })
        except (OSError, ValueError, FileExistsError) as exc:
            print(f"ERROR: {exc}")
            sys.exit(2)
        set_session_identity(
            session_id, project_id=project_name, subproject_id=subproject_id,
            repositories=list(target.repository_ids),
            branch_parent=target.branch_parent,
            branch_repository=target.branch_repository,
            branch_ref=target.branch_ref,
        )
        for field in ("research", "area", "child"):
            update_session_field(session_id, field, "")
        subproject_name = subproject_id
    elif subproject_name is not None:
        update_session_field(session_id, "subproject_id", subproject_name)

    create_context(session_id)

    if logger:
        logger.info(
            "refresh session=%s project_id=%s", session_id,
            project_name or "none",
        )
    cp = context_path(session_id)
    print_orientation(
        session_id, context_path=cp, target=_orientation_target(session_id),
    )
    update_session_field(
        session_id, "last_refresh", time.strftime("%Y-%m-%dT%H:%M:%S"),
    )
    print(f"\n__CONTX_EXPORT__ SESSION_ID={session_id}")


def restart(logger=None, project_name=None, session_id=None) -> None:
    """
    Stop the current session and start a fresh one with the same
    parameters -- does nothing further if there was no session to
    stop.
    """
    message, stopped = stop(session_id)
    print(message)
    if not stopped:
        return
    start(logger=logger, project_name=project_name, session_id=session_id)


