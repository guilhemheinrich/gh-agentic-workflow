---
name: pilot
description: >-
  Pilot-session helpers. `/agent-sessions:pilot summary` reports where every child session
  stands: it verifies each child's claims (PR state, worktree, tracker), closes
  the finished ones in the same turn, and answers with a fixed verdict table.
  `/agent-sessions:pilot help` lists the subcommands.
tags:
  - workflow
  - process
---

# `/agent-sessions:pilot` — Helpers for a pilot session

Goal: give the pilot (or the human steering it) one fixed gesture to see where
the child sessions stand and to close the finished ones.

Input: `$ARGUMENTS`.

## Parse the arguments

Read the first word of `$ARGUMENTS`:

| First word | Action |
|---|---|
| empty, `help` | list the subcommands below (one line each), in the user's language |
| `summary` | run the status report below |
| anything else | not a subcommand: say so in one line, then list the subcommands |

Reply in the user's language.

## `/agent-sessions:pilot summary` — child status report and automatic closing

Run it without asking anything back, in one turn. Nothing is started, merged or
sent by the report itself: it reads, archives the finished children and tells
the rest.

### 1. Collect and verify

For every child the pilot started (`list_sessions {"linked": true}`, plus the
pilot's own launch list): title, `state`, `prNumber`, last report. Then verify
the facts a report only claims:

- PR state: `gh pr view <n> --json state,mergedAt,mergeStateStatus` (or the Git
  host's CLI); never write "merged" from a child's word.
- Worktree: clean, branch merged or deliberately dropped.
- Tracker: ticket status, blocking relations.

A child untouched for more than 3 days is verified like the others, never
skipped: "I did not check whether its PR is merged" is not an acceptable line.

### 2. Close what is finished (same turn, without asking)

The test: "what is this child for, and is that done?"

- **Close it** when its change is integrated (merged into the target branch, or
  reviewed read-only and reported), its report has been read and acted on,
  nothing in its branch or worktree is unmerged or dirty, and it is idle.
- **Keep it open** while it owns an open PR the pilot follows, holds a decision
  the human must read, or has a follow-up queued for it.

Archive with the harness archive call (`mcp__ccd_session_mgmt__archive_session`).
If the harness refuses ("still has live work") or asks to re-issue the call with
hook-modified input, re-issue **once** with that exact input; if refused again,
say so in one line in the report and move on, never loop.

### 3. Answer with the fixed table

Fill it, never reword the columns: the reader sees the same table every time.

Verdict vocabulary (one per child, nothing else):

| Verdict | Means | Action |
|---|---|---|
| **Terminée** | change integrated (or read-only report delivered and read), worktree clean, idle | archive now |
| **Garder** | owns an open PR, runs, or has a follow-up queued | say what it waits for: CI, review, another PR, the human's green light |
| **Bloquée** | cannot move without something outside the pilot | name the cause in 8 words or fewer |
| **Arbitrage** | waits for a product decision of the human | state the decision to take |
| **Ancienne** | untouched for more than 3 days | verify its PR and worktree now, then fall into one of the four above |

Output:

```text
<one sentence: N children, X closed just now, Y waiting for you>

| Fille | Verdict |
|---|---|
| `<name>` (PR #n) | **Garder** : <what it waits for> |
| `<name>` | **Terminée** : <proof: PR merged, report on TT-n> → archivée |
| `<name>` | **Bloquée** : <cause> |
| `<name>` | **Arbitrage** : <the question> |

Pour vous : <only the Bloquée and Arbitrage rows that need the human, one line each, or "rien">
```

Order: Arbitrage, Bloquée, Garder, Terminée. The reply is the table and the
"Pour vous" line; no narration of how it was collected.
