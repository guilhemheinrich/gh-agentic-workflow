"""Offline tests of project_report.py on the milestone fixture of linear-atlas."""
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
FIXTURE = SKILL.parent / "linear-atlas" / "tests" / "fixtures" / "linear-deps-milestones.json"
sys.path.insert(0, str(SKILL / "scripts"))

sys.path.insert(0, str(SKILL.parent / "linear-atlas" / "scripts"))

import atlas_config  # noqa: E402
import delivery  # noqa: E402
import project_report  # noqa: E402


@contextlib.contextmanager
def _chdir(path):
    """The model also reads ./.linear.json: run in a scratch directory."""
    before = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


@contextlib.contextmanager
def _environ(**values):
    saved = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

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
        project_report.main(["collect", "--from-json", str(FIXTURE), "--out", str(self.out), "--accept-default-model"])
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
        self.assertEqual(project_report.main(["build", "--out", str(self.out), "--accept-default-model"]), 0)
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
        self.assertEqual(project_report.main(["build", "--out", str(self.out), "--accept-default-model"]), 1)
        self.assertFalse((self.out / "report.html").exists())


class FakeBitbucket(delivery.Provider):
    """PR 1 merged into develop only, PR 2 in staging, PR 3 in main (so staging too), PR 4 open, PR 5 declined."""
    kind = "bitbucket"
    PRS = {1: ("MERGED", "aaa111aaa111"), 2: ("MERGED", "bbb222bbb222"), 3: ("MERGED", "ccc333ccc333"),
           4: ("OPEN", None), 5: ("DECLINED", None)}
    IN = {"staging": {"bbb222bbb222", "ccc333ccc333"}, "main": {"ccc333ccc333"},
          "develop": {"aaa111aaa111", "bbb222bbb222", "ccc333ccc333"},
          "TAG-v2": {"ccc333ccc333"}}                       # commits contained in the latest v* tag
    TAGS = {"v*": ["TAG-v2"]}

    def tag_commits(self, ref, glob):
        return self.TAGS.get(glob, [])

    def pull_request(self, ref, number):
        state, commit = self.PRS[number]
        return {"state": state, "dest": "develop", "commit": commit}

    def contains(self, ref, commit, branch):
        return commit in self.IN.get(branch, ())


class FakeGitHub(FakeBitbucket):
    """Same facts under other numbers: PR 101 staging, 102 prod, 103 open, 104 declined; a tag stage accepts any tag."""
    kind = "github"
    PRS = {101: ("MERGED", "bbb222bbb222"), 102: ("MERGED", "ccc333ccc333"), 103: ("OPEN", None), 104: ("DECLINED", None)}
    TAGS = {"v*": ["TAG-v1", "TAG-v2", "TAG-v3"]}           # newest-first is not guaranteed: v2 holds the commit


def clients(bitbucket=True, github=True):
    return delivery.Clients(factories={"bitbucket": (lambda: FakeBitbucket()) if bitbucket else (lambda: None),
                                       "github": (lambda: FakeGitHub()) if github else (lambda: None)})


def pr(n):
    return "https://bitbucket.org/ws/repo/pull-requests/%d" % n


def gh(n):
    return "https://github.com/acme/app/pull/%d" % n


class DeliveryTest(unittest.TestCase):
    def levels(self, numbers):
        return delivery.ticket_delivery([pr(n) for n in numbers], clients(), self.model())

    @staticmethod
    def model():
        return delivery.normalize_model(project_report.parse_envs(["staging=staging", "prod=main"]))

    def test_level_follows_the_branches_that_contain_the_merge_commit(self):
        self.assertEqual(self.levels([1])["level"], "merged")
        self.assertEqual(self.levels([2])["level"], "staging")
        self.assertEqual(self.levels([3])["level"], "prod")
        self.assertEqual(self.levels([4])["level"], "open")
        self.assertEqual(self.levels([])["level"], "none")

    def test_per_repository_override_changes_what_a_stage_means(self):
        raw = project_report.parse_envs(["staging=staging", "prod=main"])
        # PR 3 is contained in main; for repo "repo" prod is redefined as a branch that does not hold it.
        over = dict(raw, repos={"repo": {"prod": {"branches": ["release"]}}})
        model = delivery.normalize_model(over)
        self.assertEqual(delivery.ticket_delivery([pr(3)], clients(), model)["level"], "staging")
        self.assertEqual(delivery.ticket_delivery([pr(3)], clients(), self.model())["level"], "prod")
        with self.assertRaises(ValueError):
            delivery.normalize_model(dict(raw, repos={"repo": {"nope": {}}}))

    def test_declined_pr_is_ignored_and_lowest_pr_wins(self):
        self.assertEqual(self.levels([5])["level"], "none")
        both = self.levels([3, 2, 5])
        self.assertEqual((both["level"], both["partial"]), ("staging", True))

    def test_pr_url_parsing_and_env_mapping(self):
        self.assertEqual(delivery.parse_pr_url(pr(12) + "/diff"), ("bitbucket", "ws", "repo", 12))
        self.assertEqual(delivery.parse_pr_url(gh(7) + "/files"), ("github", "acme", "app", 7))
        self.assertIsNone(delivery.parse_pr_url("https://gitlab.com/a/b/-/merge_requests/1"))
        stages = project_report.parse_envs(["staging=stg", "prod=release"])["stages"]
        self.assertEqual([(s["id"], s["branches"]) for s in stages], [("staging", ["stg"]), ("prod", ["release"])])

    def test_single_branch_model_only_asks_merged_into_main(self):
        model = delivery.default_model()
        one = lambda n: delivery.ticket_delivery([pr(n)], clients(), model)["level"]
        self.assertEqual([one(1), one(2), one(3), one(4)], ["merged", "merged", "main", "open"])

    def test_develop_main_and_prod_tag_model(self):
        model = delivery.normalize_model({"stages": [
            {"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
            {"id": "prod", "label": "En prod", "branches": ["main"], "tag": "v*"}]})
        one = lambda n: delivery.ticket_delivery([pr(n)], clients(), model)["level"]
        self.assertEqual([one(1), one(2), one(3)], ["staging", "staging", "prod"])   # PR 3 is on main AND under the v* tag
        no_tag = delivery.Clients(factories={"bitbucket": lambda: type("NoTag", (FakeBitbucket,), {"TAGS": {}})()})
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
            self.assertEqual(project_report.load_model(args)[0]["stages"][0]["branches"], ["trunk"])

    def test_model_validation_refuses_reserved_ids_and_loose_overrides(self):
        stage = lambda sid: {"stages": [{"id": sid, "label": "x", "branches": ["main"]}]}
        for sid in ("done", "started", "todo", "none", "open", "merged"):
            with self.subTest(sid), self.assertRaises(ValueError):
                delivery.normalize_model(stage(sid))
        for sid in (["a"], {"a": 1}, 3, None):          # unhashable or non-string ids used to raise TypeError
            with self.subTest(repr(sid)), self.assertRaises(ValueError):
                delivery.normalize_model(stage(sid))
        base = {"stages": [{"id": "prod", "label": "Prod", "branches": ["main"]}]}
        for ov in ({"id": "other"}, {"label": "x"}, {"branches": None}, {"branches": []}, {"branches": [1]},
                   {"tag": 3}, {"tag": None}, "nope"):
            with self.subTest(repr(ov)), self.assertRaises(ValueError):
                delivery.normalize_model(dict(base, repos={"r": {"prod": ov}}))
        with self.assertRaises(ValueError):
            delivery.normalize_model(dict(base, repos={"r": "nope"}))
        ok = delivery.normalize_model(dict(base, repos={"r": {"prod": {"branches": ["release"], "tag": "v*"}}}))
        self.assertEqual(ok["repos"]["r"]["prod"], {"branches": ["release"], "tag": "v*"})

    def test_normalize_model_is_idempotent(self):
        once = delivery.normalize_model(dict(self.model(), repos={"r": {"prod": {"tag": "v*"}}}))
        self.assertEqual(delivery.normalize_model(once), once)

    def test_load_model_precedence_with_the_atlas_config(self):
        url = "https://linear.app/acme/project/demo-484d7fc79130"
        model = lambda branch: {"stages": [{"id": "live", "label": "Live", "branches": [branch]}]}
        branch_of = lambda args: project_report.load_model(args)[0]["stages"][0]["branches"]
        with tempfile.TemporaryDirectory() as tmp, _chdir(tmp):
            cfg = Path(tmp) / "cfg" / "config.json"
            atlas_config.set_delivery("484d7fc79130", model("from-atlas"), cfg)
            Path(".linear.json").write_text(json.dumps({"delivery": model("from-linear-json")}), encoding="utf-8")
            file_model = Path(tmp) / "m.json"
            file_model.write_text(json.dumps(model("from-file")), encoding="utf-8")
            ns = lambda **kw: project_report.argparse.Namespace(**dict(
                dict(delivery_model=None, env=None, project_url=url, config=str(cfg)), **kw))
            self.assertEqual(branch_of(ns(delivery_model=str(file_model), env=["x=env"])), ["from-file"])
            self.assertEqual(branch_of(ns(env=["x=env"])), ["env"])
            self.assertEqual(branch_of(ns()), ["from-atlas"])
            # another project of the same file has no entry: falls through to ./.linear.json
            other = ns(project_url="https://linear.app/acme/project/demo-aaaaaaaaaaaa")
            self.assertEqual(branch_of(other), ["from-linear-json"])
            # no URL, or no `config` attribute at all: the atlas config is skipped
            self.assertEqual(branch_of(ns(project_url=None)), ["from-linear-json"])
            bare = project_report.argparse.Namespace(delivery_model=None, env=None)
            self.assertEqual(branch_of(bare), ["from-linear-json"])
            Path(".linear.json").unlink()
            with self.assertRaises(SystemExit):                                       # nothing declared: refused
                branch_of(ns(project_url=None))
            self.assertEqual(branch_of(ns(project_url=None, accept_default_model=True)), ["main"])

    def test_load_model_reads_the_environment_variable_when_no_flag_is_given(self):
        url = "https://linear.app/acme/project/demo-484d7fc79130"
        with tempfile.TemporaryDirectory() as tmp, _chdir(tmp):
            cfg = Path(tmp) / "config.json"
            atlas_config.set_delivery("484d7fc79130", {"stages": [{"id": "live", "label": "L", "branches": ["envvar"]}]}, cfg)
            args = project_report.argparse.Namespace(delivery_model=None, env=None, project_url=url, config=None)
            with _environ(**{atlas_config.ENV_VAR: str(cfg)}):
                self.assertEqual(project_report.load_model(args)[0]["stages"][0]["branches"], ["envvar"])

    def test_a_malformed_atlas_config_is_a_clean_error_exit(self):
        url = "https://linear.app/acme/project/demo-484d7fc79130"
        with tempfile.TemporaryDirectory() as tmp, _chdir(tmp):
            cfg = Path(tmp) / "config.json"
            cfg.write_text("{broken", encoding="utf-8")
            args = project_report.argparse.Namespace(delivery_model=None, env=None, project_url=url, config=str(cfg))
            with self.assertRaises(SystemExit) as ctx:
                project_report.load_model(args)
            self.assertTrue(str(ctx.exception).startswith("error:"), str(ctx.exception))
            self.assertIn(str(cfg), str(ctx.exception))
            self.assertEqual(cfg.read_text(encoding="utf-8"), "{broken")

    def test_collect_accepts_config(self):
        with tempfile.TemporaryDirectory() as tmp, _chdir(tmp):
            cfg = Path(tmp) / "config.json"
            atlas_config.set_delivery("484d7fc79130", {"stages": [{"id": "live", "label": "Live", "branches": ["trunk"]}]}, cfg)
            out = Path(tmp) / "out"
            project_report.main(["collect", "https://linear.app/acme/project/demo-484d7fc79130", "--from-json", str(FIXTURE),
                                 "--out", str(out), "--config", str(cfg), "--no-delivery"])
            report = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["delivery"]["model"]["stages"][0]["id"], "live")

    def test_activity_is_a_cumulative_step_series(self):
        extras = {"A-1": {"created": "2026-01-01T10:00", "started": "2026-01-02T10:00", "completed": "2026-01-03T10:00"},
                  "A-2": {"created": "2026-01-02T10:00", "canceled": "2026-01-03T10:00"}}
        series = delivery.activity(extras, today="2026-01-05")
        self.assertEqual([(p["d"], p["scope"], p["started"], p["done"]) for p in series],
                         [("2026-01-01", 1, 0, 0), ("2026-01-02", 2, 1, 0), ("2026-01-03", 1, 1, 1), ("2026-01-05", 1, 1, 1)])

    def test_github_prs_map_states_and_stages(self):
        order = [delivery.ticket_delivery([gh(n)], clients(), self.model()) for n in (101, 102, 103, 104)]
        self.assertEqual([o["level"] for o in order], ["staging", "prod", "open", "none"])
        entry = order[1]["prs"][0]
        self.assertEqual((entry["url"], entry["repo"], entry["state"]), (gh(102), "acme/app", "MERGED"))

    def test_tag_stage_accepts_any_matching_tag(self):
        model = delivery.normalize_model({"stages": [{"id": "prod", "label": "Prod", "branches": ["main"], "tag": "v*"}]})
        self.assertEqual(delivery.ticket_delivery([gh(102)], clients(), model)["level"], "prod")   # commit is in v2, not v1/v3
        self.assertEqual(delivery.ticket_delivery([gh(101)], clients(), model)["level"], "merged")

    def test_mixed_providers_on_one_ticket_lowest_wins(self):
        both = delivery.ticket_delivery([pr(3), gh(101), gh(104)], clients(), self.model())
        self.assertEqual((both["level"], both["partial"], len(both["prs"])), ("staging", True, 3))
        mixed = delivery.ticket_delivery([pr(3), gh(101)], clients(), self.model())
        self.assertEqual((mixed["level"], mixed["partial"]), ("staging", True))

    def test_unavailable_provider_is_excluded_and_warned_once(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            c = clients(github=False)
            res = delivery.ticket_delivery([gh(101), gh(102), pr(3)], c, self.model())
        gh_prs = [p for p in res["prs"] if "github" in p["url"]]
        self.assertTrue(all(p["level"] is None and p["note"] == "provider unavailable" for p in gh_prs))
        self.assertEqual(res["level"], "prod")                      # only the Bitbucket PR counts
        self.assertEqual(err.getvalue().count("github provider unavailable"), 1)
        self.assertTrue(c.any_available())
        self.assertFalse(clients(False, False).any_available())

    def test_pr_level_reports_dest_branches_and_stages(self):
        model = delivery.normalize_model(project_report.parse_envs(["staging=develop,main", "prod=main"]))
        one = lambda n: delivery.pr_level(("bitbucket", "ws", "repo", n), clients(), model)
        develop_only = one(1)                                   # merged into develop, not in main
        self.assertEqual((develop_only["dest"], develop_only["level"]), ("develop", "staging"))
        self.assertEqual(develop_only["branches"], {"develop": True, "main": False})
        self.assertEqual(develop_only["stages"], {"staging": True, "prod": False})
        in_main = one(3)                                        # contained in develop and main
        self.assertEqual(in_main["branches"], {"develop": True, "main": True})
        self.assertEqual((in_main["stages"], in_main["level"]), ({"staging": True, "prod": True}, "prod"))
        merged_elsewhere = delivery.pr_level(("bitbucket", "ws", "repo", 1), clients(),
                                             delivery.normalize_model(project_report.parse_envs(["prod=main"])))
        self.assertEqual((merged_elsewhere["branches"], merged_elsewhere["stages"], merged_elsewhere["level"]),
                         ({"main": False}, {"prod": False}, "merged"))
        for n in (4, 5):                                        # open / declined: nothing was measured
            self.assertNotIn("branches", one(n))
            self.assertNotIn("stages", one(n))

    def test_a_stage_is_answered_from_the_branch_answers_without_extra_calls(self):
        class Counting(FakeBitbucket):
            calls = []

            def contains(self, ref, commit, branch):
                self.calls.append((commit, branch))
                return super().contains(ref, commit, branch)
        model = delivery.normalize_model(project_report.parse_envs(["staging=develop,main", "prod=main"]))
        c = delivery.Clients(factories={"bitbucket": lambda: Counting()})
        res = delivery.pr_level(("bitbucket", "ws", "repo", 3), c, model)
        self.assertEqual(res["level"], "prod")
        self.assertEqual(sorted(Counting.calls), [("ccc333ccc333", "develop"), ("ccc333ccc333", "main")])   # main asked once

    def test_tag_stage_keeps_its_branch_answer_when_the_tag_does_not_hold_the_commit(self):
        model = delivery.normalize_model({"stages": [
            {"id": "staging", "label": "S", "branches": ["develop", "main"]},
            {"id": "prod", "label": "P", "branches": ["main"], "tag": "v*"}]})
        no_tag = delivery.Clients(factories={"bitbucket": lambda: type("NoTag", (FakeBitbucket,), {"TAGS": {}})()})
        res = delivery.pr_level(("bitbucket", "ws", "repo", 3), no_tag, model)
        self.assertEqual((res["level"], res["branches"], res["stages"]),
                         ("staging", {"develop": True, "main": True}, {"staging": True, "prod": False}))
        tagged = delivery.pr_level(("bitbucket", "ws", "repo", 3), clients(), model)
        self.assertEqual((tagged["level"], tagged["stages"]), ("prod", {"staging": True, "prod": True}))

    def test_branches_follow_the_per_repository_override(self):
        raw = project_report.parse_envs(["staging=staging", "prod=main"])
        model = delivery.normalize_model(dict(raw, repos={"repo": {"prod": {"branches": ["release"]}}}))
        res = delivery.pr_level(("bitbucket", "ws", "repo", 3), clients(), model)
        self.assertEqual(res["branches"], {"staging": True, "release": False})
        self.assertEqual(res["stages"], {"staging": True, "prod": False})

    def test_runtime_failure_and_missing_provider_are_told_apart(self):
        class Broken(FakeBitbucket):
            def pull_request(self, ref, number):
                raise delivery.ProviderUnavailable("Bitbucket answered HTTP 401")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            c = delivery.Clients(factories={"bitbucket": lambda: Broken(), "github": lambda: None})
            res = delivery.ticket_delivery([pr(3), pr(2), gh(101)], c, self.model())
        by_url = {p["url"]: p for p in res["prs"]}
        self.assertEqual(by_url[pr(3)]["unavailable"], "runtime_failure")
        self.assertEqual(by_url[gh(101)]["unavailable"], "not_configured")
        self.assertEqual(c.failed, {"bitbucket": "Bitbucket answered HTTP 401"})
        self.assertEqual(c.not_configured, {"github"})
        self.assertEqual(err.getvalue().count("bitbucket provider unavailable"), 1)
        self.assertIn("HTTP 401", err.getvalue())
        self.assertFalse(c.any_available())

    def test_other_providers_still_resolve_after_one_fails_or_is_missing(self):
        class Broken(FakeBitbucket):
            def pull_request(self, ref, number):
                raise delivery.ProviderUnavailable("down")
        with contextlib.redirect_stderr(io.StringIO()):
            c = delivery.Clients(factories={"bitbucket": lambda: Broken(), "github": lambda: FakeGitHub()})
            res = delivery.resolve({"A-1": [pr(3)], "A-2": [gh(102)]}, c, self.model())
            self.assertEqual((res["A-1"]["level"], res["A-2"]["level"]), ("none", "prod"))
            self.assertEqual((set(c.failed), c.not_configured), ({"bitbucket"}, set()))
            c = delivery.Clients(factories={"bitbucket": lambda: FakeBitbucket(), "github": lambda: None})
            res = delivery.resolve({"A-1": [pr(3)], "A-2": [gh(102)]}, c, self.model())
            self.assertEqual((res["A-1"]["level"], res["A-2"]["level"]), ("prod", "none"))
            self.assertEqual((c.failed, c.not_configured), ({}, {"github"}))

    def test_page_carries_prose_date_delivery_and_activity(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            extras = {"MS-1": {"created": "2026-01-01T10:00", "attachments": [pr(2)]}}
            (out / "extras-in.json").write_text(json.dumps(extras), encoding="utf-8")
            project_report.main(["collect", "--from-json", str(FIXTURE), "--out", str(out), "--no-delivery", "--accept-default-model",
                                 "--extras-json", str(out / "extras-in.json")])
            report = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertFalse(report["delivery"]["resolved"])
            e = json.loads((out / "extras.json").read_text(encoding="utf-8"))
            e.update(resolved=True, delivery={"MS-1": self.levels([2])}, resolved_at="2026-01-02T10:00+00:00")
            (out / "extras.json").write_text(json.dumps(e), encoding="utf-8")
            (out / "narrative.json").write_text(json.dumps(NARRATIVE), encoding="utf-8")
            self.assertEqual(project_report.main(["build", "--out", str(out), "--accept-default-model"]), 0)
            html = (out / "report.html").read_text(encoding="utf-8")
            payload = json.loads(html.split('id="payload">')[1].split("</script>")[0].replace("<\\/", "</"))
            self.assertRegex(payload["narrative_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
            self.assertEqual(payload["nodes"]["MS-1"]["delivery"]["level"], "staging")
            self.assertEqual(payload["nodes"]["MS-2"]["delivery"]["level"], "none")
            self.assertTrue(payload["delivery"]["resolved"])
            self.assertEqual(payload["delivery"]["model"]["stages"][0]["id"], "main")   # default model, embedded
            self.assertIn('id="delivery-model"', html)
            self.assertEqual(payload["activity"][0]["d"], "2026-01-01")


class ModelRefusalTest(unittest.TestCase):
    def collect(self, tmp, *extra):
        return project_report.main(["collect", "--from-json", str(FIXTURE), "--out", tmp, *extra])

    def test_collect_refuses_without_a_declared_model_and_names_the_three_ways(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SystemExit) as cm:
            self.collect(tmp)
        msg = str(cm.exception)
        for way in ("--delivery-model", "--env", ".linear.json", "--accept-default-model"):
            self.assertIn(way, msg)
        self.assertFalse((Path(tmp) / "extras.json").exists() if Path(tmp).exists() else False)

    def test_explicit_env_is_accepted_and_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.collect(tmp, "--env", "staging=staging", "--env", "prod=main@v*", "--no-delivery"), 0)
            extras = json.loads((Path(tmp) / "extras.json").read_text(encoding="utf-8"))
            self.assertEqual(extras["model_source"], "--env")
            self.assertEqual([st["label"] for st in extras["model"]["stages"]], ["En staging", "En prod"])

    def test_build_refuses_a_default_model_unless_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.collect(tmp, "--accept-default-model"), 0)
            (Path(tmp) / "narrative.json").write_text(json.dumps(NARRATIVE), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(project_report.main(["build", "--out", tmp]), 1)
            self.assertIn("--delivery-model", err.getvalue())
            self.assertEqual(project_report.main(["build", "--out", tmp, "--accept-default-model"]), 0)

    def test_page_delivery_column_has_three_values_and_no_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.collect(tmp, "--env", "staging=staging", "--env", "prod=main@v*", "--no-delivery")
            (Path(tmp) / "narrative.json").write_text(json.dumps(NARRATIVE), encoding="utf-8")
            self.assertEqual(project_report.main(["build", "--out", tmp]), 0)
            html = (Path(tmp) / "report.html").read_text(encoding="utf-8")
            self.assertIn("function chipLabel", html)
            self.assertIn("Hors d\\u00e9ploiement", html)
            self.assertIn("En staging", html)
            self.assertIn("En prod", html)
            self.assertNotIn("\u25d0", html)
            self.assertIn("sous-ticket(s)</span>", html)                  # kept beside the chip
            self.assertIn("return [chipLabel(n)]", html)


    def refused(self, raw=None, **kw):
        with tempfile.TemporaryDirectory() as tmp, _chdir(tmp):
            path = None
            if raw is not None:
                path = str(Path(tmp) / "m.json")
                Path(path).write_text(json.dumps(raw), encoding="utf-8")
            args = project_report.argparse.Namespace(delivery_model=path, env=None, **kw)
            with self.assertRaises(SystemExit) as cm:
                project_report.load_model(args)
            self.assertIn("--accept-default-model", str(cm.exception))

    def test_origin_alone_does_not_declare_a_model(self):
        self.refused(origin=["ws/extra"])

    def test_a_model_without_stages_is_not_a_declaration(self):
        for raw in ({}, {"team": "TT"}, {"delivery": {}}, {"origins": ["ws/repo"]}, {"delivery": {"code_types": ["Bug"]}}):
            with self.subTest(raw=raw):
                self.refused(raw)

    def test_an_atlas_config_model_is_declared_and_builds_without_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp, _chdir(tmp):
            cfg = Path(tmp) / "config.json"
            atlas_config.set_delivery("484d7fc79130", {"stages": [{"id": "live", "label": "Live", "branches": ["trunk"]}]}, cfg)
            out = Path(tmp) / "out"
            project_report.main(["collect", "https://linear.app/acme/project/demo-484d7fc79130", "--from-json", str(FIXTURE),
                                 "--out", str(out), "--config", str(cfg), "--no-delivery"])
            (out / "narrative.json").write_text(json.dumps(NARRATIVE), encoding="utf-8")
            self.assertEqual(project_report.main(["build", "--out", str(out)]), 0)


class RollupTest(unittest.TestCase):
    MODEL = delivery.normalize_model({"stages": [{"id": "staging", "label": "S", "branches": ["develop"]},
                                                 {"id": "prod", "label": "P", "branches": ["main"]}]})

    @staticmethod
    def d(level, with_pr=True):
        return {"level": level, "partial": False,
                "prs": [{"id": 1, "level": level}] if with_pr and level != "none" else []}

    def roll(self, nodes, deliveries):
        return delivery.rollup({i: dict({"parent": None}, **n) for i, n in nodes.items()}, deliveries, self.MODEL)

    def test_is_code_mirrors_the_page(self):
        self.assertTrue(delivery.is_code("technical TASK", self.MODEL))
        self.assertFalse(delivery.is_code("Proof", self.MODEL))
        self.assertTrue(delivery.is_code("Proof", self.MODEL, has_pr=True))
        self.assertTrue(delivery.is_code(None, self.MODEL))
        self.assertFalse(delivery.is_code(None, dict(self.MODEL, untyped="other")))

    def test_own_prs_win(self):
        res = self.roll({"F": {"type": "Feature"}, "T": {"type": "Technical task", "parent": "F"}},
                        {"F": self.d("staging"), "T": self.d("prod")})
        self.assertEqual(res["F"], self.d("staging"))

    def test_all_children_in_prod(self):
        res = self.roll({"F": {"type": "Feature"}, "A": {"type": "Technical task", "parent": "F"},
                         "B": {"type": "Technical task", "parent": "F"}},
                        {"A": self.d("prod"), "B": self.d("prod")})
        self.assertEqual((res["F"]["level"], res["F"]["partial"]), ("prod", False))
        self.assertEqual((res["F"]["via"], res["F"]["children"], res["F"]["prs"]), ("children", ["A", "B"], []))

    def test_lowest_child_wins_and_is_partial(self):
        res = self.roll({"F": {"type": "Feature"}, "A": {"type": "Technical task", "parent": "F"},
                         "B": {"type": "Technical task", "parent": "F"}},
                        {"A": self.d("prod"), "B": self.d("staging")})
        self.assertEqual((res["F"]["level"], res["F"]["partial"]), ("staging", True))

    def test_code_child_without_pr_makes_the_parent_none(self):
        res = self.roll({"F": {"type": "Feature"}, "A": {"type": "Technical task", "parent": "F"},
                         "B": {"type": "Technical task", "parent": "F"}}, {"A": self.d("prod")})
        self.assertEqual((res["F"]["level"], res["F"]["partial"]), ("none", True))

    def test_non_code_children_are_ignored(self):
        res = self.roll({"F": {"type": "Feature"}, "A": {"type": "Technical task", "parent": "F"},
                         "P": {"type": "Proof", "parent": "F"}}, {"A": self.d("prod")})
        self.assertEqual((res["F"]["level"], res["F"]["children"]), ("prod", ["A"]))
        only_proof = self.roll({"F": {"type": "Feature"}, "P": {"type": "Proof", "parent": "F"}}, {})
        self.assertEqual(only_proof["F"]["level"], "none")
        self.assertNotIn("via", only_proof["F"])

    def test_grandchildren_recurse(self):
        res = self.roll({"E": {"type": "Feature"}, "F": {"type": "Feature", "parent": "E"},
                         "T": {"type": "Technical task", "parent": "F"}}, {"T": self.d("staging")})
        self.assertEqual((res["F"]["level"], res["E"]["level"], res["E"]["children"]), ("staging", "staging", ["F"]))

    def test_no_children_no_pr_stays_none(self):
        res = self.roll({"F": {"type": "Feature"}}, {})
        self.assertEqual(res["F"], {"level": "none", "partial": False, "prs": []})

    def test_cycle_terminates(self):
        res = self.roll({"A": {"type": "Feature", "parent": "B"}, "B": {"type": "Feature", "parent": "A"}}, {})
        self.assertEqual({res["A"]["level"], res["B"]["level"]}, {"none"})

    def test_build_page_shows_the_rolled_up_level(self):
        export = {"project": {"name": "p", "milestones": []}, "cycles": [], "no_dependency": [], "nodes": [
            {"identifier": ident, "title": ident, "url": "u", "external": False, "state": "completed", "type": typ,
             "parent": parent, "milestone": None, "blocked_by": [], "blocks": []}
            for ident, typ, parent in (("A-1", "Feature", None), ("A-2", "Technical task", "A-1"), ("A-3", "Proof", "A-1"))]}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "graph.json").write_text(json.dumps(export), encoding="utf-8")
            (out / "report.json").write_text(json.dumps(project_report.compute(export)), encoding="utf-8")
            (out / "extras.json").write_text(json.dumps({"resolved": True, "delivery": {"A-2": self.d("main")}}), encoding="utf-8")
            (out / "narrative.json").write_text(json.dumps({"status": "on_track", "headline": "h", "summary": ["s"],
                                                            "blockers": [], "risks": [], "next": ["n"]}), encoding="utf-8")
            self.assertEqual(project_report.main(["build", "--out", str(out), "--accept-default-model"]), 0)
            html = (out / "report.html").read_text(encoding="utf-8")
            payload = json.loads(html.split('id="payload">')[1].split("</script>")[0].replace("<\\/", "</"))
            self.assertEqual(payload["nodes"]["A-2"]["parent"], "A-1")
            feature = payload["nodes"]["A-1"]["delivery"]
            self.assertEqual((feature["level"], feature["via"], feature["children"], feature["prs"]), ("main", "children", ["A-2"], []))
            self.assertEqual(payload["nodes"]["A-3"]["delivery"]["level"], "none")


class FetchExtrasTest(unittest.TestCase):
    """`fetch_extras(..., api_url=...)`: the serve daemon reads Linear through its own --api-url."""

    class FakeLinear:
        API_URL = "https://default.example/graphql"
        QUERY_PROJECT_BY_FILTER, QUERY_PROJECT_BY_ID = "by-filter", "by-id"

        def __init__(self):
            self.urls = []

        def api_key(self, workspace=None):
            return "fake-key"

        def gql(self, api, key, query, variables):
            self.urls.append(api)
            if query == "by-filter":
                return {"projects": {"nodes": [{"id": "pid"}]}}
            return {"project": {"issues": {"pageInfo": {"hasNextPage": False}, "nodes": [
                {"identifier": "A-1", "attachments": {"nodes": [{"url": "https://github.com/o/r/pull/1"}]}}]}}}

    def test_api_url_is_used_when_given_and_the_default_otherwise(self):
        fake = self.FakeLinear()
        out = delivery.fetch_extras(fake, "ws", "slug", api_url="http://127.0.0.1:9/graphql")
        self.assertEqual(out["A-1"]["attachments"], ["https://github.com/o/r/pull/1"])
        self.assertEqual(set(fake.urls), {"http://127.0.0.1:9/graphql"})
        fake = self.FakeLinear()
        delivery.fetch_extras(fake, "ws", "slug")
        self.assertEqual(set(fake.urls), {self.FakeLinear.API_URL})


class BitbucketProviderTest(unittest.TestCase):
    """Bitbucket.get without the network: urlopen is replaced, the secret never appears in an error."""
    TOKEN = "s3cret-token"

    def provider(self):
        return delivery.Bitbucket("me@example.com", self.TOKEN)

    def fail_with(self, exc):
        return mock.patch.object(delivery.urllib.request, "urlopen", side_effect=exc)

    @staticmethod
    def http(code):
        return urllib.error.HTTPError("https://api.bitbucket.org/2.0/x", code, "msg", {}, None)

    def test_unusable_answers_raise_provider_unavailable(self):
        for exc in (self.http(401), self.http(403), self.http(429), self.http(500), self.http(503),
                    urllib.error.URLError("dns down"), TimeoutError("read timed out")):
            with self.subTest(exc=repr(exc)), self.fail_with(exc):
                with self.assertRaises(delivery.ProviderUnavailable) as ctx:
                    self.provider().get("/repositories/ws/repo/pullrequests/1?fields=state")
                self.assertNotIn(self.TOKEN, str(ctx.exception))
                self.assertNotIn("fields=", str(ctx.exception))     # the query string stays out of the message

    def test_404_is_none_and_is_cached(self):
        bb = self.provider()
        with self.fail_with(self.http(404)) as opened:
            self.assertIsNone(bb.get("/repositories/ws/repo/pullrequests/9"))
            self.assertIsNone(bb.get("/repositories/ws/repo/pullrequests/9"))
        self.assertEqual(opened.call_count, 1)

    def test_a_401_is_a_runtime_failure_the_run_survives(self):
        with self.fail_with(self.http(401)), contextlib.redirect_stderr(io.StringIO()):
            c = delivery.Clients(factories={"bitbucket": self.provider, "github": lambda: FakeGitHub()})
            res = delivery.resolve({"A-1": [pr(3)], "A-2": [gh(102)]}, c,
                                   delivery.normalize_model(project_report.parse_envs(["staging=staging", "prod=main"])))
        self.assertEqual(res["A-1"]["prs"][0]["unavailable"], "runtime_failure")
        self.assertEqual(res["A-2"]["level"], "prod")
        self.assertIn("HTTP 401", c.failed["bitbucket"])
        self.assertEqual(c.not_configured, set())


class GitHubProviderTest(unittest.TestCase):
    def provider(self, answers, calls=None):
        def runner(argv):
            if calls is not None:
                calls.append(argv)
            return answers.get(argv[2], (1, "", "HTTP 404: Not Found"))
        return delivery.GitHub(runner=runner)

    def test_pull_request_args_and_status_mapping(self):
        calls = []
        base = {"base": {"ref": "main"}, "merge_commit_sha": "abc123"}
        gh_ = self.provider({
            "repos/o/r/pulls/1": (0, json.dumps(dict(base, state="closed", merged=True)), ""),
            "repos/o/r/pulls/2": (0, json.dumps(dict(base, state="open", merged=False)), ""),
            "repos/o/r/pulls/3": (0, json.dumps(dict(base, state="closed", merged=False)), "")}, calls)
        self.assertEqual(gh_.pull_request(("o", "r"), 1), {"state": "MERGED", "dest": "main", "commit": "abc123"})
        self.assertEqual(gh_.pull_request(("o", "r"), 2)["state"], "OPEN")
        self.assertEqual(gh_.pull_request(("o", "r"), 3)["state"], "DECLINED")
        self.assertIsNone(gh_.pull_request(("o", "r"), 4))          # 404: unreadable, not unavailable
        self.assertEqual(calls[0], ["gh", "api", "repos/o/r/pulls/1"])
        gh_.pull_request(("o", "r"), 1)
        self.assertEqual(len(calls), 4)                              # cached

    def test_contains_and_tags(self):
        answers = {"repos/o/r/compare/abc...release/1": (0, json.dumps({"status": "ahead"}), ""),
                   "repos/o/r/compare/abc...main": (0, json.dumps({"status": "diverged"}), ""),
                   "repos/o/r/tags?per_page=100": (0, json.dumps([
                       {"name": "v1.0", "commit": {"sha": "s1"}}, {"name": "nightly", "commit": {"sha": "s2"}}]), "")}
        gh_ = self.provider(answers)
        self.assertTrue(gh_.contains(("o", "r"), "abc", "release/1"))
        self.assertFalse(gh_.contains(("o", "r"), "abc", "main"))
        self.assertFalse(gh_.contains(("o", "r"), "abc", "gone"))   # 404
        self.assertEqual(gh_.tag_commits(("o", "r"), "v*"), ["s1"])

    def test_missing_or_unauthenticated_gh_makes_the_provider_unavailable(self):
        def missing(argv):
            raise FileNotFoundError("gh")
        with self.assertRaises(delivery.ProviderUnavailable):
            delivery.GitHub(runner=missing).pull_request(("o", "r"), 1)
        unauth = delivery.GitHub(runner=lambda argv: (1, "", "To get started with GitHub CLI, please run:  gh auth login"))
        with self.assertRaises(delivery.ProviderUnavailable):
            unauth.pull_request(("o", "r"), 1)
        c = delivery.Clients(factories={"github": lambda: unauth})
        with contextlib.redirect_stderr(io.StringIO()):
            res = delivery.pr_level(("github", "o", "r", 1), c, delivery.default_model())
        self.assertEqual((res["level"], res["note"]), (None, "provider unavailable"))


class OriginsTest(unittest.TestCase):
    """The page carries the repositories it may ask the viewer's forge MCP about (never a disk path)."""

    def test_origins_come_from_attached_prs_and_declared_origins(self):
        model = delivery.normalize_model({"origins": ["github:acme/lib", "https://bitbucket.org/ws/extra.git", "ws/other"]})
        out = delivery.origins_of(model, {"A-1": [pr(3), gh(7)], "A-2": [pr(4), "https://example.com/not-a-pr"]})
        self.assertEqual(sorted(out), ["acme/app", "acme/lib", "ws/extra", "ws/other", "ws/repo"])   # one entry per repo
        self.assertEqual(out["ws/repo"], {"key": "ws/repo", "kind": "bitbucket", "url": "https://bitbucket.org/ws/repo"})
        self.assertEqual(out["acme/app"]["key"], "github:acme/app")
        self.assertEqual(out["acme/lib"]["url"], "https://github.com/acme/lib")
        self.assertNotIn("/Users", json.dumps(out))

    def test_declared_origin_never_removes_or_overrides_an_attached_one(self):
        model = delivery.normalize_model({"origins": ["ws/repo"]})
        self.assertEqual(len(delivery.origins_of(model, {"A-1": [pr(1)]})), 1)

    def test_a_bad_origin_is_refused_with_the_expected_shapes(self):
        with self.assertRaises(ValueError) as ctx:
            delivery.normalize_model({"origins": ["not a repo"]})
        self.assertIn("owner/repo", str(ctx.exception))

    def test_origin_flag_adds_to_the_model_origins(self):
        args = project_report.argparse.Namespace(delivery_model=None, env=["staging=staging"], origin=["ws/extra", "github:a/b"])
        self.assertEqual(project_report.load_model(args)[0]["origins"], ["ws/extra", "github:a/b"])

    def test_collect_then_build_embed_origins_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            fixture = Path(__file__).resolve().parents[2] / "linear-atlas" / "tests" / "fixtures" / "linear-deps-milestones.json"
            extras = {"M-1": {"attachments": [pr(5), gh(9)]}}
            (out / "x.json").write_text(json.dumps(extras), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(project_report.main(["collect", "--from-json", str(fixture), "--out", str(out), "--extras-json",
                                                      str(out / "x.json"), "--no-delivery", "--env", "staging=staging"]), 0)
            written = json.loads((out / "extras.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(written["origins"]), ["acme/app", "ws/repo"])
            rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
            (out / "narrative.json").write_text(json.dumps({"status": "on_track", "headline": "ok"}), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(project_report.main(["build", "--out", str(out)]), 0)
            html = (out / "report.html").read_text(encoding="utf-8")
            self.assertIn('<script type="application/json" id="origins">{"acme/app"', html)
            self.assertIn('"forge_server": "host:forge"', html)
            self.assertNotIn("__ORIGINS__", html)
            self.assertTrue(rep["delivery"]["origins"])

class StubGitHub:
    """A local HTTP server standing in for api.github.com: `routes` {path: (status, body, headers)}; it records
    every request as (path, headers). A route body of None means "sleep 1.5 s, then answer" (timeout tests)."""

    def __init__(self, routes):
        self.routes, self.seen = routes, []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                stub.seen.append((self.path, dict(self.headers)))
                status, body, headers = stub.routes.get(self.path, (404, {"message": "Not Found"}, {}))
                try:
                    if body is None:
                        time.sleep(1.5)
                        status, body = 200, {}
                    raw = json.dumps(body).encode()
                    self.send_response(status)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass                                    # the client gave up (timeout test)

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


class GitHubApiRunnerTest(unittest.TestCase):
    """The urllib runner of the GitHub provider (no `gh` in the serve container), against a local stub server."""
    TOKEN = "ghp_faketoken1234567890"

    def runner(self, stub, timeout=60):
        return delivery.github_api_runner(self.TOKEN, api=stub.url, timeout=timeout)

    def test_200_returns_the_body_and_sends_the_bearer_token(self):
        with StubGitHub({"/repos/o/r/pulls/7": (200, {"state": "open"}, {})}) as stub:
            code, out, err = self.runner(stub)(["gh", "api", "repos/o/r/pulls/7"])
        self.assertEqual((code, json.loads(out), err), (0, {"state": "open"}, ""))
        path, headers = stub.seen[0]
        self.assertEqual(headers["Authorization"], "Bearer " + self.TOKEN)
        self.assertIn("github", headers["Accept"])

    def test_404_is_a_not_found_answer_not_an_outage(self):
        with StubGitHub({}) as stub:
            code, out, err = self.runner(stub)(["gh", "api", "repos/o/r/pulls/404"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("404", err)
        self.assertNotIn(self.TOKEN, err)

    def test_unusable_answers_raise_provider_unavailable_without_the_token(self):
        routes = {"/repos/o/r/pulls/%d?per_page=100" % code: (code, {"message": "no"}, {}) for code in (401, 403, 429, 500, 503)}
        err = io.StringIO()
        with StubGitHub(routes) as stub, contextlib.redirect_stderr(err):
            run = self.runner(stub)
            for code in (401, 403, 429, 500, 503):
                with self.subTest(code=code):
                    with self.assertRaises(delivery.ProviderUnavailable) as ctx:
                        run(["gh", "api", "repos/o/r/pulls/%d?per_page=100" % code])
                    text = str(ctx.exception)
                    self.assertIn("HTTP %d" % code, text)
                    self.assertIn("repos/o/r/pulls/%d" % code, text)
                    self.assertNotIn("per_page", text)          # the query string stays out
                    self.assertNotIn(self.TOKEN, text)
                    self.assertNotIn(self.TOKEN, repr(ctx.exception.__context__))
        self.assertNotIn(self.TOKEN, err.getvalue())

    def test_timeout_and_unreachable_server_raise_provider_unavailable(self):
        with StubGitHub({"/slow": (200, None, {})}) as stub:
            with self.assertRaises(delivery.ProviderUnavailable) as ctx:
                self.runner(stub, timeout=0.3)(["gh", "api", "slow"])
            self.assertNotIn(self.TOKEN, str(ctx.exception))
        with self.assertRaises(delivery.ProviderUnavailable) as ctx:   # the stub is shut down: connection refused
            self.runner(stub)(["gh", "api", "repos/o/r/pulls/1"])
        self.assertNotIn(self.TOKEN, str(ctx.exception))

    def test_the_token_is_never_sent_to_another_host_on_redirect(self):
        with StubGitHub({}) as elsewhere:
            routes = {"/repos/old/r/pulls/1": (301, {}, {"Location": elsewhere.url + "/leak"}),
                      "/repos/o/r/pulls/2": (301, {}, {"Location": "/repos/o/r/pulls/3"}),
                      "/repos/o/r/pulls/3": (200, {"state": "open"}, {})}
            with StubGitHub(routes) as stub:
                run = self.runner(stub)
                with self.assertRaises(delivery.ProviderUnavailable):      # cross-host: refused, nothing sent
                    run(["gh", "api", "repos/old/r/pulls/1"])
                self.assertEqual(elsewhere.seen, [])
                code, out, _ = run(["gh", "api", "repos/o/r/pulls/2"])      # same host: followed
                self.assertEqual((code, json.loads(out)["state"]), (0, "open"))

    def test_the_provider_resolves_a_pull_request_through_the_runner(self):
        sha = "abc123def456abc123def456"
        routes = {"/repos/o/r/pulls/5": (200, {"state": "closed", "merged": True, "base": {"ref": "develop"},
                                              "merge_commit_sha": sha}, {}),
                  "/repos/o/r/compare/%s...develop" % sha: (200, {"status": "identical"}, {}),
                  "/repos/o/r/compare/%s...main" % sha: (200, {"status": "diverged"}, {})}
        model = delivery.normalize_model(project_report.parse_envs(["staging=develop,main"]))
        with StubGitHub(routes) as stub:
            c = delivery.Clients(factories={"github": lambda: delivery.GitHub(runner=self.runner(stub))})
            res = delivery.pr_level(("github", "o", "r", 5), c, model)
        self.assertEqual((res["level"], res["dest"], res["branches"], res["stages"]),
                         ("staging", "develop", {"develop": True, "main": False}, {"staging": True}))

    def test_a_401_is_recorded_as_a_runtime_failure_without_leaking_the_token(self):
        err = io.StringIO()
        with StubGitHub({"/repos/acme/app/pulls/5": (401,{"message": "Bad credentials"}, {})}) as stub, \
                contextlib.redirect_stderr(err):
            c = delivery.Clients(factories={"github": lambda: delivery.GitHub(runner=self.runner(stub)),
                                            "bitbucket": lambda: FakeBitbucket()})
            res = delivery.resolve({"A-1": [gh(5)], "A-2": [pr(3)]}, c, delivery.default_model())
        self.assertEqual(res["A-1"]["prs"][0]["unavailable"], "runtime_failure")
        self.assertEqual(res["A-2"]["level"], "main")               # the other provider still resolves
        self.assertEqual((set(c.failed), c.not_configured), ({"github"}, set()))
        self.assertNotIn(self.TOKEN, err.getvalue())
        self.assertNotIn(self.TOKEN, json.dumps(res) + str(c.failed))

    def test_from_environment_picks_gh_then_the_token_then_nothing(self):
        def provider(which, env):
            with mock.patch.object(delivery.shutil, "which", return_value=which), \
                    mock.patch.dict(os.environ, env, clear=True):
                return delivery.GitHub.from_environment()
        self.assertIs(provider("/usr/bin/gh", {"GH_TOKEN": self.TOKEN}).runner, delivery.run_gh)   # gh wins, unchanged
        self.assertIs(provider("/usr/bin/gh", {}).runner, delivery.run_gh)
        via_token = provider(None, {"GH_TOKEN": self.TOKEN})
        self.assertIsNot(via_token.runner, delivery.run_gh)
        self.assertIsNone(provider(None, {}))
        self.assertIsNone(provider(None, {"GH_TOKEN": ""}))
        self.assertNotIn(self.TOKEN, repr(via_token))


class PayloadRenderTest(unittest.TestCase):
    """build_payload / render_html: the page can be produced from memory, with or without a narrative."""

    @classmethod
    def setUpClass(cls):
        data = project_report.linear_deps.load_json(str(FIXTURE))
        cls.export = project_report.linear_deps.build_export(data, "", None)
        cls.report = project_report.compute(cls.export)

    def report_without_date(self):
        return {k: v for k, v in self.report.items() if k != "generated"}

    @staticmethod
    def payload_of(html):
        return json.loads(html.split('id="payload">')[1].split("</script>")[0].replace("<\\/", "</"))

    def merged_pr(self):
        return {"repo": "acme/calendar", "id": 186, "url": "https://github.com/acme/calendar/pull/186", "state": "MERGED",
                "dest": "develop", "level": "staging", "commit": "abc123abc123",
                "branches": {"develop": True, "main": True, "release": False}, "stages": {"staging": True}}

    def test_payload_without_narrative(self):
        payload = project_report.build_payload(self.export, self.report_without_date(), {})
        self.assertIsNone(payload["narrative"])
        self.assertIsNone(payload["narrative_at"])
        self.assertEqual(payload["report"]["generated"], datetime.date.today().isoformat())   # collect sets it; serve does not
        self.assertEqual(set(payload["nodes"]), {n["identifier"] for n in self.export["nodes"] if not n["external"]})
        self.assertFalse(payload["delivery"]["resolved"])
        self.assertEqual(payload["delivery"]["labels"]["merged"], "Mergé, aucune étape atteinte")

    def test_payload_keeps_a_given_date_and_does_not_mutate_the_report(self):
        report = dict(self.report, generated="2026-01-02")
        payload = project_report.build_payload(self.export, report, {})
        self.assertEqual(payload["report"]["generated"], "2026-01-02")
        bare = self.report_without_date()
        project_report.build_payload(self.export, bare, {})
        self.assertNotIn("generated", bare)

    def test_payload_with_narrative_stamps_it(self):
        payload = project_report.build_payload(self.export, self.report, {}, NARRATIVE)
        self.assertEqual(payload["narrative"], NARRATIVE)
        self.assertTrue(payload["narrative_at"])

    def test_payload_rolls_up_over_live_nodes_only(self):
        node = lambda ident, typ, parent, state="completed": {
            "identifier": ident, "title": ident, "url": "u", "external": False, "state": state, "type": typ,
            "parent": parent, "milestone": None, "blocked_by": [], "blocks": []}
        export = {"project": {"name": "p", "milestones": []}, "cycles": [], "no_dependency": [], "nodes": [
            node("A-1", "Feature", None), node("A-2", "Technical task", "A-1"),
            node("A-3", "Technical task", "A-1", "canceled")]}
        extras = {"resolved": True, "model": {"stages": [{"id": "main", "label": "Main", "branches": ["main"]}]},
                  "delivery": {"A-2": {"level": "main", "partial": False, "prs": [self.merged_pr()]}}}
        payload = project_report.build_payload(export, project_report.compute(export), extras)
        feature = payload["nodes"]["A-1"]["delivery"]
        self.assertEqual((feature["level"], feature["via"], feature["children"]), ("main", "children", ["A-2"]))   # A-3 is dropped

    def test_render_html_fills_every_placeholder_and_round_trips_the_payload(self):
        extras = {"resolved": True, "delivery": {"MS-1": {"level": "merged", "partial": False, "prs": [self.merged_pr()]}}}
        payload = project_report.build_payload(self.export, self.report, extras)
        html = project_report.render_html(payload, payload["delivery"]["model"], "Linear </script>")
        for placeholder in ("__PAYLOAD__", "__TITLE__", "__LINEAR_SERVER__", "__DELIVERY_MODEL__"):
            self.assertNotIn(placeholder, html)
        self.assertTrue(html.startswith("<!doctype html>"))
        back = self.payload_of(html)
        self.assertIsNone(back["narrative"])
        pr = back["nodes"]["MS-1"]["delivery"]["prs"][0]
        self.assertEqual((pr["dest"], pr["branches"]), ("develop", {"develop": True, "main": True, "release": False}))
        self.assertNotIn("Linear </script>", html)                       # the connector name cannot close the script tag

    def test_template_guards_every_narrative_read_and_shows_the_branches(self):
        html = project_report.TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("if (N) renderCompteRendu();", html)
        self.assertIn("compte-rendu", html)
        self.assertIn("(N && N.milestones)", html)
        self.assertIn("p.branches", html)                                 # the delivery cell lists the branches set to true
        self.assertNotIn("hors branches de déploiement", html)

    def test_default_merged_label(self):
        self.assertEqual(delivery.labels_of(delivery.default_model())["merged"], "Mergé, aucune étape atteinte")

    def test_build_command_still_requires_a_narrative(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            project_report.main(["collect", "--from-json", str(FIXTURE), "--out", str(out), "--accept-default-model"])
            with self.assertRaises(FileNotFoundError):
                project_report.main(["build", "--out", str(out)])


if __name__ == "__main__":
    unittest.main()
