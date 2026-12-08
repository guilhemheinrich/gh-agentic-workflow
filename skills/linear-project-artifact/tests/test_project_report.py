"""Offline tests of project_report.py on the milestone fixture of linear-atlas."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURE = SKILL.parent / "linear-atlas" / "tests" / "fixtures" / "linear-deps-milestones.json"
sys.path.insert(0, str(SKILL / "scripts"))

import delivery  # noqa: E402
import project_report  # noqa: E402

NARRATIVE = {
    "status": "at_risk",
    "headline": "Staging is moving, production waits.",
    "summary": ["One paragraph."],
    "blockers": [{"id": "MS-2", "why": "holds MS-5", "next": "finish it"}],
    "risks": [{"text": "no id is fine"}],
    "next": ["Finish MS-2."],
}


class ProjectReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        project_report.main(["collect", "--from-json", str(FIXTURE), "--out", str(self.out)])
        self.report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_progress_and_blockers(self):
        self.assertEqual(self.report["totals"]["total"], 9)
        self.assertEqual(self.report["by_milestone"]["Staging"]["progress_pct"], 25)
        self.assertEqual([b["id"] for b in self.report["open_blockers"]], ["MS-3", "MS-2"])
        self.assertIn("Sans jalon", self.report["milestones"])

    def test_duplicate_counts_as_closed(self):
        export = {"project": {"name": "p", "milestones": []}, "cycles": [], "no_dependency": [], "nodes": [
            {"identifier": "A-1", "title": "t", "url": "u", "external": False, "state": "duplicate",
             "milestone": None, "blocked_by": [], "blocks": []},
            {"identifier": "A-2", "title": "t", "url": "u", "external": False, "state": "completed",
             "milestone": None, "blocked_by": [], "blocks": []}]}
        totals = project_report.compute(export)["totals"]
        self.assertEqual((totals["open"], totals["progress_pct"]), (0, 100))

    def test_build_writes_a_full_page_without_graph(self):
        narrative = dict(NARRATIVE, milestones={"Staging": "In progress."})
        (self.out / "narrative.json").write_text(json.dumps(narrative), encoding="utf-8")
        self.assertEqual(project_report.main(["build", "--out", str(self.out)]), 0)
        html = (self.out / "report.html").read_text(encoding="utf-8")
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn("<title>Staging then production (made up)</title>", html)
        self.assertNotIn("__PAYLOAD__", html)
        self.assertNotIn("<svg xmlns", html)  # no dependency graph (the page draws its own activity chart)
        self.assertNotIn("__LINEAR_SERVER__", html)
        self.assertIn("SERVER = 'Linear'", html)  # live layer targets the connector by name

    def test_labels_skip_the_type_group(self):
        labels = [{"name": "Proof", "group": "Type"}, {"name": "modelo-hub", "group": "repo"}, {"name": "urgent"}]
        self.assertEqual(project_report.filter_labels(labels), ["repo/modelo-hub", "urgent"])

    def test_build_refuses_unknown_ticket_and_status(self):
        bad = dict(NARRATIVE, status="fine", blockers=[{"id": "ZZ-9", "why": "x"}], milestones={"Nope": "x"})
        (self.out / "narrative.json").write_text(json.dumps(bad), encoding="utf-8")
        self.assertEqual(project_report.main(["build", "--out", str(self.out)]), 1)
        self.assertFalse((self.out / "report.html").exists())


class FakeBitbucket:
    """PR 1 merged into develop only, PR 2 in staging, PR 3 in main (so staging too), PR 4 open, PR 5 declined."""
    PRS = {1: ("MERGED", "aaa111aaa111"), 2: ("MERGED", "bbb222bbb222"), 3: ("MERGED", "ccc333ccc333"),
           4: ("OPEN", None), 5: ("DECLINED", None)}
    IN = {"staging": {"bbb222bbb222", "ccc333ccc333"}, "main": {"ccc333ccc333"},
          "develop": {"aaa111aaa111", "bbb222bbb222", "ccc333ccc333"},
          "TAG-v2": {"ccc333ccc333"}}                       # commits contained in the latest v* tag
    TAGS = {"v*": "TAG-v2"}

    def latest_tag(self, ws, repo, pattern):
        return self.TAGS.get(pattern)

    def pull_request(self, ws, repo, number):
        state, commit = self.PRS[number]
        return {"state": state, "destination": {"branch": {"name": "develop"}}, "merge_commit": {"hash": commit} if commit else None}

    def contains(self, ws, repo, commit, branch):
        return commit in self.IN.get(branch, ())


def pr(n):
    return "https://bitbucket.org/ws/repo/pull-requests/%d" % n


class DeliveryTest(unittest.TestCase):
    def levels(self, numbers):
        return delivery.ticket_delivery([pr(n) for n in numbers], FakeBitbucket(), self.model())

    @staticmethod
    def model():
        return delivery.normalize_model(project_report.parse_envs(["staging=staging", "prod=main"]))

    def test_level_follows_the_branches_that_contain_the_merge_commit(self):
        self.assertEqual(self.levels([1])["level"], "merged")
        self.assertEqual(self.levels([2])["level"], "staging")
        self.assertEqual(self.levels([3])["level"], "prod")
        self.assertEqual(self.levels([4])["level"], "open")
        self.assertEqual(self.levels([])["level"], "none")

    def test_declined_pr_is_ignored_and_lowest_pr_wins(self):
        self.assertEqual(self.levels([5])["level"], "none")
        both = self.levels([3, 2, 5])
        self.assertEqual((both["level"], both["partial"]), ("staging", True))

    def test_pr_url_parsing_and_env_mapping(self):
        self.assertEqual(delivery.parse_pr_url(pr(12) + "/diff"), ("ws", "repo", 12))
        self.assertIsNone(delivery.parse_pr_url("https://github.com/a/b/pull/1"))
        stages = project_report.parse_envs(["staging=stg", "prod=release"])["stages"]
        self.assertEqual([(s["id"], s["branches"]) for s in stages], [("staging", ["stg"]), ("prod", ["release"])])

    def test_single_branch_model_only_asks_merged_into_main(self):
        model = delivery.default_model()
        one = lambda n: delivery.ticket_delivery([pr(n)], FakeBitbucket(), model)["level"]
        self.assertEqual([one(1), one(2), one(3), one(4)], ["merged", "merged", "main", "open"])

    def test_develop_main_and_prod_tag_model(self):
        model = delivery.normalize_model({"stages": [
            {"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
            {"id": "prod", "label": "En prod", "branches": ["main"], "tag": "v*"}]})
        one = lambda n: delivery.ticket_delivery([pr(n)], FakeBitbucket(), model)["level"]
        self.assertEqual([one(1), one(2), one(3)], ["staging", "staging", "prod"])   # PR 3 is on main AND under the v* tag
        no_tag = FakeBitbucket()
        no_tag.TAGS = {}
        self.assertEqual(delivery.ticket_delivery([pr(3)], no_tag, model)["level"], "staging")  # on main, never tagged

    def test_env_flags_take_free_names_branches_and_tags(self):
        model = delivery.normalize_model(project_report.parse_envs(["develop=develop", "staging=main", "prod=main,release@v*"]))
        self.assertEqual([(s["id"], s["branches"], s.get("tag")) for s in model["stages"]],
                         [("develop", ["develop"], None), ("staging", ["main"], None), ("prod", ["main", "release"], "v*")])
        with self.assertRaises(SystemExit):
            project_report.parse_envs(["prod"])

    def test_model_validation_lists_every_problem(self):
        with self.assertRaises(ValueError) as ctx:
            delivery.normalize_model({"untyped": "maybe", "stages": [{"id": "open", "label": "", "branches": []}]})
        text = str(ctx.exception)
        for needle in ("untyped", ".id", ".label", ".branches"):
            self.assertIn(needle, text)
        self.assertEqual(delivery.normalize_model(None)["stages"][0]["id"], "main")

    def test_model_is_read_from_a_linear_json_delivery_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / ".linear.json"
            f.write_text(json.dumps({"team": "TT", "delivery": {"stages": [{"id": "live", "label": "Live", "branches": ["trunk"]}]}}), encoding="utf-8")
            args = project_report.argparse.Namespace(delivery_model=str(f), env=None)
            self.assertEqual(project_report.load_model(args)["stages"][0]["branches"], ["trunk"])

    def test_activity_is_a_cumulative_step_series(self):
        extras = {"A-1": {"created": "2026-01-01T10:00", "started": "2026-01-02T10:00", "completed": "2026-01-03T10:00"},
                  "A-2": {"created": "2026-01-02T10:00", "canceled": "2026-01-03T10:00"}}
        series = delivery.activity(extras, today="2026-01-05")
        self.assertEqual([(p["d"], p["scope"], p["started"], p["done"]) for p in series],
                         [("2026-01-01", 1, 0, 0), ("2026-01-02", 2, 1, 0), ("2026-01-03", 1, 1, 1), ("2026-01-05", 1, 1, 1)])

    def test_page_carries_prose_date_delivery_and_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            extras = {"MS-1": {"created": "2026-01-01T10:00", "attachments": [pr(2)]}}
            (out / "extras-in.json").write_text(json.dumps(extras), encoding="utf-8")
            project_report.main(["collect", "--from-json", str(FIXTURE), "--out", str(out), "--no-bitbucket",
                                 "--extras-json", str(out / "extras-in.json")])
            report = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertFalse(report["delivery"]["resolved"])
            e = json.loads((out / "extras.json").read_text(encoding="utf-8"))
            e.update(resolved=True, delivery={"MS-1": self.levels([2])}, resolved_at="2026-01-02T10:00+00:00")
            (out / "extras.json").write_text(json.dumps(e), encoding="utf-8")
            (out / "narrative.json").write_text(json.dumps(NARRATIVE), encoding="utf-8")
            self.assertEqual(project_report.main(["build", "--out", str(out)]), 0)
            html = (out / "report.html").read_text(encoding="utf-8")
            payload = json.loads(html.split('id="payload">')[1].split("</script>")[0].replace("<\\/", "</"))
            self.assertRegex(payload["narrative_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
            self.assertEqual(payload["nodes"]["MS-1"]["delivery"]["level"], "staging")
            self.assertEqual(payload["nodes"]["MS-2"]["delivery"]["level"], "none")
            self.assertTrue(payload["delivery"]["resolved"])
            self.assertEqual(payload["delivery"]["model"]["stages"][0]["id"], "main")   # default model, embedded
            self.assertIn('id="delivery-model"', html)
            self.assertEqual(payload["activity"][0]["d"], "2026-01-01")


if __name__ == "__main__":
    unittest.main()
