import os
from pathlib import Path

from ..utils.staging import merge_into_workspace_file, strip_marker_block

# Marker blocks older contx versions and owrap wrote into instruction files
OLD_BLOCKS = tuple(
    (tool, marker) for tool in ("contx", "owrap") for marker in ("planner", "executor")
)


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
        Install the staged manual into the harness's instruction file and
        its hooks into `workspace`; returns the paths written.
        """
        written = []
        if self.instruction_file:
            dest = workspace / self.instruction_file
            merge_into_workspace_file(
                dest, (staged / "manual.md").read_text().rstrip(), "manual",
            )
            for tool, marker in OLD_BLOCKS:
                strip_marker_block(dest, marker, tool)
            written.append(dest)
        return written + self._install_hooks(workspace, staged / self.name)

    def notices(self, workspace: Path) -> list:
        """
        Warnings about the harness's settings in `workspace` that the user
        should act on after an install.
        """
        return []


    # Private Methods

    def _install_hooks(self, workspace: Path, staged: Path) -> list:
        """
        Merge the harness's staged hook settings into `workspace`.
        """
        return []
