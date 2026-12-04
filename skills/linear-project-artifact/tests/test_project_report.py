"""Offline tests of project_report.py on the milestone fixture of linear-atlas."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURE = SKILL.parent / "linear-atlas" / "tests" / "fixtures" / "linear-deps-milestones.json"
sys.path.insert(0, str(SKILL / "scripts"))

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
        self.assertNotIn("<svg", html)  # the dependency graph is not part of the page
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


if __name__ == "__main__":
    unittest.main()
