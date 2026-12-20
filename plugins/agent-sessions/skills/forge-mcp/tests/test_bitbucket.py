import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from forge_contract import ForgeError, validate_tool_output as v  # noqa: E402
from providers.bitbucket import BitbucketProvider  # noqa: E402

FX = HERE / "fixtures" / "bitbucket-real"
PR = (FX / "pullrequest.json").read_text()
ST = (FX / "statuses.json").read_text()
KEY = "ws/repo"


def fake(routes, calls=None):
    def transport(url):
        if calls is not None:
            calls.append(url)
        for frag, resp in routes:
            if frag in url:
                return resp(url) if callable(resp) else resp
        return 404, "", None
    return transport


class BitbucketTest(unittest.TestCase):
    def test_pr_status_real_payload(self):
        p = BitbucketProvider(transport=fake([("/statuses", (200, ST, None)), ("/pullrequests/18", (200, PR, None))]))
        out = {"ok": True, **p.pr_status(KEY, 18)}
        self.assertEqual(v("forge_pr_status", out), [])
        self.assertEqual(out["pr"]["state"], "MERGED")
        self.assertEqual(out["pr"]["dest_branch"], "staging")
        self.assertEqual(out["pr"]["merge_commit"], "ea36cb33fa54")
        self.assertEqual(out["statuses"][0]["state"], "SUCCESSFUL")
        self.assertIsNone(out["conflict"])  # merged: no live conflict, no diffstat call

    def test_open_pr_asks_diffstat(self):
        open_pr = json.dumps({**json.loads(PR), "state": "OPEN", "merge_commit": None})
        diff = json.dumps({"values": [{"status": "merge conflict"}]})
        calls = []
        p = BitbucketProvider(transport=fake([("/diffstat", (200, diff, None)), ("/statuses", (200, ST, None)),
                                              ("/pullrequests/18", (200, open_pr, None))], calls))
        out = p.pr_status(KEY, 18)
        self.assertTrue(out["conflict"])
        self.assertIsNone(out["pr"]["merge_commit"])
        self.assertTrue(any("/diffstat" in c for c in calls))

    def test_pr_for_branch(self):
        listing = json.dumps({"values": [json.loads(PR)]})
        calls = []
        p = BitbucketProvider(transport=fake([("/pullrequests?q=", (200, listing, None))], calls))
        pr = p.pr_for_branch(KEY, 'feat/"x"')
        self.assertEqual(pr["number"], 18)
        self.assertIn("%22", calls[0])  # quotes are encoded in the query
        p2 = BitbucketProvider(transport=fake([("/pullrequests?q=", (200, '{"values": []}', None))]))
        self.assertIsNone(p2.pr_for_branch(KEY, "none"))

    def test_http_codes(self):
        for http, code in [(401, "auth"), (403, "forbidden"), (404, "not_found"), (500, "transport"), (0, "transport")]:
            p = BitbucketProvider(transport=fake([("", (http, "", None))]))
            with self.assertRaises(ForgeError) as cm:
                p.pr_status(KEY, 1)
            self.assertEqual(cm.exception.code, code, http)

    def test_429_retries_once(self):
        seq = [(429, "", 7), (200, PR, None)]
        slept = []
        p = BitbucketProvider(transport=lambda url: seq.pop(0) if seq else (200, ST, None), sleep=slept.append)
        p._get("repositories/a/b/pullrequests/1")
        self.assertEqual(slept, [7])
        p2 = BitbucketProvider(transport=fake([("", (429, "", 1))]), sleep=lambda s: None)
        with self.assertRaises(ForgeError) as cm:
            p2._get("x")
        self.assertEqual(cm.exception.code, "rate_limited")

    def test_no_credential_never_calls_network(self):
        p = BitbucketProvider(cred_path=Path("/nonexistent/none"))
        p._cred = None
        with self.assertRaises(ForgeError) as cm:
            p.pr_status(KEY, 1)
        self.assertEqual(cm.exception.code, "auth")
        self.assertIn("BB_EMAIL", p.check_credential())

    def test_bad_key_and_urls(self):
        p = BitbucketProvider(transport=fake([]))
        with self.assertRaises(ForgeError) as cm:
            p.pr_status("github:o/r", 1)
        self.assertEqual(cm.exception.code, "bad_input")
        self.assertEqual(p.repo_from_url("git@bitbucket.org:ws/repo.git"), "ws/repo")
        self.assertEqual(p.repo_from_url("https://bitbucket.org/ws/repo"), "ws/repo")
        self.assertIsNone(p.repo_from_url("git@github.com:o/r.git"))


if __name__ == "__main__":
    unittest.main()
