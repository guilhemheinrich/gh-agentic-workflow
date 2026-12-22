# Forge MCP: neutral tool contract (v0)

One local MCP server (`forge`), stdio, stdlib Python, reached by artifacts as
`host:forge`. It answers the same questions whatever the Git host, so a caller
(the Linear project artifact, later `pr-watch`) never names a host.

Additive: nothing in `skills/pr-watch` changes until the proofs of the first
milestone pass. The provider functions below extend, and reuse the vocabulary
of, `skills/pr-watch/references/provider-contract.md`.

## 1. Repo key (same as pr-watch)

| Host | Key |
|---|---|
| Bitbucket Cloud | `WS/REPO` |
| GitHub | `github:OWNER/REPO` |
| GitLab (reserved, not built) | `gitlab:GROUP/REPO` |

## 2. Tools

Every tool returns one JSON object: `{"ok": true, ...}` or
`{"ok": false, "error": {"code": "...", "message": "..."}}`. Error codes:
`auth` (credential rejected), `not_found`, `forbidden`, `rate_limited`,
`unsupported_host`, `bad_input`, `transport`. A tool never raises and never
prints a credential.

| Tool | Input | Output (`ok: true`) |
|---|---|---|
| `forge_repo_from_remote` | `repo_path` (absolute) | `repo` (key) |
| `forge_pr_for_branch` | `repo` (key), `branch` | `pr`: `{number, state, title, url}` or `null` when no open PR |
| `forge_pr_status` | `repo` (key), `pr` (number) | `pr` (below), `statuses[]`, `conflict` |
| `forge_is_ancestor` | `repo_path` (absolute), `commit`, `ref` | `ancestor` (bool), `commit`, `ref` |
| `forge_delivery` | `prs` (`[{repo, id}]`, 1 to 300), `model` (`{stages: [{id, branches, tag?}], repos?}`), `fetch` (default true) | `prs` (`[{repo, id, state, level, commit?, note?}]`), `clones` (`{key: {found, age_s?, fetched?}}`), `at` |

`pr`: `{number, state, head, dest_branch, merge_commit, title, url}` with
`state` in `OPEN | MERGED | DECLINED | SUPERSEDED` and `merge_commit` a sha or
`null`. `statuses[]`: `{name, state, url}` with `state` in
`SUCCESSFUL | FAILED | STOPPED | INPROGRESS`, the CI of the head commit.
`conflict`: bool, `null` while the host cannot say yet.

On Windows `repo_path` may be `D:\code\x`, `D:/code/x` or the MSYS form `/d/code/x` (rewritten to `D:/code/x`).
`forge_is_ancestor` is local git (`git -C repo_path merge-base --is-ancestor`)
and needs no provider: it is what turns "PR merged" into "commit reached
staging/prod" for a clone the user already has.

`forge_delivery` exists because a caller may run only one host tool call per click. `level` is `null`
(unknown here), `open`, `merged`, or a stage id of `model`; clones are found from the repo key (no path in
the input), `origin/<branch>` is tested after a bounded fetch of stale clones. See SKILL.md.

## 3. Provider interface (server side)

A provider is a Python class registered per host prefix. The server resolves
the key, then calls:

| Method | Returns |
|---|---|
| `repo_from_url(url)` | key or `None` |
| `check_credential()` | `None`, or a one-line fix string |
| `pr_for_branch(path, branch)` | `{number, state, title, url}` or `None` |
| `pr_status(path, number)` | `{pr, statuses, conflict}` |

Providers raise `ForgeError(code, message)`; the server turns it into the error
object above. HTTP mapping, shared with pr-watch: 401 `auth`, 404 `not_found`,
403 `forbidden`, 429 `rate_limited` (after one `Retry-After` wait), else
`transport`.

## 4. Rules

- **Read only.** No tool writes to a forge.
- **Credentials never in argv or output.** Bitbucket: `~/.config/modelo-workspace/bitbucket`
  (`BB_EMAIL`, `BB_TOKEN`) through a curl config on stdin. GitHub: `gh`.
- **Absolute paths.** The app launches the server with cwd `/`.
- **No comment bodies** (third-party text), same rule as pr-watch.
- **Calls are click-driven.** Measured on the probe: the app only runs a host
  tool call shortly after a user gesture, so callers refresh on interaction,
  never by polling, and show the age of the data.
- Bitbucket from the LAT office network: REST over 443 only; never SSH.

## 5. Contract test

`skills/forge-mcp/tests/test_contract.py` checks any provider (the fake one
today, the real ones through recorded payloads) against section 2 with
`validate_tool_output(tool, output)` from `forge_contract.py`.
