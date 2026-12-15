---
name: summary
description: >-
  Pilot-session status report. `/agent-sessions:summary` reports where every child session
  stands: it verifies each child's claims (PR state, worktree, tracker), closes
  the finished ones in the same turn, and answers with a fixed verdict table.
tags:
  - workflow
  - process
---

# `/agent-sessions:summary` — Child status report for a pilot session

Goal: give the pilot (or the human steering it) one fixed gesture to see where
the child sessions stand and to close the finished ones.

Input: none. Any text after `/agent-sessions:summary` is ignored.

Reply in the user's language.

## Child status report and automatic closing

Run it without asking anything back, in one turn. Nothing is started, merged or
sent by the report itself: it reads, archives the finished children and tells
the rest.

### 1. Collect and verify

For every child the pilot started (`list_sessions {"linked": true}`, plus the
pilot's own launch list): session id (`local_…`), title, `state`, `prNumber`,
last report. Keep the exact id: the table links to it. Then verify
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

Session links: the first column of every row is a clickable link to the child
session, `[<title>](#local_<id>)`, built from the `local_…` id returned by the
session tools, never from one remembered or guessed (the id is the one in the
tool result, never the display name). The PR number stays beside it. A child
without a known id (cloud session, started elsewhere) is written as plain text
and the report says why in the row. Archived children stay linked: the link
reopens them.

Output:

```text
<one sentence: N children, X closed just now, Y waiting for you>

| Fille | Verdict |
|---|---|
| [<name>](#local_<id>) (PR #n) | **Garder** : <what it waits for> |
| [<name>](#local_<id>) | **Terminée** : <proof: PR merged, report on TT-n> → archivée |
| [<name>](#local_<id>) | **Bloquée** : <cause> |
| [<name>](#local_<id>) | **Arbitrage** : <the question> |

Pour vous : <only the Bloquée and Arbitrage rows that need the human, one line each, or "rien">
```

Order: Arbitrage, Bloquée, Garder, Terminée. The reply is the table and the
"Pour vous" line; no narration of how it was collected.
