import os
from pathlib import Path


class Harness:
    """
    One agent harness (Claude Code, Codex, ...): how contx finds its
    window, reads its transcript, and installs its instructions and hooks.
    A subclass sets the class fields and overrides what its harness has.

    Fields:
        name: registry key and `_index/<name>/` pointer directory.
        env_var: environment variable holding the current window id.
        session_key: `.session` field recording the attached window id.
        instruction_file: file the harness reads its instructions from.
        transcripts: whether contx reads this harness's transcripts.
    """

    name = ""
    env_var = ""
    session_key = ""
    instruction_file = ""
    transcripts = True


    # Public Methods

    def window_id(self) -> str:
        """
        This process's window id for the harness, or "" outside it.
        """
        return os.environ.get(self.env_var, "").strip() if self.env_var else ""

    def transcript_path(self, window_id: str, workspace: Path) -> Path | None:
        """
        Path to the window's transcript, or None if the harness keeps none.
        """
        return None

    def excerpt(self, lines: list, cursor_ns: int) -> list:
        """
        Turn transcript lines newer than `cursor_ns` into excerpt lines:
        `[User] ...` prompts, assistant prose, `$ cmd` with `-> result`,
        and `[Tool] path` file markers.
        """
        return []

    def recognizes(self, entry: dict) -> bool:
        """
        Whether a parsed transcript entry is one `excerpt` reads.
        """
        return False

    def file_uses(self, entry: dict) -> list:
        """
        The file tool calls in one parsed transcript entry, as
        `(path, is_read, chars_changed)` tuples.
        """
        return []

    def install(self, workspace: Path, staged: Path) -> list:
        """
        Install the harness's settings and hooks into `workspace` from the
        `staged` runtime folder; returns the paths written.
        """
        return []
