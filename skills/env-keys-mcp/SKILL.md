---
name: env-keys-mcp
description: >-
  Local stdio MCP server (Python, standard library only) that lets an agent find
  which dotenv file holds which KEY and move values between dotenv files without
  ever seeing a value. Tools: scan (key names + file + git-ignore state under an
  allowed root), compare (shared / different / only-in-one keys, booleans only)
  and copy (server-side copy of named keys into a git-ignored dotenv file, with
  dry_run, overwrite flag and rename). No output, error or audit-journal line
  ever contains a value. Use when an agent needs a secret from one .env,
  .env.staging or similar file copied into another, or must locate where a key
  is defined, and the read-deny rules on dotenv files must stay in place.
tags:
  - mcp
  - security
  - environment
  - python
  - tooling
---

# env-keys-mcp — inventory and move dotenv values, blind

The agent is not allowed to read dotenv files, and that is the right rule. This
server gives it the two things it actually needs: **where is key X** and **put
the value of X from file A into file B** — without the value ever crossing the
MCP boundary.

Example (made-up): "copy `INGENEO_CLIENT_ID` and `INGENEO_CLIENT_SECRET` from
`~/code/bill-e/.env.staging` into `~/code/hub/.env`":

1. `scan {root: "~/code", key_pattern: "INGENEO_*"}` → files and key names only.
2. `copy {from, to, keys: [...], dry_run: true}` → `create` / `skip-identical` /
   `skip-exists-differs` per key.
3. Same call without `dry_run` → the file is written; the reply says `written: true`.

## Tools

| Tool | Returns | Never returns |
|---|---|---|
| `scan(root, key_pattern?, include_templates?)` | files, key names, line numbers, `empty`, `template`, `git` state | values |
| `compare(a, b)` | `only_in_a`, `only_in_b`, `same`, `different` (key names) | values, diffs |
| `copy(from, to, keys, rename?, overwrite?, dry_run?)` | per-key action | values |

## Guardrails (enforced in code, covered by tests)

- **Allowed roots only.** `ENV_KEYS_ROOTS` (path-separated), default `~/code` and `~/lab`.
  Paths are resolved first, so a symlink that escapes the roots is refused.
- **Dotenv file names only**: `.env`, `.env.*`, `*.env`. No `~/.ssh`, no `~/.aws`.
- **Copy target must be git-ignored** (`git check-ignore`), or outside any repo.
  A tracked file counts as not ignored and is refused.
- **Templates are never written** (`.env.example`, `.sample`, `.template`, `.dist`, `.tpl`).
- **No silent overwrite**: an existing key with a different value is kept unless `overwrite: true`.
- **Values stay opaque**: quotes, inline comments and multi-line values are copied verbatim.
- **Atomic write**, mode kept (new files are `0600`).
- **Audit journal** `~/.claude/env-keys-mcp.log` (`ENV_KEYS_LOG`), JSON lines with
  key names and paths only. A copy that cannot be journaled is refused.
- **Errors are generic** for unexpected failures (`internal error (OSError)`), since an
  exception text could quote file content.

## What this does not do

It does not make the agent unable to read secrets by other means. The guarantee
"the agent never sees values" holds only while the deny rule on reading dotenv
files stays in place (for example a `Read(**/.env*)` deny plus a hook on `cat`).
Keep that rule; this server is the sanctioned path around it, not a replacement.

## Register it (Claude Code)

The `agent-tooling` plugin ships it: enabling the plugin loads the `env-keys`
server from its generated `.mcp.json`, with no `claude mcp add`. The tools then
appear as `mcp__plugin_agent-tooling_env-keys__scan`, `__compare` and `__copy`.

Outside the plugin, register it by hand:

```bash
claude mcp add env-keys -- python3 -I /absolute/path/to/skills/env-keys-mcp/scripts/env_keys_mcp.py
```

Pass `-e ENV_KEYS_ROOTS=/Users/me/code:/Users/me/lab` to change the roots. Runs
on the host (it must see the real files and `git`); the tests run in Docker.

## Tests

```bash
docker run --rm -v "$PWD":/w -w /w python:3.12 python -I -m unittest discover -s skills/env-keys-mcp/scripts -v
```
