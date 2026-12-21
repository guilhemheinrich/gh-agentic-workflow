---
name: joplin-second-brain
description: >-
  Run a Joplin second brain through the Joplin MCP tools, in two modes that share one config note. Mode 1 keeps a
  lightweight PARA-style notebook tree (Inbox, Projects, Areas, Resources, Archive), closed tag namespaces (type/,
  status/, tech/, sys/) and native to-dos for dated actions. Mode 2 mocks Linear for small IT projects inside Joplin:
  one flat notebook per project, tickets as native to-dos titled `KEY-n`, the six Linear ticket types, complexity 1-5
  with a forced split above 3, milestone = feature, a Proof per environment blocked by every dev ticket, blocks /
  blocked-by through `(:/note-id)` links, and state, type, priority and milestone carried by `pm/*` tags because
  Joplin search can only filter on notebook, tag, type, completion, due date, title and text. Designed around what the
  MCP cannot do (no due date, no is_todo toggle, no notebook move) and around what search cannot do (punctuation is
  ignored, 100 results at most). Use when creating or triaging notes or to-dos in Joplin, setting up or reading the
  `second-brain config` note, opening a ticket or project in Joplin instead of Linear, changing a ticket state, listing
  what is blocked or due, auditing tag or state drift, or tidying the notebook tree. Triggers on "Joplin", "second
  brain", "second cerveau", "ticket Joplin", "projet dans Joplin", "to-do Joplin", "Inbox Joplin", "pm/state",
  "second-brain config", "joplin-second-brain".
license: Apache-2.0
tags:
  - mcp
  - process
  - workflow
---

# Joplin second brain

Joplin is physically hierarchical (a note lives in exactly one notebook) and weakly queryable. This skill puts what
must be **found** in tags and native fields, and what must be **read** in the note body.

| Mode | When | Details |
|---|---|---|
| 1. Second brain | capture, knowledge, loose to-dos, tags, tree | [references/structure.md](references/structure.md) |
| 2. Small IT project | tickets, milestones, proofs, blocked / due views | [references/tickets.md](references/tickets.md) |

Both modes read the same config note and obey the same hard rules below.

## What the MCP can and cannot do (design constraints)

- `create_note(title, body, notebook_id, is_todo)`; `update_note` can `append`, `prepend`, `replace_text` (one exact
  occurrence), move a note (`notebook_id`) and tick `todo_completed`.
- It **cannot** set a due date, **cannot** turn a note into a to-do after the fact, and has **no** tool to move or rename
  a notebook, nor any userdata access. So: a ticket is created as a to-do from the start; a wanted due date goes in the
  body (`due_wish`) plus the tag `sys/needs-due`, and the human sets the real date in the app; restructuring notebooks
  is a human drag-and-drop, the agent prepares the list.
- Full-text search ignores punctuation (`body:"status: doing"` also matches prose containing "status doing"), and
  `search_notes` returns at most 100 results.

## Session start (always, in this order, nothing else is read first)

1. `search_notes("tag:sys/config")`, fallback `title:"second-brain config"`.
2. `read_note`, extract the **first** fenced `yaml` block, check `schema_version`.
3. Only if the request is about a project: read that project's note (`kind: project`). Never scan all projects at
   startup; a full audit is a separate, explicit request.

| Config failure | Behaviour |
|---|---|
| no result | ask the human whether to create it from [templates/config-note.md](templates/config-note.md); write nothing else |
| two or more `sys/config` notes | **suspend all writes**, show both (id, created, first lines), let the human choose; "oldest" is not necessarily right |
| invalid YAML | read-only mode: searches allowed, no create / retag / move; quote the faulty line |
| a notebook id answers 404 | re-resolve the id by name with `list_notebooks`, propose the fix, then `replace_text` the line |
| tag outside the config vocabulary | refuse; propose the nearest allowed value or a config change |

## Hard rules

1. **Query by tag or native field, never by header text.** State, type, priority, milestone: tags. Done: `iscompleted:1`.
2. **Every "open" view carries `iscompleted:0`** (a ticket completed but still tagged `doing` must never show as active).
3. **A result of 100 is truncated, not complete.** Narrow it (per project, milestone, date window) and never take an
   automatic decision (milestone size, "all blockers done") from a saturated result.
4. **Transitions are idempotent and ordered**: add the new tag, remove the old tag, re-read the note to confirm exactly
   one `pm/state/*` (or completed), and write the `## Journal` line **last**. After an interruption, rerun the same
   transition; it must converge.
5. **Machine metadata lives in a fenced `yaml` block at the top of the body (`meta`), not in front matter.** Joplin
   renders front matter flattened, and the Markdown + Front Matter import/export drops unknown keys. Tags and links
   are authoritative over the block; on divergence fix the block from the tags, never the reverse.
6. **Tag hygiene**: only namespaces listed in the config; closed vocabularies change by editing the config, never on the
   fly; `tech/*` is open but check `list_tags` first (no `tech/ts` next to `tech/typescript`) and announce the new tag.
7. **Single writer for ticket numbers**: create tickets only from the desktop + agent. Never number tickets offline or
   from mobile (captured offline items go to `00 Inbox` unnumbered). After a sync, run the duplicate-key audit.
8. **Sync conflicts**: Joplin copies conflicting notes into a notebook named `Conflicts`. Ignore it in every query, but
   report any note there whose title matches the config or a project note; never merge without the human.
9. **Never delete**: archive (move to `90 Archive`) or complete. `delete_note` only on the human's explicit request.
10. **Primitives are verified before they are trusted.** The queries marked "to verify" in the references are
   hypotheses until the bootstrap checks below pass and are recorded in the config (`verified:`).
11. **Date every write, in the note body, in a `## Journal` section.** Joplin's `updated_time` is rewritten by every
   edit and every sync, so it cannot say when the agent last worked on a note, and the human wants a trace that
   survives across devices and outside sync. After each create or change (body, title, tags, notebook, completion),
   write one line `- YYYY-MM-DD · <what changed, one short phrase>` with `update_note` `append`, as the last write of
   that operation. Details:
   - `create_note`: the body ends with `## Journal` and `- YYYY-MM-DD · créé`.
   - `## Journal` is always the last section (a `Source :` line goes above it). A note without one (a migrated copy,
     a note the human wrote) gets `## Journal` appended at its first agent write, with `- YYYY-MM-DD · première
     modification par l'agent`. No backfill of earlier history.
   - The date is today's local date, read from the session context or `date +%F`. Never guess it, never copy an
     earlier line's date.
   - One line per change, not per tool call: three tag edits in one request are one line.
   - Bulk work (ingestion, migration) writes one line per note, for example `· copié depuis [titre](:/id)`.
   - The human's own edits are not stamped (the agent cannot see them); `updated_time` still covers those on the device.

## Bootstrap (first run, about 10 minutes, in a throwaway notebook `_scratch`)

Run and record each result in the config note under `verified:` (true / false + date):

1. A note whose body contains `[x](:/<32hex>)` is found by searching the bare `<32hex>` (backlinks). Plan B: `/"<id>"`.
2. `due:` semantics: which of `due:day+7`, `due:day+0 -due:day+8` means "due in the next 7 days".
3. `title:"JB-12"` finds exactly the ticket titled `JB-12 · …` and not `JB-120`.
4. The `/` basic-search prefix and `-id:<id>` pass through `search_notes`.
5. `-tag:type/*` (negative wildcard) works.
6. A `(:/id)` link survives moving the target note to another notebook.
7. Completed to-dos are hidden or shown in the app (so ticket lists stay readable).
8. A Journal date line is searchable: after stamping a `_scratch` note `- 2026-12-08 · test`, one of
   `body:2026-12-08`, `body:20261208`, `2026-12-08` finds it. If none does, "what did I touch on day X" is answered by
   reading the Journal of candidate notes (`updated:` narrows them), not by search.

If a check fails, use the fallback written next to the query in the references; do not improvise a new mechanism.

## v1 scope

IN: config note, the root notebooks, one pilot project with a milestone and three tickets (one blocked, one Proof),
the bootstrap checks, the cookbook queries, the audit. OUT: Linear / G-Team sync, dependency graph, watcher,
plugins (Backlinks Navigator, Link Graph are optional, human side), userData, cycles, estimates, assignee, mass
migration of the old tree, password handling.

## Language

Skill files are English. Notes written for the human are French by default (`defaults.language_content` in the
config); ticket titles follow the same rule. Identifiers, tag names and YAML keys stay English.
