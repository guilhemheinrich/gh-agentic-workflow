"""Tests for scripts/delivery_job.py: the delivery job of the serve daemon, with stub providers.

Run through run-linear-deps-in-docker.sh. No network: Linear is a `fetch` stub, the Git hosts are stub
providers. The SQLite store and the atlas config live in a temporary directory (the skills mount is read-only,
and `:memory:` would give the worker thread its own empty database).
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import atlas_config  # noqa: E402
import delivery_job  # noqa: E402
import linear_store  # noqa: E402

import delivery  # noqa: E402  (atlas_config put its directory on sys.path)

SLUG = "abc123def456"
TOKENS = {"LINEAR_API_KEY": "lin_api_FAKEKEY0123456789", "GH_TOKEN": "ghp_FAKETOKEN0123456789",
          "BB_TOKEN": "ATBBFAKETOKEN0123456789"}

MODEL = {"stages": [{"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
                    {"id": "prod", "label": "En prod", "branches": ["main"]}]}
OTHER_MODEL = {"stages": [{"id": "staging", "label": "En staging", "branches": ["develop"]},
                          {"id": "prod", "label": "En prod", "branches": ["main"]}]}


def bb(n):
    return "https://bitbucket.org/ws/repo/pull-requests/%d" % n


def gh(n):
    return "https://github.com/acme/app/pull/%d" % n


class Host(delivery.Provider):
    """A stub Git host. `prs` {number: (state, dest, commit)}, `inside` {branch: {commits}}; every call is logged."""

    def __init__(self, kind, log, prs, inside, fail=False):
        self.kind, self.log, self.prs, self.inside, self.down = kind, log, prs, inside, fail

    def pull_request(self, ref, number):
        self.log.append((self.kind, "pull_request", number))
        if self.down:
            raise delivery.ProviderUnavailable("%s answered HTTP 401 for /pullrequests/%d" % (self.kind, number))
        state, dest, commit = self.prs[number]
        return {"state": state, "dest": dest, "commit": commit}

    def contains(self, ref, commit, branch):
        self.log.append((self.kind, "contains", commit, branch))
        if self.down:                      # a revoked token fails every call, a cached merged PR included
            raise delivery.ProviderUnavailable("%s answered HTTP 401 for /compare" % self.kind)
        return commit in self.inside.get(branch, ())

    def tag_commits(self, ref, glob):
        return []


class JobCase(unittest.TestCase):
    """Bitbucket PR 1 is merged into develop only, PR 2 into main, PR 4 is open; GitHub PR 101 is merged into main."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = linear_store.Store(str(root / "atlas.sqlite"))
        self.cfg = root / "config.json"
        atlas_config.set_delivery(SLUG, MODEL, path=self.cfg)
        self.log, self.down, self.missing = [], set(), set()
        self.extras = {"A-1": {"attachments": [bb(1)]}, "A-2": {"attachments": [bb(2), gh(101)]},
                       "A-3": {"attachments": [bb(4), gh(101)]}, "A-4": {}}
        self.fetches = 0
        self.fetch_hook = None
        self.prs = {"bitbucket": {1: ("MERGED", "develop", "c1"), 2: ("MERGED", "main", "c2"), 4: ("OPEN", "develop", None)},
                    "github": {101: ("MERGED", "main", "c2")}}
        self.inside = {"develop": {"c1", "c2"}, "main": {"c2"}}
        self.jobs = self.make_jobs()
        self.addCleanup(self.jobs.stop)
        self.addCleanup(self.tmp.cleanup)

    def provider(self, kind):
        if kind in self.missing:
            return None
        return Host(kind, self.log, self.prs[kind], self.inside, fail=kind in self.down)

    def fetch(self, slug):
        self.fetches += 1
        if self.fetch_hook:
            self.fetch_hook()
        return self.extras

    def make_jobs(self, **kw):
        return delivery_job.DeliveryJobs(
            self.store, fetch=self.fetch, config_path=self.cfg,
            factories={"bitbucket": lambda: self.provider("bitbucket"), "github": lambda: self.provider("github")}, **kw)

    def run_project(self, slug=SLUG):
        self.jobs.enqueue(slug)
        self.jobs.drain()
        return self.jobs.snapshot(slug)

    @staticmethod
    def entry(snap, ticket, url):
        return next(p for p in snap["extras"]["delivery"][ticket]["prs"] if p["url"] == url)

    def count(self, op, kind=None):
        return len([c for c in self.log if c[1] == op and (kind is None or c[0] == kind)])


class FirstRunTest(JobCase):
    def test_first_request_runs_without_waiting_for_the_interval(self):
        self.jobs.interval = 600
        self.jobs.start()
        self.jobs.open_project(SLUG)
        deadline = time.time() + 5
        while self.jobs.snapshot(SLUG)["status"] != "ready" and time.time() < deadline:
            time.sleep(0.02)
        snap = self.jobs.snapshot(SLUG)
        self.assertEqual(snap["status"], "ready")
        self.assertEqual(snap["revision"], 1)
        self.assertEqual(snap["extras"]["delivery"]["A-1"]["level"], "staging")
        self.assertEqual(snap["extras"]["delivery"]["A-2"]["level"], "prod")
        self.assertEqual(snap["extras"]["delivery"]["A-2"]["prs"][0]["branches"], {"develop": True, "main": True})

    def test_a_project_without_a_run_reads_as_pending(self):
        snap = self.jobs.snapshot(SLUG)
        self.assertEqual((snap["status"], snap["revision"], snap["extras"]), ("pending", 0, None))

    def test_stop_ends_the_worker_thread(self):
        self.jobs.start()
        thread = self.jobs.thread
        self.assertTrue(thread.is_alive())
        self.jobs.stop()
        self.assertFalse(thread.is_alive())

    def test_the_snapshot_carries_the_model_hash_and_no_activity(self):
        extras = self.run_project()["extras"]
        self.assertEqual(extras["model_hash"], delivery_job.model_hash(delivery.normalize_model(MODEL)))
        self.assertEqual(extras["model"]["stages"][0]["id"], "staging")
        self.assertNotIn("activity", extras)
        self.assertTrue(extras["resolved"])

    def test_a_ticket_without_a_pull_request_is_not_listed(self):
        self.assertNotIn("A-4", self.run_project()["extras"]["delivery"])

    def test_without_a_saved_model_the_default_model_is_used(self):
        self.cfg.unlink()
        extras = self.run_project()["extras"]
        self.assertEqual([s["id"] for s in extras["model"]["stages"]], ["main"])
        self.assertEqual(extras["delivery"]["A-1"]["level"], "merged")       # develop only: not main
        self.assertEqual(extras["delivery"]["A-2"]["level"], "main")


class SchedulingTest(JobCase):
    def test_open_enqueues_once_and_refresh_and_model_save_always(self):
        self.jobs.open_project(SLUG)
        self.jobs.drain()
        self.jobs.open_project(SLUG)                      # a second /report: nothing to run
        self.jobs.drain()
        self.assertEqual(self.fetches, 1)
        self.jobs.refresh(SLUG)
        self.jobs.drain()
        self.jobs.model_saved(SLUG)
        self.assertEqual(self.jobs.snapshot(SLUG)["status"], "pending")        # at once, before the run answers it
        self.assertEqual(self.jobs.snapshot(SLUG)["revision"], 2)               # the previous result is kept meanwhile
        self.jobs.drain()
        self.assertEqual((self.fetches, self.jobs.snapshot(SLUG)["revision"], self.jobs.snapshot(SLUG)["status"]),
                         (3, 3, "ready"))

    def test_refresh_marks_a_ready_snapshot_pending_and_the_run_stores_the_next_revision(self):
        self.jobs.enqueue(SLUG)
        self.jobs.drain()
        self.assertEqual((self.jobs.snapshot(SLUG)["status"], self.jobs.snapshot(SLUG)["revision"]), ("ready", 1))
        self.jobs.refresh(SLUG)
        self.assertEqual((self.jobs.snapshot(SLUG)["status"], self.jobs.snapshot(SLUG)["revision"]), ("pending", 1))
        self.assertEqual(self.jobs.queue_snapshot(), [SLUG])
        self.jobs.drain()
        self.assertEqual((self.jobs.snapshot(SLUG)["status"], self.jobs.snapshot(SLUG)["revision"]), ("ready", 2))

    def test_a_project_queued_twice_runs_once(self):
        self.jobs.enqueue(SLUG)
        self.jobs.enqueue(SLUG)
        self.jobs.drain()
        self.assertEqual(self.fetches, 1)

    def test_an_opened_project_is_rerun_every_interval_and_others_are_not(self):
        now = [1000.0]
        jobs = self.make_jobs(interval=600, clock=lambda: now[0])
        jobs.open_project(SLUG)
        jobs.drain()
        jobs.enqueue_due()
        jobs.drain()
        self.assertEqual(self.fetches, 1)                  # nothing due yet
        now[0] += 599
        jobs.enqueue_due()
        jobs.drain()
        self.assertEqual(self.fetches, 1)
        now[0] += 2
        jobs.enqueue_due()
        jobs.drain()
        self.assertEqual(self.fetches, 2)
        now[0] += 601
        jobs.refresh("other-project")                        # refreshed, never opened: not re-run by the interval
        jobs.drain()
        before = self.fetches
        now[0] += 10000
        jobs.enqueue_due()
        self.assertEqual(sorted(jobs.queue_snapshot()), [SLUG])
        jobs.drain()
        self.assertEqual(self.fetches, before + 1)

    def test_an_interval_of_zero_never_reruns_by_itself(self):
        now = [0.0]
        jobs = self.make_jobs(interval=0, clock=lambda: now[0])
        jobs.open_project(SLUG)
        jobs.drain()
        now[0] += 10 ** 6
        jobs.enqueue_due()
        jobs.drain()
        self.assertEqual(self.fetches, 1)


class ResolveTest(JobCase):
    def test_a_merged_pr_is_not_refetched_but_its_containment_is(self):
        self.run_project()
        first = (self.count("pull_request"), self.count("contains"))
        self.assertEqual(first[0], 4)                                      # bb 1, 2, 4 and gh 101
        self.run_project()
        self.assertEqual(self.count("pull_request"), 4 + 1)                # only the open PR 4 was asked again
        self.assertEqual(self.count("contains"), first[1] * 2)             # containment re-checked for every merged PR
        rows = self.store.conn().execute("SELECT provider, repo_full, number, dest, merge_commit FROM pr_cache "
                                         "ORDER BY provider, number").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("bitbucket", "ws/repo", 1, "develop", "c1"),
                                                    ("bitbucket", "ws/repo", 2, "main", "c2"),
                                                    ("github", "acme/app", 101, "main", "c2")])

    def test_a_pr_that_reached_main_meanwhile_moves_up_on_the_next_run(self):
        self.assertEqual(self.run_project()["extras"]["delivery"]["A-1"]["level"], "staging")
        self.inside["main"].add("c1")
        self.assertEqual(self.run_project()["extras"]["delivery"]["A-1"]["level"], "prod")

    def test_a_bitbucket_401_keeps_that_prs_previous_entry_with_a_warning(self):
        before = self.run_project()
        self.down.add("bitbucket")
        after = self.run_project()
        self.assertEqual(after["status"], "ready")
        kept = self.entry(after, "A-1", bb(1))
        self.assertEqual((kept["level"], kept["state"], kept["stale"]), ("staging", "MERGED", True))
        self.assertEqual(self.entry(after, "A-2", gh(101))["level"], "prod")      # GitHub resolved for real
        self.assertNotIn("stale", self.entry(after, "A-2", gh(101)))
        warnings = [w for w in after["warnings"] if w["code"] == "provider_failed"]
        self.assertEqual({(w["provider"], w["pr"], w["kept_previous"]) for w in warnings},
                         {("bitbucket", bb(1), True), ("bitbucket", bb(2), True), ("bitbucket", bb(4), True)})
        self.assertEqual(after["revision"], before["revision"] + 1)

    def test_a_missing_github_config_does_not_fail_the_run(self):
        self.missing.add("github")
        snap = self.run_project()
        self.assertEqual(snap["status"], "ready")
        self.assertEqual(snap["extras"]["delivery"]["A-1"]["level"], "staging")          # Bitbucket still resolves
        unknown = self.entry(snap, "A-2", gh(101))
        self.assertEqual((unknown["state"], unknown["level"], unknown["unavailable"]), ("UNKNOWN", None, "not_configured"))
        self.assertNotIn("stale", unknown)
        self.assertEqual(snap["extras"]["delivery"]["A-2"]["level"], "prod")             # only its Bitbucket PR counts
        self.assertEqual([w["provider"] for w in snap["warnings"] if w["code"] == "provider_not_configured"], ["github"])

    def test_a_401_after_a_model_change_gives_unknown_not_the_old_level(self):
        self.run_project()
        atlas_config.set_delivery(SLUG, OTHER_MODEL, path=self.cfg)
        self.down.add("bitbucket")
        after = self.run_project()
        unknown = self.entry(after, "A-1", bb(1))
        self.assertEqual((unknown["state"], unknown["level"]), ("UNKNOWN", None))
        self.assertNotIn("stale", unknown)
        self.assertEqual(after["extras"]["delivery"]["A-1"]["level"], "none")
        self.assertTrue(all(w["kept_previous"] is False for w in after["warnings"] if w["code"] == "provider_failed"))

    def test_round_4_the_ticket_level_is_recomputed_after_the_fallback(self):
        """A-3 has an open Bitbucket PR and a GitHub PR at prod: open, until Bitbucket answers 401, and still open."""
        before = self.run_project()["extras"]["delivery"]["A-3"]
        self.assertEqual((before["level"], before["partial"]), ("open", True))
        self.down.add("bitbucket")
        after = self.run_project()["extras"]["delivery"]["A-3"]
        self.assertEqual((after["level"], after["partial"]), ("open", True))          # not "prod" (resolve's pre-fallback view)
        self.assertEqual(self.jobs.snapshot(SLUG)["status"], "ready")

    def test_without_a_previous_entry_a_failed_provider_leaves_the_pr_unknown(self):
        self.down.add("bitbucket")
        snap = self.run_project()
        self.assertEqual(self.entry(snap, "A-3", bb(4))["level"], None)
        self.assertEqual(snap["extras"]["delivery"]["A-3"]["level"], "prod")             # only live PRs count, as ever
        self.assertFalse(snap["warnings"][0]["kept_previous"])

    def test_the_aggregate_matches_ticket_delivery_when_no_fallback_applies(self):
        snap = self.run_project()
        model = delivery.normalize_model(MODEL)
        clients = delivery.Clients(factories={"bitbucket": lambda: self.provider("bitbucket"),
                                              "github": lambda: self.provider("github")})
        expected = delivery.resolve(delivery.attachments_of(self.extras), clients, model)
        got = snap["extras"]["delivery"]
        self.assertEqual(sorted(got), sorted(expected))
        for ticket in expected:
            self.assertEqual((got[ticket]["level"], got[ticket]["partial"]),
                             (expected[ticket]["level"], expected[ticket]["partial"]), ticket)
            self.assertEqual([p["url"] for p in got[ticket]["prs"]], [p["url"] for p in expected[ticket]["prs"]])

    def test_a_failed_provider_does_not_stay_failed_for_the_next_run(self):
        self.down.add("bitbucket")
        self.run_project()
        self.down.clear()
        after = self.run_project()
        self.assertEqual(self.entry(after, "A-1", bb(1))["level"], "staging")
        self.assertNotIn("stale", self.entry(after, "A-1", bb(1)))


class FailureTest(JobCase):
    def test_a_linear_failure_keeps_the_previous_snapshot_with_status_error(self):
        before = self.run_project()
        self.fetch_hook = lambda: (_ for _ in ()).throw(SystemExit("error: Linear answered HTTP 502"))
        after = self.run_project()
        self.assertEqual(after["status"], "error")
        self.assertIn("HTTP 502", after["error"])
        self.assertEqual(after["extras"], before["extras"])
        self.assertEqual(after["revision"], before["revision"])
        self.fetch_hook = None
        healed = self.run_project()
        self.assertEqual((healed["status"], healed["error"], healed["revision"]), ("ready", None, before["revision"] + 1))

    def test_a_linear_failure_on_the_first_run_stores_an_error_without_extras(self):
        self.fetch_hook = lambda: (_ for _ in ()).throw(SystemExit("error: no key"))
        snap = self.run_project()
        self.assertEqual((snap["status"], snap["extras"], snap["revision"]), ("error", None, 0))

    def test_a_save_during_a_run_drops_the_stale_result_and_reruns(self):
        def save_once():
            self.fetch_hook = None
            atlas_config.set_delivery(SLUG, OTHER_MODEL, path=self.cfg)      # no model_saved() call: the hash check catches it
        self.fetch_hook = save_once
        self.jobs.enqueue(SLUG)
        self.assertTrue(self.jobs.run_next())
        self.assertEqual(self.jobs.snapshot(SLUG)["revision"], 0)             # the stale result was not stored
        self.assertEqual(self.jobs.queue_snapshot(), [SLUG])                   # and the project is queued again
        self.jobs.drain()
        snap = self.jobs.snapshot(SLUG)
        self.assertEqual(snap["revision"], 1)
        self.assertEqual(snap["extras"]["model_hash"], delivery_job.model_hash(delivery.normalize_model(OTHER_MODEL)))
        self.assertEqual(snap["extras"]["delivery"]["A-1"]["level"], "staging")
        self.assertEqual(snap["extras"]["delivery"]["A-2"]["level"], "prod")
        self.assertEqual(snap["extras"]["delivery"]["A-1"]["prs"][0]["branches"], {"develop": True, "main": False})

    def test_a_save_queued_while_the_project_runs_is_not_lost(self):
        def save_and_notify():
            self.fetch_hook = None
            self.jobs.model_saved(SLUG)                                      # the project is running, not queued
        self.fetch_hook = save_and_notify
        self.run_project()
        self.assertEqual(self.fetches, 2)

    def test_a_malformed_config_fails_one_job_and_the_next_job_runs(self):
        doc = json.loads(self.cfg.read_text(encoding="utf-8"))
        doc["projects"]["broken"] = {"delivery": {"stages": [{"id": "open", "label": "", "branches": []}]}}
        doc["projects"]["fine"] = {"delivery": MODEL}
        self.cfg.write_text(json.dumps(doc), encoding="utf-8")
        self.jobs.enqueue("broken")
        self.jobs.enqueue("fine")
        self.jobs.drain()
        broken, fine = self.jobs.snapshot("broken"), self.jobs.snapshot("fine")
        self.assertEqual(broken["status"], "error")
        self.assertIn("delivery model", broken["error"])
        self.assertEqual((fine["status"], fine["revision"]), ("ready", 1))

    def test_any_exception_is_stored_and_the_worker_goes_on_but_a_keyboard_interrupt_is_not_swallowed(self):
        self.fetch_hook = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        snap = self.run_project()
        self.assertEqual(snap["status"], "error")
        self.assertIn("RuntimeError: boom", snap["error"])
        self.fetch_hook = lambda: (_ for _ in ()).throw(KeyboardInterrupt())
        self.jobs.enqueue(SLUG)
        with self.assertRaises(KeyboardInterrupt):
            self.jobs.drain()

    def test_the_thread_survives_a_failing_job_and_runs_the_next_one(self):
        self.fetch_hook = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        self.jobs.start()
        self.jobs.enqueue("first")
        self.fetch_hook = None
        self.jobs.enqueue("second")
        deadline = time.time() + 5
        while self.jobs.snapshot("second")["status"] != "ready" and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.jobs.snapshot("second")["status"], "ready")
        self.assertTrue(self.jobs.thread.is_alive())


class SecretsTest(JobCase):
    def dump(self):
        rows = []
        for table in ("delivery_snapshot", "pr_cache"):
            rows += [tuple(r) for r in self.store.conn().execute("SELECT * FROM %s" % table)]
        return json.dumps(rows, default=str)

    def test_tokens_never_reach_a_column_or_a_message(self):
        saved = {k: os.environ.get(k) for k in TOKENS}
        os.environ.update(TOKENS)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        self.run_project()
        self.down.add("bitbucket")
        self.run_project()
        self.fetch_hook = lambda: (_ for _ in ()).throw(SystemExit(
            "error: Linear refused %s then %s then Bearer %s" % (TOKENS["LINEAR_API_KEY"], TOKENS["GH_TOKEN"], "abcdef123456")))
        snap = self.run_project()
        self.assertEqual(snap["status"], "error")
        everything = self.dump() + json.dumps(snap)
        for name, value in TOKENS.items():
            self.assertNotIn(value, everything, name)
        self.assertNotIn("abcdef123456", everything)
        self.assertIn("Linear refused", snap["error"])


class StoreTest(unittest.TestCase):
    def test_the_tables_are_created_without_a_migration_and_twice_is_harmless(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.sqlite")
            first = linear_store.Store(path)
            first.save_snapshot("s", "{}", "2026-01-01T00:00:00Z", "[]")
            second = linear_store.Store(path)                      # CREATE TABLE IF NOT EXISTS: data survives
            self.assertEqual(second.snapshot_row("s")["revision"], 1)
            tables = {r[0] for r in second.conn().execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"delivery_snapshot", "pr_cache"} <= tables)

    def test_pr_cache_refuses_a_pr_without_a_merge_commit(self):
        store = linear_store.Store(":memory:")
        store.pr_cache_put("github", "o/r", 1, "main", None)
        self.assertIsNone(store.pr_cache_get("github", "o/r", 1))


if __name__ == "__main__":
    unittest.main()
