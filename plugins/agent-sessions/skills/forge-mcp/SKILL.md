---
name: forge-mcp
description: >-
  A local, read-only MCP server (`forge`, stdio, Python standard library) that answers the same four questions
  whatever the Git host — which repo is this clone, is there an open PR for this branch, what is the state/CI/conflict
  of this PR, did this commit reach that branch, and (one batch call, `forge_delivery`) how far several PRs of several repos got — for Bitbucket Cloud and GitHub today (GitLab reserved). Built so a
  Claude Artifact (the Linear project-tracking page) can show live code progress through `host:forge`, and so agents
  stop depending on a remote forge MCP that lacks `is_ancestor`. Ships the neutral tool contract, one provider per host
  (Bitbucket REST on port 443, GitHub through `gh`), and a probe that measured how artifacts may call a local MCP. Use
  when a page or agent needs PR state or "has this commit reached staging/prod" from a local clone, when registering
  the server in Claude Desktop, or when adding a host. Triggers on "forge mcp", "MCP forge", "host:forge",
  "PR status live", "is_ancestor", "artefact live Bitbucket/GitHub".
---

# forge-mcp

Additive: nothing in `pr-watch` depends on it. `linear-project-artifact` uses `forge_delivery` as an optional live layer (the page falls back to its snapshot without it).

## Tools (contract: `references/contract.md`)

| Tool | Answers |
|---|---|
| `forge_repo_from_remote` | repo key of a local clone's origin (`WS/REPO`, `github:OWNER/REPO`) |
| `forge_pr_for_branch` | the open PR of a source branch, or null |
| `forge_pr_status` | state, head, merge commit, CI statuses, conflict |
| `forge_is_ancestor` | `git merge-base --is-ancestor` in a local clone |
| `forge_delivery` | batch: for several PRs of several repos, how far each got (open, merged, or the highest stage of a delivery model) |

Every tool returns `{"ok": true, ...}` or `{"ok": false, "error": {"code", "message"}}`; forge failures are data,
never protocol errors.

## `forge_delivery`: one call per click, origins in, no paths

The app lets only the **first** host tool call after a click run, so a page cannot loop over PRs. `forge_delivery`
takes `{prs: [{repo: <forge key>, id}], model: {stages: [{id, branches, tag?}], repos?}, fetch?}` and answers
`{prs: [{repo, id, state, level, commit?, note?}], clones: {<key>: {found, age_s, fetched, fetch_error?}}, at}`.

- The page sends **origins** (repo keys carried in the artifact), never a disk path. The server finds the clone whose
  `origin` matches, scanning `FORGE_CLONE_ROOTS` (`:`-separated, default `~/code:~/lab`, depth 3, linked worktrees
  skipped).
- Level: `open`; `merged` (merged, in no stage branch); else the highest stage whose `origin/<branch>` contains the merge
  commit and, when the stage has a `tag` glob, a tag matching it contains it (`git tag --contains`). `null` = unknown
  here (no clone, forge error, declined PR): the caller keeps its own value.
- Freshness: a clone whose `FETCH_HEAD` is older than 10 min is fetched first (20 s cap, failure reported in `clones`,
  never raised); `age_s` lets the page show how old the answer is. The Bitbucket remote must be reachable from the
  machine (from the LAT office network use the port-443 `altssh` remote).

## Register it (Claude Desktop, then restart the app once)

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`, `mcpServers`, with an **absolute** path
to a stable checkout (never a temporary worktree):

```json
"forge": { "command": "python3", "args": ["-I", "/ABS/PATH/skills/forge-mcp/forge_mcp.py"] }
```

An artifact then declares `{"mcp": {"servers": [{"server": "host:forge", "tools": ["forge_pr_status", "..."]}]}}`.
Claude Code and other agents register the same command as a stdio MCP server.

## Credentials (read, never printed)

- Bitbucket: `BB_EMAIL` and `BB_TOKEN` in `~/.config/modelo-workspace/bitbucket` (or the environment). REST over 443
  only, so it works from the LAT office network.
- GitHub: whatever `gh auth login` stored (or `GH_TOKEN`).

## Limits measured on the probe (`probe/`)

- The app runs a host tool call only shortly after a user gesture (window between about 1 and 3.4 s): refresh on
  click and on open, never by polling (`watchTool` intervals are cancelled), and show the age of the data.
- First call after start can take several seconds (consent); later ones 200-500 ms.
- Bitbucket PR payloads carry 12-character hashes, GitHub 40: compare commits by prefix.
- Behind an HTTP proxy the system Python 3.9 (LibreSSL) can fail TLS; see GTE-108.

## Tests

```bash
for t in contract bitbucket github server delivery; do python3 -I skills/forge-mcp/tests/test_$t.py; done
```

Real payloads live in `tests/fixtures/{bitbucket,github}-real/`. Add a host: write `providers/<host>.py`
(`repo_from_url`, `check_credential`, `pr_for_branch`, `pr_status`), register it in `forge_mcp.provider()` and
`forge_contract.provider_of()`, record real payloads, run the contract validator on its output.
