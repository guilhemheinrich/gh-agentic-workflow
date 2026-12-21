# Mode 1: the second brain

## Belonging rule

**A note lives where you will act on it; everything else goes through a tag or a link.**
Real example: the note "Typescript" (one of 43 in `_Informatique`) is knowledge, so it lives in
`30 Ressources/Informatique/Typescript`. A personal project that uses it **links** to it, it does not move it.

## Target tree (3 levels at most, numbered prefixes, no emoji)

Numbered prefixes fix the order. Emoji would have to be typed inside `notebook:"…"` queries.

```text
00 Inbox            all capture lands here (agent default target), emptied weekly
01 Système          config note, templates, MOC index
05 Actions          loose native to-dos with no project or area ("call the plumber")
10 Projets          things with an end; one notebook per project (mode 2 layout)
20 Domaines         ongoing responsibilities (work, admin, home, leisure)
30 Ressources       knowledge (former _Informatique, _Theory, Veille tech)
90 Archive          finished projects and inactive material
99 Ancien           the old tree, moved under here notebook by notebook, then emptied
```

Eight roots. The existing `_Ménage 2026-10` notebook stays at the root as the triage zone until it is empty.

## Incremental migration (no big bang)

1. Day 0, agent: `create_notebook` for the eight roots, then the config note (the human confirms).
2. Ongoing, agent: every new note goes to `00 Inbox` or to its real place. The old tree is read-only by convention.
3. By batches, **human**: drag an old notebook as a whole under its new place (`_Informatique` →
   `30 Ressources/Informatique`). Note ids do not change, so links survive (bootstrap check 6). Afterwards, fix the
   notebook id in the config if the agent references it.
4. Ongoing, agent: "sort 20 notes of `99 Ancien`": propose a place per note, the human validates, the agent moves with
   `update_note notebook_id`. Done when `99 Ancien` is empty and the human deletes it.

## To-dos: native vs checklist

| Need | Tool |
|---|---|
| Dated or tracked action ("send the form on the 15th") | **native to-do** (`is_todo`) in its area, or in `05 Actions` |
| Sub-steps of one action | `- [ ]` checklist **inside** the to-do (not queryable, and does not need to be) |
| Wish lists (watch, play, listen) | checklist note in `20 Domaines/Loisirs`; inventories, not commitments |
| "Today" / "this week" lists | **no hand-kept list**; use the due query (it goes stale otherwise) |

A wanted due date cannot be set by the agent: write `due_wish: 2026-12-15` in the `meta` block, add the tag
`sys/needs-due`, and tell the human. The human sets the real date in the app, then the agent removes the tag.
The queue is `tag:sys/needs-due iscompleted:0`; it must be emptied each session, otherwise the item is invisible to the
due query and no alarm rings. Never promise a dated reminder without this tag.

Do not retire an existing hand-kept list (ToDay, ToWeek) until each item is either a native to-do with a real date or
consciously dropped, action by action.

## Tag taxonomy

| Namespace | Vocabulary | Values | Rule |
|---|---|---|---|
| `type/*` | closed | how-to, journal, idea, spec, reference, report, meeting, prompt, admin, template | one per note; `artefacts` merges into `report`; `bug-report` leaves this namespace (tickets use `pm/type/bug`) |
| `status/*` | closed | draft, active, evergreen, archived | lifecycle of **knowledge** only, never of a ticket |
| `tech/*` | open, checked | the existing ~55 | `list_tags` first, announce the new tag |
| `sys/*` | closed | config, moc, template, needs-due | system use |
| `pm/*` | closed + milestone pattern | see mode 2 | tickets only |

Anti-sprawl rules (also in the config): a tag whose prefix is not in `tags.namespaces` is refused; a closed vocabulary
grows only by editing the config; no tag may duplicate the tree (no `domaine/septeo`, `notebook:"Septeo"` answers it);
monthly review: `list_tags`, then tags with no note or outside any namespace go to the human.

Existing example: `status/active` already means "living knowledge note" and `type/bug-report` marks the bug reports
in `Septeo/modelo-*/bug-report`. Reusing them for tickets would put knowledge notes into ticket queries, hence the
separate `pm/*` namespace. Only `tech/*` is shared, because it names a subject, not a state.

## Knowledge note

````markdown
```yaml
kind: knowledge
summary: One-line answer this note gives
source: https://...
reviewed: 2026-12-08
```

# <Title>

## L'essentiel
## Détails
## Liens
- Voir aussi : [Docker compose ports](:/<id>)

## Journal
- 2026-12-08 · créé
````

Every agent write adds one dated `## Journal` line (SKILL.md, hard rule 11).

Tags: `type/how-to`, `status/evergreen`, `tech/docker`. Made-up example: "Rebase interactif sans perdre un commit",
in `30 Ressources/Informatique/git`, `summary: git reflog + reset --hard ORIG_HEAD recovers a botched rebase`,
tags `type/how-to`, `tech/git`, `status/evergreen`.

## Simple to-do

Native to-do created with `is_todo: true` in its area. Body:

````markdown
```yaml
kind: todo
due_wish: 2026-12-15
```
- [ ] Fill in the form
- [ ] Scan the proof

## Journal
- 2026-12-08 · créé
````

Tag `sys/needs-due` until the human sets the date. Made-up example: "Renvoyer l'attestation URSSAF" in
`20 Domaines/Administratif`.

## Query cookbook (mode 1)

| Question | Query | Note |
|---|---|---|
| Open to-dos due in the coming week | `type:todo iscompleted:0 due:day+0 -due:day+8` | check 2; the tool description suggests `due:day+7` |
| Overdue (personal) | `type:todo iscompleted:0 -tag:pm/* -due:day+0` | `-tag:pm/*` keeps project tickets out; may still return undated to-dos: filter when reading |
| Dates still to enter | `tag:sys/needs-due iscompleted:0` | must be emptied each session |
| Inbox to sort | `notebook:"00 Inbox"` | |
| What changed this week | `updated:day-7` | saturated at 100: split by notebook |
| What the agent touched on a day | `<YYYY-MM-DD>` then read the Journal | check 8; the Journal is the cross-device trace, `updated:` is not |
| Knowledge notes with no type | `notebook:"30 Ressources" -tag:type/*` | check 5 |
| Notes referencing note `<id>` | `<id>`, then `/"<id>"` | check 1 |

## Risks

| Risk | Mitigation |
|---|---|
| Agent cannot set due dates or convert to to-do | notes that must be to-dos are created as to-dos; `due_wish` + `sys/needs-due` queue |
| Notebook restructuring is manual | batches of drag-and-drop by the human, list prepared by the agent |
| Search ignores punctuation | filter by tag / notebook / type, never by header text |
| Sync conflicts create duplicate config or notes | config duplicate rule in SKILL.md; duplicate-key audit (mode 2) |
| No official limit on notebook size | empirical 300 notes per notebook and 3 levels, unverified |
| Backup | before any migration batch, the human exports the profile (File > Export all) and tests a restore |
