"""
Harness registry. Core code reaches a harness only through `get`,
`current` and `HARNESSES`; adding a harness is one module plus one entry
in `HARNESSES`, which is also the order a window is resolved in.
"""
from .claude import Claude
from .codex import Codex
from .opencode import Opencode

HARNESSES = (Claude(), Opencode(), Codex())


def get(name: str):
    """
    The harness registered as `name`; raises ValueError if unknown.
    """
    for harness in HARNESSES:
        if harness.name == name:
            return harness
    raise ValueError(f"unknown harness: {name!r}")


def current() -> tuple:
    """
    `(harness, window_id)` for the first harness whose window id is set in
    this process's environment, or `(None, "")` outside every harness.
    """
    for harness in HARNESSES:
        window_id = harness.window_id()
        if window_id:
            return harness, window_id
    return None, ""
