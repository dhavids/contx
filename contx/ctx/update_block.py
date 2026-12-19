"""
The CONTX-UPDATE v1 block: one format for a planner's output.md, an update
captured from a web chat reply and one pasted by hand.

    <<<CONTX-UPDATE v1 project=<id> [sub=<id>] [session=<id>]
    # Context
    ...
    CONTX-UPDATE>>>
"""
import re

OPEN_RE = re.compile(
    r"^<<<CONTX-UPDATE v(\d+)((?:[ \t]+\w+=\S+)*)[ \t]*$", re.MULTILINE,
)
CLOSE = "CONTX-UPDATE>>>"
VERSION = "1"


def header(project: str, subproject: str = "", session: str = "") -> str:
    """
    The opening line of a block for this target.
    """
    fields = [f"project={project}"]
    if subproject:
        fields.append(f"sub={subproject}")
    if session:
        fields.append(f"session={session}")
    return f"<<<CONTX-UPDATE v{VERSION} " + " ".join(fields)


def unwrap(text: str) -> tuple:
    """
    Return `(fields, body)` for the last complete block in `text`; text
    with no block is returned whole as the body with empty fields. Raises
    ValueError for an unsupported version or a block left unclosed.
    """
    opens = list(OPEN_RE.finditer(text))
    if not opens:
        if CLOSE in text:
            raise ValueError("update block has a closing line but no opening line")
        return {}, text
    for match in reversed(opens):
        end = text.find(CLOSE, match.end())
        if end == -1:
            continue
        if match.group(1) != VERSION:
            raise ValueError(f"unsupported update block version v{match.group(1)}")
        fields = dict(
            pair.split("=", 1) for pair in match.group(2).split() if "=" in pair
        )
        return fields, text[match.end():end].strip("\n") + "\n"
    raise ValueError("update block is not closed with " + CLOSE)


def check_target(fields: dict, project: str, subproject: str = "") -> None:
    """
    Raise ValueError when a block names a different project or subproject
    than the one being updated.
    """
    named = fields.get("project")
    if named and project and named != project:
        raise ValueError(f"update block is for project {named}, not {project}")
    sub = fields.get("sub", "")
    if named and sub and sub != (subproject or "main"):
        raise ValueError(
            f"update block is for subproject {sub}, not {subproject or 'main'}"
        )
