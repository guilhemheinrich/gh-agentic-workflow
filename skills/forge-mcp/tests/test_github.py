import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from forge_contract import ForgeError, validate_tool_output as v  # noqa: E402
from providers.github import GitHubProvider  # noqa: E402

FX = HERE / "fixtures" / "github-real"
PULL = json.loads((FX / "pull.json").read_text())
CHECKS = (FX / "check-runs.json").read_text()
STATUS = (FX / "status.json").read_text()
KEY = "github:guilhemheinrich/gh-agentic-workflow"


def runner(routes, calls=None):
    def run(args):
        if calls is not None:
            calls.append(args)
        path = args[-1]
        for frag, resp in routes:
            if frag in path:
                return resp
        return 1, "", "gh: Not Found (HTTP 404)"
    return run


def routes(pull, checks=CHECKS, status=STATUS):
    return [("/check-runs", (0, checks, "")), ("/status", (0, status, "")), ("/pulls/", (0, json.dumps(pull), ""))]


class GitHubTest(unittest.TestCase):
    def test_merged_real_payload(self):
        out = {"ok": True, **GitHubProvider(runner(routes(PULL))).pr_status(KEY, 70)}
        self.assertEqual(v("forge_pr_status", out), [])
        self.assertEqual(out["pr"]["state"], "MERGED")
        self.assertEqual(out["pr"]["dest_branch"], "main")
        self.assertEqual(len(out["pr"]["merge_commit"]), 40)
        self.assertIsNone(out["conflict"])
        self.assertEqual(out["statuses"][0]["state"], "SUCCESSFUL")

    def test_open_pr_conflict_states(self):
        base = {**PULL, "state": "open", "merged": False, "merged_at": None, "merge_commit_sha": "x" * 40}
        cases = [({"mergeable": None, "mergeable_state": "unknown"}, None),
                 ({"mergeable": True, "mergeable_state": "clean"}, False),
                 ({"mergeable": False, "mergeable_state": "dirty"}, True)]
        for extra, want in cases:
            out = GitHubProvider(runner(routes({**base, **extra}))).pr_status(KEY, 70)
            self.assertEqual(out["conflict"], want, extra)
            self.assertEqual(out["pr"]["state"], "OPEN")
            self.assertIsNone(out["pr"]["merge_commit"])  # only meaningful once merged

    def test_closed_unmerged_is_declined(self):
        pr = {**PULL, "state": "closed", "merged": False, "merged_at": None}
        self.assertEqual(GitHubProvider(runner(routes(pr))).pr_status(KEY, 70)["pr"]["state"], "DECLINED")

    def test_ci_vocabulary(self):
        checks = json.dumps({"check_runs": [
            {"name": "a", "status": "completed", "conclusion": "success"},
            {"name": "b", "status": "completed", "conclusion": "skipped"},
            {"name": "c", "status": "completed", "conclusion": "cancelled"},
            {"name": "d", "status": "completed", "conclusion": "failure"},
            {"name": "e", "status": "in_progress", "conclusion": None}]})
        status = json.dumps({"statuses": [{"context": "ci/x", "state": "pending"}, {"context": "ci/y", "state": "error"}]})
        st = GitHubProvider(runner(routes(PULL, checks, status))).pr_status(KEY, 70)["statuses"]
        self.assertEqual([s["state"] for s in st],
                         ["SUCCESSFUL", "SUCCESSFUL", "STOPPED", "FAILED", "INPROGRESS", "INPROGRESS", "FAILED"])

    def test_pr_for_branch(self):
        calls = []
        listing = json.dumps([{**PULL, "state": "open", "merged": False, "merged_at": None}])
        p = GitHubProvider(runner([("/pulls?", (0, listing, ""))], calls))
        self.assertEqual(p.pr_for_branch(KEY, "feat/x")["number"], 70)
        self.assertIn("head=guilhemheinrich:feat%2Fx", calls[0][-1])
        self.assertIsNone(GitHubProvider(runner([("/pulls?", (0, "[]", ""))])).pr_for_branch(KEY, "none"))

    def test_errors(self):
        for rc, err, code in [(1, "gh: Not Found (HTTP 404)", "not_found"),
                              (1, "gh: Resource not accessible (HTTP 403)", "forbidden"),
                              (1, "gh: API rate limit exceeded (HTTP 403)", "rate_limited"),
                              (1, "gh: Bad credentials (HTTP 401)", "auth"),
                              (1, "To get started with GitHub CLI, please run: gh auth login", "auth"),
                              (1, "gh: Server Error (HTTP 502)", "transport"),
                              (127, "", "auth")]:
            with self.assertRaises(ForgeError) as cm:
                GitHubProvider(lambda a, rc=rc, err=err: (rc, "", err)).pr_status(KEY, 1)
            self.assertEqual(cm.exception.code, code, err)

    def test_bad_key_and_urls(self):
        p = GitHubProvider(runner([]))
        with self.assertRaises(ForgeError) as cm:
            p.pr_status("WS/REPO", 1)
        self.assertEqual(cm.exception.code, "bad_input")
        self.assertEqual(p.repo_from_url("git@github.com:o/r.git"), "github:o/r")
        self.assertEqual(p.repo_from_url("https://github.com/o/r"), "github:o/r")
        self.assertIsNone(p.repo_from_url("git@bitbucket.org:ws/r.git"))

    def test_credential_check(self):
        self.assertIsNone(GitHubProvider(runner([], None) if False else (lambda a: (0, "", ""))).check_credential())
        self.assertIn("gh auth login", GitHubProvider(lambda a: (1, "", "")).check_credential())


if __name__ == "__main__":
    unittest.main()
