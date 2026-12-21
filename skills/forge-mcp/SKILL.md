---
name: forge-mcp
description: >-
  A local, read-only MCP server (`forge`, stdio, Python standard library) that answers the same four questions
  whatever the Git host — which repo is this clone, is there an open PR for this branch, what is the state/CI/conflict
  of this PR, did this commit reach that branch — for Bitbucket Cloud and GitHub today (GitLab reserved). Built so a
  Claude Artifact (the Linear project-tracking page) can show live code progress through `host:forge`, and so agents
  stop depending on a remote forge MCP that lacks `is_ancestor`. Ships the neutral tool contract, one provider per host
  (Bitbucket REST on port 443, GitHub through `gh`), and a probe that measured how artifacts may call a local MCP. Use
  when a page or agent needs PR state or "has this commit reached staging/prod" from a local clone, when registering
  the server in Claude Desktop, or when adding a host. Triggers on "forge mcp", "MCP forge", "host:forge",
  "PR status live", "is_ancestor", "artefact live Bitbucket/GitHub".
---

# forge-mcp

Additive: nothing in `pr-watch` or `linear-project-artifact` depends on it yet.

## Tools (contract: `references/contract.md`)

| Tool | Answers |
|---|---|
| `forge_repo_from_remote` | repo key of a local clone's origin (`WS/REPO`, `github:OWNER/REPO`) |
| `forge_pr_for_branch` | the open PR of a source branch, or null |
| `forge_pr_status` | state, head, merge commit, CI statuses, conflict |
| `forge_is_ancestor` | `git merge-base --is-ancestor` in a local clone |

Every tool returns `{"ok": true, ...}` or `{"ok": false, "error": {"code", "message"}}`; forge failures are data,
never protocol errors.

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
for t in contract bitbucket github server; do python3 -I skills/forge-mcp/tests/test_$t.py; done
```

Real payloads live in `tests/fixtures/{bitbucket,github}-real/`. Add a host: write `providers/<host>.py`
(`repo_from_url`, `check_credential`, `pr_for_branch`, `pr_status`), register it in `forge_mcp.provider()` and
`forge_contract.provider_of()`, record real payloads, run the contract validator on its output.
