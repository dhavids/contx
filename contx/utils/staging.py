"""
Render a workspace's contx instructions and harness hook templates into its
staged folder. Staging never writes into the workspace; each harness's
`install` does that from the staged files.
"""
import re
import shlex
import shutil
from pathlib import Path

from .checkout import is_development
from .paths import CONTX_HOME, CONTX_ROOT, TEMPLATES_DIR, staged_dir

PLACEHOLDER_RE = re.compile(r"\{\{([A-Z_]+)\}\}")
# Matches only innermost {{IF:FLAG}}...{{ENDIF}} blocks
COND_RE = re.compile(r"\{\{IF:([A-Z_]+)\}\}((?:(?!\{\{IF:)[\s\S])*?)\{\{ENDIF\}\}")
INSTRUCTION_SECTIONS = ("Instructions", "Self")
# Older instruction.md section names and the section each now feeds
LEGACY_SECTIONS = {"Planner": "Instructions"}
DEFAULT_HARNESSES = ("claude",)


# Configuration

def resolve_harnesses(config: dict) -> list:
    """
    The harnesses installed into a workspace: its `harnesses` list, else
    the older `role_harnesses.planner`, else Claude Code.
    """
    from ..harness import get as get_harness

    names = config.get("harnesses")
    if names is None:
        names = (config.get("role_harnesses") or {}).get("planner")
    names = names or list(DEFAULT_HARNESSES)
    if not isinstance(names, list):
        raise ValueError("harnesses must be a list of harness names")
    return [get_harness(name) for name in dict.fromkeys(names)]


def resolve_flags(config: dict) -> dict:
    """
    Build the boolean flag map for conditional template blocks.
    """
    enabled = bool(config.get("contx_context_manager_enabled", True))
    return {
        "CONTEXT_MANAGER_ENABLED": enabled,
        "CONTEXT_MANAGER_DISABLED": not enabled,
    }


def resolve_placeholders(config: dict, workspace_name: str) -> dict:
    """
    Build the placeholder -> value map from the workspace config.
    """
    workspace = config.get("workspace", "")
    docs_root = config.get("docs_root") or (
        f"{workspace}/docs/research" if workspace else ""
    )
    default_bin = (
        CONTX_ROOT / "files" / "bin" if is_development(CONTX_ROOT)
        else Path.home() / "bin"
    )
    bin_dir = config.get("bin_dir") or str(default_bin)
    self_path = str(staged_dir(workspace_name) / "self.md")
    executable = _executable(bin_dir, "contx")
    return {
        "WORKSPACE": workspace,
        "DOCS_ROOT": docs_root,
        "BIN_DIR": bin_dir,
        "PROJECT_NAME": workspace_name,
        "CONTX_HOME": str(CONTX_HOME),
        "SELF_PATH": self_path,
        "CTX_COMMAND": f"{executable} ctx get hook",
        "REMIND_COMMAND": f"{executable} ctx get remind",
        "REFRESH_COMMAND": f"{executable} refresh",
    }


# Instructions

def read_instruction_sections(path: Path | None) -> dict:
    """
    Read the workspace-owned `## Instructions` and `## Self` sections from
    instruction.md; an older `## Planner` section counts as Instructions.
    """
    sections = {name: [] for name in INSTRUCTION_SECTIONS}
    if path is None or not path.exists():
        return {name: "" for name in INSTRUCTION_SECTIONS}
    current = None
    for line in path.read_text().splitlines():
        match = re.match(r"^## (.+?)\s*$", line)
        if match:
            name = LEGACY_SECTIONS.get(match.group(1), match.group(1))
            current = name if name in sections else None
        elif current:
            sections[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


# Rendering

def substitute(text: str, placeholders: dict) -> str:
    """
    Replace known {{NAME}} placeholders, leaving unknown ones as they are.
    """
    def replace(match):
        return placeholders.get(match.group(1), match.group(0))
    return PLACEHOLDER_RE.sub(replace, text)


def process_conditionals(text: str, flags: dict) -> str:
    """
    Strip {{IF:FLAG}}...{{ENDIF}} blocks, including nested ones, whose
    flag is falsy, and keep the contents of the rest.
    """
    def resolve_block(match):
        return match.group(2) if flags.get(match.group(1)) else ""
    # Resolve innermost blocks until none remain
    prev = None
    while prev != text:
        prev = text
        text = COND_RE.sub(resolve_block, text)
    # Collapse blank runs left by stripped blocks
    return re.sub(r"\n{3,}", "\n\n", text)


def render_template(path: Path, flags: dict, placeholders: dict) -> str:
    """
    Render one template file: conditionals first, then placeholders.
    """
    return substitute(process_conditionals(path.read_text(), flags), placeholders)


# Workspace Files

def merge_into_workspace_file(dest_path: Path, content: str, marker: str) -> None:
    """
    Write content between contx markers into dest_path, replacing an
    existing block or prepending one.
    """
    open_marker = f"<!-- contx:{marker} -->"
    close_marker = f"<!-- /contx:{marker} -->"
    wrapped = f"{open_marker}\n{content}\n{close_marker}\n"
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if not dest_path.exists():
        dest_path.write_text(wrapped)
        return
    existing = dest_path.read_text()
    open_idx = existing.find(open_marker)
    close_idx = existing.find(close_marker, open_idx) if open_idx >= 0 else -1
    if close_idx >= 0:
        before = existing[:open_idx]
        after = existing[close_idx + len(close_marker):]
        dest_path.write_text(before + wrapped + after.lstrip("\n"))
        return
    dest_path.write_text(wrapped + existing)


def strip_marker_block(dest_path: Path, marker: str, tool: str = "contx") -> None:
    """
    Remove an existing `<!-- tool:marker -->` block from dest_path if present.
    """
    if not dest_path.exists():
        return
    open_marker = f"<!-- {tool}:{marker} -->"
    close_marker = f"<!-- /{tool}:{marker} -->"
    existing = dest_path.read_text()
    open_idx = existing.find(open_marker)
    close_idx = existing.find(close_marker, open_idx) if open_idx >= 0 else -1
    if close_idx < 0:
        return
    before = existing[:open_idx]
    after = existing[close_idx + len(close_marker):]
    dest_path.write_text(before + after.lstrip("\n"))


# Staging

def stage_all(workspace_name: str) -> Path:
    """
    Render the manual (with the workspace's own instructions appended), the
    reference docs and every harness's hook templates into the workspace's
    staged folder, and return that folder.
    """
    from .paths import get_workspace_config

    config = get_workspace_config(workspace_name)
    placeholders = resolve_placeholders(config, workspace_name)
    flags = resolve_flags(config)
    docs_root = placeholders["DOCS_ROOT"]
    instructions = read_instruction_sections(
        Path(docs_root) / "instruction.md" if docs_root else None,
    )

    out_dir = staged_dir(workspace_name)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    # Harness templates land in their harness's own folder, e.g. claude/
    for template in TEMPLATES_DIR.rglob("*"):
        if not template.is_file() or "__pycache__" in template.parts:
            continue
        relative = template.relative_to(TEMPLATES_DIR)
        staged = out_dir / relative
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text(render_template(template, flags, placeholders))
    from .reference import commands_markdown
    (out_dir / "self").mkdir(parents=True, exist_ok=True)
    (out_dir / "self" / "commands.md").write_text(commands_markdown())
    _append_section(
        out_dir / "manual.md", "Workspace Instructions", instructions["Instructions"],
    )
    _append_section(out_dir / "self.md", "Workspace Notes", instructions["Self"])
    return out_dir


def _append_section(path: Path, heading: str, content: str) -> None:
    if not content or not path.exists():
        return
    path.write_text(f"{path.read_text().rstrip()}\n\n## {heading}\n\n{content}\n")


def _executable(bin_dir: str, name: str) -> str:
    directory = Path(bin_dir).expanduser()
    if directory == Path.home() / "bin":
        return f"~/bin/{name}"
    return shlex.quote(str(directory / name))
