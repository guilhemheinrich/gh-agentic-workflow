---
name: linear-verify
description: >-
  Check a Linear project, or the neighbourhood of one ticket, against the semantic model of the linear-semantics
  skill and report the inconsistencies (a Done ticket still blocked by an open one, a Done parent with open
  sub-issues, a Proof not blocked by every dev ticket...). With no argument, a pilot session checks its own project.
tags:
  - linear
  - process
  - workflow
---

# `/agent-sessions:linear-verify` — Semantic check of a Linear project or ticket

Goal: list where the tracking contradicts the vocabulary of `linear-semantics`, so a human can fix the
tickets. It reads Linear, never writes it.

Input, one of:

- a **project URL** (`https://linear.app/<ws>/project/<name>-<slugId>`): the whole project;
- a **ticket** (`TT-123` or its URL), optionally `--depth N` (default 1, `all` = the whole connected graph):
  the project of the ticket is fetched, every rule is judged on it, and only the ticket and the tickets
  within N blocking / parent hops are reported;
- **nothing**: the project (or ticket) this session is subscribed to with `lw subscribe`, which is what a pilot
  session attached to a project has. No subscription: ask for a URL, do not guess a project.

Reply in the user's language.

## Run

Docker only, the key is forwarded and never printed (`~/.config/linear/<workspace>.env` is read when
`LINEAR_API_KEY` is not set):

```bash
docker run --rm -e LINEAR_API_KEY -v "$HOME/.config/linear:/root/.config/linear:ro" \
  -v "$HOME/.local/state/linear-watch:/root/.local/state/linear-watch" \
  -v "${CLAUDE_PLUGIN_ROOT}/skills:/skills:ro" -w /skills python:3.12-slim \
  python -I linear-atlas/scripts/linear_deps.py verify <target> --exit-zero \
  --semantics linear-semantics/references/semantics.json
```

- `<target>` is the project URL, or `TT-123 --depth 2`, or empty with `--session <this session's id>`.
- Add `--json` when another tool consumes the result, `--open-only` to skip closed tickets (the two state
  rules ignore it on purpose), `--rules FILE` for the project's own rules.

## Report

Lead with the verdict (clean / N inconsistencies), then only the `FAIL` lines grouped by rule, each with its
ticket link and reason. `WARN` are advice (one line each), `UNKNOWN` means the export lacks the fact: say what
is missing, never call it a violation. Group the mass findings (every ticket without a Type, every body
without « In plain words ») in one line with a count, so the logic errors (open blocker of a Done ticket, Done
parent with open sub-issues) stay visible. Offer to fix nothing unasked.
