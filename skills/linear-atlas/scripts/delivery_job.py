"""delivery_job.py: resolves where each ticket's pull requests have landed, in the background of `serve`.

Asking Bitbucket or GitHub "is this commit in main?" for every PR of a project takes a while, so one worker
thread does it and the page reads the stored snapshot (table `delivery_snapshot` of the store). Made-up
example: opening the Livraison view of a 120-ticket project queues one run at once; the page shows "pending",
then the result; ten minutes later the job re-checks containment, so a PR that reached `main` meanwhile moves
from "staging" to "prod" without anyone clicking.

When a project is queued
  * `open_project(slug)`  its first /report in this process: queued at once (no wait for an interval);
                          from then on it is queued again every `interval` seconds (default 600);
  * `refresh(slug)`       the page's Refresh (`refresh=1`);
  * `model_saved(slug)`   a delivery model was saved (the model is part of the answer).
There are no routes here: the HTTP layer calls these methods and `snapshot(slug)`.

A run
  1. reads the project's saved model (`atlas_config.get_delivery`, else `delivery.default_model()`) and hashes it;
  2. reads Linear (`delivery.fetch_extras`): each ticket's attachment urls;
  3. resolves every pull request with `delivery.pr_level` through FRESH providers (a provider that failed in
     one run is tried again in the next; provider caches never outlive a run). The `pr_cache` table keeps the
     facts of MERGED pull requests (destination, merge commit), which never change; containment in the
     branches and tags is re-checked every run;
  3b. a provider that failed AT RUNTIME (Bitbucket 401, GitHub quota...) keeps each of its PRs' previous entry
     (marked `stale`, with a warning), but only when the previous snapshot used the same model hash; otherwise
     the PR is UNKNOWN. A provider never configured leaves its PRs UNKNOWN, as the CLI does;
  4. only then computes each ticket's `level` / `partial` (the rule of `delivery.ticket_delivery`) over the
     entries that are left, restored ones included;
  5. if the model changed while the run was going, drops the result and queues the project again.

Any failure (Linear down, a malformed config, a bug) is stored as `status=error` with the previous result
kept, and the worker goes on with the queue. Tokens never reach a column or a message: errors are scrubbed.
Standard library only.
"""
import collections
import datetime
import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import atlas_config
import linear_deps as ld

# `python -I` drops the script directory from sys.path; atlas_config already put the delivery resolver's there.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "linear-project-artifact" / "scripts"))
import delivery  # noqa: E402

DEFAULT_INTERVAL = 600
MAX_ERROR_CHARS = 500
DRAIN_LIMIT = 50
SECRET_ENV = ("LINEAR_API_KEY", "GH_TOKEN", "GITHUB_TOKEN", "BB_TOKEN", "BB_PASSWORD")
SECRET_SHAPES = re.compile(r"(lin_(?:api|oauth)_\w+|gh[pousr]_\w+|github_pat_\w+|(?:Bearer|Basic)\s+[\w.~+/=-]+)")


def scrub(text):
    """`text` without anything that looks like a credential: the environment's secrets and well-known shapes."""
    text = str(text)
    for name in SECRET_ENV:
        value = os.environ.get(name)
        if value and len(value) >= 4:
            text = text.replace(value, "***")
    return SECRET_SHAPES.sub("***", text)


def model_hash(model):
    """Short stable hash of a normalised delivery model: what a snapshot says it was computed with."""
    raw = json.dumps(model, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def ticket_aggregate(entries, model):
    """A ticket's delivery from its PR entries: the rule of `delivery.ticket_delivery` (lowest live level,
    `partial` when they differ, "none" without a live PR), applied AFTER the per-PR fallback."""
    live = [e["level"] for e in entries if e.get("level")]
    if not live:
        return {"level": "none", "partial": False, "prs": entries}
    order = delivery.levels_of(model)
    ranks = [order.index(level) for level in live]
    return {"level": order[min(ranks)], "partial": min(ranks) != max(ranks), "prs": entries}


class CachedProvider:
    """A provider whose `pull_request` answers MERGED pull requests from the `pr_cache` table. Containment
    (`contains`) and tags (`tag_commits`) always go to the host: the branches move, the merge commit does not."""

    def __init__(self, inner, kind, store):
        self.inner, self.kind, self.store = inner, kind, store

    def pull_request(self, ref, number):
        repo = "%s/%s" % ref
        hit = self.store.pr_cache_get(self.kind, repo, number)
        if hit:
            return {"state": "MERGED", "dest": hit["dest"], "commit": hit["merge_commit"]}
        info = self.inner.pull_request(ref, number)
        if info and info.get("state") == "MERGED" and info.get("commit"):
            self.store.pr_cache_put(self.kind, repo, number, info.get("dest"), info["commit"])
        return info

    def tag_commits(self, ref, glob):
        return self.inner.tag_commits(ref, glob)

    def contains(self, ref, commit, branch):
        return self.inner.contains(ref, commit, branch)


class DeliveryJobs:
    """The queue, the worker thread and the runs. `fetch(slug)` returns Linear's extras {ticket: {"attachments": [...]}}
    (default: `delivery.fetch_extras` on `api_url`); `factories` {kind: callable -> provider or None} replaces the
    real providers (tests); `clock` is injectable for the interval."""

    def __init__(self, store, api_url=None, workspace=None, interval=DEFAULT_INTERVAL, config_path=None,
                 creds_path=None, fetch=None, factories=None, clock=time.monotonic):
        self.store, self.interval, self.config_path, self.clock = store, interval, config_path, clock
        self.fetch = fetch or (lambda slug: delivery.fetch_extras(ld, workspace, slug, api_url=api_url))
        self.factories = factories if factories is not None else delivery.Clients(creds_path).factories
        self.cv = threading.Condition()
        self.queue = collections.deque()
        self.queued = set()               # waiting slugs only: the one being run is NOT in it, so a save during a run re-queues
        self.opened = {}                  # slug -> clock() of its last enqueue, for the interval
        self.running = None
        self.run_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None

    # ---- what the HTTP layer calls -----------------------------------------------------------

    def open_project(self, slug):
        """The page asked for the project's delivery: queued at once the first time, then by the interval."""
        with self.cv:
            first = slug not in self.opened
            self.opened[slug] = self.clock()
            if first:
                self._enqueue(slug)

    def refresh(self, slug):
        """The page's Refresh: like a model save, the snapshot reads `pending` at once (the previous result and its
        revision are kept) and a run is queued, so the page waits for revision + 1 instead of showing stale data."""
        self.store.mark_snapshot_pending(slug)
        self.enqueue(slug)

    def model_saved(self, slug):
        """A delivery model was saved: the snapshot reads `pending` from now on (before any run), and a run is queued."""
        self.store.mark_snapshot_pending(slug)
        self.enqueue(slug)

    def enqueue(self, slug):
        with self.cv:
            self._enqueue(slug)

    def snapshot(self, slug):
        """{status, revision, resolved_at, error, warnings, extras, running, queued}; `pending` before any result."""
        row = self.store.snapshot_row(slug) or {}
        extras = row.get("extras_json")
        with self.cv:
            running, queued = self.running == slug, slug in self.queued
        return {"status": row.get("status") or "pending", "revision": row.get("revision") or 0,
                "resolved_at": row.get("resolved_at"), "error": row.get("error"),
                "warnings": json.loads(row.get("warnings_json") or "[]"),
                "extras": json.loads(extras) if extras else None, "running": running, "queued": queued}

    # ---- queue and worker ----------------------------------------------------------------------

    def _enqueue(self, slug):                       # caller holds self.cv
        if slug in self.opened:
            self.opened[slug] = self.clock()
        if slug in self.queued:
            return
        self.queued.add(slug)
        self.queue.append(slug)
        self.store.ensure_snapshot_row(slug)
        self.cv.notify_all()

    def queue_snapshot(self):
        with self.cv:
            return list(self.queue)

    def enqueue_due(self):
        """Queue the opened projects whose last enqueue is `interval` seconds old."""
        with self.cv:
            self._enqueue_due()

    def _enqueue_due(self):                         # caller holds self.cv
        if self.interval <= 0:
            return
        now = self.clock()
        for slug, last in list(self.opened.items()):
            if now - last >= self.interval:
                self._enqueue(slug)

    def _seconds_to_next_due(self):                 # caller holds self.cv
        if self.interval <= 0 or not self.opened:
            return None
        return max(0.05, min(self.opened.values()) + self.interval - self.clock())

    def _take(self, block):
        with self.cv:
            while not self.stop_event.is_set():
                self._enqueue_due()
                if self.queue:
                    slug = self.queue.popleft()
                    self.queued.discard(slug)
                    self.running = slug
                    return slug
                if not block:
                    return None
                self.cv.wait(self._seconds_to_next_due())
            return None

    def run_next(self):
        """Run the next queued project in the calling thread; False when the queue is empty."""
        slug = self._take(block=False)
        if slug is None:
            return False
        self.run_once(slug)
        return True

    def drain(self):
        """Run everything queued, re-queued projects included (tests, and a daemon with no thread)."""
        for _ in range(DRAIN_LIMIT):
            if not self.run_next():
                return

    def start(self):
        if self.thread:
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._loop, name="delivery-job", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        with self.cv:
            self.cv.notify_all()
        thread, self.thread = self.thread, None
        if thread and thread is not threading.current_thread():
            thread.join(timeout=10)

    def _loop(self):
        while not self.stop_event.is_set():
            slug = self._take(block=True)
            if slug is not None:
                self.run_once(slug)

    # ---- one job ---------------------------------------------------------------------------------

    def run_once(self, slug):
        """One job inside the catch-all boundary: anything but a KeyboardInterrupt becomes `status=error`."""
        try:
            with self.run_lock:
                self._run(slug)
        except KeyboardInterrupt:
            raise
        except BaseException as exc:                 # SystemExit included: Linear trouble is reported that way
            message = scrub("%s: %s" % (type(exc).__name__, exc) if not isinstance(exc, SystemExit) else exc)
            try:
                self.store.fail_snapshot(slug, message[:MAX_ERROR_CHARS])
            except Exception as store_exc:           # the store itself is down: nothing more to keep
                print("delivery job: could not record the error of %s: %s" % (slug, scrub(store_exc)), file=sys.stderr)
        finally:
            with self.cv:
                self.running = None

    def current_model(self, slug):
        """(normalised model, hash) of what the config says now; a malformed config raises ConfigError."""
        model = atlas_config.get_delivery(slug, self.config_path) or delivery.default_model()
        return model, model_hash(model)

    def model_source(self, slug):
        """"config" when the project declares its model, else "default" (the page then says so)."""
        return "config" if atlas_config.get_delivery(slug, self.config_path) else "default"

    def _previous(self, slug):
        row = self.store.snapshot_row(slug) or {}
        return json.loads(row["extras_json"]) if row.get("extras_json") else None

    def _clients(self):
        """Fresh providers for one run, each behind the merged-PR cache; a factory returning None stays "not configured"."""
        def wrapped(kind, factory):
            def build():
                inner = factory()
                return CachedProvider(inner, kind, self.store) if inner is not None else None
            return build
        return delivery.Clients(factories={kind: wrapped(kind, f) for kind, f in self.factories.items()})

    def _run(self, slug):
        model, digest = self.current_model(slug)
        source = self.model_source(slug)
        previous = self._previous(slug)
        reuse = previous if previous and previous.get("model_hash") == digest else None
        kept = {p["url"]: p for d in (reuse or {}).get("delivery", {}).values() for p in d.get("prs", []) if p.get("url")}
        attachments = delivery.attachments_of(self.fetch(slug))
        clients = self._clients()
        configured = clients.any_available()
        memo, warnings = {}, []
        out = {}
        for ticket, urls in sorted(attachments.items()):
            entries, seen = [], set()
            for pr in (delivery.parse_pr_url(u) for u in urls):
                if not pr or pr in seen:
                    continue
                seen.add(pr)
                if pr not in memo:
                    memo[pr] = self._entry(pr, clients, model, kept, warnings)
                entries.append(memo[pr])
            out[ticket] = ticket_aggregate(entries, model)
        for kind in sorted(clients.not_configured):
            warnings.append({"code": "provider_not_configured", "provider": kind,
                             "reason": scrub(delivery.Clients.reason_not_configured(kind))})
        if self.current_model(slug)[1] != digest or self.model_source(slug) != source:    # saved while we were running: this result answers an old question
            self.enqueue(slug)
            return
        resolved_at = now_iso()
        extras = {"resolved": configured, "model": model, "model_source": source, "model_hash": digest, "delivery": out, "resolved_at": resolved_at}
        self.store.save_snapshot(slug, json.dumps(extras, ensure_ascii=False), resolved_at, json.dumps(warnings, ensure_ascii=False))

    @staticmethod
    def _entry(pr, clients, model, kept, warnings):
        """One PR's entry, with the fallback for a provider that failed at runtime (before any ticket aggregate)."""
        entry = delivery.pr_level(pr, clients, model)
        if entry.get("unavailable") != "runtime_failure":
            return entry
        previous = kept.get(entry["url"])
        restorable = previous is not None and previous.get("state") != "UNKNOWN"
        warnings.append({"code": "provider_failed", "provider": pr[0], "pr": entry["url"],
                         "reason": scrub(clients.failed.get(pr[0], "failed")), "kept_previous": restorable})
        if previous is None or not restorable:
            return entry
        return dict(previous, stale=True, unavailable="runtime_failure")
