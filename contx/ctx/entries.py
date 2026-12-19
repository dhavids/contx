"""
Stable entry ids and edit ops for list sections of context.md, project
records and repository memory. An id is a hidden trailing comment,
`- text <!-- id:d7k2 -->`, unique within its file. An update names an
entry by id to replace or remove it; any other line adds one.
"""
import re
import secrets
import string

from ..utils.io.filelock import file_lock
from ..utils.parser.sections import extract_section, replace_section

ID_RE = re.compile(r"\s*<!-- id:([a-z0-9]{4}) -->\s*$")
SHOWN_ID_RE = re.compile(r"^- \[([a-z0-9]{4})\]\s+")
OP_RE = re.compile(
    r"^-\s+(?:(add):\s*(.*)|(replace)\s+([a-z0-9]{4}):\s*(.*)"
    r"|(remove)\s+([a-z0-9]{4}))\s*$"
)
ID_CHARS = string.ascii_lowercase + string.digits


# Ids

def split_id(line: str) -> tuple:
    """
    Return `(line without its id comment, id or None)`.
    """
    match = ID_RE.search(line)
    if not match:
        return line.rstrip(), None
    return line[:match.start()].rstrip(), match.group(1)


def strip_id(line: str) -> str:
    """
    Return `line` without its trailing id comment.
    """
    return split_id(line)[0]


def with_id(line: str, entry_id: str) -> str:
    """
    Return `line` carrying `entry_id` as its trailing comment.
    """
    return f"{strip_id(line)} <!-- id:{entry_id} -->"


def file_ids(text: str) -> set:
    """
    Every entry id used anywhere in `text`.
    """
    return set(re.findall(r"<!-- id:([a-z0-9]{4}) -->", text))


def mint_id(taken: set) -> str:
    """
    A new 4-character id not in `taken`, which it is added to.
    """
    while True:
        entry_id = "".join(secrets.choice(ID_CHARS) for _ in range(4))
        if entry_id not in taken:
            taken.add(entry_id)
            return entry_id


def ensure_ids(text: str, headings) -> str:
    """
    Give every `- ` entry under each of `headings` an id, minting one for
    entries without and for repeats of an id already used in the file.
    """
    taken = set()
    seen = set()
    lines = text.splitlines()
    sections = _section_spans(lines, headings)
    for start, end in sections:
        for i in range(start, end):
            line = lines[i]
            if not line.startswith("- "):
                continue
            _, entry_id = split_id(line)
            if entry_id:
                taken.add(entry_id)
    for start, end in sections:
        for i in range(start, end):
            line = lines[i]
            if not line.startswith("- "):
                continue
            body, entry_id = split_id(line)
            if not entry_id or entry_id in seen:
                entry_id = mint_id(taken)
            seen.add(entry_id)
            lines[i] = f"{body} <!-- id:{entry_id} -->"
    trailing = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + trailing


def ensure_file_ids(path, headings, lock_path=None) -> str:
    """
    Give `path`'s entries under `headings` ids, writing the file only when
    one was missing, and return its text. Returns "" for a missing file.
    """
    if not path or not path.exists():
        return ""
    with file_lock(lock_path or path.with_name(path.name + ".lock")):
        text = path.read_text()
        fixed = ensure_ids(text, headings)
        if fixed != text:
            path.write_text(fixed)
    return fixed


def show_ids(text: str, headings) -> str:
    """
    Render `text` for reading: entries under `headings` show their id as a
    `[d7k2]` prefix, and no id comment is left anywhere.
    """
    lines = text.splitlines()
    for start, end in _section_spans(lines, headings):
        for i in range(start, end):
            body, entry_id = split_id(lines[i])
            if entry_id and body.startswith("- "):
                lines[i] = f"- [{entry_id}] {body[2:]}"
    return "\n".join(strip_id(line) for line in lines)


# Ops

def parse_op(line: str) -> tuple:
    """
    Parse one update line into `("add", text)`, `("replace", id, text)` or
    `("remove", id)`. A plain `- text` line, or one with a shown `[id]`
    prefix copied from rendered context, is an add.
    """
    match = OP_RE.match(line.strip())
    if match:
        if match.group(1):
            return ("add", match.group(2).strip())
        if match.group(3):
            return ("replace", match.group(4), match.group(5).strip())
        return ("remove", match.group(7))
    text = line.strip().removeprefix("- ").strip()
    return ("add", SHOWN_ID_RE.sub("", f"- {text}").removeprefix("- "))


def apply_ops(
    text: str, heading: str, ops: list, key_fn, cap: int = None,
    prepend: bool = False,
) -> str:
    """
    Apply `ops` to the entries under `heading`: replace and remove act on
    the entry with that id; an add whose `key_fn` matches an existing
    entry replaces it, otherwise it is appended (or prepended). Trims to
    the newest `cap` entries. Raises ValueError for an unknown id.
    """
    section = extract_section(text, heading)
    entries = [
        line for line in (section.splitlines()[1:] if section else [])
        if line.strip()
    ]
    by_id = {split_id(line)[1]: i for i, line in enumerate(entries)}
    removed = set()
    added = []
    for op in ops:
        if op[0] in ("replace", "remove"):
            if op[1] not in by_id:
                raise ValueError(f"{heading}: no entry with id {op[1]}")
            index = by_id[op[1]]
            if op[0] == "remove":
                removed.add(index)
            else:
                entries[index] = with_id(f"- {op[2]}", op[1])
            continue
        line = f"- {op[1]}"
        match = next(
            (i for i, old in enumerate(entries)
             if i not in removed and key_fn(old) == key_fn(line)),
            None,
        )
        if match is None:
            added.append(line)
        else:
            old_id = split_id(entries[match])[1]
            entries[match] = with_id(line, old_id) if old_id else line
    kept = [line for i, line in enumerate(entries) if i not in removed]
    merged = added + kept if prepend else kept + added
    if cap is not None:
        merged = merged[:cap] if prepend else merged[-cap:]
    return replace_section(text, heading, "\n".join([heading, ""] + merged))


def _section_spans(lines: list, headings) -> list:
    spans = []
    for heading in headings:
        level = len(heading) - len(heading.lstrip("#"))
        start = next(
            (i for i, line in enumerate(lines) if line.rstrip() == heading), None,
        )
        if start is None:
            continue
        end = len(lines)
        for i in range(start + 1, len(lines)):
            depth = len(lines[i]) - len(lines[i].lstrip("#"))
            if lines[i].startswith("#") and depth <= level:
                end = i
                break
        spans.append((start + 1, end))
    return spans
