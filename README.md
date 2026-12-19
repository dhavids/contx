# contx

**Harness-agnostic context for AI coding agents.**

contx keeps what an agent needs to pick work back up — the session's focus,
the files to read first, decisions, commands that worked, and each project's
and repository's durable records — as plain Markdown in your workspace,
organised by project, subproject and repository rather than by chat.

- **Any harness.** Claude Code and Codex read the same records through a
  short manual installed into `CLAUDE.md` / `AGENTS.md` and a few hooks.
  A new harness is one adapter module under `contx/harness/`.
- **The agent keeps it current.** Hooks remind the agent when enough new
  transcript has built up and after a compaction. The agent writes the update
  itself (`--mctx` / `--mpctx`); entries carry ids, so it can replace or
  remove stale ones, not only add. opencode can do this automatically instead.
- **Portable.** `contx ctx get export` renders the context for a web chat or
  any other tool, with instructions for replying with an update block that
  contx merges back.

## Requirements

- Python >= 3.10 with PyYAML (`python3 -c "import yaml"` checks; on Linux
  `sudo apt install python3-yaml`)
- Claude Code and/or Codex CLI
- opencode, optional: only for automatic updates

## Install

```bash
git clone <contx repository> contx
cd contx
python3 setup.py     # installs the contx launcher in ~/bin
```

After pulling new code, run `python3 update.py` to refresh the launcher.

contx keeps its state (configs, sessions, staged instructions) in one home,
chosen in this order: the `CONTX_HOME` environment variable, the path in
`~/.contx_home`, then `~/.contx`.

## First run

```bash
contx setup /path/to/workspace --harness claude,codex   # default: claude
cd /path/to/workspace
contx start project <project-id>
contx sync
```

`setup` writes the workspace config and where its records live (`--docs_root
<path>`, default `<workspace>/docs/research`). `sync` installs, for each
harness:

- **Claude Code:** the manual block in `CLAUDE.md`; reminder, PreCompact and
  post-compaction refresh hooks in `.claude/settings.local.json`.
- **Codex:** the manual block in `AGENTS.md`; hooks in `.codex/hooks.json`.
  Codex also needs the workspace trusted in `~/.codex/config.toml`
  (`[projects."/path/to/workspace"] trust_level = "trusted"`) and the hooks
  trusted once under `/hooks`.

Your own text in those files and your own hooks are kept. Workspace-wide
instructions go in `<docs_root>/instruction.md` under `## Instructions`; they
are appended to the installed manual on every sync.

## Coming from owrap

```bash
contx do import --check     # report what would be copied from ~/.owrap
contx do import             # copy configs, sessions and window pointers
```

The import only copies, so owrap keeps working; records in the docs root are
shared by both. Run `contx sync` in a workspace to switch it over: it
replaces owrap's `CLAUDE.md`/`AGENTS.md` blocks and hooks with contx's. If
`sync` warns that `permissions.defaultMode` is `dontAsk`, remove it from
`.claude/settings.local.json`: without owrap's permission hook it denies
every tool call outside the allow list.

## Keeping context current

Without opencode, the hooks print a `#DO NOW` reminder once enough new
transcript has built up (fractions of `ctx_limit_chars`). The agent then runs
`--mctx` (session context) or `--mpctx` (also project and repository
records): `contx ctx template` writes the transcript excerpt and lists the
current entries with ids, the agent writes `output.md`, and `contx ctx done`
merges it. An update that names an unknown id changes nothing.

With opencode installed, the daemon and the PreCompact hook run the same
update automatically; `contx get self opencode` shows whether it is up.

## Outside a harness

```bash
contx ctx get export <project>          # context + how to reply with an update
contx ctx get export <project> update   # only the update request
```

Paste the export into any chat. The reply's `<<<CONTX-UPDATE v1 ...>>>`
block, saved as the session's `output.md`, is merged by `contx ctx done`.

## Daemon

A small background daemon starts on demand. Its workers, each with its own
interval in `contx get config`: context updates when opencode is available,
detaching windows whose transcript went stale, the reminder hook's pending
size, housekeeping of orphaned sessions, and a local `.docs` copy of each
workspace's records.

## Reference

The staged reference, `contx get self`, links every topic; `self/commands.md`
next to it lists every command and config key and is generated from the
installed code. Templates live under `templates/`.
