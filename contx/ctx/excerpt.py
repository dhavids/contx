"""
Harness-neutral transcript helpers: timestamp parsing, tail reading,
context-update turn detection and per-file tool-call counts. Each harness
parses its own entries (contx/harness/).
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path


MAX_RESULT_CHARS = 100
# A user prompt is clipped to this; the assistant text around it carries the rest.
MAX_USER_CHARS = 600


def ts_ns(stamp) -> int | None:
    """
    Parse a transcript entry's `timestamp` field (ISO-8601, `Z` suffix)
    into integer nanoseconds since epoch. None if missing or unparseable.
    """
    if not isinstance(stamp, str):
        return None
    try:
        value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return int(value.timestamp() * 1_000_000_000)


def latest_event_ns(lines):
    """
    Return the newest transcript timestamp in nanoseconds, or None.
    """
    latest = None
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = ts_ns(entry.get("timestamp"))
        if ts is not None:
            latest = max(latest or ts, ts)
    return latest


def lines_up_to_ceiling(lines: list, ceiling_ns: int) -> list:
    """
    Drop transcript lines timestamped after `ceiling_ns`; lines with no
    parseable timestamp are kept.
    """
    kept = []
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            kept.append(line)
            continue
        ts = ts_ns(entry.get("timestamp"))
        if ts is not None and ts > ceiling_ns:
            continue
        kept.append(line)
    return kept


def fmt_ts_ns(ns: int) -> str:
    """
    Render a nanosecond timestamp as UTC ISO-8601, for log messages.
    """
    if not ns:
        return "(start)"
    return datetime.fromtimestamp(
        ns / 1_000_000_000, tz=timezone.utc,
    ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def last_attach_ts_ns(lines: list, contx_sid: str) -> int:
    """
    Return the nanosecond timestamp of the latest
    `__CONTX_EXPORT__ SESSION_ID=<contx_sid>` marker in the transcript,
    or 0 if there is none.
    """
    marker = f"__CONTX_EXPORT__ SESSION_ID={contx_sid}"
    latest = 0
    for line in lines:
        if marker not in line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = ts_ns(entry.get("timestamp"))
        if ts is not None:
            latest = max(latest, ts)
    return latest


def is_context_update_request(text: str) -> bool:
    """
    True when a prompt asks for a context or record update.
    """
    command = (
        r"(?:--mpctx|--mctx|--pctx|--uallm|--muall|--uall|--ctx|--updr"
        r"|contx\s+(?:(?:start|done|get|add|wait)\s+)?(?:ctx|pctx|updr|request))\b"
    )
    return bool(
        re.search(rf"^\s*`?{command}", text, re.IGNORECASE)
        or re.search(
            rf"\b(?:run|do|try|execute|rerun|another)\b[^\n]{{0,80}}{command}",
            text, re.IGNORECASE,
        )
    )


def is_context_update_command(command: str) -> bool:
    """
    True when a shell command runs an contx context or record update.
    """
    return bool(re.search(
        r"(?:^|[/\s])contx\s+(?:(?:start|done|get|add|wait)\s+)?"
        r"(?:ctx|pctx|updr|request|ctx-worker)\b",
        command,
    ))


def has_recognized_transcript_entries(
    lines: list, cursor_ns: int, harness,
) -> bool:
    """
    True when any entry after `cursor_ns` is one `harness` reads.
    """
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        entry_ts = ts_ns(entry.get("timestamp"))
        if entry_ts is None or entry_ts <= cursor_ns:
            continue
        if harness.recognizes(entry):
            return True
    return False


def user_prompt_line(prompt: str) -> str:
    """
    One `[User]` excerpt line for a prompt, clipped to `MAX_USER_CHARS`;
    "" for harness-injected text (commands, reminders, compaction notes).
    """
    prompt = prompt.strip()
    if not prompt or prompt.startswith("<"):
        return ""
    if prompt.startswith("This session is being continued"):
        return ""
    flat = " ".join(prompt.split())
    if len(flat) > MAX_USER_CHARS:
        flat = flat[:MAX_USER_CHARS] + " …"
    return f"[User] {flat}"


def _stamp_at(handle, offset: int):
    """
    The timestamp of the first line that starts after `offset` and has one,
    or None if the next 50 lines have none.
    """
    handle.seek(offset)
    handle.readline()
    for _ in range(50):
        line = handle.readline()
        if not line:
            return None
        try:
            stamp = ts_ns(json.loads(line).get("timestamp"))
        except (json.JSONDecodeError, AttributeError):
            continue
        if stamp is not None:
            return stamp
    return None


def read_after(path, after_ns: int) -> list:
    """
    The transcript lines from 256 KB before the first entry newer than
    `after_ns` to the end, at most the last 32 MB.
    """
    margin = 256 * 1024
    cap = 32 * 1024 * 1024
    size = Path(path).stat().st_size
    with open(path, "rb") as handle:
        low, high = 0, size
        # Find the offset where entries turn newer than the mark
        while high - low > margin:
            mid = (low + high) // 2
            stamp = _stamp_at(handle, mid)
            # An unknown stamp narrows toward the start, so more is read
            if stamp is None or stamp > after_ns:
                high = mid
            else:
                low = mid
        start = max(low - margin, size - cap, 0)
        handle.seek(start)
        # Drop the partial line the offset landed in
        if start:
            handle.readline()
        data = handle.read()
    return data.decode("utf-8", "replace").splitlines()


def read_end(path, size: int = 1024 * 1024) -> list:
    """
    The last `size` bytes of a transcript as whole lines.
    """
    with open(path, "rb") as handle:
        handle.seek(0, 2)
        start = max(0, handle.tell() - size)
        handle.seek(start)
        # Drop the partial line the offset landed in
        if start:
            handle.readline()
        return handle.read().decode("utf-8", "replace").splitlines()


def tally_files(lines: list, after_ns: int, harness) -> tuple:
    """
    Count `harness`'s file tool calls in transcript `lines` newer than
    `after_ns`; returns (per-file counts, newest timestamp seen).
    """
    found = {}
    newest = after_ns
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        stamp = ts_ns(entry.get("timestamp"))
        if stamp is None or stamp <= after_ns:
            continue
        for path, is_read, chars in harness.file_uses(entry):
            row = found.setdefault(
                path, {"reads": 0, "edits": 0, "chars": 0, "last_ns": 0},
            )
            if is_read:
                row["reads"] += 1
            else:
                row["edits"] += 1
                row["chars"] += chars
            row["last_ns"] = max(row["last_ns"], stamp)
            newest = max(newest, stamp)
    return found, newest
