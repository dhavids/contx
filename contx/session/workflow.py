import os
import tempfile
import time
from pathlib import Path

from ..utils.session.resolver import (
    _parse, _write, attach, mint_session_id, move_windows, resolve, session_file,
)
from ..ctx.context import ID_SECTIONS, set_key_locations, split_key_locations
from ..ctx.entries import ensure_ids, strip_id
from ..utils.io.filelock import file_lock
from ..utils.parser.sections import extract_section, merge_log_entries
from ..utils.paths import context_path, _read_config


def _context_entries(text: str, heading: str) -> list[str]:
    section = extract_section(text, heading)
    if not section:
        return []
    return [line for line in section.splitlines()[1:] if line.strip()]


def _write_atomic(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(content)
        if path.exists():
            os.chmod(name, path.stat().st_mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _create_context(sid: str, mode: str, name: str):
    from ..ctx.context import ensure
    ensure(context_path(sid), {"session": sid, "mode": mode, "name": name})


class SessionWorkflow:
    """
    Create, reconcile, and merge temporary and inherited sessions.
    """

    def create(self, mode: str, label: str = "") -> dict:
        """
        Create a child (`spawn`) or standalone (`temp`) session.
        """
        if mode not in ("spawn", "temp"):
            raise ValueError(f"unknown session mode: {mode}")
        parent_sid = None
        parent = {}
        if mode != "temp":
            parent_sid, parent_path, _ = resolve(mode="refresh")
            if not parent_sid:
                raise ValueError("no active parent session")
            parent = _parse(parent_path)
            if parent.get("collapsed_into"):
                raise ValueError("parent session is already collapsed")

        sid = mint_session_id()
        display = label or f"{mode}-{sid}"
        if "\n" in display or "\r" in display or "=" in display:
            raise ValueError("session name cannot contain newlines or '='")
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        data = {
            "session_id": sid, "session_mode": mode, "session_name": display,
            "started": now,
        }
        if parent_sid:
            data["parent_session_id"] = parent_sid
            for field in (
                "workspace", "target_kind", "project_id", "subproject_id",
                "repository_id", "repositories",
            ):
                if parent.get(field):
                    data[field] = parent[field]
        else:
            data["workspace"] = _read_config().get("default_workspace", "")

        try:
            sf = session_file(sid)
            if sf.exists():
                raise FileExistsError(f"session already exists: {sid}")
            _write(sf, data)
            _create_context(sid, mode, display)
            attach(sid)
        except Exception:
            session_file(sid).unlink(missing_ok=True)
            context_path(sid).unlink(missing_ok=True)
            raise
        return data

    def collapse(self, sid: str = "", apply: bool = False) -> dict:
        """
        Preview or reconcile a child session's context with its parent.
        """
        if not sid:
            sid, _, _ = resolve(mode="refresh")
        child_path = session_file(sid)
        if not child_path.is_file():
            raise FileNotFoundError(f"session not found: {sid}")
        child = _parse(child_path)
        parent_sid = child.get("parent_session_id", "")
        if not parent_sid:
            raise ValueError("session has no parent to collapse into")
        if child.get("collapsed_into"):
            raise ValueError("session is already collapsed")
        parent_path = session_file(parent_sid)
        if not parent_path.is_file():
            raise FileNotFoundError(f"parent session not found: {parent_sid}")
        child_context = context_path(sid)
        parent_context = context_path(parent_sid)
        source = child_context.read_text() if child_context.is_file() else ""
        preview = {"child": sid, "parent": parent_sid, "entries": {},
                   "applied": False}
        with file_lock(parent_context.with_suffix(".md.lock")):
            target = parent_context.read_text() if parent_context.is_file() else ""
            merged = target
            read, note = split_key_locations(merged)
            known = {line for line in read + note}
            incoming = [
                line for group in split_key_locations(source) for line in group
                if line not in known
            ]
            preview["entries"]["## Key Locations"] = incoming
            if incoming:
                merged = set_key_locations(merged, read, note + incoming)
            for heading in ID_SECTIONS:
                incoming = [strip_id(line) for line in _context_entries(source, heading)]
                existing = {strip_id(line) for line in _context_entries(merged, heading)}
                additions = [line for line in incoming if line not in existing]
                preview["entries"][heading] = additions
                if additions:
                    merged = merge_log_entries(merged, heading, additions)
            merged = ensure_ids(merged, ID_SECTIONS)
            if apply:
                _write_atomic(parent_context, merged)
                child["collapsed_into"] = parent_sid
                child["collapsed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                _write(child_path, child)
                preview["applied"] = True
        if apply:
            move_windows(sid, parent_sid)
        return preview
