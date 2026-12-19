import difflib
import json
import os
import secrets
import sys
import time
from pathlib import Path

from ..paths import SESSIONS_DIR
from ...harness import HARNESSES, current, get as get_harness

SESSION_INDEX_DIR = SESSIONS_DIR / "_index"


# Session Files

def _parse(path: Path) -> dict:
    data = {}
    try:
        for line in path.read_text().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                data[k.strip()] = v.strip()
    except Exception:
        pass
    return data


def _write(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{k}={v}" for k, v in data.items() if v is not None]
    path.write_text("\n".join(lines) + "\n")


def session_file(session_id: str) -> Path:
    return SESSIONS_DIR / session_id / ".session"


def session_files() -> list[Path]:
    """
    Return every current session's metadata file.
    """
    return sorted(SESSIONS_DIR.glob("*/.session"))


def session_label(session_id: str) -> str:
    """
    Return a session's project (subproject-qualified if set) for
    display, falling back to the raw session id when it has neither.
    """
    data = _parse(session_file(session_id))
    project = data.get("project_id")
    if not project:
        return session_id
    subproject = data.get("subproject_id")
    return f"{project}/{subproject}" if subproject else project


# Window Anchors

def window_dir(harness: str) -> Path:
    """
    The pointer directory holding `harness`'s attached windows.
    """
    return SESSION_INDEX_DIR / harness


def window_pointer(harness: str, window_id: str) -> Path:
    """
    The pointer file naming the contx session a window is attached to.
    """
    return window_dir(harness) / window_id


def contx_sid_for_window(harness: str, window_id: str) -> str | None:
    """
    The contx session a window is attached to, or None.
    """
    if not window_id:
        return None
    ptr = window_pointer(harness, window_id)
    return (ptr.read_text().strip() or None) if ptr.exists() else None


def find_window(window_id: str) -> tuple:
    """
    `(harness name, contx session)` for an attached window id, searching
    every harness, or `(None, None)` when no harness has it attached.
    """
    for harness in HARNESSES:
        sid = contx_sid_for_window(harness.name, window_id)
        if sid:
            return harness.name, sid
    return None, None


def mint_session_id() -> str:
    return secrets.token_hex(3)


def _detached_marker(harness: str, window_id: str) -> Path:
    return SESSION_INDEX_DIR / f"{harness}_detached" / window_id


def list_sessions() -> list:
    """
    Return session records with ownership for the current window.
    """
    out = []
    windows = [(h.session_key, h.window_id()) for h in HARNESSES if h.window_id()]
    if SESSIONS_DIR.exists():
        for sf in session_files():
            d = _parse(sf)
            sid = d.get("session_id") or sf.stem
            d["session_id"] = sid
            d["owned_by_current"] = any(d.get(key) == wid for key, wid in windows)
            out.append(d)
    return out


def project_sessions(project_id: str) -> list:
    """
    Ids of the sessions that target `project_id` itself, not a
    repository or a child session.
    """
    return [
        data["session_id"] for data in list_sessions()
        if data.get("project_id") == project_id
        and not data.get("repository_id") and not data.get("parent_session_id")
    ]


def taken_message(project_id: str, session_ids: list) -> str:
    """
    The refusal for a project that already has live sessions.
    """
    return (
        f"project '{project_id}' already has session {', '.join(session_ids)}: "
        f"attach one with `contx attach <id>` and stop the others with "
        f"`contx session stop <id>`."
    )


def _rebind_stale_anchor(sid: str, harness, window_id: str) -> None:
    """
    Point `window_id`'s anchor at `sid` and record it in the session file.
    """
    ptr = window_pointer(harness.name, window_id)
    current = ptr.read_text().strip() if ptr.exists() else None
    if current != sid:
        ptr.parent.mkdir(parents=True, exist_ok=True)
        ptr.write_text(sid)
    _detached_marker(harness.name, window_id).unlink(missing_ok=True)
    sf = session_file(sid)
    d = _parse(sf)
    if d.get(harness.session_key) != window_id:
        d[harness.session_key] = window_id
        _write(sf, d)


def _last_holder(session_key: str, token: str) -> str | None:
    """
    Return the single session that last held `token`, or None when no
    session or several sessions match.
    """
    holders = []
    for sf in session_files():
        windows = {}
        # A missing or unreadable ctx_state means no windows recorded
        try:
            state = json.loads((sf.parent / "ctx_state.json").read_text())
            windows = state.get("windows", {})
        except (OSError, ValueError):
            pass
        if _parse(sf).get(f"last_{session_key}") == token or token in windows:
            holders.append(sf.parent.name)
    return holders[0] if len(holders) == 1 else None


# Resolution

def resolve(mode: str) -> tuple:
    """
    Resolve the current contx session, minting one in start mode.
    """
    env_sid = os.environ.get("SESSION_ID", "").strip()
    windows = [(h, h.window_id()) for h in HARNESSES if h.window_id()]

    if env_sid:
        sf = session_file(env_sid)
        if sf.exists():
            # Keep each window anchor from going stale behind SESSION_ID.
            for harness, window_id in windows:
                if harness.name != "opencode":
                    _rebind_stale_anchor(env_sid, harness, window_id)
            return env_sid, sf, "env"

    for harness, window_id in windows:
        ptr = window_pointer(harness.name, window_id)
        if not ptr.exists():
            continue
        sid = ptr.read_text().strip()
        sf = session_file(sid)
        if sf.exists():
            return sid, sf, harness.session_key
        # A pointer to a removed session is stale
        ptr.unlink(missing_ok=True)

    # Reattach a resumed window to the session that last held it
    if mode == "refresh":
        for harness, window_id in windows:
            if _detached_marker(harness.name, window_id).exists():
                continue
            sid = _last_holder(harness.session_key, window_id)
            if sid:
                _rebind_stale_anchor(sid, harness, window_id)
                return sid, session_file(sid), "last_window"

    if mode == "start":
        sid = mint_session_id()
        return sid, write_new_session(sid), "minted"

    return None, None, "missing"


def write_new_session(sid: str, **fields) -> Path:
    """
    Write a new `.session` file for `sid` recording this process's window
    ids plus `fields`, and point each of those windows at it.
    """
    sf = session_file(sid)
    data = {"session_id": sid}
    data.update({h.session_key: h.window_id() for h in HARNESSES})
    data["started"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    data.update(fields)
    _write(sf, data)
    for harness in HARNESSES:
        window_id = harness.window_id()
        if not window_id:
            continue
        ptr = window_pointer(harness.name, window_id)
        ptr.parent.mkdir(parents=True, exist_ok=True)
        ptr.write_text(sid)
        _detached_marker(harness.name, window_id).unlink(missing_ok=True)
    return sf


# Anchor Binding

def _bind_anchor(target_sid: str, harness, window_id: str) -> str | None:
    """
    Point a window's anchor at target_sid, releasing it from its
    previous session, whose id is returned.
    """
    ptr = window_pointer(harness.name, window_id)
    ptr.parent.mkdir(parents=True, exist_ok=True)
    prev_sid = None
    if ptr.exists():
        prev_sid = ptr.read_text().strip()
        if prev_sid and prev_sid != target_sid:
            prev_sf = session_file(prev_sid)
            if prev_sf.exists():
                d = _parse(prev_sf)
                d[harness.session_key] = ""
                _write(prev_sf, d)
    ptr.write_text(target_sid)
    _detached_marker(harness.name, window_id).unlink(missing_ok=True)
    return prev_sid


def clear_anchors(target_sid: str, harness: str = None) -> None:
    """
    Remove every window pointer referencing target_sid, for one harness or
    all of them.
    """
    names = [harness] if harness else [h.name for h in HARNESSES]
    for name in names:
        directory = window_dir(name)
        if not directory.exists():
            continue
        for ptr in directory.iterdir():
            if ptr.is_file() and ptr.read_text().strip() == target_sid:
                ptr.unlink(missing_ok=True)


def attached_windows(session_id: str, harness: str = None) -> list:
    """
    `(harness name, window id)` for every window attached to session_id,
    for one harness or all of them.
    """
    return [
        (name, window_id) for name, window_id, sid in all_attached_windows(harness)
        if sid == session_id
    ]


def all_attached_windows(harness: str = None) -> list:
    """
    `(harness name, window id, contx session)` for every attached window,
    for one harness or all of them.
    """
    names = [harness] if harness else [h.name for h in HARNESSES]
    found = []
    for name in names:
        directory = window_dir(name)
        if not directory.exists():
            continue
        for ptr in directory.iterdir():
            sid = ptr.read_text().strip() if ptr.is_file() else ""
            if sid:
                found.append((name, ptr.name, sid))
    return found


# Attach Targets

def _suggest_attach_targets(token: str, sessions: list) -> list:
    """
    Return session/project/repository strings close to token, for a
    "did you mean" hint when no exact match was found.
    """

    candidates = set()
    for s in sessions:
        candidates.add(s.get("session_id", ""))
        candidates.add(s.get("project_id", ""))
        candidates.add(s.get("subproject_id", ""))
        candidates.add(s.get("repository_id", ""))
        if s.get("project_id") and s.get("subproject_id"):
            candidates.add(f"{s['project_id']}/{s['subproject_id']}")
    candidates.discard("")

    substring = [c for c in candidates if token.lower() in c.lower()]
    close = difflib.get_close_matches(token, candidates, n=5, cutoff=0.6)

    ordered = []
    for c in substring + close:
        if c not in ordered:
            ordered.append(c)
    return ordered[:5]


def resolve_attach_target(token: str) -> tuple:
    """
    Resolve a user-typed `contx attach` argument to a session.

    Tries an exact session id first, then an exact match on
    project_id/subproject_id/repository_id; hits are unioned and
    deduped by session_id. Collapsed sessions never match, and a single
    root session wins over its own child sessions.

    Returns (status, payload):
      ("session_id", token) — token is a valid session id
      ("unique", session_dict) — exactly one session matched
      ("ambiguous", (differential, [session_dicts])) — 2+ matched
      ("none", [suggestions]) — no match; near-miss strings, if any
    """
    if session_file(token).exists():
        return "session_id", token

    sessions = list_sessions()
    fields = ("project_id", "subproject_id", "repository_id")
    field_matches = [
        s for s in sessions if any(s.get(field) == token for field in fields)
    ]
    field_matches.extend(
        s for s in sessions
        if s.get("project_id") and s.get("subproject_id")
        and f"{s['project_id']}/{s['subproject_id']}" == token
    )

    seen = {}
    for s in field_matches:
        if not s.get("collapsed_into"):
            seen[s["session_id"]] = s
    matches = list(seen.values())
    roots = [s for s in matches if not s.get("parent_session_id")]
    if len(matches) > 1 and len(roots) == 1:
        return "unique", roots[0]

    if not matches:
        return "none", _suggest_attach_targets(token, sessions)
    if len(matches) == 1:
        return "unique", matches[0]

    varying = [
        field for field in (
            "project_id", "subproject_id", "repository_id",
        )
        if len({s.get(field, "") for s in matches}) > 1
    ]
    differential = varying[0] if len(varying) == 1 else "multi"

    matches.sort(key=lambda s: (
        s.get("project_id", ""), s.get("subproject_id", ""),
    ))
    return "ambiguous", (differential, matches)


def format_ambiguous_attach_error(target: str, differential: str, matches: list) -> str:
    """
    Format the standard AMBIGUOUS error for a resolve_attach_target()
    ambiguous result, listing each match by its differing field and
    session id so the caller knows what to re-run with.
    """
    lines = [
        f"AMBIGUOUS: '{target}' matches {len(matches)} sessions "
        f"(differing by {differential}) - results:",
    ]
    for s in matches:
        if differential != "multi":
            label = s.get(differential, "-")
        else:
            label = (
                f"project={s.get('project_id', '-')} "
                f"subproject={s.get('subproject_id', '-')} "
                f"repository={s.get('repository_id', '-')}"
            )
        lines.append(f"  {label:<24} session={s['session_id']}")
    return "\n".join(lines)


def print_known_sessions():
    """
    Print the session id/identity table for all known sessions.
    """
    print("Known sessions:")
    for s in list_sessions():
        ccsid_val = s.get("claude_session_id", "-")
        short_id = ccsid_val[:8] if ccsid_val != "-" else "-"
        identity = ""
        if s.get("target_kind") == "project":
            identity = (
                f" project={s.get('project_id', '-')}"
                f"/{s.get('subproject_id') or 'main'}"
            )
        elif s.get("target_kind") == "repository":
            identity = f" repository={s.get('repository_id', '-')}"
        print(
            f"  {s['session_id']}  started={s.get('started', '-')}  "
            f"ccsid={short_id}{identity}",
        )


def resolve_session_or_exit(token: str, print_known_on_none: bool = False) -> str:
    """
    Resolve a user-typed session id/project/repository target to a
    session id, printing the standard error and exiting(2) on an unknown
    or ambiguous match.
    """
    status, payload = resolve_attach_target(token)
    if status == "session_id":
        return token
    if status == "unique":
        return payload["session_id"]
    if status == "none":
        print(f"ERROR: no session found matching '{token}'.")
        if payload:
            print(f"Did you mean: {', '.join(payload)}?")
        if print_known_on_none:
            print()
            print_known_sessions()
        sys.exit(2)
    differential, matches = payload
    print(format_ambiguous_attach_error(token, differential, matches))
    sys.exit(2)


# Attach and Detach

def attach(target_sid: str) -> tuple:
    """
    Bind a session to the caller's harness window, or to the caller's
    parent process outside every harness.
    """
    sf = session_file(target_sid)
    if not sf.exists():
        raise FileNotFoundError(f"session not found: {target_sid}")
    d = _parse(sf)
    harness, window_id = current()
    prev_sid = None
    if harness:
        prev_sid = _bind_anchor(target_sid, harness, window_id)
    for other in HARNESSES:
        if other is not harness:
            clear_anchors(target_sid, other.name)
        d[other.session_key] = window_id if other is harness else ""
    if not harness:
        d["attached_ppid"] = str(os.getppid())
    d["last_attach"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _write(sf, d)
    return target_sid, sf, prev_sid


def detach() -> str | None:
    """
    Release the caller's window pointer and return its contx session ID.
    """
    windows = [(h, h.window_id()) for h in HARNESSES if h.window_id()]
    sid = None
    for harness, window_id in windows:
        ptr = window_pointer(harness.name, window_id)
        if ptr.exists():
            sid = sid or ptr.read_text().strip()
            ptr.unlink(missing_ok=True)
    if not sid:
        return None
    # Keep refresh from reattaching a window the user detached
    for harness, window_id in windows:
        marker = _detached_marker(harness.name, window_id)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    for harness, window_id in windows:
        _forget_window(sid, harness, window_id)
    return sid


def move_windows(from_sid: str, to_sid: str) -> list:
    """
    Point every window attached to `from_sid` at `to_sid` instead; returns
    the `(harness name, window id)` pairs moved.
    """
    moved = attached_windows(from_sid)
    for name, window_id in moved:
        _rebind_stale_anchor(to_sid, get_harness(name), window_id)
    return moved


def detach_window(window_id: str, contx_sid: str, harness: str) -> None:
    """
    Release one known window attachment: unlink its pointer and clear it
    from the session's current-window field if it was recorded there.
    """
    window_pointer(harness, window_id).unlink(missing_ok=True)
    _forget_window(contx_sid, get_harness(harness), window_id)


def _forget_window(contx_sid: str, harness, window_id: str) -> None:
    sf = session_file(contx_sid)
    if not sf.exists():
        return
    d = _parse(sf)
    if d.get(harness.session_key) != window_id:
        return
    d[f"last_{harness.session_key}"] = window_id
    remaining = [
        w for _, w in attached_windows(contx_sid, harness.name) if w != window_id
    ]
    d[harness.session_key] = remaining[-1] if remaining else ""
    _write(sf, d)


# Session Fields

def update_session_field(session_id: str, key: str, value: str):
    """
    Set/update a single field in a session file.
    """
    sf = session_file(session_id)
    if not sf.exists():
        return
    d = _parse(sf)
    d[key] = value
    _write(sf, d)


def set_session_identity(
    session_id: str,
    *,
    project_id: str | None = None,
    subproject_id: str | None = None,
    repository_id: str | None = None,
    repositories: list[str] | None = None,
    branch_parent: str | None = None,
    branch_repository: str | None = None,
    branch_ref: str | None = None,
) -> None:
    """
    Store an explicit project or repository target on a session.
    """
    if bool(project_id) == bool(repository_id):
        raise ValueError("choose exactly one project or repository target")
    if repository_id and (
        subproject_id or branch_parent or branch_repository or branch_ref
    ):
        raise ValueError("repository-only sessions cannot have a subproject")
    if subproject_id and not project_id:
        raise ValueError("subproject requires a project")
    if branch_parent and not subproject_id:
        raise ValueError("branch parent requires a subproject")
    if branch_parent and branch_parent == subproject_id:
        raise ValueError("branch subproject cannot be its own parent")
    if bool(branch_parent) != bool(branch_repository) or (
        bool(branch_parent) != bool(branch_ref)
    ):
        raise ValueError("branch requires parent, repository, and ref")

    repo_ids = list(dict.fromkeys(repositories or []))
    if repository_id:
        if repo_ids and repo_ids != [repository_id]:
            raise ValueError(
                "repository-only session must target its sole repository"
            )
        repo_ids = [repository_id]
    if branch_repository and branch_repository not in repo_ids:
        raise ValueError("branch repository must be associated with the session")

    sf = session_file(session_id)
    if not sf.exists():
        raise FileNotFoundError(f"session not found: {session_id}")
    data = _parse(sf)
    data.update({
        "target_kind": "project" if project_id else "repository",
        "project_id": project_id or "",
        "subproject_id": subproject_id or "",
        "repository_id": repository_id or "",
        "repositories": json.dumps(repo_ids, separators=(",", ":")),
        "branch_parent": branch_parent or "",
        "branch_repository": branch_repository or "",
        "branch_ref": branch_ref or "",
    })
    _write(sf, data)


def remove_session(session_id: str):
    """
    Delete a session file and all pointers to it.
    """
    sf = session_file(session_id)
    if sf.exists():
        sf.unlink(missing_ok=True)
    clear_anchors(session_id)
