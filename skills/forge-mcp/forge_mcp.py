#!/usr/bin/env python3
"""forge_mcp - local, read-only MCP server over code forges (stdio, standard library only).

One neutral vocabulary for Bitbucket Cloud and GitHub (GitLab reserved): see
references/contract.md. Artifacts reach it as `host:forge` once it is registered in
claude_desktop_config.json; agents reach it as a normal stdio MCP server.

Every tool answers one JSON object: {"ok": true, ...} or {"ok": false, "error": {code, message}}.
Forge failures are data, not protocol errors, so a page can render them.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

# `python3 -I` (what the app config uses) does not put the script directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from forge_contract import ForgeError, provider_of  # noqa: E402

PROTOCOL = "2024-11-05"
SERVER = {"name": "forge", "version": "0.1.0"}

_PROVIDERS: dict = {}


def provider(host: str):
    if host not in _PROVIDERS:
        if host == "bitbucket":
            from providers.bitbucket import BitbucketProvider as P
        elif host == "github":
            from providers.github import GitHubProvider as P
        else:
            raise ForgeError("unsupported_host", f"no provider for host {host!r} yet")
        _PROVIDERS[host] = P()
    return _PROVIDERS[host]


def _need(a: dict, *keys: str) -> None:
    for k in keys:
        if a.get(k) in (None, ""):
            raise ForgeError("bad_input", f"missing: {k}")


def _abs_path(a: dict) -> str:
    _need(a, "repo_path")
    if not str(a["repo_path"]).startswith("/"):
        raise ForgeError("bad_input", "repo_path must be absolute (the server runs with cwd /)")
    return a["repo_path"]


def _git(args: "list[str]") -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        raise ForgeError("transport", f"git failed: {type(e).__name__}") from None


def t_repo_from_remote(a: dict) -> dict:
    path = _abs_path(a)
    p = _git(["-C", path, "remote", "get-url", a.get("remote") or "origin"])
    if p.returncode != 0:
        raise ForgeError("not_found", "no such remote in that clone")
    url = p.stdout.strip()
    for host in ("bitbucket", "github"):
        key = provider(host).repo_from_url(url)
        if key:
            return {"repo": key}
    raise ForgeError("unsupported_host", "remote is not a Bitbucket or GitHub URL")


def t_pr_for_branch(a: dict) -> dict:
    _need(a, "repo", "branch")
    return {"pr": provider(provider_of(a["repo"])).pr_for_branch(a["repo"], a["branch"])}


def t_pr_status(a: dict) -> dict:
    _need(a, "repo", "pr")
    try:
        number = int(a["pr"])
    except (TypeError, ValueError):
        raise ForgeError("bad_input", "pr must be a number") from None
    return provider(provider_of(a["repo"])).pr_status(a["repo"], number)


def t_is_ancestor(a: dict) -> dict:
    path = _abs_path(a)
    _need(a, "commit", "ref")
    for k in ("commit", "ref"):
        if str(a[k]).startswith("-"):
            raise ForgeError("bad_input", f"{k} must not start with '-'")
    p = _git(["-C", path, "merge-base", "--is-ancestor", a["commit"], a["ref"]])
    if p.returncode not in (0, 1):
        raise ForgeError("not_found", "git could not resolve the commit or the ref in that clone")
    return {"ancestor": p.returncode == 0, "commit": a["commit"], "ref": a["ref"]}


def _key_of_url(url: str) -> "str | None":
    for host in ("bitbucket", "github"):
        key = provider(host).repo_from_url(url)
        if key:
            return key
    return None


def _status(repo: str, number: int) -> dict:
    return provider(provider_of(repo)).pr_status(repo, number)


def t_delivery(a: dict) -> dict:
    import forge_delivery
    return forge_delivery.compute(a, _status, forge_delivery.default_roots(), _key_of_url)


def _s(d: str) -> dict:
    return {"type": "string", "description": d}


TOOLS = {
    "forge_repo_from_remote": (
        "Repo key (WS/REPO or github:OWNER/REPO) of the origin remote of a local clone.",
        {"repo_path": _s("absolute path of a git clone"), "remote": _s("remote name, default origin")},
        ["repo_path"], t_repo_from_remote),
    "forge_pr_for_branch": (
        "The open pull request whose source branch is `branch`, or null.",
        {"repo": _s("repo key"), "branch": _s("source branch name")}, ["repo", "branch"], t_pr_for_branch),
    "forge_pr_status": (
        "State, head, merge commit, CI statuses and conflict flag of one pull request.",
        {"repo": _s("repo key"), "pr": {"type": "integer"}}, ["repo", "pr"], t_pr_status),
    "forge_is_ancestor": (
        "Is `commit` an ancestor of `ref` in the local clone at `repo_path` (git merge-base --is-ancestor)?",
        {"repo_path": _s("absolute path of a git clone"), "commit": _s("sha (short or full)"),
         "ref": _s("branch, tag or sha")}, ["repo_path", "commit", "ref"], t_is_ancestor),
    "forge_delivery": (
        "Delivery level of several pull requests at once (open, merged, or the highest stage of `model` whose "
        "branches/tag contain the merge commit), resolved on the local clones matching each repo key. One call per click.",
        {"prs": {"type": "array", "items": {"type": "object"}, "description": "[{repo: forge key, id: number}]"},
         "model": {"type": "object", "description": "delivery model: stages [{id, branches, tag?}], repos overrides"},
         "fetch": {"type": "boolean", "description": "fetch stale clones first (default true)"}},
        ["prs", "model"], t_delivery),
}


def call_tool(name: str, args: dict) -> dict:
    if name not in TOOLS:
        return {"ok": False, "error": {"code": "bad_input", "message": f"unknown tool {name!r}"}}
    try:
        return {"ok": True, **TOOLS[name][3](args)}
    except ForgeError as e:
        return {"ok": False, "error": {"code": e.code, "message": e.message}}
    except Exception as e:  # never leak a traceback (it could carry a URL or header) or crash the loop
        return {"ok": False, "error": {"code": "transport", "message": f"internal error: {type(e).__name__}"}}


def handle(msg: dict):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        return {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}}, "serverInfo": SERVER}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d,
                           "inputSchema": {"type": "object", "properties": props, "required": req}}
                          for n, (d, props, req, _) in TOOLS.items()]}
    if method == "tools/call":
        p = msg.get("params") or {}
        out = call_tool(str(p.get("name")), p.get("arguments") or {})
        return {"content": [{"type": "text", "text": json.dumps(out)}], "isError": False}
    if mid is None:
        return None
    raise LookupError(method)


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        try:
            result = handle(msg)
            reply = None if result is None or msg.get("id") is None else {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        except LookupError:
            reply = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": "method not found"}}
        if reply:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
