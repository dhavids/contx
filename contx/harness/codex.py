import json
import os
import shlex
from pathlib import Path

from .base import Harness
from ..utils.hooks import merge_hook_file
from ..ctx.excerpt import (
    MAX_RESULT_CHARS, is_context_update_command, is_context_update_request, ts_ns,
)
from ..utils.parser.text import extract_useful_lines


class Codex(Harness):
    """
    Codex CLI: one JSONL rollout per session under
    `$CODEX_HOME/sessions/**/rollout-*-<window id>.jsonl`.
    """

    name = "codex"
    env_var = "CODEX_SESSION_ID"
    session_key = "codex_session_id"
    instruction_file = "AGENTS.md"


    # Public Methods

    def transcript_path(self, window_id: str, workspace: Path) -> Path | None:
        """
        The newest local rollout file for the window, or None.
        """
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        matches = list((home / "sessions").glob(f"**/rollout-*-{window_id}.jsonl"))
        return max(matches, key=lambda path: path.stat().st_mtime) if matches else None

    def excerpt(self, lines: list, cursor_ns: int) -> list:
        """
        Extract assistant messages, commands with results and file changes
        from rollout lines after `cursor_ns`, skipping context update turns.
        """
        texts = []
        skip_update_turn = False
        for line in lines:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = entry.get("payload", {})
            message = self._user_message(entry, payload)
            if message.strip():
                skip_update_turn = is_context_update_request(message)
            entry_ts = ts_ns(entry.get("timestamp"))
            if entry_ts is None or entry_ts <= cursor_ns:
                continue
            if entry.get("type") == "response_item":
                if skip_update_turn or payload.get("type") != "message":
                    continue
                if payload.get("role") != "assistant":
                    continue
                for block in payload.get("content", []):
                    if isinstance(block, dict) and block.get("type") == "output_text":
                        value = block.get("text", "")
                        if value.strip():
                            texts.append(value)
            elif entry.get("type") == "event_msg":
                self._event_lines(payload, skip_update_turn, texts)
        return texts

    def recognizes(self, entry: dict) -> bool:
        """
        Whether a parsed rollout entry is a message or a completed item.
        """
        payload = entry.get("payload", {})
        if entry.get("type") == "response_item":
            return payload.get("type") == "message"
        return entry.get("type") == "event_msg" and payload.get("type") in (
            "user_message", "item_completed", "patch_apply_end",
        )


    # Private Methods

    def _event_lines(self, payload: dict, skip_update_turn: bool, texts: list) -> None:
        if payload.get("type") == "patch_apply_end" and payload.get("success"):
            texts.extend(f"[FileChange] {path}" for path in payload.get("changes", {}))
            return
        if payload.get("type") != "item_completed":
            return
        item = payload.get("item", {})
        item_type = item.get("type")
        if item_type == "AgentMessage" and not skip_update_turn:
            for block in item.get("content", []):
                if isinstance(block, dict) and block.get("type") == "text":
                    value = block.get("text", "")
                    if value.strip():
                        texts.append(value)
        elif item_type == "CommandExecution":
            command = item.get("command", [])
            if not isinstance(command, list) or not command or skip_update_turn:
                return
            if is_context_update_command(shlex.join(command)):
                return
            texts.append(f"$ {shlex.join(command)}")
            result = item.get("aggregated_output", "")
            if isinstance(result, str) and result.strip():
                texts.append(f"-> {extract_useful_lines(result, MAX_RESULT_CHARS)}")
        elif item_type == "FileChange":
            texts.extend(f"[FileChange] {path}" for path in item.get("changes", {}))

    def _install_hooks(self, workspace: Path, staged: Path) -> list:
        """
        Merge the staged hooks into `.codex/hooks.json`.
        """
        source = staged / "hooks.json"
        if not source.exists():
            return []
        dest = workspace / ".codex" / "hooks.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        current = dest.read_text() if dest.exists() else "{}"
        dest.write_text(merge_hook_file(current, source.read_text()))
        return [dest]


    # Static Methods

    @staticmethod
    def _user_message(entry: dict, payload: dict) -> str:
        if entry.get("type") == "event_msg" and payload.get("type") == "user_message":
            message = payload.get("message", "")
            return message if isinstance(message, str) else ""
        if (entry.get("type") == "response_item" and payload.get("type") == "message"
                and payload.get("role") == "user"):
            return " ".join(
                block.get("text", "") for block in payload.get("content", [])
                if isinstance(block, dict) and block.get("type") == "input_text"
            )
        return ""
