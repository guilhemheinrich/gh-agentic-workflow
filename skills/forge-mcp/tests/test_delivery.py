"""forge_delivery on real throwaway git repos: levels, tags, per-repo override, clone discovery, fetch."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import forge_delivery as fd  # noqa: E402
from forge_contract import ForgeError  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]


def sh(cwd, *a):
    return subprocess.run([*GIT, "-C", str(cwd), *a], check=True, capture_output=True, text=True).stdout.strip()


def make_repo(base: Path, name: str, origin_url: str):
    """A clone with main, staging (one commit ahead) and a tag on main. Returns (clone, shas)."""
    d = base / name
    d.mkdir(parents=True)
    sh(d, "init", "-q", "-b", "main")
    sh(d, "commit", "-q", "--allow-empty", "-m", "base")
    a = sh(d, "rev-parse", "HEAD")                       # on main (and below staging)
    sh(d, "tag", "1.0")
    sh(d, "checkout", "-q", "-b", "staging")
    sh(d, "commit", "-q", "--allow-empty", "-m", "staging only")
    b = sh(d, "rev-parse", "HEAD")                       # only on staging
    sh(d, "checkout", "-q", "-b", "feature")
    sh(d, "commit", "-q", "--allow-empty", "-m", "feature only")
    c = sh(d, "rev-parse", "HEAD")                       # on no stage branch
    sh(d, "checkout", "-q", "main")
    sh(d, "commit", "-q", "--allow-empty", "-m", "main untagged")
    e = sh(d, "rev-parse", "HEAD")                       # on main, no tag after it
    sh(d, "remote", "add", "origin", origin_url)
    return d, {"tagged_main": a, "staging": b, "feature": c, "main_untagged": e}


MODEL = {"stages": [{"id": "staging", "branches": ["staging"]},
                    {"id": "prod", "branches": ["main"], "tag": "[0-9]*"}]}


def key_of(url):
    return url.split("example.test/")[1] if "example.test/" in url else None


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.clone, self.sha = make_repo(self.base / "lab", "hub", "https://example.test/ws/hub")
        self.other = {}
        self.prs = {1: ("MERGED", self.sha["tagged_main"]), 2: ("MERGED", self.sha["staging"]),
                    3: ("MERGED", self.sha["feature"]), 4: ("MERGED", self.sha["main_untagged"]),
                    5: ("OPEN", None), 6: ("DECLINED", None), 7: ("MERGED", None)}

    def tearDown(self):
        self.tmp.cleanup()

    def status(self, repo, n):
        if n == 404:
            raise ForgeError("not_found", "no such pull request")
        state, commit = self.prs[n]
        if repo in self.other:                      # repo-specific commits: shas differ between repos
            commit = self.other[repo].get(n, commit)
        return {"pr": {"state": state, "merge_commit": commit}}

    def run_(self, prs, model=MODEL, **kw):
        args = {"prs": [{"repo": r, "id": i} for r, i in prs], "model": model, "fetch": False, **kw}
        return fd.compute(args, self.status, [self.base / "lab"], key_of)

    def test_levels(self):
        out = self.run_([("ws/hub", n) for n in (1, 2, 3, 4, 5, 6, 7, 404)])
        lv = {p["id"]: p["level"] for p in out["prs"]}
        # tagged on main = prod (and not only staging); on staging only = staging
        self.assertEqual(lv[1], "prod")
        self.assertEqual(lv[2], "staging")
        self.assertEqual(lv[3], "merged")      # merged outside every stage branch
        self.assertEqual(lv[4], "merged")      # on main but no tag contains it: not prod
        self.assertEqual(lv[5], "open")
        self.assertIsNone(lv[6])
        self.assertEqual(lv[7], "merged")
        self.assertIsNone(lv[404])
        self.assertEqual({p["id"]: p["state"] for p in out["prs"]}[404], "UNKNOWN")
        self.assertTrue(out["clones"]["ws/hub"]["found"])

    def test_per_repo_override_and_no_clone(self):
        model = dict(MODEL, repos={"hub": {"prod": {"branches": ["main"], "tag": None}}})
        out = self.run_([("ws/hub", 4), ("ws/missing", 1)], model)
        by = {(p["repo"], p["id"]): p for p in out["prs"]}
        self.assertEqual(by[("ws/hub", 4)]["level"], "prod")          # override drops the tag rule
        self.assertIsNone(by[("ws/missing", 1)]["level"])
        self.assertEqual(by[("ws/missing", 1)]["note"], "no local clone")
        self.assertFalse(out["clones"]["ws/missing"]["found"])

    def test_two_repos_in_one_call(self):
        _, api = make_repo(self.base / "lab" / "deep", "api", "https://example.test/ws/api")
        self.other["ws/api"] = {2: api["staging"]}
        out = self.run_([("ws/hub", 2), ("ws/api", 2)])
        self.assertEqual([p["level"] for p in out["prs"]], ["staging", "staging"])

    def test_worktrees_are_skipped_and_origin_ref_wins(self):
        sh(self.clone, "worktree", "add", "-q", str(self.base / "lab" / "wt"), "feature")
        self.assertEqual(list(fd.scan_clones([self.base / "lab"], key_of)), ["ws/hub"])
        # a stale local `staging` must not hide what origin/staging says: fake a remote ref
        sh(self.clone, "update-ref", "refs/remotes/origin/staging", self.sha["feature"])
        sh(self.clone, "branch", "-f", "staging", self.sha["tagged_main"])
        out = self.run_([("ws/hub", 3)])
        self.assertEqual(out["prs"][0]["level"], "staging")

    def test_fetch_failure_is_reported_not_raised(self):
        out = self.run_([("ws/hub", 2)], fetch=True)           # origin is not reachable
        info = out["clones"]["ws/hub"]
        self.assertFalse(info["fetched"])
        self.assertIn("fetch_error", info)
        self.assertEqual(out["prs"][0]["level"], "staging")

    def test_bad_input(self):
        for args in ({"prs": [], "model": MODEL}, {"prs": [{"repo": "a/b", "id": "1"}], "model": MODEL},
                     {"prs": [{"repo": "a/b", "id": 1}], "model": {"stages": []}},
                     {"prs": [{"repo": "a/b", "id": 1}], "model": {"stages": [{"id": "x", "branches": ["--all"]}]}}):
            with self.assertRaises(ForgeError) as cm:
                fd.compute(args, self.status, [], key_of)
            self.assertEqual(cm.exception.code, "bad_input")


if __name__ == "__main__":
    unittest.main()
