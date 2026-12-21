#!/usr/bin/env python3
"""forge_probe_mcp - transport probe for the future local `forge` MCP (stdio, standard library only).

Goal: prove that an artifact page can reach a local MCP server through `host:forge-probe`
(claude_desktop_config.json, stdio) before building the real provider layer.

Tools:
  probe_ping          echo + server facts (pid, cwd, time): proves the round trip.
  probe_slow          sleeps N seconds (max 20): proves long calls and watchTool polling.
  probe_is_ancestor   `git merge-base --is-ancestor`: the call the remote Bitbucket MCP lacks.
"""
import json
import os
import subprocess
import sys
import time

PROTOCOL = "2024-11-05"
SERVER = {"name": "forge-probe", "version": "0.1.0"}


def _ping(a):
    return {"ok": True, "echo": a.get("message", ""), "ts": time.time(), "pid": os.getpid(),
            "cwd": os.getcwd(), "transport": "stdio", "python": sys.version.split()[0]}


def _slow(a):
    s = max(0, min(float(a.get("seconds", 1)), 20))
    time.sleep(s)
    return {"ok": True, "slept": s, "ts": time.time()}


def _is_ancestor(a):
    for k in ("repo_path", "commit", "ref"):
        if not a.get(k):
            raise ValueError("missing: " + k)
    p = subprocess.run(["git", "-C", a["repo_path"], "merge-base", "--is-ancestor", a["commit"], a["ref"]],
                       capture_output=True, text=True, timeout=30)
    if p.returncode not in (0, 1):
        raise ValueError(p.stderr.strip() or "git failed")
    return {"ok": True, "ancestor": p.returncode == 0, "commit": a["commit"], "ref": a["ref"]}


def _s(d):
    return {"type": "string", "description": d}


TOOLS = {
    "probe_ping": ("Round-trip check: echoes `message` with server facts.", {"message": _s("any text")}, [], _ping),
    "probe_slow": ("Sleeps `seconds` (max 20) then answers.", {"seconds": {"type": "number"}}, [], _slow),
    "probe_is_ancestor": ("Is `commit` an ancestor of `ref` in the local clone at `repo_path`?",
                          {"repo_path": _s("absolute path of a git clone"), "commit": _s("sha"), "ref": _s("branch or sha")},
                          ["repo_path", "commit", "ref"], _is_ancestor),
}


def handle(msg):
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
        name = p.get("name")
        if name not in TOOLS:
            return {"content": [{"type": "text", "text": "error: unknown tool %r" % name}], "isError": True}
        try:
            out = TOOLS[name][3](p.get("arguments") or {})
        except (ValueError, OSError, subprocess.SubprocessError) as e:
            return {"content": [{"type": "text", "text": "error: %s" % e}], "isError": True}
        return {"content": [{"type": "text", "text": json.dumps(out)}], "isError": False}
    if mid is None:
        return None
    raise LookupError(method)


def main():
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
