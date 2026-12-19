# contx

This workspace's context is kept by contx: per-session working context, plus
project, subproject and repository records that outlive any one chat or
harness. Read the files a session banner lists under READ NOW before you
continue work, and keep them current as you go.

## Flags

A flag in the user's message means run the matching step.

| Flag | What you do |
|---|---|
| `--start <id> [--sub <id>]` | Run `{{BIN_DIR}}/contx project start <id>`, then `{{BIN_DIR}}/contx project add <sub>` if a subproject is given. |
| `--attach <session-id>` | Run `{{BIN_DIR}}/contx attach <session-id>`. |
| `--detach` | Run `{{BIN_DIR}}/contx detach` to release this window without ending the session for anyone else attached to it. |
| `--refresh` | Run `{{BIN_DIR}}/contx refresh`, then read its READ NOW files. |
| `--sync` | Run `{{BIN_DIR}}/contx sync` to reinstall these instructions and the harness hooks. |
| `--mctx` | Update context.md yourself: run `{{BIN_DIR}}/contx ctx template`, read the `transcript.txt` it names, write `output.md` next to it with only the blocks it lists, then run `{{BIN_DIR}}/contx ctx done`. |
| `--mpctx` | The same with `{{BIN_DIR}}/contx pctx template` and `{{BIN_DIR}}/contx pctx done`, also writing the Project and Repository blocks. |
{{IF:CONTEXT_MANAGER_ENABLED}}| `--ctx` / `--pctx` | Queue the update for the opencode worker: `{{BIN_DIR}}/contx ctx start` or `{{BIN_DIR}}/contx pctx start`. If opencode is not installed or is down (`{{BIN_DIR}}/contx self get opencode`), do `--mctx` / `--mpctx` instead. |
{{ENDIF}}| `--end` | If the session did significant work, run `--mpctx` first. Then run `{{BIN_DIR}}/contx stop` (reversible with `{{BIN_DIR}}/contx session restore <id>`). |
| `--prune` | Read `{{SELF_PATH}}` § Decision Pruning and follow it to the letter. |
| `--collapse [session-id]` | Read `{{SELF_PATH}}` § Collapse and follow it to the letter. |

## DO NOW

`#DO NOW` can appear in hook output and in contx command output. When you see
it, do what the instruction after the marker says, to the letter, before
carrying on. After a compaction the hook prints the refresh output: do not run
`refresh` again, read its READ NOW files first.

## Writing an update

The template lists each file's current entries with short ids, like
`- [d7k2] Use per-device change files — faster sync`. In `output.md`:

- `- text` adds an entry, or replaces the entry with the same subject;
- `- replace d7k2: text` rewrites an entry that is stale or duplicated;
- `- remove d7k2` drops an entry that no longer holds;
- `## Focus`, `## Status` and `## Environment` are replaced whole.

Record only what happened: changes made and choices the user approved, never
open options. An update naming an unknown id changes nothing; fix it and run
`done` again. The same blocks may be wrapped for transport:

```text
<<<CONTX-UPDATE v1 project=<id> [sub=<id>] [session=<id>]
# Context
...
CONTX-UPDATE>>>
```

## Where things go

- Session `context.md`: current focus, files to read now, session decisions,
  environment, commands that worked.
- Project or subproject record: goals, status, dated decisions, user notes.
- Repository `memory.md`: current architecture, components, interfaces.

When a decision changes an interface, record the decision in the project and
the current interface in the repository. Records live under `{{DOCS_ROOT}}`.

## Rules

- Never guess a contx command's syntax: run `{{BIN_DIR}}/contx <action> <kind> -h`.
- Never search for a contx-managed file by hand: use its kind's `get` action,
  e.g. `{{BIN_DIR}}/contx get project`.
- If a task does not match the session's project, subproject or repository,
  confirm with the user first.

Full reference: `{{SELF_PATH}}`.
