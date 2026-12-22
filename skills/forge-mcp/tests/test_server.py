"""Black-box test of the stdio server: spawn it the way the app does (python3 -I, cwd /)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from forge_contract import validate_tool_output as v  # noqa: E402


def session(calls):
    msgs = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}]
    for i, (name, args) in enumerate(calls, start=2):
        msgs.append({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}})
    p = subprocess.run([sys.executable, "-I", str(ROOT / "forge_mcp.py")], input="\n".join(map(json.dumps, msgs)) + "\n",
                       capture_output=True, text=True, cwd="/", timeout=60)
    replies = [json.loads(line) for line in p.stdout.splitlines()]
    return {r["id"]: r["result"] for r in replies}


def payload(res):
    return json.loads(res["content"][0]["text"])


class ServerTest(unittest.TestCase):
    def test_handshake_and_tools(self):
        r = session([])
        self.assertEqual(r[0]["serverInfo"]["name"], "forge")
        self.assertEqual(sorted(t["name"] for t in r[1]["tools"]),
                         ["forge_delivery", "forge_is_ancestor", "forge_pr_for_branch", "forge_pr_status", "forge_repo_from_remote"])

    def test_local_git_tools_and_errors(self):
        with tempfile.TemporaryDirectory() as d:
            sh = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)  # noqa: E731
            sh("init", "-q", "-b", "main")
            sh("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
            sh("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "two")
            sh("remote", "add", "origin", "git@bitbucket.org:ws/repo.git")
            first = subprocess.run(["git", "-C", d, "rev-parse", "HEAD~1"], capture_output=True, text=True).stdout.strip()
            r = session([
                ("forge_is_ancestor", {"repo_path": d, "commit": first, "ref": "main"}),
                ("forge_is_ancestor", {"repo_path": d, "commit": "main", "ref": first}),
                ("forge_is_ancestor", {"repo_path": d, "commit": "nope", "ref": "main"}),
                ("forge_is_ancestor", {"repo_path": "relative", "commit": "a", "ref": "b"}),
                ("forge_is_ancestor", {"repo_path": d, "commit": "--all", "ref": "main"}),
                ("forge_repo_from_remote", {"repo_path": d}),
                ("forge_pr_status", {"repo": "gitlab:g/r", "pr": 1}),
                ("forge_pr_status", {"repo": "ws/repo", "pr": "x"}),
                ("nope", {}),
            ])
        out = {i: payload(r[i]) for i in range(2, 11)}
        self.assertTrue(out[2]["ancestor"])
        self.assertFalse(out[3]["ancestor"])
        self.assertEqual(out[4]["error"]["code"], "not_found")
        self.assertEqual(out[5]["error"]["code"], "bad_input")
        self.assertEqual(out[6]["error"]["code"], "bad_input")
        self.assertEqual(out[7]["repo"], "ws/repo")
        self.assertEqual(out[8]["error"]["code"], "unsupported_host")
        self.assertEqual(out[9]["error"]["code"], "bad_input")
        self.assertEqual(out[10]["error"]["code"], "bad_input")
        for tool, i in [("forge_is_ancestor", 2), ("forge_is_ancestor", 4), ("forge_repo_from_remote", 7),
                        ("forge_pr_status", 8)]:
            self.assertEqual(v(tool, out[i]), [], (tool, out[i]))
        self.assertFalse(any(r[i]["isError"] for i in range(2, 11)))  # forge failures are data


    def test_delivery_tool_validates_input_and_reports_failures_as_data(self):
        r = session([("forge_delivery", {"prs": [], "model": {}}),
                     ("forge_delivery", {"prs": [{"repo": "gitlab:g/r", "id": 1}],
                                         "model": {"stages": [{"id": "s", "branches": ["main"]}]}, "fetch": False})])
        bad, unknown_host = payload(r[2]), payload(r[3])
        self.assertEqual(bad["error"]["code"], "bad_input")
        self.assertTrue(unknown_host["ok"])                       # a PR it cannot read is data, not a crash
        self.assertIsNone(unknown_host["prs"][0]["level"])
        self.assertEqual(v("forge_delivery", unknown_host), [])


if __name__ == "__main__":
    unittest.main()
