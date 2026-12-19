"""
Merge contx's hooks into a harness's JSON settings without touching the
user's own hooks or settings.
"""
import json
import shlex
from copy import deepcopy
from pathlib import Path


# contx, and owrap whose hooks a contx install replaces
TOOLS = ("contx", "owrap")


def _contx_hook(hook: dict) -> bool:
    command = hook.get("command", "")
    if not isinstance(command, str):
        return False
    if hook.get("statusMessage") in {
        f"{verb} {tool} {noun}" for tool in TOOLS
        for verb, noun in (("Checking", "permission"), ("Saving", "context"))
    }:
        return True
    if "#DO NOW" in command and any(f"{tool} refresh" in command for tool in TOOLS):
        return True
    try:
        parts = shlex.split(command)
    except ValueError:
        return False
    # ctx-hook is the pre-rename name, still cleaned up
    return (
        len(parts) >= 2
        and Path(parts[0]).name in TOOLS
        and (
            parts[1] in {"p", "ctx-hook"}
            or parts[1:4] in (["ctx", "get", "hook"], ["ctx", "get", "remind"])
        )
    )


def merge_hooks(existing: dict, managed: dict) -> dict:
    """
    Replace contx hooks while retaining other hooks and event settings.
    """
    if not isinstance(existing, dict) or not isinstance(managed, dict):
        raise ValueError("Hook configuration must be a JSON object")
    result = deepcopy(existing)
    for event, managed_groups in managed.items():
        groups = result.get(event, [])
        if not isinstance(groups, list) or not isinstance(managed_groups, list):
            raise ValueError(f"Invalid {event} hook groups")
        retained = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                retained.append(group)
                continue
            hooks = [hook for hook in group["hooks"] if not (
                isinstance(hook, dict) and _contx_hook(hook)
            )]
            if hooks:
                retained.append({**group, "hooks": hooks})
        result[event] = retained + deepcopy(managed_groups)
    return result


def merge_hook_file(existing_text: str, managed_text: str) -> str:
    """
    Merge the `hooks` of a managed JSON settings file into an existing
    one: contx's own hooks are replaced, everything else is kept.
    """
    existing = json.loads(existing_text) if existing_text.strip() else {}
    managed = json.loads(managed_text)
    if not isinstance(existing, dict) or not isinstance(managed, dict):
        raise ValueError("hook settings must be a JSON object")
    hooks = existing.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks must be a JSON object")
    result = deepcopy(existing)
    result["hooks"] = merge_hooks(hooks, managed.get("hooks", {}))
    return json.dumps(result, indent=2) + "\n"


def remove_contx_hooks(settings_text: str) -> str:
    """
    Remove contx's hooks from a JSON settings file's text.
    """
    data = json.loads(settings_text)
    if not isinstance(data, dict):
        raise ValueError("settings must be a JSON object")
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks must be a JSON object")
    cleaned = merge_hooks(hooks, {event: [] for event in hooks})
    if cleaned == hooks:
        return settings_text
    data["hooks"] = {event: groups for event, groups in cleaned.items() if groups}
    return json.dumps(data, indent=2) + "\n"
