"""
Apply a context-manager dispatch's model output back to the real
context.md and to explicit project/repository memory records.
"""
import re
import time
from pathlib import Path

from .context import ID_SECTIONS, set_key_locations, split_key_locations
from .entries import apply_ops, ensure_ids, parse_op, split_id
from .update_block import unwrap
from .origin import branch_origin, strip_tag, tag_entries
from ..utils.constants import REPOSITORY_HEADINGS
from ..utils.io.filelock import file_lock
from ..utils.log import rtlog
from ..utils.memory.records import (
    mirror_docs, repository_checkouts, resolve_memory_target,
    touch_record_last_updated,
)
from ..utils.parser.sections import (
    extract_section, replace_section, split_top_sections,
)
from ..utils.paths import (
    _read_config, context_lock_path, get_workspace_path, path_may_exist,
)
from ..utils.session.resolver import _parse, session_file


CONTEXT_LIST_SECTIONS = ID_SECTIONS
CONTEXT_CAPS = {"## Decisions": 7, "## How To": 3}


def validate_output(
    output_text: str, do_context: bool, do_protocol: bool,
) -> bool:
    """
    Confirm the model's output.md is structurally usable: it parses
    into the requested top-level sections, and each section's always-
    required heading (Focus for Context, Status for Project) survived.
    A CONTX-UPDATE block is unwrapped first; a malformed one is unusable.
    """
    try:
        output_text = unwrap(output_text)[1]
    except ValueError:
        return False
    if not output_text.strip():
        return False
    sections = split_top_sections(output_text, ("Context",))
    if do_context:
        if "## Focus" not in sections.get("Context", ""):
            return False
    if do_protocol and not do_context:
        if (
            "# Project:" not in output_text
            and "# Subproject:" not in output_text
            and "# Repository:" not in output_text
            and output_text.strip() != "# No updates"
        ):
            return False
    return True


def apply_record_output(
    output_text, context_file, project_path, repository_paths,
    session_id, project_snapshot, event_ns=None,
    repository_snapshots=None, project_section=None,
):
    """
    Merge an explicit session's project and touched repository records.
    Nothing is written when the update names an id a file lacks.
    """
    output_text = unwrap(output_text)[1]
    names = ["Context"] + ([project_section] if project_section else []) + [
        f"Repository: {repo_id}" for repo_id in repository_paths
    ]
    sections = split_top_sections(output_text, tuple(names))
    check_ids(sections, context_file, project_path, project_section, repository_paths)
    if sections.get("Context"):
        merge_context(sections["Context"], context_file, session_id)
    if project_path and project_section and sections.get(project_section):
        merge_record_project(
            sections[project_section], project_path,
            project_snapshot, event_ns,
        )
    for repo_id, path in repository_paths.items():
        block = sections.get(f"Repository: {repo_id}")
        if block:
            snapshot = (
                repository_snapshots.get(repo_id)
                if repository_snapshots is not None else None
            )
            merge_record_repository(
                block, path, event_ns, snapshot,
                branch_origin(session_id, repo_id),
            )
    try:
        mirror_docs()
    except OSError as exc:
        rtlog.log("docs.copy_failed", error=str(exc)[:200])


def check_ids(
    sections, context_file, project_path, project_section, repository_paths,
):
    """
    Raise ValueError naming every replace/remove id in the update that the
    file it targets does not hold, before anything is written.
    """
    targets = [("Context", context_file, CONTEXT_LIST_SECTIONS)]
    if project_section:
        targets.append((project_section, project_path, ("## Decisions",)))
    targets += [
        (f"Repository: {repo_id}", path, REPOSITORY_HEADINGS)
        for repo_id, path in repository_paths.items()
    ]
    problems = []
    for name, path, headings in targets:
        block = sections.get(name)
        if not block or path is None:
            continue
        current = path.read_text() if path.exists() else ""
        for heading in headings:
            known = {
                split_id(line)[1]
                for line in (extract_section(current, heading) or "").splitlines()
            }
            for line in entry_lines(block, heading):
                op = parse_op(line)
                if op[0] != "add" and op[1] not in known:
                    problems.append(f"{name} {heading}: no entry with id {op[1]}")
    if problems:
        raise ValueError("update not applied: " + "; ".join(problems))


def merge_record_project(block, path, original_snapshot, event_ns=None):
    """
    Update a project record while preserving its goals and notes.
    """
    with file_lock(path.with_name(path.name + ".lock")):
        if event_ns and path.exists() and path.stat().st_mtime_ns > event_ns:
            return
        text = path.read_text() if path.exists() else ""
        current_snapshot = path.read_bytes() if path.exists() else None
        status = extract_section(block, "## Status")
        if status and current_snapshot == original_snapshot:
            text = replace_section(text, "## Status", status)
        stamp = time.strftime("%Y-%m-%d %H:%M")
        ops = [
            _stamped(parse_op(line), stamp)
            for line in entry_lines(block, "## Decisions") if line.startswith("- ")
        ]
        if ops:
            text = apply_ops(
                text, "## Decisions", ops, record_decision_key, prepend=True,
            )
        text = ensure_ids(text, ("## Decisions",))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    touch_record_last_updated(path.parent / f"{path.parent.name}.yaml")


def merge_record_repository(
    block, path, event_ns=None, snapshot=None, origin=None,
):
    """
    Apply an update's architecture facts to one repository record: adds
    are tagged with the branch `origin` when the session works on one.
    """
    with file_lock(path.with_name(path.name + ".lock")):
        if event_ns and path.exists() and path.stat().st_mtime_ns > event_ns:
            return
        if snapshot is not None and path.exists():
            if path.read_bytes() != snapshot:
                return
        text = path.read_text() if path.exists() else ""
        for heading in REPOSITORY_HEADINGS:
            ops = [
                parse_op(line) for line in entry_lines(block, heading)
                if line.startswith("- ")
            ]
            if ops:
                text = apply_ops(
                    text, heading, _tag_adds(text, heading, ops, origin), bullet_key,
                )
        text = ensure_ids(text, REPOSITORY_HEADINGS)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    touch_record_last_updated(path.parent / f"{path.parent.name}.yaml")


def _tag_adds(text, heading, ops, origin):
    current = extract_section(text, heading) or ""
    existing = [line for line in current.splitlines()[1:] if line.strip()]
    adds = [f"- {op[1]}" for op in ops if op[0] == "add"]
    tagged = iter(tag_entries(adds, existing, origin, bullet_key))
    return [
        ("add", next(tagged).removeprefix("- ")) if op[0] == "add" else op
        for op in ops
    ]


def _stamped(op, stamp):
    if op[0] == "remove":
        return op
    text = re.sub(
        r"^\d{4}-\d{2}-\d{2}(\s+\d{2}:\d{2})?\s*—\s*", "", op[-1],
    )
    return op[:-1] + (f"{stamp} — {text}",)


def record_decision_key(line):
    """
    Return a decision line's dedup key, ignoring its date stamp.
    """
    stripped = re.sub(
        r"^-\s*\d{4}-\d{2}-\d{2}(\s+\d{2}:\d{2})?\s*—\s*", "", line,
    )
    return bullet_key(stripped)


def merge_context(context_block, real_context_path, contx_sid):
    """
    Apply the model's Context block to the real context.md.
    """
    with file_lock(context_lock_path(contx_sid)):
        real_text = (
            real_context_path.read_text() if real_context_path.exists() else ""
        )

        for heading in ("## Focus", "## Environment"):
            new_text = extract_section(context_block, heading)
            if new_text:
                real_text = replace_section(real_text, heading, new_text)

        real_text = merge_key_locations(
            context_block, real_text, path_roots(contx_sid),
        )

        for heading in CONTEXT_LIST_SECTIONS:
            ops = [
                parse_op(line) for line in entry_lines(context_block, heading)
                if line.startswith("- ")
            ]
            if ops:
                real_text = apply_ops(
                    real_text, heading, ops, bullet_key,
                    cap=CONTEXT_CAPS[heading],
                )
        real_text = ensure_ids(real_text, CONTEXT_LIST_SECTIONS)

        real_context_path.write_text(real_text)


def merge_key_locations(context_block, text, roots=()):
    """
    Merge the model's Key Locations into `text`. A new Read Now list, or
    a new Focus without one, moves the dropped Read Now entries to Note.
    """
    new_read, new_note = split_key_locations(context_block)
    old_read, old_note = split_key_locations(text)
    replaced = new_read or extract_section(context_block, "## Focus")
    read = new_read[:3] if replaced else old_read

    # Merge Note, leaving out paths already listed in Read Now
    seen = {bullet_key(line) for line in read}
    note = []
    for line in old_note + old_read + new_note:
        key = bullet_key(line)
        if key in seen:
            continue
        if line not in new_note and not key_location_still_exists(line, roots):
            continue
        seen.add(key)
        note.append(line)
    return set_key_locations(text, read, note[-5:])


def entry_lines(block, heading):
    """
    Return the non-empty entry lines under `heading` within `block`,
    excluding the heading line itself.
    """
    section = extract_section(block, heading)
    if not section:
        return []
    return [line for line in section.splitlines()[1:] if line.strip()]


def bullet_key(line: str) -> str:
    """
    Dedup key for a `- X — Y` style bullet: the `X` part.
    """
    stripped = strip_tag(line.strip())
    if stripped.startswith("- "):
        stripped = stripped[2:]
    return stripped.split(" — ")[0].strip().strip("`")


def path_roots(contx_sid: str) -> list:
    """
    Return the directories a session's relative paths may start from: the
    workspace and its repository checkouts.
    """
    workspace = get_workspace_path()
    roots = [Path(workspace)] if workspace else []
    session = _parse(session_file(contx_sid))
    try:
        target = resolve_memory_target(session, allow_missing=True)
        roots += repository_checkouts(
            target.repository_ids,
            session.get("workspace") or _read_config().get("default_workspace", ""),
        )
    except (OSError, ValueError):
        pass
    return roots


def key_location_still_exists(line: str, roots=()) -> bool:
    """
    False only when a Key Locations bullet's leading path looks like a
    real repo path and no longer exists on disk. A token with no file
    extension is not treated as a path.
    """
    stripped = line.strip()
    if stripped.startswith("- "):
        stripped = stripped[2:]
    path_str = stripped.split(" ", 1)[0].strip("`") if stripped else ""
    if not path_str or "." not in path_str:
        return True
    if not roots:
        return True
    return any(path_may_exist(root / path_str) for root in roots)
