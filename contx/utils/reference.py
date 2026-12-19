"""
Render the command and configuration reference from the live kind
registry and config table, so the staged `self/commands.md` always matches
the CLI it describes.
"""
from . import config_keys

INTRO = """\
# Commands

Commands are `contx <action> <kind> [args]`; `contx <kind> <action>` works
too. Exact flags and examples: `contx <action> <kind> -h`. Exit code `0`
means success, `2` a usage or input error the message explains.
"""


def commands_markdown() -> str:
    """
    The full reference: every kind with its actions' usage and purpose,
    then every config key with its type, default and description.
    """
    from ..kind import ACTION_REGISTRY, KIND_REGISTRY

    lines = [INTRO, "## Command Reference", ""]
    for kind in sorted(KIND_REGISTRY):
        cls = KIND_REGISTRY[kind]
        actions = sorted(a for a, kinds in ACTION_REGISTRY.items() if kind in kinds)
        if not actions:
            continue
        summary = (cls.__doc__ or "").strip().split("\n\n")[0]
        lines += [f"### `contx {kind}`", ""]
        if summary:
            lines += [" ".join(summary.split()), ""]
        usage = getattr(cls, "usage", {})
        for action in actions:
            spec = usage.get(action, {})
            shape = spec.get("usage", "")
            text = f"- `contx {action} {kind}{' ' + shape if shape else ''}`"
            if spec.get("purpose"):
                text += f" — {spec['purpose']}"
            lines.append(text)
        lines.append("")
    lines += ["", "## Configuration", "",
              "Set with `contx set config <key> <value>`; read with "
              "`contx get config [<key>]`.", "",
              "| Key | Type | Default | Description |", "|---|---|---|---|"]
    defaults = config_keys.defaults()
    for key in config_keys.keys():
        default = defaults.get(key, "—")
        description = " ".join(str(config_keys.description(key) or "").split())
        lines.append(
            f"| `{key}` | {config_keys.kind_of(key)} | `{default}` | {description} |"
        )
    return "\n".join(lines).rstrip() + "\n"
