# Sessions

Sessions keep working context separate from durable project and repository
records. A session is attached to harness windows (a Claude Code or Codex
chat); each window points at one session through
`{{CONTX_HOME}}/sessions/_index/<harness>/<window-id>`. A session may target a project root, a subproject, or a repository.
Multiple sessions may target the same record without sharing their plans.

## CONTX_HOME

`{{CONTX_HOME}}` resolves from `$CONTX_HOME`, then `~/.contx_home`, then
`~/.contx`. `contx update do <path>` changes the pointer; `--migrate`
relocates existing runtime state. Test work uses its own development home.


## Session files

Every session stores its lookup record and working files under
`{{CONTX_HOME}}/sessions/<session-id>/`. The `.session` file stores identity,
target, parent session, and mode:

| File | Role |
|---|---|
| `.session` | Session identity and target metadata |
| `context.md` | Current session context |
| `ctx_state.json` | Attached windows, transcript marks, update status |
| `transcript.txt`, `output.md` | The manual update's excerpt and result |
| `ctx/` | Per-window context update scratch files |

The session record uses `target_kind=project` with `project_id` and optional
`subproject_id`, or `target_kind=repository` with `repository_id`. The
`repositories` field stores associated repository IDs. `contx stat` shows
`type: normal`, `spawn`, or `temp` from `session_mode`.


## Create and attach

`contx project start <id>` (or bare `contx start <id>`) targets a project
node; `contx project add <sub-id>`/`contx project set [sub-id]` then select a
subproject within it. `contx attach <session-id>` binds the current window to
an existing session. Attaching does not change its target.

`contx session add [name]` creates a child session with its parent's target
and repository links. It records `parent_session_id` and creates no checkout.
`contx session add temp [name]` creates a standalone session with no required
target or parent. If unnamed, it receives `temp-<session-id>`. Its files use
the normal session paths above.


## Collapse

`contx session done [sid]` previews new child context entries. Add `apply`
to copy those entries into the parent context and mark the child collapsed.
It preserves the parent's active focus. A temp session has no parent and
cannot be collapsed.
