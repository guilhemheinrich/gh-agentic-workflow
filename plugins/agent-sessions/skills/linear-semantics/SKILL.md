---
name: linear-semantics
description: >-
  What a Linear ticket means, in this workspace: six issue types (Bug, Blocker,
  Question, Research, Proof, Technical task), the order of questions that picks
  one, a template body for each, and the rules around them, written as data in
  `references/semantics.json`. A milestone is a feature (no Feature or
  Improvement type); every Technical task carries a complexity from 1 to 5 that
  both suggests a model (haiku, sonnet, opus, configurable) and forces a split
  above 3; a Bug describes the problem and is fixed by Technical tasks as
  sub-issues; a feature stays small (about 8 dev tickets at most); each feature
  has Proofs, each saying where it will be shown (dev, staging, prod: none is
  mandatory), blocked by every dev ticket of the milestone (never partial), whose observations live in sub-issue Proofs that each answer
  exactly one fact or question. Use when choosing which ticket type to open,
  setting or reading a complexity, splitting a ticket or a milestone, creating
  Linear templates, planning a feature's proofs, or changing the vocabulary the
  `linear-atlas` check enforces. Triggers on "ticket type", "Linear template",
  "complexity", "complexité", "estimate", "split a ticket", "découper",
  "milestone", "feature", "proof ticket", "sub-issue proof", "preuve staging",
  "preuve prod", "Question or Blocker", "which model for this ticket",
  "semantics.json", "Resources", "pull request", "attachment".
license: Apache-2.0
tags:
  - linear
  - process
  - workflow
---

# Linear semantics: what a ticket means

The full reference is [`references/ticket-types.md`](references/ticket-types.md); the same rules
as data are [`references/semantics.json`](references/semantics.json), which
`linear_deps.py verify` (skill [`linear-atlas`](../linear-atlas/SKILL.md)) runs against a project.

## The shape of the work

A **milestone is a feature**. Its description says what it delivers and holds the acceptance
criteria. It holds **Technical tasks** (the only tickets that merge), **Bugs** (the problem, fixed
by Technical tasks as sub-issues) and **Proofs**, each saying where it will be shown (dev before the push, staging, prod or elsewhere; no environment is mandatory). There is no Feature and no
Improvement type.

## A split is a master ticket and its sub-issues

Whatever is split (a feature, a Bug, a Technical task above 3, a Proof), the larger piece is a
**master ticket** and the pieces are its **sub-issues** (`parentId`), never tickets side by side
joined by Related. A feature's master is one Technical task in the milestone; a Bug's sub-issues are
the Technical tasks that fix it. Example (made up): master « Deposit files » (4) with sub-issues
« Accept PDFs under 10 MB » (2), « Refuse PDFs over 10 MB » (2), « Add the S3 bucket values » (1).
`verify` warns when a milestone holds more than one top-level dev ticket (`feature-has-one-master`).
Planning-only rules (`change-has-complexity`, `complexity-max-unsplit`, `feature-stays-digestible`, `feature-has-one-master`) skip Done and Canceled tickets: splitting or estimating delivered work is meaningless. Consistency rules about finished work (`closed-needs-closed-blockers`, `closed-parent-needs-closed-children`) still apply.
Detail: [`references/ticket-types.md`](references/ticket-types.md#a-split-is-a-master-ticket-and-its-sub-issues).

## The six types: first yes wins

| # | First yes to | Type | Template |
|---|---|---|---|
| 1 | Something delivered breaks a promise you can cite | Bug | [`bug.md`](templates/tickets/bug.md) |
| 2 | Someone outside the team must **do** something | Blocker | [`blocker.md`](templates/tickets/blocker.md) |
| 3 | Someone must **tell** us something | Question | [`question.md`](templates/tickets/question.md) |
| 4 | Ours to find out, within a time-box | Research | [`research.md`](templates/tickets/research.md) |
| 5 | One thing must be shown working, by running something | Proof | [`proof.md`](templates/tickets/proof.md), [`proof-fact.md`](templates/tickets/proof-fact.md) |
| 6 | Otherwise: work that ends in a merge | Technical task | [`technical-task.md`](templates/tickets/technical-task.md) |

## Complexity and the model

Every Technical task gets a **complexity 1 to 5** (Linear `estimate`) when it is created.

| Complexity | Model advised (`model_hints`, editable in the binding) |
|---|---|
| 1 | haiku |
| 2 to 3 | sonnet |
| 4 to 5 | opus |

Above **3**, split into sub-issues now, so that each lands at 3 or less; a ticket that cannot be
split says « Atomic: » and why in a `Complexity` section. Example (made up): « Move invoicing to the
new tax engine » (5) becomes « Extract the tax interface » (2), « Port VAT rules » (3), « Switch the
call sites » (2): haiku is out of reach, sonnet takes all three. When you pick a model for a ticket,
read `binding.attributes.complexity.model_hints` in `semantics.json`; a failed attempt may go one
level up.

## Features you can digest

More than **8 dev tickets** in one milestone usually means it is cut too coarsely: propose two
features. Count per milestone before commenting on a plan.

## Proofs, per feature, never partial

- A top-level Proof says **where it will be shown** in its body (dev before the push, staging, prod,
  or elsewhere). No environment is mandatory and there is no Environment label: some things cannot
  be proved on staging and are proved in prod, some are proved in dev before pushing. Each is
  **blocked by every dev ticket of the milestone**: no partial proof, it waits until everything is
  developed. No Proof is blocked by another because of its place.
- The top-level Proof is for the product owner: a little context, what will be proved, where we
  stand. The observations are **sub-issue Proofs, one fact or one question each**: if the title
  needs « and », split it. Example (made up): « A PDF under 10 MB is accepted » and « A PDF over
  10 MB is refused with the size message » are two sub-issues, never « the deposit accepts and
  refuses correctly ».
- **A Proof comes with its files**: whoever runs it attaches the spec, SQL or script that was run
  (no secret) before the ticket goes to In Review, or writes « Recipe: none, because … »: skill [`proof-replay`](../proof-replay/SKILL.md), which also replays the
  Proofs of a milestone.

## Delivery: feature branch, one merge, Done = accepted by the receiving branch

A Technical task with Technical-task sub-issues is the feature's **integration
task**: it owns a branch, its leaves merge into that branch (light CI), and the
branch merges **once** into the integration branch (`staging`). A dev ticket is
**Done when accepted by the branch that must receive it, pipeline of that merge
green**: a leaf into the feature branch, the integration task into `staging`. A
simple feature is one leaf straight into `staging`. This is agent guidance,
`generic.delivery` in `semantics.json`, **not checked by `verify`** (no branch or
pipeline in the tracker); detail in
[`references/ticket-types.md`](references/ticket-types.md#delivery-branches-and-when-a-dev-ticket-is-done).
The pilot session applies it ([`pilot-session`](../pilot-session/SKILL.md)).

### Every PR is linked to its tickets, both ways

Rules `pr-links-its-tickets` and `pr-attached-to-ticket-resources` in
`generic.delivery`; the Git specifics are in `binding.delivery.pr_linking`.

- **Description links, every PR (leaf and integration).** The description lists
  each ticket the PR implements as `[TT-NNNN](<issue url>)` with the issue's
  `url`, never a bare key: the Git host does not autolink Linear identifiers. The
  integration PR also lists each merged sub-issue.
- **Resources attachment, every PR.** The PR must show in the issue's
  **Resources** section (Linear's name for the issue attachments, next to the
  sub-issues). No workspace or user setting makes that section appear: it shows as
  soon as the issue has an attachment. The only related setting, Settings >
  Account > Code & reviews > "Git attachment format" (Title or Title+Repository),
  changes only the label of GitHub/GitLab attachments. Linear's Git integration
  attaches a PR when the issue key is in the branch name or the PR title, or when
  the description holds a magic word plus key (`Fixes TT-1, TT-2`). For a leaf
  whose PR targets a feature branch prefer a non-closing word (`Refs`, `Part of`,
  `Contributes to`, `Towards`): closing words also drive status automations on
  merge, while this workspace sets Done itself (accepted by the receiving branch,
  pipeline green). For the integration PR into `staging`, `Fixes` is fine if the
  team's Workflow automation matches; check it.
- **Verify right after opening the PR**: read the issue (`get_issue`, then
  `get_attachment`, or the issue's attachments if `get_issue` returns them). If the
  PR is missing (integration not installed for the host, key left out), attach it
  with `create_attachment` (issue id, PR url, title such as `PR #544`). A ticket
  that ends in merged code with no PR attachment is not Done.

Both directions are checked deterministically by
[`linear-atlas/scripts/pr_link_check.py`](../linear-atlas/scripts/pr_link_check.py)
(`pr` for a PR, `issues` for done tickets).

Per-repository autolink setup and the two layers:
[`linear-tracker/references/git-host-autolinks.md`](../linear-tracker/references/git-host-autolinks.md).

## Checking a project or a ticket against it

`/agent-sessions:linear-verify` runs the check of these rules (`linear_deps.py verify`, in `linear-atlas`) and lists the
tickets that contradict them: a Done ticket still blocked by an open one, a Done parent with open
sub-issues, a Proof not blocked by every dev ticket, a Bug without Technical tasks. Give it a project
URL, or a ticket (`TT-123 --depth 2`: that ticket and what is within two blocking / parent hops); with
no argument, a pilot session checks the project it is subscribed to. It reads, it never edits a ticket.

## Changing the vocabulary

Edit `references/semantics.json` (or write a rules overlay with `linear_deps.py verify --init-rules`):
rule `max` values (`complexity-max-unsplit` 3, `feature-stays-digestible` 8, `feature-has-one-master` 1), `model_hints`. Then `verify` reports against the new vocabulary; the engine and its tests stay in
`linear-atlas`.
