# Mode 2: small IT projects, Linear semantics in Joplin

Same vocabulary as the `agent-sessions:linear-semantics` skill, minus Linear's tooling (no graph, no watcher, no sync).

## What is kept, what is dropped

| Linear rule | Joplin v1 | Dropped |
|---|---|---|
| Six types: Bug, Blocker, Question, Research, Proof, Technical task | all six, as tag `pm/type/*` | nothing |
| Milestone = feature, about 8 dev tickets at most | one milestone note per feature; the agent counts tickets by tag at creation (and refuses a ninth) | progress bars, computed target dates |
| Complexity 1-5, split above 3 | `complexity:` in the `meta` block; the agent refuses a `task` of complexity 4 or 5 and proposes a split | model suggestion |
| One Proof per environment, blocked by **every** dev ticket of the milestone | the Proof lists all its `Bloqué par` links; the agent adds each new dev ticket to the milestone's Proofs | offline check of `linear-atlas`; use the audit below |
| Bug fixed by Technical tasks as sub-issues | `Parent:` link | |
| blocks / blocked-by, relates, duplicates | `Bloqué par`, `Relatif à` kept; `blocks` derived by search; `duplicates` = canceled + `Doublon de` link | SVG graph, `lw` watcher |
| Assignee, cycles, points | dropped (single user) | |
| Comments, activity | `## Journal` section, one dated line per change (state, tags, links, edits; SKILL.md rule 11), written last with `append` | threads, diffs |
| Sync with Linear / G-Team | out of scope v1 | |

## Where each concept lives

| Concept | Location | Queryable |
|---|---|---|
| Project | notebook `10 Projets/<KEY> <name>/` + note `<KEY> · Projet`, tag `pm/project` | `notebook:"JB Joplin-brain"` |
| Milestone | note `<KEY>-M<n> · <title>` in the project notebook, tag `pm/milestone` | tag |
| Ticket | **native to-do**, title `<KEY>-<n> · <title>`, flat in the project notebook | `type:todo` + notebook |
| Ticket → milestone | tag `pm/ms/<milestone key lowercase>` (authoritative) + `Milestone:` link (readable) | tag |
| Sub-ticket | `Parent:` link | by reading; backlink search is a hint only |
| Type | tag `pm/type/bug` … `pm/type/task` | tag |
| Open state | one of `pm/state/backlog|todo|doing|review` | tag |
| Done | `todo_completed`, state tag removed | `iscompleted:1` |
| Canceled | completed + `pm/state/canceled` + `Doublon de` link if duplicate | tag |
| Blocked | derived tag `pm/blocked` + `Bloqué par` links | tag; the list by reading |
| Priority | tag `pm/prio/1` (urgent) to `pm/prio/4`; none = unprioritized | tag |
| Complexity, proof environment, key, next counter | `meta` block | not queryable; read the note |
| Proof environment | `env: staging` in `meta` + title `JB-9 · Proof staging · M1` | by title |

Why a separate `pm/*` namespace: see structure.md. A ticket always is a native to-do, always carries `pm/type/*` and
either one `pm/state/*` or is completed, always lives in a project notebook, and its title always starts with
`<KEY>-<n>`. A knowledge note has none of these.

Why flat: a ticket changing milestone is fixed by swapping one tag and one link, not by moving it. Finished project:
first complete or cancel every open ticket, set `state: done` in the project note and in the config registry, then the
human drags the notebook into `90 Archive`. Dragging it first leaves `state: active` and open `pm/state/*` tickets in
every query.

## Numbering

The counter `next_seq` lives in the `meta` block of the project note (local, one line, `replace_text`). Not in the
config (every ticket would rewrite the most critical note), not derived by search (100-result cap, deleted numbers
come back).

Procedure: read `next_seq: 13`; search `title:"JB-13"` and skip forward while a result **starts with** `JB-13 ·` (check the returned title yourself: `JB-5 · Fix JB-13 regression` is a false positive, and so is `JB-130`) — an interrupted run;
create the ticket; set `next_seq: 14`. This does **not** protect against two unsynchronised devices, hence hard rule 7:
single writer, no numbering offline or from mobile. If two `JB-13` appear after a sync, the human arbitrates and the
newer one is renumbered by hand; until then no command may address a ticket by that number.

## Templates

Every ticket and project body starts with the `meta` block; the rest is plain Markdown.

**Project note** (tag `pm/project`):

````markdown
```yaml
kind: project
key: JB
name: Joplin-brain
state: active            # active | paused | done
next_seq: 13
started: 2026-12-08
repo: ~/lab/joplin-brain
```
# JB · Projet
Objectif : <one sentence>

## Milestones
- [JB-M1 · Config note](:/<id>)

## Hors portée
- ...

## Journal
- 2026-12-08 · créé
````

**Milestone** (tag `pm/milestone`):

````markdown
```yaml
kind: milestone
key: JB-M1
project: JB
```
# JB-M1 · Config note
Livrable : <what a human can test at the end>

## Proofs
- [JB-9 · Proof staging · M1](:/<id>)

## Journal
````

**Ticket** (native to-do; tags `pm/type/<t>`, `pm/state/backlog`, `pm/ms/<key>`, optional `pm/prio/<n>`, `tech/*`):

````markdown
```yaml
kind: ticket
key: JB-12
complexity: 2            # 1-5; a task above 3 must be split
env:                     # Proof only: staging | prod
due_wish:                # optional; also tag sys/needs-due
```
## Contexte
## Critères d'acceptation
- [ ] ...

## Liens
- Milestone : [JB-M1 · Config note](:/<id>)
- Parent :
- Bloqué par : [JB-11 · ...](:/<id>)
- Relatif à :

## Journal
- 2026-12-08 · créé (backlog)
````

Made-up example. To-do `JB-12 · Parse the fenced yaml block of the config note`, tags `pm/type/task`,
`pm/state/doing`, `pm/blocked`, `pm/prio/2`, `pm/ms/jb-m1`, `tech/python`; `complexity: 2`; blocked by
`JB-11 · Define config schema`. Proof `JB-9 · Proof staging · M1`: tags `pm/type/proof`, `pm/state/todo`,
`pm/ms/jb-m1`; `env: staging`; `Bloqué par` lists JB-10, JB-11, JB-12, that is every dev ticket of M1.

## Workflows

**Create a ticket**: confirm project and milestone; pick the type with the `linear-semantics` question order; refuse
complexity above 3 for a `task`; count open+done dev tickets by `pm/ms/<key>` and refuse a ninth (if the count query
returns 100, stop and ask); allocate the number; create the to-do with title and body; add the tags; add the new
ticket to the milestone's Proofs `Bloqué par` lists (each Proof gains a link, and `pm/blocked` if needed); re-read the
note to confirm tags; journal last.

**Change state**: add the new `pm/state/*`, remove the old one, re-read, journal last. On completion: tick
`todo_completed`, remove the state tag, then run the unblock pass.

**Cancel a blocker**: ask the human explicitly whether the dependency is lifted or moves to a replacement ticket.
A canceled blocker does not unblock by itself.

**Unblock pass** (after each completion and at the start of a project session): for each `tag:pm/blocked iscompleted:0`
ticket of the project, read its own `Bloqué par` list from the note (not from tags) and open each blocker; remove
`pm/blocked` only if every blocker is completed and not `pm/state/canceled`.

**Proof ready?** Read the Proof's own `Bloqué par` list and check every link; do not infer readiness from the derived
tag. A Proof missing a dev ticket of its milestone is not ready (add the link first).

## Cookbook (mode 2)

| Question | Query | Note |
|---|---|---|
| Tickets of project JB | `notebook:"JB Joplin-brain" type:todo` (+ `iscompleted:0` for open) | notebook filter includes sub-notebooks |
| In progress, all projects | `tag:pm/state/doing iscompleted:0` | |
| Blocked tickets | `tag:pm/blocked iscompleted:0` | then the unblock pass |
| Tickets of milestone M1 | `tag:pm/ms/jb-m1 type:todo` | authoritative; `<milestone id>` search is only a hint |
| Open Proofs | `tag:pm/type/proof iscompleted:0` | |
| Project activity this week | `notebook:"10 Projets" updated:day-7` | read the Journal for what changed |
| Who references ticket `<id>` | `<id>`, then `/"<id>"` | check 1; hint, not proof of membership |

A backlink hit proves a mention, not membership: a M2 ticket quoting M1 under "Relatif à" matches M1's id. Count
and decide from tags; use backlinks only to discover.

## Audit (explicit request, or monthly)

Per project, with each search bounded below 100 (split by milestone if saturated):

1. ticket with no `pm/type/*`, or with no state and not completed, or with several `pm/state/*`;
2. completed ticket still carrying a `pm/state/*` or `pm/blocked`;
3. open ticket with `pm/blocked` whose blockers are all completed (stale tag), or blocked by links but no tag;
4. duplicate `key` in the project (`title:"JB-n"` returning two notes) and keys differing from the title;
5. ticket without a `pm/ms/*` tag, or whose milestone tag and `Milestone:` link disagree;
6. Proof not blocked by every dev ticket of its milestone;
7. dead links (`(:/id)` to a note that `read_note` cannot find);
8. `sys/needs-due` queue not empty.

Report findings; fix only what is mechanical (stale tags) and ask for the rest.

## Risks

| Risk | Mitigation |
|---|---|
| Interrupted transition leaves a ticket outside every state view | idempotent, ordered transitions; audit checks 1-2 |
| Silent 100-result cap | rule 3; saturated result means stop and split |
| Duplicate numbers after a sync | single writer; audit check 4; human arbitration |
| Header drifts from reality | tags and links are authoritative |
| Offline-created tickets | go to `00 Inbox` unnumbered; the human promotes them |
