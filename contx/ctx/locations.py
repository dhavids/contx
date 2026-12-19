"""
Machine-independent path forms for stored context and records. A path in
a repository checkout is stored as `@<repo_id>/...`, one elsewhere in the
workspace relative to it, one under home as `~/...`. Local views expand
them back to absolute paths; other paths are left as written.
"""
import re
from pathlib import Path

from ..utils.paths import CONTX_HOME, get_workspace_path
from ..utils.session.resolver import _parse, session_file

PATH_RE = re.compile(r"(?<![\w.~@])(/[^\s`'\"()<>\]]+)")
STORED_RE = re.compile(r"^@([a-z0-9][a-z0-9-]*)/(.*)$")


def session_roots(session_id: str) -> list:
    """
    `(root, label)` pairs for a session, longest root first: each linked
    repository checkout labelled with its id, then the workspace with "".
    """
    from ..utils.memory.records import repository_checkouts, resolve_memory_target

    workspace = get_workspace_path()
    pairs = [(Path(workspace), "")] if workspace else []
    data = _parse(session_file(session_id)) if session_id else {}
    repo_ids = ()
    if data.get("target_kind"):
        try:
            repo_ids = resolve_memory_target(data, allow_missing=True).repository_ids
        except (OSError, ValueError):
            repo_ids = ()
    for repo_id in repo_ids:
        try:
            checkouts = repository_checkouts((repo_id,), data.get("workspace", ""))
        except (OSError, ValueError):
            continue
        pairs += [(path, repo_id) for path in checkouts]
    return sorted(pairs, key=lambda pair: len(str(pair[0])), reverse=True)


def store_text(text: str, roots: list) -> str:
    """
    `text` with every absolute path under a root or home in stored form.
    """
    def replace(match):
        raw = match.group(1)
        # Sentence punctuation after a path is not part of it
        body = raw.rstrip(".,;:")
        tail = raw[len(body):]
        path = Path(body)
        for root, label in roots:
            if path.is_relative_to(root):
                relative = str(path.relative_to(root))
                if label:
                    stored = f"@{label}" if relative == "." else f"@{label}/{relative}"
                    return stored + tail
                return relative + tail
        if path.is_relative_to(Path.home()) and not path.is_relative_to(CONTX_HOME):
            return "~/" + str(path.relative_to(Path.home())) + tail
        return raw
    return PATH_RE.sub(replace, text)


def local_path(token: str, roots: list) -> Path | None:
    """
    The absolute path a stored path token names on this machine, or None
    when it does not look like a stored path or its repository is unknown.
    """
    token = token.strip("`")
    match = STORED_RE.match(token)
    if match:
        root = next((r for r, label in roots if label == match.group(1)), None)
        return root / match.group(2) if root else None
    if token.startswith("~/"):
        return Path.home() / token[2:]
    if token.startswith("/"):
        return Path(token)
    workspace = next((r for r, label in roots if not label), None)
    if workspace and ("/" in token or "." in token):
        return workspace / token
    return None


def local_bullet(line: str, roots: list) -> str:
    """
    A `path — reason` entry with its leading stored path expanded to the
    absolute path on this machine.
    """
    path_token, sep, rest = line.partition(" ")
    path = local_path(path_token, roots)
    return f"{path}{sep}{rest}" if path else line


def portable_text(text: str, roots: list) -> str:
    """
    `text` for readers on other machines: stored form, with `@<repo>/`
    shown as `<repo>/` and contx-home paths reduced to their file name.
    """
    def home_name(match):
        path = Path(match.group(1))
        return path.name if path.is_relative_to(CONTX_HOME) else match.group(1)

    text = PATH_RE.sub(home_name, store_text(text, roots))
    return re.sub(r"(?<![\w@])@([a-z0-9][a-z0-9-]*)/", r"\1/", text)
