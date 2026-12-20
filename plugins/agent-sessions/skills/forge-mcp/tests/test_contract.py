import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forge_contract import FakeProvider, ForgeError, provider_of, validate_tool_output as v  # noqa: E402


def wrap(call):
    try:
        return {"ok": True, **call()}
    except ForgeError as e:
        return {"ok": False, "error": {"code": e.code, "message": e.message}}


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.p = FakeProvider()

    def test_repo_keys(self):
        self.assertEqual(provider_of("WS/REPO"), "bitbucket")
        self.assertEqual(provider_of("github:o/r"), "github")
        self.assertEqual(provider_of("gitlab:g/r"), "gitlab")
        with self.assertRaises(ForgeError):
            provider_of("nonsense")

    def test_pr_for_branch(self):
        out = wrap(lambda: {"pr": self.p.pr_for_branch("/x", "feat")})
        self.assertEqual(v("forge_pr_for_branch", out), [])
        out = wrap(lambda: {"pr": self.p.pr_for_branch("/x", "no-pr")})
        self.assertEqual(v("forge_pr_for_branch", out), [])
        self.assertIsNone(out["pr"])

    def test_pr_status(self):
        out = wrap(lambda: self.p.pr_status("/x", 42))
        self.assertEqual(v("forge_pr_status", out), [])

    def test_error_shape(self):
        out = wrap(lambda: self.p.pr_status("/x", 404))
        self.assertFalse(out["ok"])
        self.assertEqual(v("forge_pr_status", out), [])

    def test_violations_are_caught(self):
        bad = {"ok": True, "pr": {"number": 1, "state": "WEIRD"}, "statuses": [{"name": "b", "state": "green"}]}
        errs = v("forge_pr_status", bad)
        self.assertTrue(any("state" in e for e in errs))
        self.assertTrue(any("missing key" in e for e in errs))
        self.assertEqual(len(v("forge_pr_status", {"ok": False, "error": {"code": "boom", "message": "x"}})), 1)


if __name__ == "__main__":
    unittest.main()
