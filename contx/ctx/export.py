"""
Portable rendering of a session's context for use outside a contx-aware
harness: a web chat, another CLI, or a teammate. The text names no
absolute path inside a known root, no contx command and no `#DO NOW`;
entry ids are shown as `[d7k2]` so an update can name them.
"""
import re
from pathlib import Path

from .context import ID_SECTIONS
from .entries import ensure_file_ids, show_ids
from .update_block import CLOSE, header
from ..utils.constants import REPOSITORY_HEADINGS
from ..utils.memory.records import repository_checkouts, resolve_memory_target
from ..utils.parser.sections import extract_section
from ..utils.paths import (
    CONTX_HOME, context_lock_path, context_path, get_workspace_path,
)
from ..utils.session.resolver import _parse, session_file

MAX_CHARS = 16000
PATH_RE = re.compile(r"(?<![\w.~])(/[^\s`'\"()<>\]]+)")
# Lines that only make sense inside a contx-aware CLI
CLI_LINE_RE = re.compile(r"#DO NOW|(?:^|[\s`/])contx\s+[a-z-]+")
CONTEXT_SECTIONS = ("## Focus", "## Key Locations", "## Decisions",
                    "## Environment", "## How To")
UPDATE_RULES = """\
To update this context, reply with exactly one block in this format, copied
as plain text (not inside a code block), containing only what changed:

{opening}
# Context
## Focus
<1-3 lines: the current focus; replaces the old focus>
## Decisions
- <decision> — <why>
- replace <id>: <corrected decision> — <why>
- remove <id>
## How To
- <command> — <when to use it>
{project_block}{close}

Rules: record only changes actually made or choices the user approved, never
open options. A plain `- ` line adds an entry; `replace <id>` and
`remove <id>` use the [ids] shown in the context. Omit any heading with
nothing new."""
PROJECT_BLOCK = """\
# Project: {project}
## Status
<current status, only if it changed>
## Decisions
- <decision> — <why>
"""


def render(session_id: str, with_update: bool = True) -> str:
    """
    The session's context, its project and repository records, and (with
    `with_update`) the instructions for replying with an update block,
    trimmed to `MAX_CHARS` by dropping repository detail first.
    """
    data = _parse(session_file(session_id))
    target = _target(data)
    roots = _roots(session_id, target)
    parts = [_title(data, target), _context(session_id, roots)]
    project = _project(target, roots)
    repositories = _repositories(target, roots)
    update = update_request(session_id) if with_update else ""
    while repositories and _size(parts, project, repositories, update) > MAX_CHARS:
        repositories.pop()
    blocks = parts + [project] + repositories + [update]
    text = "\n\n".join(block for block in blocks if block)
    return text[:MAX_CHARS].rstrip() + "\n"


def update_request(session_id: str) -> str:
    """
    The text asking a chat to reply with a CONTX-UPDATE block for this
    session, with the block's opening line filled in.
    """
    data = _parse(session_file(session_id))
    target = _target(data)
    project = target.project_id if target and target.kind == "project" else ""
    opening = header(project, data.get("subproject_id", ""), session_id) if (
        project
    ) else f"<<<CONTX-UPDATE v1 session={session_id}"
    project_block = f"\n{PROJECT_BLOCK.format(project=project)}" if project else "\n"
    return "## Updating this context\n\n" + UPDATE_RULES.format(
        opening=opening, project_block=project_block, close=CLOSE,
    )


def portable_line(line: str, roots: list) -> str:
    """
    `line` with absolute paths under a root made relative to it, home paths
    shown as `~/...`, and contx-home paths dropped to their file name.
    """
    def replace(match):
        path = Path(match.group(1))
        for root, label in roots:
            if path.is_relative_to(root):
                relative = path.relative_to(root)
                return str(Path(label) / relative) if label else str(relative)
        if path.is_relative_to(CONTX_HOME):
            return path.name
        if path.is_relative_to(Path.home()):
            return "~/" + str(path.relative_to(Path.home()))
        return match.group(1)
    return PATH_RE.sub(replace, line)


def _context(session_id: str, roots: list) -> str:
    text = ensure_file_ids(context_path(session_id), ID_SECTIONS,
                           context_lock_path(session_id))
    if not text:
        return ""
    shown = show_ids(text, ID_SECTIONS)
    blocks = [_clean(extract_section(shown, h), roots) for h in CONTEXT_SECTIONS]
    return "\n\n".join(block for block in blocks if block)


def _project(target, roots: list) -> str:
    text = ensure_file_ids(target.project_path, ("## Decisions",)) if target else ""
    if not text:
        return ""
    text = show_ids(text, ("## Decisions",))
    name = target.subproject_id or target.project_id
    blocks = [
        _clean(extract_section(text, heading), roots, f"## Project {heading[3:]}")
        for heading in ("## Status", "## Goals", "## Decisions")
    ]
    body = "\n\n".join(block for block in blocks if block)
    return f"# Project: {name}\n\n{body}" if body else ""


def _repositories(target, roots: list) -> list:
    if not target:
        return []
    found = []
    for repo_id, path in zip(target.repository_ids, target.repository_paths):
        text = ensure_file_ids(path, REPOSITORY_HEADINGS)
        if not text:
            continue
        text = show_ids(text, REPOSITORY_HEADINGS)
        blocks = [_clean(extract_section(text, h), roots) for h in REPOSITORY_HEADINGS]
        body = "\n\n".join(block for block in blocks if block)
        if body:
            found.append(f"# Repository: {repo_id}\n\n{body}")
    return found


def _clean(section: str, roots: list, heading: str = None) -> str:
    """
    A section without CLI-only lines and with portable paths; "" when it
    has no content left.
    """
    lines = section.splitlines()
    if len(lines) < 2:
        return ""
    body = [
        portable_line(line, roots) for line in lines[1:]
        if not CLI_LINE_RE.search(line)
    ]
    if not any(line.strip() and not line.startswith("#") for line in body):
        return ""
    return "\n".join([heading or lines[0]] + body).strip()


def _title(data: dict, target) -> str:
    if target and target.kind == "project":
        sub = target.subproject_id or "main"
        name = f"{target.project_id} (subproject {sub})"
    elif target:
        name = f"repository {target.repository_ids[0]}"
    else:
        name = f"session {data.get('session_id', '')}"
    return f"# Context: {name}\n\nSession {data.get('session_id', '')}."


def _target(data: dict):
    if not data.get("target_kind"):
        return None
    try:
        return resolve_memory_target(data, allow_missing=True)
    except (OSError, ValueError):
        return None


def _roots(session_id: str, target) -> list:
    """
    `(root, label)` pairs for relative paths: the workspace unlabelled,
    each repository checkout labelled with its id. Longest roots first.
    """
    workspace = get_workspace_path()
    pairs = [(Path(workspace), "")] if workspace else []
    ws_name = _parse(session_file(session_id)).get("workspace", "")
    for repo_id in target.repository_ids if target else ():
        try:
            checkouts = repository_checkouts((repo_id,), ws_name)
        except (OSError, ValueError):
            continue
        pairs += [(path, repo_id) for path in checkouts]
    return sorted(pairs, key=lambda pair: len(str(pair[0])), reverse=True)


def _size(parts: list, project: str, repositories: list, update: str) -> int:
    blocks = parts + [project] + repositories + [update]
    return sum(len(block) + 2 for block in blocks if block)
