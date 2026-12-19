# contx reference

The entry point for contx's workspace reference; the working rules are in
the contx manual installed in your instruction file. Records live under
`{{DOCS_ROOT}}`; session files under `{{CONTX_HOME}}/sessions/`.

## Sessions

Read [Sessions](self/sessions.md) for normal, child and temporary sessions,
how harness windows attach to them, their files, and collapse.


## Records

Read [Memory](self/memory.md) for the project, subproject and repository
record layout and ownership, and [Project](self/project.md),
[Subproject](self/subproject.md) and [Repository](self/repository.md) for
their templates.


## Formatting

Every Markdown file under `templates/` and every record or session file it
produces follows the same section spacing. Leave exactly one blank line
between a heading and the text or list below it. Leave exactly two blank
lines between one `##` section's content and the next `##` heading. Leave
exactly one blank line between one `###` subsection and the next, and
between a `###` heading and its own text. Do not add blank lines anywhere
else — no leading or trailing blank lines, no extra gaps inside a section.
List entries end with a hidden `<!-- id:xxxx -->` comment: keep it when
editing an entry by hand.


## Context File Format

Read [Context](self/context.md#context-file) for the session context sections.


## Update Context

Read [Context](self/context.md#update-context) for automatic and manual
updates, entry ids and the update block.


## Update Protocol

Read [Context](self/context.md#update-records) for updates to project and
repository records, and for the portable export.


## Context Recovery

Read [Recovery](self/recovery.md#context-recovery).


## Decision Pruning

Read [Recovery](self/recovery.md#decision-pruning).


## Collapse

Read [Sessions](self/sessions.md#collapse) for child session collapse.


## DO NOW Mechanism

Read [Recovery](self/recovery.md#do-now).


## Command Reference

Read [Commands](self/commands.md) for every command and config key; it is
generated from the installed contx.
