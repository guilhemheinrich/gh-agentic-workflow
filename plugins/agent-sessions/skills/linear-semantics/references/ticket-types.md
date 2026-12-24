# Ticket types: which issue to open, and what it must carry

Status: **proposal**. Six issue types, one order of questions to pick one, and a
template body per type in [`../templates/tickets/`](../templates/tickets/). Two
people facing the same piece of work open the same type, and the person who must
answer knows from the ticket alone what is asked of them.

Every example below is made up.

The rules below are also written as data, for a generic model and its Linear
binding, in [`semantics.json`](semantics.json); `linear_deps.py verify` (skill
`linear-atlas`) runs them against an exported project. This page stays the
reference when the two differ.

## The shape of the work

```
project
└─ milestone = a feature                      « Deposit files »
   ├─ Technical task  = the feature's master  its sub-issues are the slices; a task above 3 is split the same way
   │   └─ Technical task (sub-issue)          complexity 1..3, the dev tickets that merge
   ├─ Bug                                     the problem, described
   │   └─ Technical task (sub-issue)          its fix
   └─ Proof                                   the human face of the proof; says where it is shown
       ├─ Proof (sub-issue)                   ONE fact or question
       └─ Proof (sub-issue) …
```

There is **no Feature or Improvement type**: a feature is a milestone, and its
acceptance criteria are the milestone's description. A new capability and a
better one are both a milestone.

## Where the templates live

In Linear, as **workspace-level** templates, so every team sees them. The files
in this skill are the proposal to paste from; once a template exists in Linear,
Linear is the source and edits happen there. A workspace that works in another
language translates the headings and keeps the structure.

| | Workspace template | Team template |
|---|---|---|
| Visible to | every team | one team (and its sub-teams) |
| Can apply | workspace labels only | that team's labels and statuses too |
| Consequence | the Type label must be a **workspace** label | a team can override with its own default |

Only Linear's form templates can make a field required, and only at creation.
A standard template enforces nothing: the creation sequence below ends with a
read-back for that reason.

## Pick the type: ask in this order, stop at the first yes

The order is the rule. An outage that stops the whole team is a Bug first, and a
Blocker only when its cause is out of the team's hands.

| # | Question | Type | Template |
|---|---|---|---|
| 1 | Does something delivered fail to do what was promised? You can cite the promise: a spec, an API contract, a doc, or the behaviour before. | Bug | [`bug.md`](../templates/tickets/bug.md) |
| 2 | Do you need someone outside the team to **do** something: grant an access, deliver a piece of work, intervene? | Blocker | [`blocker.md`](../templates/tickets/blocker.md) |
| 3 | Do you need someone to **tell** you something: a decision, an information? | Question | [`question.md`](../templates/tickets/question.md) |
| 4 | Do we not know yet what to do, and is it ours to find out, within a time-box? | Research | [`research.md`](../templates/tickets/research.md) |
| 5 | Must we show that one thing works, by running something (a command, a browser session) rather than by delivering code (a recipe kept on the ticket is not delivered code)? | Proof | [`proof.md`](../templates/tickets/proof.md), sub-issues [`proof-fact.md`](../templates/tickets/proof-fact.md) |
| 6 | Otherwise: work that ends in a merge (a slice of a feature, the fix of a Bug, a version upgrade, debt, tooling, infra, a data migration). | Technical task | [`technical-task.md`](../templates/tickets/technical-task.md) |

## Question or Blocker: what is asked, not how urgent it is

Both wait on someone outside the team. They differ by **what that person must
give back**:

| | Question | Blocker |
|---|---|---|
| The answer is | words: a decision, an information | an act: an access, a deliverable, an intervention |
| It is closed when | the person has answered, in the ticket | the thing has been done and can be checked |
| The person asked is | a decider, who may answer in a sentence | an owner, who must spend time or rights |
| Example | « Which database may the new service use? » | « Create that database on the shared cluster. » |

**Whether it stops the work is not part of the type.** A Question can stop
everything and a Blocker can wait a month. That is said by the **Blocked by**
relation, not by the type. When one situation holds both, open two tickets and
link them: « Who validates the access? » (Question), then « Grant the access »
(Blocker), blocked by the first.

### Addressee: who must answer or act

A Question or a Blocker is created in **the team that must answer or act**, so
it lands in that team's triage; the issues that wait are linked to it. When the
person is outside Linear (a client, a vendor), the ticket stays in the asking
team with an internal owner who chases.

| Addressee | Expected from them | Must be in the ticket |
|---|---|---|
| Product | scope decision, missing spec, arbitration | the question in one sentence, the options, the effect on the client, the date |
| Technical | access, environment, another team's deliverable | the exact action, the account or resource, the delay after which it costs |
| Security / legal | review, compliance validation, contract clause | the scope submitted, the deadline |
| External | an answer or a deliverable from a client or vendor | the contact, the last follow-up date, the plan B |
| Organisation | budget, licence, headcount | the amount or duration, the decider, what waiting costs |

## The six types, with the test that decides each

| Type | Test | Example | Not this type |
|---|---|---|---|
| Bug | can you fill « Expected » by citing a source? | the export returns 500 for an invoice with no line, the API contract says 200 | « there is no CSV export » when nobody promised one (a feature: a milestone) |
| Blocker | can you name who must act, what, and who waits? | the deploy account lacks read access to the prod namespace | a red test on our own code (Bug or Technical task) |
| Question | can you write it in one sentence and name who decides? | « Do we bill at COMPLETED or at ACCEPTED? » | « please do X » (Blocker) |
| Research | is the deliverable a written decision or a proof of concept, never shipped code? | « Which queue library? », half a day, written decision | something someone else will tell us (Question) |
| Proof | is the work to run something and look at the result, with no code to write? | « the invitation opens as an invite in the mail client » | writing the e2e test that will prove it (Technical task) |
| Technical task | does it end in a merge? | upgrade the runtime from Node 20 to 22 | running the upgraded service and reading its version (Proof) |

## Bug: a problem, fixed by Technical tasks

A Bug **describes the problem**; it is never fixed by itself. Its fix is one or
several **Technical tasks, created as its sub-issues**, each with its own
complexity. The Bug is Done when they all are.

Example (made up): Bug « The export fails on an invoice with no line »; sub-issues
« Return an empty file when an invoice has no line » (complexity 1) and « Add the
regression test for the empty invoice » (complexity 1). `linear_deps.py verify`
flags a Bug with no Technical task as a sub-issue (`bug-split-into-tasks`).

## A split is a master ticket and its sub-issues

One rule for every split, whatever the type: **the larger piece is a master
ticket, the smaller pieces are its sub-issues (`parentId`)**. Never tickets side
by side that merely point at each other with Related, which orders nothing and
hides what belongs to what.

| Master ticket | Its sub-issues | Done when |
|---|---|---|
| a feature: one **Technical task** (the integration task) in the milestone | the Technical tasks that deliver it | all sub-issues are Done |
| a **Bug** | the Technical tasks that fix it | all sub-issues are Done |
| a **Technical task** above complexity 3 | slices at 3 or less | all sub-issues are Done |
| a top-level **Proof** | one Proof per fact | all sub-issues are Done |

Example (made up): the feature « Deposit files » is the milestone; its master is
the Technical task « Deposit files » (complexity 4); its sub-issues are « Accept
PDFs under 10 MB » (2), « Refuse PDFs over 10 MB » (2) and « Add the S3 bucket
values » (1). The Bug « The deposit hangs on a 0-byte file » is another master,
with « Reject empty files » (1) and « Add the regression test » (1).

A feature of one small piece needs no master: one Technical task, no sub-issue.
`linear_deps.py verify` warns when a milestone holds more than one top-level dev
ticket (`feature-has-one-master`): the move is to open the master and make the
others its sub-issues. Related stays for a plain reference between tickets that
are not parts of one another.

## Complexity and splitting

Every Technical task carries a **complexity from 1 to 5**, in Linear's
`estimate` field (set the team's estimation to a scale that allows 1 to 5).
It answers two questions.

**Which model may take the ticket.** The mapping is data, in the binding of
`semantics.json` (`attributes.complexity.model_hints`), never code:

| Complexity | Model advised |
|---|---|
| 1 | haiku |
| 2 to 3 | sonnet |
| 4 to 5 | opus |

It is advice: the agent that picks a model reads it, and may go higher after a
failed attempt. A project edits the table in a rules overlay.

**Whether to split it.** Above **3**, the ticket is split into sub-issues **as
early as possible**, at creation, not when someone picks it up. Example (made
up): « Move invoicing to the new tax engine » at 5 becomes « Extract the tax
interface » (2), « Port VAT rules » (3), « Switch the call sites » (2). A ticket
that really cannot be split says so in a « Complexity » section starting with
« Atomic: » and why (one data migration that must be one merge). Without a
sub-issue or that waiver, `verify` warns (`complexity-max-unsplit`); a missing
complexity is an error (`change-has-complexity`). The threshold, 3, is the
`max` of that rule.

## A feature you can digest

A milestone is a feature, so it stays small enough to read in one sitting. A
milestone that holds **more than 8 dev tickets** is usually cut too coarsely:
`verify` warns (`feature-stays-digestible`), and the move is to split it into
two features, not to shorten the tickets. When you propose a plan or comment on
a project, count the dev tickets per milestone first: that is the cheapest
signal that a cut is wrong. The 8 is the `max` of that rule.

## Proof and delivery as a feature

- A dev ticket is **Done once accepted by the branch that must receive it**, with
  the pipeline of that merge green (see [Delivery](#delivery-branches-and-when-a-dev-ticket-is-done)).
  What happens after the feature reaches staging is the Proofs' job.
- A **feature is a project milestone**. Its description says what it delivers
  and holds the acceptance criteria. It holds the dev tickets, the Technical
  tasks for infrastructure prerequisites (Helm values, secrets, migrations,
  feature flags) and the **Proofs** that show it works. It is **never
  named after, or split by, an environment**: « Deposit files on staging » and
  « Deposit files on prod » are not two features; the feature is « Deposit
  files », and where it is shown lives on its Proofs. `verify` raises a feature
  named after an environment as a **warning**, never an error
  (`feature-not-named-after-environment`, a word list in the rule).
- A feature's Proofs are **never partial**: each
  top-level Proof is **blocked by every dev ticket of the milestone**
  (`proof-blocked-by-whole-feature`). A later merge in the same milestone can
  break what held on its own, so we wait until everything is developed, then
  prove. Adding a dev ticket to a proved feature reopens its Proofs, or moves the
  ticket to the next feature.
- A **top-level Proof is the human face**: the product owner opens it and reads,
  in a few lines, where we stand, what will be proved and **where it will be shown**.
  The place is **flexible and written in the body** (« Where it will be shown »):
  dev before the push, staging, prod, or another place. No environment is
  mandatory, and there is **no Environment label**. Some things cannot be proved
  on staging (a mail provider with no sandbox: prod), some are proved in dev
  before pushing. Example (made up): « The invoice PDF opens in the viewer » is
  shown in dev, before the push; « The provider delivers the invitation » is
  shown in prod. No Proof is blocked by another because of its place. It does
  **not** hold the observations.
- The observations live in **sub-issue Proofs**, one per **fact or question**.
  Example (made up), on a Proof of « Deposit files » shown on staging: sub-issue « A PDF
  under 10 MB is accepted » and sub-issue « A PDF over 10 MB is refused with the
  size message ». Never « the deposit accepts and refuses correctly » in one
  ticket: if the title needs « and », it is two sub-issues. A top-level Proof
  without sub-issues is an error (`proof-has-subproofs`) and it cannot be Done
  before its sub-issues are (`done-proof-needs-done-subproofs`). The sub-issues
  are shown where their parent says and are not held to the blocking
  rules of the parent.
- A Done Proof says that its facts were shown, where its body says. It no longer
  stands for « in staging » or « in prod »: that is a question for the Git host.
- An issue has one milestone and a milestone belongs to one project. A feature
  that spans teams is fine; one that spans projects is not a feature.
- The proof is a **comment on the sub-issue**: a screenshot taken by a Playwright
  or browser session, URL visible; or the command, what it does, its real output,
  the date and the deployed version. A code excerpt is not a proof: it shows the
  code exists, not that it runs.
- An agent can post it through the Linear MCP: `prepare_file_upload`, a `PUT` of
  the raw bytes to the signed URL with the returned headers (it expires after
  60 s, so one file at a time), then `save_comment` with the returned markdown.
  Whoever closes has looked at the proof; by default the agent moves the
  sub-issue to In Review and a human closes the top-level Proof.

If proving something needs code to deliver first (a CI e2e test, a seed
endpoint, a test id in the app), that code is a Technical task, and the sub-issue
Proof is blocked by it. The recipe below is not that code.

### The recipe next to the proof

**A Proof comes with the files that replay it.** The ticket that holds the
observation (the sub-issue, or the Proof itself when it has none) keeps, as
**attachments**, what was run: `proof-<ID>.spec.ts`, `.sql` or `.sh`, with a fixed header (the fact, the
expected observation, where, the persona name, preconditions, variable names,
what it mutates, the date and version of the first run). It is not In Review without them; a proof that cannot be
scripted says « Recipe: none, because … ». Format and replay
procedure: skill [`proof-replay`](../../proof-replay/SKILL.md).

- It is a **record of what was done**, followed by an agent that may adapt it,
  not a deterministic test. Made-up example: six weeks later the « Send » button
  was renamed; the replay finds it, reports « adapted » and attaches the new file.
- It is part of the proof, **not code to deliver**: no repository, no PR, no
  Technical task. The rule above about code needed first is unchanged: a test
  that must run in CI is still a Technical task.
- **No secret** in it (password, token, cookie), no trace, HAR or video, no
  personal data.
- A replay posts a comment; it never closes or reopens a ticket.

## Delivery: branches and when a dev ticket is Done

Status: written as data in `semantics.json` (`generic.delivery`) but **not
checked by `verify`**: the tracker holds no branch and no pipeline. The reader is
an agent (the pilot session, its children); the mechanics that enforce it belong
to the Git host and to the Factory project. Nothing here is a lint.

Vocabulary. The **integration branch** is where finished features land and are
proved: `staging` here (`binding.delivery.integration_branch`). A Technical task
that has Technical-task sub-issues is an **integration task**: it is the ticket
of the feature. A Technical task with none is a **leaf**.

```
staging  ◀── ONE merge ──  feature/tt-210-deposit-files        branch of the integration task
                              ▲   ▲   ▲
                              │   │   └─ leaf « Add the S3 bucket values »
                              │   └───── leaf « Refuse PDFs over 10 MB »
                              └───────── leaf « Accept PDFs under 10 MB »
```

(made-up tickets). The rules:

1. A **leaf targets the branch of its parent integration task**, never `staging`
   directly. A leaf with no parent targets `staging`.
2. An **integration task owns one branch**, created when its first sub-issue
   starts, named after the ticket (`feature/<lowercase id>-<slug>`). Only its
   sub-issues merge into it.
3. A feature reaches `staging` by **one merge**, from that branch. The reason is
   cost: merges of sub-issues run a light CI on the feature branch; the heavy CI
   and the queue of `staging` are used once per feature instead of once per task.
4. **Done means accepted by the receiving branch with the pipeline of that merge
   green.** A leaf is Done when merged into the feature branch; the integration
   task is Done when the feature branch is merged into `staging`. An opened or
   approved PR is not Done, nor is a red or still-running post-merge pipeline.
5. The integration task is not merged before **all its sub-issues are Done**; its
   PR opens when the last one lands in the feature branch.
6. A **simple feature** is one leaf and has no feature branch: it merges into
   `staging` and is Done when that merge is green.
7. A Proof shown on staging starts when the integration task is Done (it is already
   blocked by it through `proof-blocked-by-whole-feature`).
8. **Every PR links its tickets** (`pr-links-its-tickets`): leaf or integration,
   its description lists each ticket it implements as `[TT-NNNN](<issue url>)`,
   never a bare key; the integration PR also lists each merged sub-issue.
9. **Every PR is attached to its tickets** (`pr-attached-to-ticket-resources`):
   it appears in the Resources of each ticket (the issue attachments; no setting,
   it shows once there is an attachment), through the issue key in the branch name
   or PR title or a magic word in the description (`Refs`/`Part of` for a leaf,
   `Fixes` for the integration PR if the team automation matches). Verify after
   opening; fall back to `create_attachment`. Merged code with no PR attachment is
   not Done.

The same shape applies to a Technical task split because it is above complexity 3:
its sub-issues are leaves, it is the integration task, its branch merges once.

## Every ticket opens with an example in plain words

Whatever the type, the body starts with « In plain words, with an example »:
what the user, the client or the team cannot do or will be able to do, and one
concrete case, for a reader who does not know the technique. Server names,
routes and error codes go in the sections below it.

❌ « Read denied on the prod namespace for the deploy account. »
✅ « Clients still see the old tracking screen: the new version cannot reach
production until the infra team grants us access. »

## Labels

Two **workspace** label groups, so every team and every workspace template can
use them:

- **Type**, single choice: the six types. Each template applies its own, so a
  ticket created from « Bug » carries Bug without anyone adding it.
- **Addressee**, single choice, on Question and Blocker only.

The complexity is not a label: it is Linear's `estimate`.

## Creating a ticket through the Linear MCP

Three traps of `save_issue`:

- a `description` passed with a `template` **replaces** the template body:
  create from the template alone, then fill it with `patch`;
- `labels` **replaces** every label, including the template's: use `addLabels`;
- a link in the description only makes a Related relation: use `blockedBy`.

| # | Step | Call or check |
|---|---|---|
| 1 | Pick the type with the order above | no call |
| 2 | Pick the team: the one that must answer or act, or that owns the work | `list_teams` |
| 3 | Create from the template, no description | `save_issue` with `team`, `title`, `template` |
| 4 | Fill the sections, « In plain words » first | `save_issue` with `id` and `patch` |
| 5 | Type label, and Addressee for Question and Blocker | `addLabels` |
| 6 | Dependencies: a Proof is blocked by every dev ticket of its milestone | `blockedBy` / `blocks` |
| 7 | **Complexity** for a Technical task (split it if above 3); project, milestone; parent for a sub-issue | `estimate`, `project`, `milestone`, `parentId` |
| 8 | Read back; do not conclude while a step is missing | `get_issue` |
