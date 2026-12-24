# Proof fact template: proposal

Workspace-level Linear issue template « Proof fact ». Applies the Type label
**Proof**. Title prefix: « Proof: ». It is created as a **sub-issue of a top-level Proof**.
Semantics: [`../../references/ticket-types.md`](../../references/ticket-types.md).

One sub-issue answers **exactly one fact or one question**. If the title needs « and », it is two
sub-issues. An agent usually runs it: a command, or a Playwright or browser session that takes the
screenshot.

```markdown
## In plain words, with an example

<The one fact or question, in one sentence. E.g. « An invitation opens as an invite in the mail app. »>

## How to prove it

* Where: <the place named by the parent Proof: dev, staging, prod or other>
* Kind of proof: command output | screenshot (Playwright or browser session)
* Path or command: <URL and persona, or the exact command>
* What it does: <one sentence>
* Expected result: <what must be seen, precisely: one observation>
* Recipe: <`proof-<ID>.spec.ts` | `.sql` | `.sh`, attached once the proof is done; or « none, because … »>

If proving needs code to deliver first (a CI e2e test, a seed endpoint, a test id in the app), that code is a Technical task, and this sub-issue is blocked by it. The recipe attached here is not that code: it records what was run.

## Proof

Posted as one comment:

* Screenshot: the screen where the fact is shown, URL visible.
* Command: the command, what it does, its real output, the date and the deployed version.
* A code excerpt is not enough: it proves the code exists, not that it runs.
* Recipe (required): attach the files that were run, or write « Recipe: none, because … » (skill `agent-sessions:proof-replay`: fixed
  header, **no password, token or cookie**, never a trace). It lets an agent replay the proof later.

## Verdict

<Observed as expected | Not as expected, and what was seen instead>
```
