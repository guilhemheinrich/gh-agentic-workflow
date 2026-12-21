#!/usr/bin/env python3
"""check.py - verify the forge-probe MCP server the way the Claude app would start it, no restart needed.

Reads the `forge-probe` entry of claude_desktop_config.json, spawns that exact command with the
minimal PATH a GUI app gets, then runs the MCP handshake and the three probe tools over stdio.

What it proves: the config entry is valid, the command resolves, the server answers, and
`git merge-base --is-ancestor` works on the repo you pass.
What it cannot prove: that the app launches it and that an artifact reaches it (needs an app restart).

Usage: python3 -I check.py [REPO_PATH ...]
"""
import json
import os
import subprocess
import sys
import time

CONFIG = os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json")
GUI_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"  # what a Finder-launched app inherits


def rpc(proc, mid, method, params=None):
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}) + "\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


def call(proc, mid, name, args):
    r = rpc(proc, mid, "tools/call", {"name": name, "arguments": args})["result"]
    return r["isError"], json.loads(r["content"][0]["text"]) if not r["isError"] else r["content"][0]["text"]


def main(repos):
    entry = json.load(open(CONFIG))["mcpServers"].get("forge-probe")
    if not entry:
        sys.exit("FAIL: no forge-probe entry in " + CONFIG)
    cmd = [entry["command"]] + entry.get("args", [])
    print("command:", " ".join(cmd))
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, env={"PATH": GUI_PATH, "HOME": os.environ["HOME"]})
    ok = True
    try:
        init = rpc(proc, 1, "initialize")["result"]["serverInfo"]
        print("OK  initialize:", init)
        names = [t["name"] for t in rpc(proc, 2, "tools/list")["result"]["tools"]]
        print("OK  tools:", names)
        err, out = call(proc, 3, "probe_ping", {"message": "check"})
        print("OK  ping:" if not err else "FAIL ping:", out)
        t = time.time()
        err, out = call(proc, 4, "probe_slow", {"seconds": 1})
        print("OK  slow 1s: %.1fs" % (time.time() - t) if not err else "FAIL slow: %s" % out)
        for i, repo in enumerate(repos):
            err, out = call(proc, 10 + i, "probe_is_ancestor", {"repo_path": repo, "commit": "HEAD", "ref": "HEAD"})
            ok &= not err
            print(("OK  " if not err else "FAIL ") + "is_ancestor " + repo + ":", out)
    except (OSError, ValueError, KeyError) as e:
        ok = False
        err_text = proc.stderr.read()[:300] if proc.stderr and proc.poll() is not None else ""
        print("FAIL:", e, "| stderr:", err_text)
    finally:
        proc.terminate()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
