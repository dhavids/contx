# Commands

Use `contx <command> -h` for exact options. Commands below describe the
current session model; existing research and area forms remain available
only during migration.

Full argument/flag syntax for every command below lives in Full Command
Reference at the end of this file — the tables below are for workflow
grouping and the one-line purpose, not the exact shape.

Graceful draining (Server management, below): an unresponsive server, or
one past `max_requests_per_server`, stops receiving new work but finishes
in-flight requests before being reaped. The daemon manages the pool —
spawns on first pooled dispatch, maintains `min_servers`, shuts down idle
servers past `idle_shutdown_s`.

<!-- BEGIN GENERATED: workflow tables (templates/build.py) -->
## Session commands

| Command | Effect |
|---|---|
| `contx get config` | Show config values grouped by where each comes from |
| `contx set config` | Set a config value for a workspace or the base |
| `contx start project` | Start a targeted project session |
| `contx add project` | Select or create a regular subproject, or create scratch notes |
| `contx set project` | Return the current project session to main, select an existing subproject, or set its risk level |
| `contx add session` | Create a child session with inherited target, or an independent one via `temp` |
| `contx done session` | Preview or merge child context |
| `contx attach session` | Bind this window to a session |
| `contx refresh session` | Refresh session context and orientation |
| `contx stop session` | Stop the current session (reversible via `contx session restore`) |
| `contx do stat` | Show sessions, types, recent tasks, live stages, and server status |
| `contx add worktree` | Create a child session with Git worktrees |
| `contx done worktree` | Preview or merge branch code |
| `contx clear worktree` | Remove merged branch worktrees |


## Record and context commands

| Command | Effect |
|---|---|
| `contx start ctx` | Queue a session context update |
| `contx get decision` | List decisions for a project/repository/session target |
| `contx start pctx` | Queue a context, project and repository update |
| `contx clear project` | Delete the active target's disposable scratch notes |
| `contx get project` | Read a project/subproject's path, goals, decisions and sections |
| `contx add proposal` | File a change request for contx's tooling |
| `contx get proposal` | List open contx tooling proposals, or print the template |
| `contx do proposal` | Work a proposal (contx session) or add a note (any) |
| `contx start request` | Ask the worker to run a ctx or pctx update |
| `contx do sync` | Stage and merge workspace instructions |
| `contx add todo` | Add a goal to a project/repository/session target |
| `contx get todo` | List goals for a project/repository/session target |
| `contx start updr` | Queue durable record updates, optionally with context |


## Dispatch commands

| Command | Effect |
|---|---|
| `contx start exec` | Execute the active session plan |
| `contx start fallback` | Run a direct fallback task or plan |
| `contx start read` | Read a file or list a directory |
| `contx wait session` | Wait for queued input to clear |
| `contx start task` | Run one inline task, or dispatch a task file |


## Server management

| Command | Effect |
|---|---|
| `contx start / stop / restart daemon` | Manage the background daemon process directly |
| `contx get daemon` | Report whether the daemon is running (pid and active jobs) |
| `contx kill daemon` | Kill all running tasks, pool servers, and the daemon itself (optionally scoped to one session) |
| `contx clean daemon` | Remove stale session/context/server-log files |
<!-- END GENERATED: workflow tables -->

contx-started opencode servers share one password, kept in `runtime/opencode.pw` and exported to `opencode run --server` clients as `OPENCODE_PASSWORD`. A server started before it existed must be restarted.


## Troubleshooting

| Symptom | Action |
|---|---|
| `NO_SERVER` / no server available | `contx stat` for pool status; `contx fallback start <path>` bypasses the pool |
| Task/exec times out | Default ceiling 600s; extend with `-t <secs>`; `contx task done <target>` sends SIGTERM |
| Stalled-job notification | Fires after `stall_notify_s` (default 120s) with no output; an unresponsive server is marked draining |
| Template changes not picked up | Run `contx sync`, then dispatch the sync task it prints |
| `contx_runner_enabled: false` | Dispatch tooling disabled, planner works directly — this alone does not grant unrestricted command access (`permit_bypass_all` is separate) |


## Configuration

Base config: `templates/config.json` → copy to `CONTX_HOME/configs/base.json`.
`contx get config` lists every key with its value and where it comes from;
`contx set config <key> <value> [--workspace <name>] [--base]` changes one. A
new key added to `templates/config.json` appears in both, and in tab
completion, with no other change.

<!-- BEGIN GENERATED: config table (templates/build.py) -->
| Key | Type | Default | Description |
|---|---|---|---|
| `contx_runner_enabled` | bool | `true` | Runner on/off switch. When `false`, dispatch tooling (`contx read`/`exec`/`agent`/`task`, or `contx fallback start`) is disabled and planner works directly. |
| `contx_context_manager_enabled` | bool | `true` | Gates the context-manager pipeline (Update Context/Update Protocol dispatch, including PreCompact), independent of the runner switch above. |
| `permit_bypass_all` | bool | `false` | When `true`, `contx p` auto-approves every Bash/Write/Edit call with no rule matching. Explicit opt-in only -- never implied by the runner switch. |
| `runner_allow_all` | bool | `true` | Pass `--auto` to opencode dispatches, approving every permission request not explicitly denied. |
| `runner_use_oread` | bool | `true` | Require file reads through `contx read` (enables Read in permission matcher). |
| `context_injection_enabled` | bool | `true` | Inject session context file into task/msg prompts. |
| `default_research` | string | — | Default target for legacy positional `start`. |
| `workspace` | string | — | Path to the project root. |
| `docs_root` | string | — | Root for projects, repositories, and the user-owned `instruction.md`. |
| `research_root` | string | — | Legacy alias read during migration. |
| `use_multiple_servers` | bool | `false` | Enable server pool mode. |
| `max_servers` | int | `1` | Maximum concurrent opencode servers. |
| `min_servers` | int | `1` | Minimum live servers the daemon maintains. |
| `max_requests_per_server` | int | `10` | Request quota per server before graceful eviction. |
| `idle_shutdown_s` | float | `300` | Idle seconds before server shutdown. |
| `daemon_interval_s` | float | `10` | Seconds between daemon pool-lifecycle checks. |
| `ctx_check_interval_s` | float | `900` | Seconds between the daemon's background checks for an attached window's unprocessed transcript diff -- an auto-dispatch still only fires once the excerpt clears `CTX_MIN_CHARS` (20k) and this window's own 5-min cooldown, and otherwise follows a 15m/1h/2h schedule that cycles back to 15m after repeated opencode-down failures. |
| `stale_detach_check_interval_s` | float | `86400` | Seconds between the daemon's sweeps for an attached window gone stale -- idle, or transcript-less, for `STALE_WINDOW_DAYS` (7 days). Only detaches the pointer; the session itself re-attaches normally later. |
| `housekeeping_interval_s` | float | `60` | Seconds between the daemon's sweeps that trash bare sessions and remove session folders no session file owns. These no longer run inside `contx refresh`. |
| `docs_copy_interval_s` | float | `60` | Seconds between the daemon's refreshes of the local `.docs` copy of each workspace's docs root, which another machine can read. Also refreshed after every record update. |
| `runner_model` | string | — | Model for regular runner dispatch (`contx task start`/`contx exec start`). |
| `context_manager_model` | string | — | Model for context-manager tasks (Update Context/Update Protocol dispatch). |
| `context_fallback_model` | string | — | Fallback model when `context_manager_model` isn't set. |
| `daemon_default_model` | string | — | Reserved for the daemon; not currently consumed (the daemon is pure lifecycle management, no model calls). |
| `msg_kill_s` / `task_kill_s` / `exec_kill_s` | int | `30`/`60`/`120` | No output kill timeouts for msg, task, exec jobs. |
| `stall_notify_s` | int | `120` | Seconds before notification for a stalled job. |
| `watchdog_poll_s` | int | `10` | Watchdog polling interval. |
| `expected_duration_*` | int | varies | Expected duration thresholds for msg/read/task/exec. |
| `ctx_limit_chars` | int | `100000` | The most transcript one update reads, in characters; the oldest text is dropped past it. |
| `ctx_start` | float | `0.2` | Fraction of `ctx_limit_chars` of new transcript at which `ctx` starts, and repeats (0.2 = every 20%). |
| `pctx_start` | float | `0.6` | Fraction of `ctx_limit_chars` of new transcript at which `pctx` starts trying (0.6 = 60%); it also runs at compaction. |
| `decision_limit` | int | `50` | Decisions at which a prune is required: every response ends with a request to prune. |
| `decision_notice` | float | `0.7` | Fraction of `decision_limit` at which a prune is suggested. |
| `decision_escalate` | float | `0.8` | Fraction of `decision_limit` at which the prune is called urgent. |
| `decision_target` | float | `0.5` | Fraction of `decision_limit` a prune ends at or below. |
| `inject_decisions` | int | `5` | Newest context decisions printed by refresh and after compaction; 0 prints none. |
| `inject_readnow` | int | `3` | Read Now files printed by refresh and after compaction; 0 prints none. |
| `inject_notes` | int | `5` | Newest Note files printed by refresh and after compaction; 0 prints none. |
| `inject_frequent` | int | `5` | Most worked-on files printed by refresh and after compaction, ranked from the transcript; 0 prints none. |
<!-- END GENERATED: config table -->


## Duration defaults

Expected durations and watchdog limits come from workspace configuration.
Check `contx self get config` for current values before changing timeouts.


## Exit codes

`0` means success. Other codes identify infra failure, timeout, crash,
unresponsiveness, or a watchdog termination. Read the dispatch output and
`contx stat` before redispatching a failed task; rewrite a consumed input file
when its content needs correction.


<!-- BEGIN GENERATED: full command reference (templates/build.py) -->
## Full Command Reference

### `contx agent`

| Action | Usage | Example |
|---|---|---|
| `start` | `<data> [--id <id>] [--timeout <s>] [--clear]` | `contx start agent 'review contx/cli.py for dead code'` |
| `get` | `<task_id>` | `contx get agent a_1234` |
| `clear` | `` | `contx clear agent` |


### `contx backup`

| Action | Usage | Example |
|---|---|---|
| `add` | `[<target>]` | `contx add backup` |
| `get` | `[<target>] [<timestamp>]` | `contx get backup` |
| `restore` | `[<target>] <timestamp>` | `contx restore backup myproject latest` |
| `remove` | `[<target>] [<which>]` | `contx remove backup myproject` |


### `contx branch`

| Action | Usage | Example |
|---|---|---|
| `add` | `<project_id> <branch_id> <parent_id> <repository_id> <branch_ref>` | `contx add branch myproject feature-x main myrepo feature/x` |
| `done` | `<project_id> <branch_id> [apply]` | `contx done branch myproject feature-x` |


### `contx config`

| Action | Usage | Example |
|---|---|---|
| `get` | `[<key>|base|default] [--workspace <name>]` | `contx get config` |
| `set` | `<key> <value|default> [--workspace <name>] [--base]` | `contx set config ctx_limit_chars 200000` |


### `contx ctx`

| Action | Usage | Example |
|---|---|---|
| `start` | `` | `contx start ctx` |
| `template` | `[subproject]` | `contx template ctx` |
| `get` | `[template [subproject]|transcript|hook|remind]` | `contx get ctx` |
| `done` | `[--error <reason>] [--force]` | `contx done ctx` |
| `add` | `<path> [path...] [--note <text>]` | `contx add ctx contx` |
| `wait` | `<job_id> [<timeout>]` | `contx wait ctx 7f67b3760d` |


### `contx daemon`

| Action | Usage | Example |
|---|---|---|
| `start` | `` | `contx start daemon` |
| `stop` | `` | `contx stop daemon` |
| `restart` | `` | `contx restart daemon` |
| `get` | `` | `contx get daemon` |
| `kill` | `[<session_id>]` | `contx kill daemon` |
| `clean` | `[<session_id>]` | `contx clean daemon` |


### `contx decision`

| Action | Usage | Example |
|---|---|---|
| `add` | `<target> "<text>" ["<text>" ...]` | `contx add decision myproject "Keep the dev/live split"` |
| `remove` | `<target> <position> [<position> ...]` | `contx remove decision myproject 2` |
| `clear` | `[<target>]` | `contx clear decision myproject` |
| `get` | `[<target> [<position|all>]]` | `contx get decision myproject 1` |


### `contx exec`

| Action | Usage | Example |
|---|---|---|
| `start` | `[--timeout <s>] [--no-watchdog]` | `contx start exec` |
| `get` | `<task_id>` | `contx get exec abc123` |


### `contx fallback`

| Action | Usage | Example |
|---|---|---|
| `start` | `<path>` | `contx start fallback plan.md` |
| `done` | `<task|exec>` | `contx done fallback task` |
| `get` | `<task|exec>` | `contx get fallback task` |


### `contx model`

| Action | Usage | Example |
|---|---|---|
| `set` | `<slot> <query> [workspace]` | `contx set model runner haiku` |


### `contx pctx`

| Action | Usage | Example |
|---|---|---|
| `done` | `[--error <reason>] [--force]` | `contx done pctx` |
| `add` | `<path> [path...] [--note <text>]` | `contx add pctx contx` |
| `wait` | `<job_id> [<timeout>]` | `contx wait pctx 7f67b3760d` |
| `start` | `[<subproject>]` | `contx start pctx` |
| `template` | `[subproject]` | `contx template pctx` |
| `get` | `[memory|transcript]` | `contx get pctx` |


### `contx permit`

| Action | Usage | Example |
|---|---|---|
| `set` | `<on|off> | <name> <on|off>` | `contx set permit on` |
| `get` | `[<workspace>]` | `contx get permit` |


### `contx project`

| Action | Usage | Example |
|---|---|---|
| `start` | `[<id>]` | `contx start project myproject` |
| `update` | `<old-id> <new-id>` | `contx update project myproject renamed-project` |
| `add` | `<name> [force]` | `contx add project docs` |
| `clear` | `scratch` | `contx clear project scratch` |
| `set` | `[<name> [force]|risk <low|high>]` | `contx set project` |
| `get` | `[<name>] [doc [<section> [<subsection>]] | subs | scratch [path] | name | path | risk]` | `contx get project` |


### `contx proposal`

| Action | Usage | Example |
|---|---|---|
| `add` | `<file|-> [--force]` | `contx add proposal proposal.md` |
| `get` | `[template|all|<id>]` | `contx get proposal` |
| `do` | `<id> <claim|done|reject|note> [<text>]` | `contx do proposal my-proposal claim` |


### `contx read`

| Action | Usage | Example |
|---|---|---|
| `start` | `<file> [--summarise] [--details <text>] [--grep <pattern>] [--id <id>]` | `contx start read contx/cli.py` |
| `get` | `<task_id>` | `contx get read r_1234` |


### `contx repository`

| Action | Usage | Example |
|---|---|---|
| `add` | `<repo_id> [checkout]` | `contx add repository myrepo` |
| `update` | `<old_id> <new_id>` | `contx update repository myrepo renamed-repo` |
| `remove` | `<repo_id>` | `contx remove repository myrepo` |
| `attach` | `<repo_id> <project_id>` | `contx attach repository myrepo myproject` |
| `detach` | `<repo_id> <project_id>` | `contx detach repository myrepo myproject` |


### `contx request`

| Action | Usage | Example |
|---|---|---|
| `start` | `<ctx|pctx> [--wait]` | `contx start request ctx` |


### `contx self`

| Action | Usage | Example |
|---|---|---|
| `get` | `[home|opencode [reason]|config [workspace]|plan|input|output <kind>|runtime [history]|history] [--count <n>] [--tail <n>] [-g <pattern>] [--sid <id>]` | `contx get self` |


### `contx session`

| Action | Usage | Example |
|---|---|---|
| `add` | `[temp] [<label>]` | `contx add session` |
| `done` | `[<sid>] [apply]` | `contx done session` |
| `restore` | `<sid>` | `contx restore session abc123` |
| `wait` | `[<timeout>]` | `contx wait session` |
| `attach` | `<target>` | `contx attach session abc123` |
| `refresh` | `` | `contx refresh session` |
| `stop` | `[force]` | `contx stop session` |


### `contx setup`

| Action | Usage | Example |
|---|---|---|
| `do` | `<path> | --name <n> --workspace <path> [options]` | `contx do setup /path/to/workspace` |


### `contx stat`

| Action | Usage | Example |
|---|---|---|
| `do` | `` | `contx do stat` |
| `get` | `<session_id>` | `contx get stat abc123` |


### `contx subproject`

| Action | Usage | Example |
|---|---|---|
| `update` | `<project_id> <old_id> <new_id>` | `contx update subproject myproject docs renamed-docs` |
| `remove` | `<project_id> <sub_id>` | `contx remove subproject myproject docs` |


### `contx sync`

| Action | Usage | Example |
|---|---|---|
| `do` | `` | `contx do sync` |


### `contx task`

| Action | Usage | Example |
|---|---|---|
| `start` | `[--msg <text>] [--id <id>] [--input <path>]` | `contx start task --msg 'summarise contx/cli.py'` |
| `done` | `<target> [<session_id>]` | `contx done task exec` |
| `get` | `<task_id>` | `contx get task r_1234` |


### `contx todo`

| Action | Usage | Example |
|---|---|---|
| `add` | `<target> [<position>] "<text>"` | `contx add todo myproject "Fix the auth redirect bug"` |
| `update` | `<target> <position> "<text>"` | `contx update todo myproject 2 "Replace item 2 in place"` |
| `remove` | `<target> <position>` | `contx remove todo myproject 2` |
| `clear` | `[<target>]` | `contx clear todo myproject` |
| `done` | `<target> <position|next|"<phrase>">` | `contx done todo myproject next` |
| `get` | `[<target> [<position|all>]]` | `contx get todo myproject 1` |


### `contx update`

| Action | Usage | Example |
|---|---|---|
| `do` | `<new_path> [--dry-run] [--migrate]` | `contx do update /mnt/new_home` |


### `contx updr`

| Action | Usage | Example |
|---|---|---|
| `start` | `[<subproject>] [--ctx]` | `contx start updr` |
| `done` | `[--error <reason>] [--force]` | `contx done updr` |
| `add` | `<path> [path...] [--note <text>]` | `contx add updr contx` |
| `get` | `[memory]` | `contx get updr` |
| `wait` | `<job_id> [<timeout>]` | `contx wait updr 7f67b3760d` |


### `contx worktree`

| Action | Usage | Example |
|---|---|---|
| `add` | `[<name>] [<ref>]` | `contx add worktree` |
| `done` | `[<sid>] [<repo_id>] [apply]` | `contx done worktree` |
| `clear` | `[<sid>] [apply]` | `contx clear worktree` |
<!-- END GENERATED: full command reference -->
