# Context and record updates

## Context file

Each session has `{{CONTX_HOME}}/sessions/<sid>/context.md` with these
sections:

- `## Focus`: current task or direction.
- `## Key Locations`: paths useful to ongoing work, split into `### Read Now`
  (up to three files to open before continuing) and `### Note` (up to five
  others). `contx refresh` lists them under READ NOW and NOTE.
- `## Decisions`: choices made in this session.
- `## Environment`: active tools, flags, and constraints.
- `## How To`: commands and techniques that worked.

Session context helps continuation. Durable project decisions and repository
architecture belong in their canonical record files.


## Update Context

`{{BIN_DIR}}/contx ctx start` queues a context update for the current window. The
context worker reads the new transcript excerpt, reports new facts, and contx
merges them into `context.md`. The daemon also checks attached windows on its
configured interval. A precompaction hook may trigger the same update when
that integration is available for the agent host.

Use `contx ctx add <path> [<path> ...] [--note <text>]` when an important
file change should be included in the next context pass. `contx refresh` and
`contx attach` show the last context update status.

If `ctx_status` isn't `ok`, check `contx self get opencode`. `contx self get
opencode reason` gives `<code>: <detail>` — `no_output: ...` (nothing
responded), `subscription_required: <model> — <error>` (plan restriction on
that model), or `model_error: <model> — <output>` (an unclassified failure).
If status reports `down`, run `contx ctx template [subproject]`, update the
listed files yourself following its instructions, then run `contx ctx done`
(use `contx pctx done` after `contx pctx template`; pass
`--error "<reason>"` instead if the manual attempt itself failed).

When the session works on a branch of a repository, `ctx template` prints the
branch tag to end the first new line of each `memory.md` section with, such as
`[feature-x@1a2b3c4]`. Later lines of the same run carry no tag while the
branch and commit stay the same; `[@<commit>]` marks a new commit, and
`[base]` a return to the base checkout. `contx ctx done` fails when a new line
lacks a tag it needs; `--force` skips that check.

`contx add project <sub>` and `contx set project <sub>` fail while the window
holds 20000 or more characters of unrecorded transcript. Run `contx ctx start`
or `contx pctx start` (or the manual form) first, or add `force` to
discard that transcript.


## Choosing an update

Two operations, each with its own mark on the transcript:

- `contx ctx start` (`--ctx`) updates `context.md` from the transcript since
  the last `ctx`. The daemon runs it once 20,000 characters are pending, and
  again at each further 20,000.
- `contx pctx start` (`--pctx`) updates `context.md`, the project record and
  the repository records from the transcript since the last `pctx`, and moves
  both marks. The daemon runs it from 60,000 pending characters, and the
  precompaction hook runs it at compaction.
- `contx start request <ctx|pctx> [--wait]` hands either one to the worker
  when you are busy. It needs opencode configured and up.
- By hand: `contx ctx template` (or `contx pctx template`) writes
  `transcript.txt` next to `context.md`; read it, write `output.md` beside it
  with the listed blocks, then run `contx ctx done` (or `pctx done`).

Keep the excerpt small by updating often. A worker reads at most the newest
100000 characters; the oldest are dropped and the log says `excerpt
truncated`. A failed dispatch leaves its excerpt queued, so the next one is
larger — after a failure, finish the update by hand rather than let it
pile up.

Every list entry carries a hidden id (`<!-- id:d7k2 -->`), shown as
`[d7k2]` in the template's Current entries and in refresh output. An
update line `- text` adds an entry (or replaces the one with the same
subject), `- replace <id>: text` rewrites one, and `- remove <id>` drops
one, so the writer can fix stale or duplicate entries. An update that
names an unknown id changes nothing. `## Focus`, `## Status` and
`## Environment` are replaced whole. [Pruning](recovery.md#decision-pruning)
remains the bulk cleanup. `context.md` keeps only its section caps, so
durable decisions and facts must reach the records.

An update may be wrapped as a block, the same format web chats and hand
pastes use:

```text
<<<CONTX-UPDATE v1 project=<id> [sub=<id>] [session=<id>]
# Context
...
CONTX-UPDATE>>>
```

The last complete block in the text is used; a block naming another
project is refused.


## Update records

`contx pctx start` (or `--mpctx` by hand) updates the durable records
associated with the current session as well as `context.md`. For a project
target, goals, status, and decisions belong in its project or
subproject Markdown file. Shared architecture belongs in each associated
repository's `memory.md`. An update must preserve user-owned `## Notes`, must
not infer an association from a name alone, and must follow the
[top-level reference](../self.md#formatting)'s section-spacing rule.

Outside a contx-aware harness, `contx ctx get export [<target>]` prints the
same context in a portable form (relative paths, no contx commands) ending
with how to reply with an update block; `export <target> update` prints only
that request.
