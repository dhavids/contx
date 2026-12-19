import json
from pathlib import Path

from .base import Harness
from ..utils.hooks import merge_hook_file, remove_contx_hooks
from ..ctx.excerpt import (
    MAX_RESULT_CHARS, is_context_update_command, is_context_update_request,
    ts_ns, user_prompt_line,
)
from ..utils.parser.text import extract_useful_lines

# The input field holding each tool's path, and the field whose length
# counts as the amount changed
PATH_FIELDS = {
    "Read": ("file_path", ""), "Edit": ("file_path", "new_string"),
    "Write": ("file_path", "content"),
    "NotebookEdit": ("notebook_path", "new_source"),
}


class Claude(Harness):
    """
    Claude Code: one JSONL transcript per window under
    `~/.claude/projects/<workspace path with / as ->/<window id>.jsonl`.
    """

    name = "claude"
    env_var = "CLAUDE_CODE_SESSION_ID"
    session_key = "claude_session_id"
    instruction_file = "CLAUDE.md"


    # Public Methods

    def transcript_path(self, window_id: str, workspace: Path) -> Path | None:
        """
        The window's transcript path, derived from the workspace path.
        """
        project_dir = str(workspace).replace("/", "-")
        return Path.home() / ".claude" / "projects" / project_dir / f"{window_id}.jsonl"

    def excerpt(self, lines: list, cursor_ns: int) -> list:
        """
        Return the user's clipped prompts, assistant prose, Bash commands,
        file paths and the useful part of their results from transcript
        lines after `cursor_ns`, skipping context update turns.
        """
        texts = []
        pending = {}
        skip_update_turn = False
        for line in lines:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            entry_type = entry.get("type")
            content = entry.get("message", {}).get("content", [])
            if not isinstance(content, list):
                continue
            prompt = ""
            if entry_type == "user":
                prompt = " ".join(
                    block.get("text", "") for block in content
                    if isinstance(block, dict) and block.get("type") == "text"
                )
                if prompt.strip():
                    skip_update_turn = is_context_update_request(prompt)
            entry_ts = ts_ns(entry.get("timestamp"))
            if entry_ts is None or entry_ts <= cursor_ns:
                continue
            if entry_type == "user" and prompt.strip() and not skip_update_turn:
                user_line = user_prompt_line(prompt)
                if user_line:
                    texts.append(user_line)
            if entry_type == "assistant":
                self._assistant_lines(content, skip_update_turn, texts, pending)
            elif entry_type == "user":
                self._result_lines(content, texts, pending)
        return texts

    def recognizes(self, entry: dict) -> bool:
        """
        Whether a parsed transcript entry is a user or assistant message.
        """
        return entry.get("type") in ("assistant", "user")

    def notices(self, workspace: Path) -> list:
        """
        Warn when `dontAsk` is set: without a permission hook, Claude Code
        then denies every tool call the allow list does not cover.
        """
        found = []
        for name in ("settings.local.json", "settings.json"):
            path = workspace / ".claude" / name
            try:
                mode = json.loads(path.read_text()).get("permissions", {}).get(
                    "defaultMode",
                )
            except (OSError, ValueError, AttributeError):
                continue
            if mode == "dontAsk":
                found.append(
                    f"{path}: permissions.defaultMode is dontAsk (left by owrap?); "
                    "tool calls outside its allow list are denied without asking. "
                    "Remove it to get Claude Code's prompts back."
                )
        return found

    def file_uses(self, entry: dict) -> list:
        """
        The Read/Edit/Write/NotebookEdit calls in an assistant entry.
        """
        content = entry.get("message", {}).get("content", [])
        if entry.get("type") != "assistant" or not isinstance(content, list):
            return []
        uses = []
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            fields = PATH_FIELDS.get(block.get("name"))
            tool_input = block.get("input", {})
            path = tool_input.get(fields[0], "") if fields else ""
            if not path:
                continue
            is_read = block["name"] == "Read"
            chars = 0 if is_read else len(str(tool_input.get(fields[1], "")))
            uses.append((path, is_read, chars))
        return uses


    # Private Methods

    def _assistant_lines(
        self, content: list, skip_update_turn: bool, texts: list, pending: dict,
    ) -> None:
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text = block.get("text", "")
                if text.strip() and not skip_update_turn:
                    texts.append(text)
                continue
            if btype != "tool_use":
                continue
            name = block.get("name", "")
            tool_input = block.get("input", {})
            if name == "Bash":
                cmd = tool_input.get("command", "")
                if (cmd.strip() and not skip_update_turn
                        and not is_context_update_command(cmd)):
                    texts.append(f"$ {cmd}")
                    pending[block.get("id")] = name
            elif name in ("Edit", "Write", "Read"):
                path = tool_input.get("file_path", "")
                if path and (not skip_update_turn or name != "Read"):
                    texts.append(f"[{name}] {path}")
                    pending[block.get("id")] = name
            elif name == "NotebookEdit":
                path = tool_input.get("notebook_path", "")
                if path and not skip_update_turn:
                    texts.append(f"[{name}] {path}")
                    pending[block.get("id")] = name

    def _install_hooks(self, workspace: Path, staged: Path) -> list:
        """
        Merge the staged hooks into `.claude/settings.local.json`, and drop
        contx hooks an older install left in `.claude/settings.json`.
        """
        source = staged / "settings.json"
        if not source.exists():
            return []
        dest = workspace / ".claude" / "settings.local.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        current = dest.read_text() if dest.exists() else "{}"
        dest.write_text(merge_hook_file(current, source.read_text()))
        shared = workspace / ".claude" / "settings.json"
        if shared.exists():
            text = shared.read_text()
            cleaned = remove_contx_hooks(text)
            if cleaned != text:
                shared.write_text(cleaned)
        return [dest]

    def _result_lines(self, content: list, texts: list, pending: dict) -> None:
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            tool_use_id = block.get("tool_use_id")
            if tool_use_id not in pending:
                continue
            del pending[tool_use_id]
            result = block.get("content", "")
            if isinstance(result, list):
                result = " ".join(
                    b.get("text", "") for b in result
                    if isinstance(b, dict) and b.get("type") == "text"
                )
            if isinstance(result, str) and result.strip():
                texts.append(
                    f"-> {extract_useful_lines(result.strip(), MAX_RESULT_CHARS)}"
                )
