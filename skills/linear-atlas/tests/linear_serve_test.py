"""Tests for scripts/linear_serve.py: the filters, the project cache and the local HTTP server.

Run through run-linear-deps-in-docker.sh. No network: the Linear fetch is replaced by a fixture.
"""
import http.client
import http.server
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import xml.dom.minidom as minidom

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import atlas_config  # noqa: E402
import delivery_job  # noqa: E402
import linear_deps as ld  # noqa: E402
import linear_serve as ls  # noqa: E402
import linear_store  # noqa: E402

MILESTONES = os.path.join(HERE, "fixtures", "linear-deps-milestones.json")


def load():
    with open(MILESTONES, encoding="utf-8") as fh:
        return json.load(fh)


def labelled():
    data = load()
    for n, issue in enumerate(data["issues"]):
        issue["labels"] = [{"name": "api" if n % 2 else "ui", "group": "Area"}]
        issue["priority"] = n % 5                      # 0 none, 1 urgent ... 4 low
        issue["priority_name"] = ld.PRIORITY_NAMES[n % 5]
    return data


SLUG = "484d7fc79130"
PROJECT_URL = "https://linear.app/acme/project/p-" + SLUG
VALID_MODEL = {"stages": [{"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
                          {"id": "prod", "label": "En prod", "branches": ["main"]}]}


class DeliveryRoutesTest(unittest.TestCase):
    """GET/PUT /api/delivery-model, GET /api/delivery, GET /report: one server, a file-backed store and config."""
    SAVED = ("cache", "workspace", "allowed_hosts", "delivery", "config_path")

    @classmethod
    def setUpClass(cls):
        cls.saved = {k: getattr(ls.Handler, k) for k in cls.SAVED}
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ls.Handler)
        cls.port = cls.srv.server_address[1]
        ls.Handler.allowed_hosts = ("localhost:%d" % cls.port, "127.0.0.1:%d" % cls.port)
        ls.Handler.workspace = "acme"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        for k, v in cls.saved.items():
            setattr(ls.Handler, k, v)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = os.path.join(self.tmp.name)
        self.store = linear_store.Store(os.path.join(root, "t.sqlite"))
        self.cfg = os.path.join(root, "config.json")
        self.fetched, self.linear_down = [], None
        self.jobs = delivery_job.DeliveryJobs(self.store, fetch=lambda slug: {"MS-1": {"attachments": []}},
                                              config_path=self.cfg, factories={})
        self.addCleanup(self.jobs.stop)
        ls.Handler.cache = ls.ProjectCache("x", fetch=self.backfill)
        ls.Handler.delivery, ls.Handler.config_path = self.jobs, self.cfg

    def backfill(self, slug):
        """What syncer.ensure does in serve: the project row only exists once the cache fetched it."""
        self.fetched.append(slug)
        if self.linear_down:
            raise SystemExit(self.linear_down)
        self.store.apply_project({"id": "pid", "slugId": slug, "name": "Staging then production (made up)",
                                  "url": PROJECT_URL, "state": "started"})
        return load()

    def call(self, method, path, body=None, host=None, origin=None, ctype="application/json", raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        headers = {"Host": host or "127.0.0.1:%d" % self.port}
        if method == "PUT":
            headers["Content-Type"] = ctype
        if origin:
            headers["Origin"] = origin
        payload = raw if raw is not None else (json.dumps(body) if body is not None else None)
        conn.request(method, path, body=payload, headers=headers)
        r = conn.getresponse()
        text = r.read().decode("utf-8")
        conn.close()
        return r.status, r.getheader("Content-Type"), text

    def jcall(self, *a, **kw):
        status, ctype, text = self.call(*a, **kw)
        self.assertIn("application/json", ctype)
        return status, json.loads(text)

    def put(self, body, **kw):
        return self.jcall("PUT", "/api/delivery-model?project=" + SLUG, body, **kw)

    # ---- GET /api/delivery-model -------------------------------------------------------------

    def test_model_defaults_to_one_main_stage_and_says_so(self):
        status, out = self.jcall("GET", "/api/delivery-model?project=" + SLUG)
        self.assertEqual(status, 200)
        self.assertEqual(out["source"], "default")
        self.assertEqual([s["id"] for s in out["model"]["stages"]], ["main"])

    def test_a_saved_model_is_read_back_from_the_config(self):
        atlas_config.set_delivery(SLUG, VALID_MODEL, path=self.cfg)
        status, out = self.jcall("GET", "/api/delivery-model?project=" + SLUG)
        self.assertEqual((status, out["source"]), (200, "config"))
        self.assertEqual([s["id"] for s in out["model"]["stages"]], ["staging", "prod"])

    def test_a_malformed_config_answers_500_with_its_message(self):
        with open(self.cfg, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        status, out = self.jcall("GET", "/api/delivery-model?project=" + SLUG)
        self.assertEqual(status, 500)
        self.assertIn("not valid JSON", out["error"])

    def test_a_project_is_required_and_must_look_like_a_slug_id(self):
        self.assertEqual(self.jcall("GET", "/api/delivery-model")[0], 400)
        self.assertEqual(self.jcall("GET", "/api/delivery?project=")[0], 400)
        self.assertEqual(self.jcall("GET", "/api/delivery-model?project=../../etc")[0], 400)
        self.assertEqual(self.put(VALID_MODEL.copy(), host="127.0.0.1:%d" % self.port)[0], 200)   # control: slug in the URL is fine
        status, _ = self.jcall("PUT", "/api/delivery-model?project=a%2Fb", VALID_MODEL)
        self.assertEqual(status, 400)

    # ---- PUT /api/delivery-model -------------------------------------------------------------

    def test_a_valid_put_stores_the_model_and_the_snapshot_reads_pending_right_after(self):
        self.jobs.enqueue(SLUG)
        self.jobs.drain()
        self.assertEqual(self.jcall("GET", "/api/delivery?project=" + SLUG)[1]["status"], "ready")
        status, out = self.put(VALID_MODEL)
        self.assertEqual((status, out["source"]), (200, "config"))
        self.assertEqual([s["id"] for s in out["model"]["stages"]], ["staging", "prod"])
        self.assertEqual(atlas_config.get_delivery(SLUG, self.cfg)["stages"][0]["branches"], ["develop", "main"])
        status, body = self.jcall("GET", "/api/delivery?project=" + SLUG)
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "pending")
        self.assertEqual(set(body), {"status", "revision", "resolved_at", "error", "warnings"})
        self.assertEqual(self.jobs.queue_snapshot(), [SLUG])             # and the job is queued to answer it
        self.jobs.drain()
        self.assertEqual(self.jcall("GET", "/api/delivery?project=" + SLUG)[1]["status"], "ready")

    def test_a_put_wrapped_like_the_get_answer_is_accepted(self):
        self.assertEqual(self.put({"model": VALID_MODEL})[0], 200)
        self.assertEqual(atlas_config.get_delivery(SLUG, self.cfg)["stages"][1]["id"], "prod")

    def test_an_invalid_model_answers_400_with_the_validators_text_and_writes_nothing(self):
        status, out = self.put({"stages": [{"id": "done", "label": "Done", "branches": ["main"]}]})
        self.assertEqual(status, 400)
        self.assertIn("stages[0].id", out["error"])
        self.assertIn("done", out["error"])
        self.assertIsNone(atlas_config.get_delivery(SLUG, self.cfg))
        self.assertEqual(self.jobs.queue_snapshot(), [])
        self.assertEqual(self.put(["not", "an", "object"])[0], 400)
        self.assertEqual(self.put(None, raw="{broken")[0], 400)
        self.assertEqual(self.put(None, raw="null")[0], 400)

    def test_a_put_from_a_foreign_origin_or_host_is_403_and_writes_nothing(self):
        self.assertEqual(self.put(VALID_MODEL, origin="http://evil.example")[0], 403)
        self.assertEqual(self.put(VALID_MODEL, host="evil.example")[0], 403)
        self.assertIsNone(atlas_config.get_delivery(SLUG, self.cfg))

    def test_a_put_with_another_content_type_is_415(self):
        self.assertEqual(self.put(VALID_MODEL, ctype="text/plain")[0], 415)

    def test_a_body_over_64_kib_is_413_not_silently_truncated(self):
        big = {"stages": VALID_MODEL["stages"], "code_types": ["T"] * 20000}
        self.assertGreater(len(json.dumps(big)), 64 * 1024)
        status, out = self.put(big)
        self.assertEqual(status, 413)
        self.assertIn("64 KiB", out["error"])
        self.assertIsNone(atlas_config.get_delivery(SLUG, self.cfg))
        just_under = {"stages": VALID_MODEL["stages"], "code_types": ["T"] * 12000}
        self.assertLess(len(json.dumps(just_under)), 64 * 1024)
        self.assertEqual(self.put(just_under)[0], 200)

    def test_a_put_on_a_malformed_config_answers_500_and_leaves_the_file(self):
        with open(self.cfg, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        status, out = self.put(VALID_MODEL)
        self.assertEqual(status, 500)
        self.assertIn("not valid JSON", out["error"])
        with open(self.cfg, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "{not json")

    # ---- GET /api/delivery -------------------------------------------------------------------

    def test_delivery_status_is_pending_before_any_run_then_ready_with_a_revision(self):
        status, out = self.jcall("GET", "/api/delivery?project=" + SLUG)
        self.assertEqual((status, out["status"], out["revision"], out["error"], out["warnings"]), (200, "pending", 0, None, []))
        self.jobs.enqueue(SLUG)
        self.jobs.drain()
        out = self.jcall("GET", "/api/delivery?project=" + SLUG)[1]
        self.assertEqual((out["status"], out["revision"]), ("ready", 1))
        self.assertTrue(out["resolved_at"])

    # ---- GET /report -------------------------------------------------------------------------

    def test_a_model_without_stages_is_not_saved(self):
        for body in ({}, {"code_types": ["Bug"]}, {"model": {}}):
            with self.subTest(body=body):
                self.assertEqual(self.put(body)[0], 400)
        self.assertEqual(self.jcall("GET", "/api/delivery-model?project=" + SLUG)[1]["source"], "default")

    def test_report_says_when_the_model_is_not_declared(self):
        notice = '"undeclared": true'
        self.call("GET", "/report?project=" + SLUG)
        self.jobs.drain()
        self.assertIn(notice, self.call("GET", "/report?project=" + SLUG)[2])
        self.put(VALID_MODEL)
        self.jobs.drain()
        self.assertIn('"undeclared": false', self.call("GET", "/report?project=" + SLUG)[2])

    def test_report_backfills_the_project_first_and_asks_for_a_run(self):
        self.assertIsNone(self.store.project_row(SLUG))                   # never opened in the graph view
        status, ctype, html = self.call("GET", "/report?project=" + SLUG)
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertEqual(self.fetched, [SLUG])
        self.assertIsNotNone(self.store.project_row(SLUG))
        self.assertIn("résolution en cours", html)
        self.assertEqual(self.jobs.queue_snapshot(), [SLUG])              # the first /report queues the run at once

    def test_report_renders_the_page_from_the_snapshot(self):
        self.call("GET", "/report?project=" + SLUG)
        self.jobs.drain()
        status, ctype, html = self.call("GET", "/report?project=" + SLUG)
        self.assertEqual(status, 200)
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn("<title>Staging then production (made up)</title>", html)
        payload = json.loads(html.split('id="payload">')[1].split("</script>")[0].replace("<\\/", "</"))
        self.assertIn("resolved", payload["delivery"])
        self.assertEqual(payload["nodes"]["MS-1"]["url"].split("/")[2], "linear.app")
        self.assertEqual(payload["url"], PROJECT_URL)
        self.assertNotIn("__PAYLOAD__", html)
        self.assertIn("SERVER = 'Linear'", html)

    def test_report_after_a_model_save_waits_instead_of_showing_the_old_model(self):
        self.call("GET", "/report?project=" + SLUG)
        self.jobs.drain()
        self.put(VALID_MODEL)
        self.assertIn("résolution en cours", self.call("GET", "/report?project=" + SLUG)[2])
        self.jobs.drain()
        html = self.call("GET", "/report?project=" + SLUG)[2]
        self.assertNotIn("résolution en cours", html)
        self.assertIn("En staging", html)

    def test_refresh_on_a_ready_snapshot_reads_pending_then_the_next_run_stores_the_next_revision(self):
        ls.Handler.cache = ls.ProjectCache("x", fetch=self.backfill,      # the wiring serve_main builds
                                           on_refresh=ls.chain_refresh(self.jobs, lambda slug: None))
        self.call("GET", "/report?project=" + SLUG)
        self.jobs.drain()
        before = self.jcall("GET", "/api/delivery?project=" + SLUG)[1]
        self.assertEqual((before["status"], before["revision"]), ("ready", 1))
        status, _, html = self.call("GET", "/report?project=" + SLUG + "&refresh=1")
        self.assertEqual(status, 200)
        self.assertIn("résolution en cours", html)                         # not the stale page
        self.assertNotIn("refresh=1", html)                                # the self-reload must not queue a run again
        self.assertEqual(self.jobs.queue_snapshot(), [SLUG])
        mid = self.jcall("GET", "/api/delivery?project=" + SLUG)[1]
        self.assertEqual((mid["status"], mid["revision"]), ("pending", 1))
        self.jobs.drain()
        after = self.jcall("GET", "/api/delivery?project=" + SLUG)[1]
        self.assertEqual((after["status"], after["revision"]), ("ready", 2))
        self.assertNotIn("résolution en cours", self.call("GET", "/report?project=" + SLUG)[2])

    def test_the_waiting_page_reloads_the_plain_report_url(self):
        self.call("GET", "/report?project=" + SLUG)
        html = self.call("GET", "/report?project=" + SLUG)[2]
        self.assertIn('content="3;url=/report?project=%s"' % SLUG, html)

    def test_report_shows_the_error_when_the_first_run_failed(self):
        def boom(slug):
            raise SystemExit("error: Linear answered HTTP 502 <b>x</b>")
        self.jobs.fetch = boom
        self.call("GET", "/report?project=" + SLUG)
        self.jobs.drain()
        status, _, html = self.call("GET", "/report?project=" + SLUG)
        self.assertEqual(status, 200)
        self.assertIn("HTTP 502", html)
        self.assertNotIn("<b>x</b>", html)                                  # escaped
        self.assertNotIn("résolution en cours", html)

    def test_report_keeps_the_previous_page_when_a_later_run_fails(self):
        self.call("GET", "/report?project=" + SLUG)
        self.jobs.drain()
        self.jobs.fetch = lambda slug: (_ for _ in ()).throw(SystemExit("error: Linear is down"))
        self.jobs.refresh(SLUG)
        self.jobs.drain()
        self.assertEqual(self.jcall("GET", "/api/delivery?project=" + SLUG)[1]["status"], "error")
        self.assertIn("<title>Staging", self.call("GET", "/report?project=" + SLUG)[2])

    def test_report_never_renders_from_a_missing_row(self):
        self.linear_down = "error: Linear answered HTTP 401"
        status, out = self.jcall("GET", "/report?project=" + SLUG)
        self.assertEqual(status, 502)
        self.assertIn("401", out["error"])
        self.linear_down = None
        ls.Handler.cache = ls.ProjectCache("x", fetch=lambda slug: load())    # a fetch that never stores the row
        status, out = self.jcall("GET", "/report?project=" + SLUG)
        self.assertEqual(status, 404)

    def test_report_requires_a_project(self):
        self.assertEqual(self.jcall("GET", "/report")[0], 400)

    # ---- without the cache -------------------------------------------------------------------

    def test_without_the_cache_every_delivery_route_says_so_with_a_503(self):
        ls.Handler.delivery = None
        for method, path in (("GET", "/api/delivery-model?project=" + SLUG), ("GET", "/api/delivery?project=" + SLUG),
                             ("GET", "/report?project=" + SLUG), ("PUT", "/api/delivery-model?project=" + SLUG)):
            status, out = self.jcall(method, path, VALID_MODEL if method == "PUT" else None)
            self.assertEqual(status, 503, path)
            self.assertIn("vue Livraison indisponible sans cache", out["error"])
        self.assertEqual(self.jcall("PUT", "/api/delivery-model?project=" + SLUG, VALID_MODEL, origin="http://evil.example")[0], 403)


class RefreshHookTest(unittest.TestCase):
    def test_refresh_queues_the_delivery_run_even_when_the_linear_reread_fails(self):
        calls = []

        class Jobs:
            def refresh(self, slug):
                calls.append(("delivery", slug))

        def backfill(slug):
            calls.append(("backfill", slug))
            raise SystemExit("error: Linear is down")
        with self.assertRaises(SystemExit):
            ls.chain_refresh(Jobs(), backfill)("abc")
        self.assertEqual(calls, [("delivery", "abc"), ("backfill", "abc")])


class FilterTest(unittest.TestCase):
    def test_no_filter_keeps_everything(self):
        data = load()
        self.assertEqual(ls.filter_data(data, None, None)["issues"], data["issues"])

    def test_milestone_filter_keeps_only_its_issues(self):
        out = ls.filter_data(load(), {"Staging"}, None)
        self.assertTrue(out["issues"])
        self.assertEqual({i["milestone"] for i in out["issues"]}, {"Staging"})

    def test_empty_name_selects_issues_without_milestone(self):
        out = ls.filter_data(load(), {""}, None)
        self.assertEqual([i["identifier"] for i in out["issues"]], ["MS-5", "MS-9"])

    def test_label_filter_is_any_of(self):
        data = labelled()
        out = ls.filter_data(data, None, {"api"})
        self.assertEqual({i["identifier"] for i in out["issues"]},
                         {i["identifier"] for n, i in enumerate(data["issues"]) if n % 2})
        both = ls.filter_data(data, None, {"api", "ui"})
        self.assertEqual(len(both["issues"]), len(data["issues"]))

    def test_a_link_to_a_filtered_out_issue_becomes_external(self):
        data = load()
        out = ls.filter_data(data, {"Staging"}, None)
        gone = {i["identifier"] for i in data["issues"]} - {i["identifier"] for i in out["issues"]}
        for r in out["relations"]:
            for end in (r["from"], r["to"]):
                if end in gone:
                    self.assertIn(end, out["external"])
        graph = ld.build_graph(out, False, "drop", bands=True)
        self.assertGreaterEqual(graph["dropped"], 0)

    def test_neighbors_add_the_issues_one_blocking_link_away(self):
        data = load()
        plain = ls.filter_data(data, {"Production"}, None)
        self.assertEqual({i["identifier"] for i in plain["issues"]}, {"MS-3", "MS-4", "MS-8"})
        near = ls.filter_data(data, {"Production"}, None, neighbors=True)
        self.assertEqual({i["identifier"] for i in near["issues"]}, {"MS-3", "MS-4", "MS-6", "MS-8"})
        pairs = {(r["from"], r["to"]) for r in near["relations"]}
        self.assertIn(("MS-3", "MS-6"), pairs)          # seed to neighbor: kept
        self.assertNotIn(("MS-2", "MS-5"), pairs)       # neither end is a seed: left out

    def test_priority_filter_keeps_only_the_ticked_priorities(self):
        data = labelled()
        out = ls.filter_data(data, None, None, priorities={1, 2})
        self.assertEqual({i["priority"] for i in out["issues"]}, {1, 2})
        self.assertEqual(len(ls.filter_data(data, None, None, priorities={0})["issues"]),
                         len([i for i in data["issues"] if i["priority"] == 0]))

    def test_facets_list_priorities_urgent_first_and_none_last(self):
        f = ls.facets(labelled())
        self.assertEqual([p["value"] for p in f["priorities"]], [1, 2, 3, 4, 0])
        self.assertEqual(f["priorities"][0]["name"], "Urgent")
        self.assertEqual(sum(p["count"] for p in f["priorities"]), len(load()["issues"]))

    def test_issues_without_priority_data_count_as_none(self):
        f = ls.facets(load())                          # the fixture predates priorities
        self.assertEqual([p["value"] for p in f["priorities"]], [0])

    def test_priority_tints_the_card_background(self):
        data = labelled()
        graph = ld.build_graph(data, False, "drop", bands=True)
        svg = ld.render_svg(data, graph, "acme", False)
        minidom.parseString(svg)
        self.assertIn('id="pr1"', svg)                 # gradients are defined
        self.assertIn('fill="url(#pr1)"', svg)          # an urgent card uses it
        self.assertNotIn("url(#pr0)", svg)              # no priority: no tint
        self.assertIn("Priority: Urgent", svg)          # and the tooltip says it

    def test_cards_have_an_open_chip_and_the_click_pins_the_connections(self):
        data = labelled()
        graph = ld.build_graph(data, False, "drop", bands=True)
        svg = ld.render_svg(data, graph, "acme", False)
        minidom.parseString(svg)
        chips = re.findall(r'<g class="open" data-href="([^"]+)">', svg)
        self.assertTrue(chips)
        self.assertTrue(all(c.startswith("https://linear.app/acme/issue/") for c in chips))
        self.assertIn("Open in Linear", svg)
        self.assertIn("function pin(", svg)                 # the click focuses the connections
        self.assertIn("setTimeout", svg)                    # animated with timers: rAF stops in a hidden tab
        self.assertEqual(svg.count("<a "), svg.count('target="_blank"'))   # no script: still a plain link

    def test_neighbors_without_a_filter_change_nothing(self):
        data = load()
        self.assertEqual(ls.filter_data(data, None, None, neighbors=True)["issues"], data["issues"])

    def test_state_filter_matches_the_status_name_linear_shows(self):
        out = ls.filter_data(load(), None, None, states={"In Progress"})
        self.assertEqual([i["identifier"] for i in out["issues"]], ["MS-2"])

    def test_neighbours_of_a_status_filter_are_dimmed_copies(self):
        data = load()
        out = ls.filter_data(data, None, None, neighbors=True, states={"Done"})
        self.assertEqual({i["identifier"]: bool(i.get("context")) for i in out["issues"]},
                         {"MS-1": False, "MS-2": True})
        self.assertFalse(any("context" in i for i in data["issues"]))   # the cached input is never touched
        self.assertEqual(out["expandable"], {"MS-2": 1})                 # MS-5 waits behind MS-2

    def test_expand_unrolls_the_neighbours_of_a_card_with_their_links(self):
        out = ls.filter_data(load(), None, None, neighbors=True, states={"Done"}, expand=["MS-2"])
        self.assertEqual({i["identifier"] for i in out["issues"] if i.get("context")}, {"MS-2", "MS-5"})
        self.assertIn(("MS-2", "MS-5"), {(r["from"], r["to"]) for r in out["relations"]})
        self.assertEqual(out["expandable"], {})
        again = ls.filter_data(load(), None, None, neighbors=True, states={"Done"})
        self.assertNotIn("MS-5", {i["identifier"] for i in again["issues"]})   # reset = the base alone

    def test_expand_ignores_ids_outside_the_project(self):
        base = ls.filter_data(load(), None, None, neighbors=True, states={"Done"})
        out = ls.filter_data(load(), None, None, neighbors=True, states={"Done"}, expand=["OTHER-1", "NOPE"])
        self.assertEqual(out["issues"], base["issues"])

    def test_facets_list_statuses_in_workflow_order(self):
        f = ls.facets(load())
        self.assertEqual([(s["name"], s["count"]) for s in f["states"]],
                         [("Todo", 7), ("In Progress", 1), ("Done", 1)])

    def test_dimmed_cards_and_the_graph_glyph_only_in_the_served_view(self):
        data = load()
        svg = ls.render_filtered(data, "acme", None, None, False, False, True, states={"Done"})
        minidom.parseString(svg)
        self.assertIn('data-id="MS-2" class="ctx"', svg)
        self.assertNotIn('data-id="MS-1" class="ctx"', svg)
        self.assertIn('class="edge ctx"', svg)
        self.assertEqual(re.findall(r'class="grow" data-expand="([^"]+)"', svg), ["MS-2"])
        self.assertIn("linearExpand", svg)
        shown = ls.filter_data(data, None, None, True, states={"Done"})
        plain = ld.render_svg(shown, ld.build_graph(shown, False, "drop", bands=True), "acme", False)
        self.assertNotIn('class="grow"', plain)           # a standalone file cannot redraw itself

    def test_hover_previews_but_only_a_click_lights_the_chain(self):
        data = load()
        svg = ld.render_svg(data, ld.build_graph(data, False, "drop", bands=True), "acme", False)
        self.assertNotIn("if (!pinned) focus(", svg)
        self.assertIn("on click: direct link", svg)
        self.assertNotIn("on hover", svg)

    def test_facets_follow_project_order_and_count(self):
        f = ls.facets(labelled())
        self.assertEqual([m["name"] for m in f["milestones"]][:2], ["Staging", "Production"])
        self.assertEqual(sum(m["count"] for m in f["milestones"]), len(load()["issues"]))
        self.assertEqual({l["name"] for l in f["labels"]}, {"api", "ui"})


class CliEntryTest(unittest.TestCase):
    def test_serve_starts_under_isolated_mode(self):
        """`python -I` drops the script dir from sys.path; serve must still find linear_serve."""
        import subprocess
        script = os.path.join(HERE, "..", "scripts", "linear_deps.py")
        import tempfile
        home = tempfile.mkdtemp(prefix="linear-serve-home-")  # no ~/.config/linear in there
        env = {k: v for k, v in os.environ.items() if k != "LINEAR_API_KEY"}
        env.update(HOME=home, USERPROFILE=home)
        res = subprocess.run([sys.executable, "-I", script, "serve"], capture_output=True, text=True, env=env)
        self.assertNotIn("ModuleNotFoundError", res.stderr)
        self.assertIn("LINEAR_API_KEY", res.stderr)


class ServeConfigFlagTest(unittest.TestCase):
    def test_serve_config_flag_is_accepted_and_resolved(self):
        """--config is parsed by serve_main and wins over $LINEAR_ATLAS_CONFIG; the run then stops at the missing key."""
        import subprocess
        script = os.path.join(HERE, "..", "scripts", "linear_deps.py")
        home = tempfile.mkdtemp(prefix="linear-serve-home-")
        env = {k: v for k, v in os.environ.items() if k != "LINEAR_API_KEY"}
        env.update(HOME=home, USERPROFILE=home, LINEAR_ATLAS_CONFIG="/env/config.json")
        res = subprocess.run([sys.executable, "-I", script, "serve", "--config", "/cli/config.json"],
                             capture_output=True, text=True, env=env)
        self.assertNotIn("unrecognized arguments", res.stderr)
        self.assertNotIn("ModuleNotFoundError", res.stderr)
        self.assertIn("LINEAR_API_KEY", res.stderr)

    def test_serve_can_import_the_delivery_module_under_isolated_mode(self):
        import subprocess
        scripts = os.path.join(HERE, "..", "scripts")
        code = "import sys; sys.path.insert(0, %r); import linear_serve; import delivery, atlas_config; print('ok')" % scripts
        res = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(res.stdout.strip(), "ok", res.stderr)


class CacheTest(unittest.TestCase):
    def test_second_get_reuses_the_fetch_until_refresh(self):
        calls = []
        cache = ls.ProjectCache("x", fetch=lambda slug: calls.append(slug) or load())
        cache.get("p")
        cache.get("p")
        self.assertEqual(calls, ["p"])
        cache.get("p", refresh=True)
        self.assertEqual(calls, ["p", "p"])


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ls.Handler.cache = ls.ProjectCache("x", fetch=lambda slug: labelled())
        ls.Handler.workspace = "acme"
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ls.Handler)
        cls.port = cls.srv.server_address[1]
        ls.Handler.allowed_hosts = ("localhost:%d" % cls.port, "127.0.0.1:%d" % cls.port)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        conn.request("GET", path, headers={"Host": host or "127.0.0.1:%d" % self.port})
        r = conn.getresponse()
        return r.status, r.getheader("Content-Type"), r.read().decode("utf-8")

    def test_page_is_served(self):
        status, ctype, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn("graph.svg", body)

    def test_page_clears_a_srcdoc_before_drawing_again(self):
        """After "untick all" the iframe holds an empty srcdoc, which wins over src until it is removed."""
        _, _, body = self.get("/")
        self.assertLess(body.index("removeAttribute('srcdoc')"), body.index("$('view').src ="))

    def page(self):
        status, _, body = self.get("/")
        self.assertEqual(status, 200)
        return body

    def test_page_has_the_graph_livraison_switch_next_to_the_project_picker(self):
        body = self.page()
        picker, graph, deliv = (body.index(x) for x in ('id="project"', 'id="v-graph"', 'id="v-deliv"'))
        self.assertLess(picker, graph)
        self.assertLess(graph, deliv)
        self.assertLess(deliv, body.index("<main>"))                       # in the header, not in the view
        self.assertIn("Graphe", body)
        self.assertIn("Livraison", body)
        self.assertIn("aria-pressed", body)

    def test_livraison_view_is_an_iframe_on_report_following_the_picker(self):
        body = self.page()
        self.assertIn('id="report"', body)
        self.assertIn("'/report?project=' + encodeURIComponent(slug)", body)
        self.assertIn("refresh=1", body)
        # a project change while Livraison is shown reloads the report, not the graph
        self.assertIn("if (view.mode === 'deliv')", body)

    def test_livraison_polls_the_status_every_five_seconds_and_reloads_on_a_new_revision(self):
        body = self.page()
        self.assertIn("/api/delivery?project=", body)
        self.assertIn("setInterval(pollDelivery, 5000)", body)
        self.assertIn("clearInterval(view.timer)", body)                  # polling stops with the view
        self.assertIn("snap.revision !== view.rev", body)

    def test_banner_sits_outside_the_iframes_and_shows_pending_error_and_warnings(self):
        body = self.page()
        banner = body.index('id="banner"')
        self.assertLess(banner, body.index("<main>"))
        for needle in ("résolution en cours", "snap.status === 'pending'", "snap.status === 'error'", "snap.warnings", "textContent"):
            self.assertIn(needle, body)
        self.assertNotIn("banner').innerHTML", body)                      # server text never goes through innerHTML

    def test_editor_fields_and_endpoints(self):
        body = self.page()
        self.assertIn("Modèle de livraison", body)
        for ident in ('id="modelbtn"', 'id="editor"', 'id="e-stages"', 'id="e-addstage"', 'id="e-code"', 'id="e-untyped"',
                      'id="e-repos"', 'id="e-default"', 'id="e-save"', 'id="e-err"', 'id="e-close"'):
            self.assertIn(ident, body)
        for field in ("'id', st.id", "'label', st.label", "'branches', (st.branches || []).join(', ')", "'tag', st.tag || ''"):
            self.assertIn("field(", body)
            self.assertIn(field, body)                                    # stage rows: id, label, branches (comma separated), tag
        self.assertIn("/api/delivery-model?project=", body)
        self.assertIn("method: 'PUT'", body)
        self.assertIn("par défaut", body)
        self.assertIn("MAX_STAGES = 4", body)

    def test_editor_sends_repos_back_untouched_and_locks_referenced_stage_ids(self):
        body = self.page()
        self.assertIn("structuredClone(ed.model)", body)                   # every field the editor does not show is sent back
        self.assertIn("repoStageIds", body)
        self.assertIn(".disabled = locked", body)
        self.assertIn("référencée par un remplacement par dépôt", body)    # the tooltip saying why
        self.assertIn("e-err').textContent = e.message", body)             # the server's error text is shown as is

    def test_foreign_host_header_is_refused(self):
        self.assertEqual(self.get("/", host="evil.example")[0], 403)

    def post(self, body, host=None, origin=None, ctype="application/json"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        headers = {"Host": host or "127.0.0.1:%d" % self.port, "Content-Type": ctype}
        if origin:
            headers["Origin"] = origin
        conn.request("POST", "/api/projects", body=json.dumps(body), headers=headers)
        r = conn.getresponse()
        return r.status, json.loads(r.read().decode("utf-8"))

    def test_add_project_from_a_url_with_any_route_pins_it(self):
        import linear_store
        saved_gql, saved_key, saved_store = ld.gql, os.environ.get("LINEAR_API_KEY"), ls.PIN_STORE
        os.environ["LINEAR_API_KEY"] = "k"
        asked = []
        ld.gql = lambda api, key, q, v: (asked.append(v["id"]), {"project": {"name": "P", "slugId": "5842ed0c2bcd", "url": "u", "state": "started"}})[1]
        tmp = tempfile.mkdtemp()  # :memory: is one database per thread, the handler runs in its own
        ls.PIN_STORE = linear_store.Store(os.path.join(tmp, "t.sqlite"))
        try:
            for route in ("overview", "issues", "updates/all", "issues?filter=x"):
                url = "https://linear.app/acme/project/broker-pa-5842ed0c2bcd/" + route
                status, body = self.post({"url": url})
                self.assertEqual((status, body["slug"]), (200, "5842ed0c2bcd"), route)
            self.assertEqual(set(asked), {"5842ed0c2bcd"})
            self.assertEqual(ls.PIN_STORE.pins(), ["5842ed0c2bcd"])
        finally:
            ld.gql, ls.PIN_STORE = saved_gql, saved_store
            if saved_key is None:
                os.environ.pop("LINEAR_API_KEY", None)
            else:
                os.environ["LINEAR_API_KEY"] = saved_key

    def test_add_project_refuses_other_hosts_origins_and_content_types(self):
        url = {"url": "https://linear.app/acme/project/x-5842ed0c2bcd"}
        self.assertEqual(self.post(url, host="evil.example")[0], 403)
        self.assertEqual(self.post(url, origin="http://evil.example")[0], 403)
        self.assertEqual(self.post(url, ctype="text/plain")[0], 415)

    def test_add_project_without_the_cache_says_so(self):
        saved, ls.PIN_STORE = ls.PIN_STORE, None
        try:
            status, body = self.post({"url": "https://linear.app/acme/project/x-5842ed0c2bcd"})
        finally:
            ls.PIN_STORE = saved
        self.assertEqual(status, 400)
        self.assertIn("--no-db", body["error"])

    def test_facets_endpoint(self):
        status, _, body = self.get("/api/facets?project=p")
        self.assertEqual(status, 200)
        out = json.loads(body)
        self.assertEqual(out["issues"], len(load()["issues"]))
        self.assertTrue(out["milestones"] and out["labels"])

    def test_graph_is_a_wellformed_svg_and_filters_apply(self):
        status, ctype, full = self.get("/graph.svg?project=p")
        self.assertEqual((status, ctype), (200, "image/svg+xml"))
        minidom.parseString(full)
        _, _, one = self.get("/graph.svg?project=p&milestone=Production")
        minidom.parseString(one)
        self.assertIn("MS-3", one)
        self.assertNotIn('data-id="MS-1"', one)
        self.assertIn('data-id="MS-1"', full)

    def test_graph_priority_param_filters(self):
        _, _, svg = self.get("/graph.svg?project=p&priority=1&neighbors=0")
        minidom.parseString(svg)
        ids = set(re.findall(r'data-id="([^"]+)"', svg))
        urgent = {i["identifier"] for i in labelled()["issues"] if i["priority"] == 1}
        self.assertTrue(urgent)
        self.assertEqual(ids, urgent)

    def test_graph_state_and_expand_params(self):
        _, _, base = self.get("/graph.svg?project=p&state=Done")
        self.assertEqual(set(re.findall(r'data-id="([^"]+)"', base)), {"MS-1", "MS-2"})
        _, _, more = self.get("/graph.svg?project=p&state=Done&expand=MS-2")
        minidom.parseString(more)
        self.assertEqual(set(re.findall(r'data-id="([^"]+)"', more)), {"MS-1", "MS-2", "MS-5"})

    def test_page_has_a_status_filter_and_a_reset(self):
        _, _, body = self.get("/")
        self.assertIn("'Status', 'states'", body)
        self.assertIn('id="reset"', body)
        self.assertIn("linearExpand", body)

    def test_graph_requires_a_project(self):
        self.assertEqual(self.get("/graph.svg")[0], 400)

    def test_unknown_path_is_404(self):
        self.assertEqual(self.get("/nope")[0], 404)

    def test_api_trouble_becomes_a_502_not_a_crash(self):
        def boom(slug):
            raise SystemExit("error: Linear API answered HTTP 401")
        saved = ls.Handler.cache
        ls.Handler.cache = ls.ProjectCache("x", fetch=boom)
        try:
            status, _, body = self.get("/api/facets?project=p")
        finally:
            ls.Handler.cache = saved
        self.assertEqual(status, 502)
        self.assertIn("401", body)

    def test_projects_endpoint_lists_active_first(self):
        pages = {"projects": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
            {"name": "Old", "slugId": "aa", "url": "https://linear.app/acme/project/old-aa", "state": "completed"},
            {"name": "Live", "slugId": "bb", "url": "https://linear.app/acme/project/live-bb", "state": "started"}]}}
        saved_gql, saved_key = ld.gql, os.environ.get("LINEAR_API_KEY")
        ld.gql = lambda api, key, q, v: pages
        os.environ["LINEAR_API_KEY"] = "k"
        try:
            status, _, body = self.get("/api/projects")
        finally:
            ld.gql = saved_gql
            if saved_key is None:
                del os.environ["LINEAR_API_KEY"]
            else:
                os.environ["LINEAR_API_KEY"] = saved_key
        self.assertEqual(status, 200)
        self.assertEqual([p["slug"] for p in json.loads(body)], ["bb", "aa"])

    def test_pinned_project_is_listed_even_when_not_a_member(self):
        mine = {"projects": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
            {"name": "Mine", "slugId": "aa", "url": "https://linear.app/acme/project/mine-aa", "state": "started"}]}}
        extra = {"project": {"name": "Shared", "slugId": "cc", "url": "https://linear.app/acme/project/shared-cc", "state": "started"}}
        asked = []

        def fake(api, key, q, v):
            asked.append(v)
            return extra if "project(id" in q else mine
        saved, saved_key = ld.gql, os.environ.get("LINEAR_API_KEY")
        ld.gql, ls.PINNED[:] = fake, ["cc", "aa"]      # "aa" is already mine: not fetched twice
        os.environ["LINEAR_API_KEY"] = "k"
        try:
            rows = ls.list_my_projects("x")
        finally:
            ld.gql, ls.PINNED[:] = saved, []
            if saved_key is None:
                del os.environ["LINEAR_API_KEY"]
            else:
                os.environ["LINEAR_API_KEY"] = saved_key
        self.assertEqual([r["slug"] for r in rows], ["aa", "cc"])   # active first, then by name
        self.assertIn({"id": "cc"}, asked)
        self.assertNotIn({"id": "aa"}, asked)


if __name__ == "__main__":
    unittest.main()
