# contx

**Harness-independent memory and cheap execution for AI coding agents.**

contx is a CLI that gives a frontier-model planner (Claude Code or Codex)
three things:

- **Segmented memory that outlives the harness.** Project records, repository
  changes, and per-session context live as plain files in your workspace,
  organized by project, subproject, and repository rather than by chat.
  Because they belong to the workspace and not to any one agent, a different
  harness or session can pick up the project files and continue seamlessly.
- **Automatic compaction through opencode.** contx keeps the records and each
  session's `context.md` current from the transcript (`contx ctx`/`pctx`, a
  PreCompact hook, and a background daemon sweep),
  dispatching the work to opencode **free models** instead of the planner's
  own tokens. After a compaction the planner re-reads its state instead of
  starting cold. Setting a project's `risk` level to `high` disables this.
- **Execution offloaded to opencode.** The frontier model plans and reviews;
  reads, edits, and long tasks go to an opencode-backed executor (`contx
  read`/`exec`/`agent`/`task`, or `contx f`), with session isolation, a
  server pool, and watchdog-based stall/failure handling.

Memory management and execution are independent. Memory and compaction run
regardless of whether execution is enabled, except for *high-risk projects*.
Execution can be turned off with `contx_runner_enabled: false`, and the
planner then works directly.

opencode is optional. Without it, install still works, runner commands are
off, and nothing updates by itself: see [No opencode](#no-opencode).

Full reference docs — session lifecycle, every command, config keys,
timeouts, troubleshooting — live under `templates/self/*.md` and are staged
into each workspace's `CLAUDE.md`/`AGENTS.md`/`self.md` by `contx sync`. This
file covers only install and setup.

## Requirements

- Claude Code (VSCode or CLI) and/or Codex CLI, as the planner
- opencode CLI (tested with 2.6.3), for automatic compaction and execution;
  optional, see [No opencode](#no-opencode)
- Python >= 3.10
- PyYAML for the Python interpreter used to run `setup.py`
- bubblewrap (`bwrap`), only to run a development checkout

## Install

```bash
git clone https://github.com/dhavids/contx.git
cd contx
python3 setup.py     # installs the contx launcher for this checkout
```

Install PyYAML first if it is missing (`python3 -c "import yaml"` checks). On
Linux, where `pip` may refuse to install into the system Python, use
`sudo apt install python3-yaml`.

This installs the `contx` launcher to `~/bin`. After a code update, run
`python3 update.py` to refresh it, and restart any running contx processes
to load the changed code.

### Home

contx keeps its state (configs, sessions, runtime files, the `.docs` copy) in
one home directory, chosen in this order:

1. the `CONTX_HOME` environment variable;
2. the path written in the one-line file `~/.contx_home`;
3. `~/.contx`.

### First run

For a new workspace, run `contx setup <workspace_path> --planner claude
--executor opencode` first (pass `.` as the path for the current directory) —
it writes the workspace config and stages `CLAUDE.md`/`AGENTS.md`/`self.md`
(`claude` → `CLAUDE.md`; `codex`/`opencode` → `AGENTS.md`). `--docs_root
<path>` sets where project and repository records live. Workspace-owned
additions live in `docs_root/instruction.md`; its `## Planner`/`## Executor`/
`## Self` sections are merged into the corresponding staged document on every
sync.

Then start a session and sync workspace settings/hooks:

```bash
~/bin/contx start project <project_name>
contx sync
```

Check the result with `contx get config` (every key with its value),
`contx get daemon` and `contx do stat` (sessions, recent tasks, live
stages).

### No opencode

If `opencode` is not on `PATH`, setup says so and carries on. Then:

- the daemon sweep and the PreCompact hook do not dispatch updates;
- the session banner says opencode is not installed;
- the planner is reminded to update the files itself. The `UserPromptSubmit`
  and `PreToolUse` hooks run `contx ctx get remind`, which prints a reminder
  once enough new transcript has built up, at the same thresholds automatic
  updates use (fractions of `ctx_limit_chars`), at most once every 5 minutes.
  It names `--mctx` or `--mpctx` as needed. A background worker keeps the
  pending size current so the hook only reads it.

`--mctx` updates `context.md` by hand: `contx ctx template`, write `output.md`,
`contx ctx done`. `--mpctx` does the same through `contx pctx template` and
`pctx done`, also writing the project and repository blocks.

### Daemon

A background daemon starts on demand (any contx command revives it if it
died) and runs periodic workers; each has its own interval in `contx get
config`:

- context sweep (`ctx`): updates attached sessions whose transcript grew
  (about every 15 minutes, backing off after repeated failures);
- `docs_copy`: mirrors `docs_root` into `<home>/.docs/<workspace>/`, also
  refreshed whenever a record update is applied;
- `housekeeping`: removes orphaned session folders;
- `pending`: precomputes the pending transcript size, only while opencode is
  down.

`contx get daemon` shows whether it is running and which jobs are active.

### Permissions (`contx p`)

`contx p` is contx's own permission check — any harness can wire it up to
gate tool calls. It reads the tool call from stdin, loads the workspace's
staged allow rules, and approves or denies by pattern match. It answers
before the CLI loads any command, so a hook call costs about 25 ms.
`permit_bypass_all` auto-approves everything; otherwise anything not
matching an allow rule is denied. This gates the planner only: opencode
dispatches have their own switch, `runner_allow_all`, which passes `--auto`
to `opencode run`. Claude and Codex are the two harnesses
currently wired up:

- **Claude**: staged into `CLAUDE.md`'s `settings.json` as a single
  `PreToolUse` hook running `contx p`, with `defaultMode: dontAsk` so Claude
  never falls back to its own interactive prompt — contx's hook is the only
  gate. The same file also wires `contx ctx get remind` on `PreToolUse` and
  `UserPromptSubmit`, the PreCompact hook, and a SessionStart hook that
  prints the refresh output after a compaction.
- **Codex**: staged into `AGENTS.md`'s `hooks.json` as two hooks on `^Bash$`
  — `PreToolUse` and `PermissionRequest` — both running `contx p`, since
  Codex's permission-request flow needs its own matching hook. One-time
  setup:
  1. Run `contx sync`.
  2. Add to `~/.codex/config.toml` (absolute workspace path):
     ```toml
     [projects."/absolute/path/to/workspace"]
     trust_level = "trusted"
     ```
  3. Start a new Codex session, open `/hooks`, and trust the `contx p` hooks.

## Reference

- Session lifecycle, `CONTX_HOME`, spawn/branch/collapse: `templates/self/sessions.md`
- Commands, server management, timeouts, troubleshooting: `templates/self/commands.md`
- Context/record update behavior: `templates/self/context.md`
- Recovery, decision pruning, fallback dispatch: `templates/self/recovery.md`
- Config keys: `templates/self/commands.md` § Configuration
