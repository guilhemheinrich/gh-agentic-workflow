# Child status report — template

Fixed shape of the answer to "where are the child sessions?". Fill it, never
reword the columns: the human reads the same table every time.

## Collect (no questions to the human)

For every child the pilot started (`list_sessions {"linked": true}`, plus the
pilot's own launch list): title, `state`, `prNumber`, last report. Then verify
the facts a report only claims:

- PR state: `gh pr view <n> --json state,mergedAt,mergeStateStatus` (or the Git
  host's CLI); never write "merged" from a child's word.
- Worktree: clean, branch merged or deliberately dropped.
- Tracker: ticket status, blocking relations.

## Verdict vocabulary (one per child, nothing else)

| Verdict | Means | Action |
|---|---|---|
| **Terminée** | change integrated (or read-only report delivered and read), worktree clean, idle | archive now (SKILL.md §6, "Closing children") |
| **Garder** | owns an open PR, runs, or has a follow-up queued | say what it waits for: CI, review, another PR, the human's green light |
| **Bloquée** | cannot move without something outside the pilot | name the cause in 8 words or fewer |
| **Arbitrage** | waits for a product decision of the human | state the decision to take |
| **Ancienne** | untouched for more than 3 days | verify its PR and worktree now, then fall into one of the four above |

## Output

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
