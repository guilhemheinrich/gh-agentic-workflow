"""Tests for scripts/linear_deps.py: layout, links, cycles, and the live path against a stub server.

Run through run-linear-deps-in-docker.sh. The stub server proves the pagination, the
Authorization header and the normalization of the code; it cannot prove Linear's real schema.
"""
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import xml.dom.minidom as minidom

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "linear_deps.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
import linear_deps as ld  # noqa: E402

DEMO = os.path.join(HERE, "fixtures", "linear-deps-demo.json")
MILESTONES = os.path.join(HERE, "fixtures", "linear-deps-milestones.json")
CYCLE = os.path.join(HERE, "fixtures", "linear-deps-cycle.json")
URL = "https://linear.app/acme/project/checkout-redesign-0123456789ab"


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


ISOLATED_HOME = tempfile.mkdtemp(prefix="linear-deps-home-")  # no ~/.config/linear in there


def run_cli(*args, env=None):
    full_env = {k: v for k, v in os.environ.items() if k != "LINEAR_API_KEY"}
    full_env.update(HOME=ISOLATED_HOME, USERPROFILE=ISOLATED_HOME)
    full_env.setdefault("LINEAR_SEMANTICS", os.path.join(HERE, "fixtures", "model-legacy.json"))
    full_env.update(env or {})
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=full_env)


def hrefs(svg_text):
    doc = minidom.parseString(svg_text)
    return [a.getAttribute("href") for a in doc.getElementsByTagName("a")]


def card_xs(svg_text):
    """{identifier: x of its box} for every card and chip."""
    doc = minidom.parseString(svg_text)
    out = {}
    for a in doc.getElementsByTagName("a"):
        rect = [r for r in a.getElementsByTagName("rect") if "box" in r.getAttribute("class").split()][0]
        out[a.getAttribute("data-id")] = float(rect.getAttribute("x"))
    return out


def classed(svg_text, cls):
    doc = minidom.parseString(svg_text)
    return [e for tag in ("line", "path", "text") for e in doc.getElementsByTagName(tag)
            if cls in e.getAttribute("class").split()]


def banded_svg(data=None, external="drop", hide_isolated=False, bands=True):
    data = data or load(MILESTONES)
    return ld.render_svg(data, ld.build_graph(data, False, external, bands=bands), "acme", hide_isolated)


class UrlTests(unittest.TestCase):
    def test_workspace_and_slug_are_extracted(self):
        self.assertEqual(ld.parse_project_url(URL), ("acme", "0123456789ab"))

    def test_non_project_url_is_refused(self):
        with self.assertRaises(SystemExit):
            ld.parse_project_url("https://example.com/acme/project/x")


class LayoutTests(unittest.TestCase):
    def graph(self, related=False, external="drop"):
        return ld.build_graph(load(DEMO), related, external)

    def test_layers_follow_the_longest_path(self):
        g = self.graph()
        self.assertEqual(g["layer"]["DEMO-1"], 0)
        self.assertEqual(g["layer"]["DEMO-3"], 0)
        self.assertEqual(g["layer"]["DEMO-2"], 1)
        self.assertEqual(g["layer"]["DEMO-4"], 2)
        self.assertEqual(g["layer"]["DEMO-5"], 2)

    def test_issues_without_blocking_links_are_isolated(self):
        self.assertEqual(self.graph()["isolated"], ["DEMO-8", "DEMO-9"])

    def test_external_links_are_dropped_and_counted_by_default(self):
        g = self.graph()
        self.assertEqual(g["dropped"], 1)
        self.assertNotIn("OTHER-77", g["nodes"])

    def test_external_issue_is_drawn_when_asked(self):
        g = self.graph(external="show")
        self.assertTrue(g["nodes"]["OTHER-77"]["external"])
        self.assertEqual(g["layer"]["OTHER-77"], 0)

    def test_related_links_are_off_unless_asked(self):
        self.assertEqual(self.graph()["related"], set())
        self.assertEqual(self.graph(related=True)["related"], {("DEMO-4", "DEMO-7")})

    def test_cycle_is_detected_and_does_not_loop(self):
        g = ld.build_graph(load(CYCLE), False, "show")
        self.assertEqual(len(g["back"]), 1)
        self.assertEqual(set(g["layer"]), set(g["nodes"]))


class SvgTests(unittest.TestCase):
    def test_every_box_links_to_its_issue(self):
        data = load(DEMO)
        g = ld.build_graph(data, True, "show")
        links = hrefs(ld.render_svg(data, g, "acme", False))
        expected = {"https://linear.app/acme/issue/" + n for n in list(g["nodes"]) + g["isolated"]}
        self.assertEqual(set(links), expected)
        self.assertEqual(len(links), len(expected))

    def test_every_link_opens_in_a_new_tab(self):
        data = load(DEMO)
        svg = ld.render_svg(data, ld.build_graph(data, False, "drop"), "acme", False)
        self.assertEqual(svg.count("<a "), svg.count('target="_blank"'))

    def test_titles_are_escaped(self):
        data = load(DEMO)
        data["issues"][0]["title"] = "Fix <b>&\"quotes\""
        svg = ld.render_svg(data, ld.build_graph(data, False, "drop"), "acme", False)
        minidom.parseString(svg)  # raises when the XML is broken

    def test_hide_isolated_removes_the_strip(self):
        data = load(DEMO)
        g = ld.build_graph(data, False, "drop")
        links = hrefs(ld.render_svg(data, g, "acme", True))
        self.assertNotIn("https://linear.app/acme/issue/DEMO-8", links)


class CliTests(unittest.TestCase):
    def test_offline_run_writes_the_svg(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "g.svg")
            r = run_cli(URL, "--from-json", DEMO, "-o", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out, encoding="utf-8") as fh:
                self.assertIn("https://linear.app/acme/issue/DEMO-4", fh.read())

    def test_cycle_is_reported_on_stderr_and_exit_is_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = run_cli(URL, "--from-json", CYCLE, "-o", os.path.join(tmp, "c.svg"))
            self.assertEqual(r.returncode, 0)
            self.assertIn("cycle detected", r.stderr)

    def test_missing_key_stops_with_a_clear_message(self):
        r = run_cli(URL)
        self.assertEqual(r.returncode, 1)
        self.assertIn("LINEAR_API_KEY", r.stderr)

    def test_the_key_is_never_printed_even_when_the_api_is_unreachable(self):
        r = run_cli(URL, "--api-url", "http://127.0.0.1:9", env={"LINEAR_API_KEY": "lin_api_SECRET_VALUE"})
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("SECRET_VALUE", r.stdout + r.stderr)


class StubHandler(http.server.BaseHTTPRequestHandler):
    """Answers the three queries of linear_deps with canned data, over two issue pages."""
    seen_auth = []
    seen_external_ids = []

    def log_message(self, *args):
        pass

    @staticmethod
    def node(ident, rel, inv):
        return {"identifier": ident, "title": "Title " + ident, "state": {"type": "unstarted"}, "parent": None,
                "relations": {"pageInfo": {"hasNextPage": False}, "nodes": rel},
                "inverseRelations": {"pageInfo": {"hasNextPage": False}, "nodes": inv}}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        StubHandler.seen_auth.append(self.headers.get("Authorization"))
        q, v = body["query"], body["variables"]
        if "projects(filter" in q:
            data = {"projects": {"nodes": [{"id": "uuid-1", "name": "Stub project"}]}}
        elif "issues(filter" in q:
            StubHandler.seen_external_ids.append(v["ids"])
            data = {"issues": {"nodes": [{"identifier": "OUT-9", "labels": {"nodes": [
                {"name": "Technical task", "parent": {"name": "Type"}}]}}]}}
        elif "issues(first" in q:
            page2 = v.get("after") == "cursor-1"
            if not page2:
                nodes = [self.node("S-1", [{"type": "blocks", "relatedIssue": {"identifier": "S-2", "title": "Title S-2"}}], [])]
            else:
                nodes = [self.node("S-2", [], [{"type": "blocks", "issue": {"identifier": "S-1", "title": "Title S-1"}},
                                              {"type": "blocks", "issue": {"id": "uuid-out-9", "identifier": "OUT-9", "title": "Outside"}}])]
            data = {"project": {"issues": {"pageInfo": {"hasNextPage": not page2, "endCursor": "cursor-1"}, "nodes": nodes}}}
        else:
            data = {}
        payload = json.dumps({"data": data}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class WorkspaceKeyTests(unittest.TestCase):
    """The key follows the workspace of the project URL (linear_creds.py)."""

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), StubHandler)
        cls.url = "http://127.0.0.1:%d/graphql" % cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="linear-deps-ws-")
        os.makedirs(os.path.join(self.home, ".config", "linear"))
        saved = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE", "LINEAR_API_KEY")}
        os.environ.update(HOME=self.home, USERPROFILE=self.home)
        os.environ.pop("LINEAR_API_KEY", None)
        StubHandler.seen_auth = []
        ld.ACTIVE_WORKSPACE = None

        def restore():
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            ld.ACTIVE_WORKSPACE = None
        self.addCleanup(restore)

    def write_key(self, name, key):
        with open(os.path.join(self.home, ".config", "linear", name), "w") as fh:
            fh.write("LINEAR_API_KEY=%s" % key + chr(10))

    def test_each_workspace_uses_its_own_file(self):
        self.write_key("acme.env", "key-acme")
        self.write_key("other.env", "key-other")
        ld.fetch_live("0123456789ab", self.url, workspace="acme")
        self.assertEqual(set(StubHandler.seen_auth), {"key-acme"})
        StubHandler.seen_auth = []
        ld.fetch_live("0123456789ab", self.url, workspace="other")
        self.assertEqual(set(StubHandler.seen_auth), {"key-other"})

    def test_without_a_workspace_file_the_default_file_serves(self):
        self.write_key("env", "key-default")
        ld.fetch_live("0123456789ab", self.url, workspace="acme")
        self.assertEqual(set(StubHandler.seen_auth), {"key-default"})

    def test_no_key_names_the_file_to_create(self):
        with self.assertRaises(SystemExit) as ctx:
            ld.fetch_live("0123456789ab", self.url, workspace="other")
        self.assertIn("~/.config/linear/other.env", str(ctx.exception))

    def test_not_found_names_the_workspace_the_key_belongs_to(self):
        saved = ld.gql
        ld.gql = lambda api_url, key, query, variables: {"organization": {"urlKey": "acme"}}
        self.addCleanup(lambda: setattr(ld, "gql", saved))
        message = ld.not_found_message(self.url, "secret-key", "other", "0123456789ab")
        self.assertIn("belongs to workspace 'acme'", message)
        self.assertIn("~/.config/linear/other.env", message)
        self.assertNotIn("secret-key", message)

    def test_not_found_in_the_right_workspace_stays_plain(self):
        saved = ld.gql
        ld.gql = lambda api_url, key, query, variables: {"organization": {"urlKey": "acme"}}
        self.addCleanup(lambda: setattr(ld, "gql", saved))
        self.assertEqual(ld.not_found_message(self.url, "k", "acme", "0123456789ab"),
                         "error: project not found for slug id '0123456789ab'")


class LivePathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), StubHandler)
        cls.url = "http://127.0.0.1:%d/graphql" % cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_two_pages_are_merged_and_relations_are_deduplicated(self):
        os.environ["LINEAR_API_KEY"] = "stub-key"
        try:
            data = ld.fetch_live("0123456789ab", self.url)
        finally:
            del os.environ["LINEAR_API_KEY"]
        self.assertEqual([i["identifier"] for i in data["issues"]], ["S-1", "S-2"])
        blocks = [r for r in data["relations"] if r["type"] == "blocks"]
        self.assertEqual(len([r for r in blocks if (r["from"], r["to"]) == ("S-1", "S-2")]), 1)
        self.assertIn({"type": "blocks", "from": "OUT-9", "to": "S-2"}, blocks)
        self.assertEqual(data["external"]["OUT-9"], "Outside")
        self.assertEqual(set(StubHandler.seen_auth), {"stub-key"})
        self.assertEqual(StubHandler.seen_external_ids, [["uuid-out-9"]])
        self.assertEqual(data["external_labels"]["OUT-9"], [{"name": "Technical task", "group": "Type"}])
        self.assertNotIn("S-1", data["external"])

    def test_query_stays_far_below_the_complexity_limit(self):
        sizes = [int(n) for n in re.findall(r"first: (\d+)", ld.QUERY_ISSUES)]
        self.assertEqual(len(sizes), 4)  # issues, labels, relations, inverseRelations
        self.assertLessEqual(sizes[0] * (1 + sum(sizes[1:])), 5000)  # Linear rejects above 10000
        ext = [int(n) for n in re.findall(r"first: (\d+)", ld.QUERY_EXTERNAL_LABELS)]
        self.assertLessEqual(ext[0] * (1 + ext[1]), 5000)


class CardAndLegendTests(unittest.TestCase):
    def svg(self, path=DEMO, **kw):
        data = load(path)
        return ld.render_svg(data, ld.build_graph(data, kw.get("related", False), kw.get("external", "drop")),
                             "acme", False)

    def legend(self, svg_text):
        doc = minidom.parseString(svg_text)
        g = [g for g in doc.getElementsByTagName("g") if g.getAttribute("class") == "legend"][0]
        return [t.firstChild.data for t in g.getElementsByTagName("text")]

    def test_every_state_drawn_is_in_the_legend_with_its_name(self):
        for path, kw in ((DEMO, {"external": "show", "related": True}), (CYCLE, {}), (PASS, {"external": "show"})):
            data = load(path)
            legend = self.legend(self.svg(path, **kw))
            graph = ld.build_graph(data, kw.get("related", False), kw.get("external", "drop"))
            for n in list(graph["nodes"].values()) + [dict(i, external=False) for i in data["issues"]
                                                      if i["identifier"] in graph["isolated"]]:
                kind, _, name = ld.state_look(n)
                self.assertIn("outside the project (hatched)" if kind == "ext" else name, legend, (path, n))

    def test_legend_names_only_what_is_drawn(self):
        legend = self.legend(self.svg(CYCLE))
        self.assertIn("link closing a cycle", legend)
        self.assertNotIn("related (dotted)", legend)
        self.assertNotIn("Triage", legend)
        self.assertNotIn("outside the project (hatched)", legend)
        legend = self.legend(self.svg(related=True, external="show"))
        self.assertIn("related (dotted)", legend)
        self.assertIn("In Review", legend)
        self.assertIn("outside the project (hatched)", legend)

    def test_colour_comes_from_linear_then_from_the_type(self):
        self.assertEqual(ld.state_look({"state": "started", "state_name": "In Review", "state_color": "#26b37a"}),
                         ("started", "#26b37a", "In Review"))
        self.assertEqual(ld.state_look({"state": "completed"}), ("completed", "#5e6ad2", "Done"))
        self.assertEqual(ld.state_look({"state": "backlog", "state_color": "red;}<script>"})[1], "#bec2c8")
        self.assertEqual(ld.state_look({"external": True}), ("ext", None, None))

    def test_outline_and_icon_follow_the_state_type(self):
        self.assertIn(".backlog .box { stroke-dasharray", ld.STYLE)
        self.assertNotIn("dasharray", ld.STYLE.split(".ext .box")[1].split("}")[0])
        self.assertIn("stroke-dasharray:2 1.7", ld.state_glyph("backlog", "#bec2c8", 0, 0))
        self.assertIn(" A", ld.state_glyph("started", "#f2c94c", 0, 0))
        self.assertIn("l2.2 2.2", ld.state_glyph("completed", "#5e6ad2", 0, 0))
        self.assertIn("l-5 5", ld.state_glyph("canceled", "#95a2b3", 0, 0))

    def test_card_is_tinted_with_the_state_colour(self):
        text = self.svg()
        self.assertIn('style="stroke:#26b37a"', text)
        self.assertIn('style="fill:#26b37a"', text)

    def test_external_box_is_hatched_and_tagged(self):
        text = self.svg(external="show")
        self.assertIn('<pattern id="hatch"', text)
        self.assertIn(">external<", text)

    def test_card_shows_type_labels_state_assignee_milestone(self):
        text = self.svg()
        self.assertIn(">In Progress · Sam K. · M1 · Payments on…<", text)
        self.assertIn("Milestone: M1 · Payments on staging", text)
        self.assertIn('<g class="tchip"><rect', text)
        self.assertIn(">repo/backend<", text)
        tips = [t.firstChild.data for t in minidom.parseString(text).getElementsByTagName("title")]
        tip = [t for t in tips if t.startswith("DEMO-3:")][0]
        self.assertIn("Type: Technical task", tip)
        self.assertIn("Labels: repo/backend, database, performance", tip)

    def test_too_many_chips_end_with_a_count(self):
        chips = ld.fit_chips(["a-rather-long-label-%d" % i for i in range(6)], 250)
        self.assertEqual(chips[-1][0], None)
        self.assertEqual(chips[-1][1], "+%d" % (6 - len(chips) + 1))
        self.assertLessEqual(sum(w for _, _, w in chips) + 4 * (len(chips) - 1), 250)

    def test_unknown_state_type_is_other(self):
        self.assertEqual(ld.state_kind({"external": False, "state": "paused"}), "other")
        self.assertEqual(ld.state_kind({"external": False, "state": "triage"}), "triage")


class PeekTests(unittest.TestCase):
    def test_excerpt_strips_markdown_noise(self):
        text = ld.excerpt(load(DEMO)["issues"][0]["description"])
        self.assertEqual(text, "Context We need one state model for payments: pending, authorized, captured, refunded. "
                               "See the ADR template and")
        self.assertEqual(ld.excerpt("- [ ] retry\n- [x] key\n> quote\n1. first"), "retry key quote first")
        self.assertIsNone(ld.excerpt(""))
        self.assertIsNone(ld.excerpt("![only an image](https://x/y.png)"))

    def test_excerpt_is_cut_on_a_word_with_an_ellipsis(self):
        text = ld.excerpt("word " * 300)
        self.assertTrue(text.endswith("word…"))
        self.assertLessEqual(len(text), ld.EXCERPT_CHARS + 1)

    def svg(self, data):
        return ld.render_svg(data, ld.build_graph(data, False, "show"), "acme", False)

    def peek_data(self, svg_text):
        doc = minidom.parseString(svg_text)
        blob = [e for e in doc.getElementsByTagName("script") if e.getAttribute("id") == "peek-data"][0]
        return doc, json.loads("".join(c.data for c in blob.childNodes))

    def test_every_linked_box_has_preview_data(self):
        data = load(DEMO)
        doc, peek = self.peek_data(self.svg(data))
        ids = [a.getAttribute("data-id") for a in doc.getElementsByTagName("a")]
        self.assertEqual(sorted(ids), sorted(peek))
        self.assertEqual(peek["DEMO-7"]["state"], "In Review")
        self.assertEqual(peek["DEMO-7"]["color"], "#26b37a")
        self.assertEqual(peek["DEMO-7"]["type"], "Improvement")
        self.assertTrue(peek["DEMO-7"]["text"].endswith("…"))
        self.assertEqual(peek["DEMO-3"]["labels"], ["repo/backend", "database", "performance"])
        self.assertTrue(peek["OTHER-77"]["state"].startswith("outside"))

    def test_preview_data_cannot_break_out_of_its_script(self):
        data = load(DEMO)
        data["issues"][0]["description"] = "a ]]> </script><script>alert(1)</script> & b"
        text = self.svg(data)
        self.assertNotIn("alert(1)</script>", text)
        _, peek = self.peek_data(text)        # still parses as XML and as JSON
        self.assertIn("]]> alert(1) & b", peek["DEMO-1"]["text"])

    def test_no_descriptions_drops_them_everywhere(self):
        with tempfile.TemporaryDirectory() as d:
            svg, js = os.path.join(d, "g.svg"), os.path.join(d, "g.json")
            res = run_cli(URL, "--from-json", DEMO, "-o", svg, "--json-out", js, "--no-descriptions")
            self.assertEqual(res.returncode, 0, res.stderr)
            with open(svg, encoding="utf-8") as fh:
                text = fh.read()
            self.assertNotIn("exponential backoff", text)
            self.assertTrue(all(n["description_excerpt"] is None for n in load(js)["nodes"]))
            res = run_cli(URL, "--from-json", DEMO, "-o", svg, "--json-out", js)
            self.assertIn("exponential backoff", [n for n in load(js)["nodes"]
                                                  if n["identifier"] == "DEMO-2"][0]["description_excerpt"])

    def test_live_query_asks_for_the_description_only_when_wanted(self):
        self.assertIn("        description\n", ld.QUERY_ISSUES)


class UpstreamTests(unittest.TestCase):
    def chains(self, path, external="drop"):
        data = load(path)
        return ld.upstream_chains(ld.build_graph(data, False, external))

    def test_direct_and_transitive_blockers(self):
        c = self.chains(DEMO)
        self.assertEqual(c["DEMO-4"], {"blockers": ["DEMO-2"], "upstream": ["DEMO-1", "DEMO-3"]})
        self.assertEqual(c["DEMO-5"], {"blockers": ["DEMO-2", "DEMO-6"], "upstream": ["DEMO-1", "DEMO-3"]})
        self.assertEqual(c["DEMO-1"], {"blockers": [], "upstream": []})

    def test_outside_blockers_count_when_drawn(self):
        self.assertIn("OTHER-77", self.chains(DEMO, "show")["DEMO-3"]["blockers"])
        self.assertNotIn("OTHER-77", self.chains(DEMO)["DEMO-3"]["blockers"])

    def test_a_cycle_ends_and_never_lists_the_issue_itself(self):
        c = self.chains(CYCLE)
        for ident, chain in c.items():
            self.assertNotIn(ident, chain["blockers"] + chain["upstream"])
            self.assertFalse(set(chain["blockers"]) & set(chain["upstream"]))
        self.assertEqual(sorted(c["X-1"]["blockers"] + c["X-1"]["upstream"]), ["X-2", "X-3", "X-4"])

    def test_chains_and_edge_ends_are_embedded(self):
        data = load(DEMO)
        text = ld.render_svg(data, ld.build_graph(data, False, "drop"), "acme", False)
        doc = minidom.parseString(text)
        blob = [e for e in doc.getElementsByTagName("script") if e.getAttribute("id") == "peek-data"][0]
        peek = json.loads("".join(c.data for c in blob.childNodes))
        self.assertEqual(peek["DEMO-4"]["blockers"], ["DEMO-2"])
        self.assertEqual(peek["DEMO-8"], dict(peek["DEMO-8"], blockers=[], upstream=[]))
        ends = {(p.getAttribute("data-from"), p.getAttribute("data-to")) for p in doc.getElementsByTagName("path")
                if p.getAttribute("data-blocks")}
        self.assertEqual(ends, ld.build_graph(data, False, "drop")["block"])
        self.assertIn("on click: direct link", text)

    def test_highlight_works_without_descriptions(self):
        with tempfile.TemporaryDirectory() as d:
            svg = os.path.join(d, "g.svg")
            self.assertEqual(run_cli(URL, "--from-json", DEMO, "-o", svg, "--no-descriptions").returncode, 0)
            with open(svg, encoding="utf-8") as fh:
                text = fh.read()
        self.assertIn('"blockers": ["DEMO-2"]', text)
        self.assertIn("function focus(", text)


class StateFilterCliTests(unittest.TestCase):
    def test_state_draws_the_status_and_its_neighbours_dimmed_but_exports_everything(self):
        ms = os.path.join(HERE, "fixtures", "linear-deps-milestones.json")
        with tempfile.TemporaryDirectory() as d:
            svg, js = os.path.join(d, "g.svg"), os.path.join(d, "g.json")
            p = run_cli(URL, "--from-json", ms, "-o", svg, "--json-out", js, "--state", "Done")
            self.assertEqual(p.returncode, 0, p.stderr)
            with open(svg, encoding="utf-8") as fh:
                text = fh.read()
            with open(js, encoding="utf-8") as fh:
                export = json.load(fh)
        minidom.parseString(text)
        self.assertEqual(set(re.findall(r'data-id="([^"]+)"', text)), {"MS-1", "MS-2"})
        self.assertIn('data-id="MS-2" class="ctx"', text)
        self.assertNotIn('class="grow"', text)
        self.assertLessEqual({i["identifier"] for i in load(ms)["issues"]}, {n["identifier"] for n in export["nodes"]})


PASS = os.path.join(HERE, "fixtures", "linear-deps-types-pass.json")
FAIL = os.path.join(HERE, "fixtures", "linear-deps-types-fail.json")


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.g = ld.build_export(load(PASS), URL, "acme")
        self.by_id = {n["identifier"]: n for n in self.g["nodes"]}

    def test_shape(self):
        self.assertEqual(self.g["format"], "linear-deps/1")
        self.assertEqual(self.g["project"], {"name": "Invitations lot (made up)", "url": URL,
                                             "milestones": ["Staging: invitations"]})
        n = self.by_id["INV-3"]
        self.assertEqual(n["url"], "https://linear.app/acme/issue/INV-3")
        self.assertEqual(n["type"], "Proof")
        self.assertEqual(n["milestone"], "Staging: invitations")
        self.assertEqual(n["blocked_by"], ["INV-1", "INV-2"])
        self.assertEqual(self.by_id["INV-1"]["blocks"], ["INV-3"])
        self.assertEqual(set(n), {"identifier", "title", "url", "external", "state", "state_name", "state_color", "assignee", "description_excerpt", "body", "parent", "estimate", "milestone",
                                  "type", "labels", "blocked_by", "blocks"})
        json.dumps(self.g)  # serializable as is

    def test_blocks_and_inverse_blocked_by_are_one_edge(self):
        inv1_inv3 = [e for e in self.g["edges"] if {e["from"], e["to"]} == {"INV-1", "INV-3"}]
        self.assertEqual(inv1_inv3, [{"from": "INV-1", "to": "INV-3", "type": "blocks"}])

    def test_related_in_both_directions_is_one_edge(self):
        rel = [e for e in self.g["edges"] if e["type"] == "related"]
        self.assertEqual(rel, [{"from": "INV-1", "to": "INV-5", "type": "related"}])

    def test_outside_issues_are_kept_with_their_type(self):
        out = self.by_id["CORE-9"]
        self.assertTrue(out["external"])
        self.assertEqual(out["type"], "Technical task")
        self.assertEqual(out["title"], "Shared token service")

    def test_type_falls_back_to_a_bare_label_name(self):
        self.assertEqual(self.by_id["INV-4"]["type"], "Proof")
        self.assertEqual(self.by_id["INV-4"]["labels"], [{"name": "proof", "group": None}])

    def test_no_dependency_counts_blocking_links_only(self):
        self.assertEqual(self.g["no_dependency"], ["INV-5"])

    def test_cycles_are_whole_loops(self):
        g = ld.build_export(load(CYCLE), URL, "acme")
        self.assertEqual(g["cycles"], [["X-1", "X-2", "X-3"]])
        self.assertEqual(ld.build_export(load(DEMO), URL, "acme")["cycles"], [])

    def test_old_fixtures_without_labels_give_no_type(self):
        g = ld.build_export(load(CYCLE), URL, "acme")
        self.assertTrue(all(n["type"] is None for n in g["nodes"]))

    def test_cli_writes_svg_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            svg, js = os.path.join(d, "g.svg"), os.path.join(d, "g.json")
            res = run_cli(URL, "--from-json", PASS, "-o", svg, "--json-out", js)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(os.path.exists(svg))
            self.assertEqual(load(js), json.loads(json.dumps(self.g)))


class CheckTests(unittest.TestCase):
    def export(self, fixture, d):
        path = os.path.join(d, "g.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(ld.build_export(load(fixture), URL, "acme"), fh)
        return path

    def test_every_proof_blocked_by_dev_work_passes(self):
        with tempfile.TemporaryDirectory() as d:
            res = run_cli("check", self.export(PASS, d), "--type", "Proof",
                          "--blocked-by", "Technical task,Feature", "--blocked-by", "Improvement")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("2 Proof issue(s) checked", res.stdout)
        self.assertIn("2 ok, 0 fail, 0 unknown", res.stdout)

    def test_violations_are_listed_with_their_links(self):
        with tempfile.TemporaryDirectory() as d:
            res = run_cli("check", self.export(FAIL, d), "--type", "proof", "--blocked-by", "technical-task,Feature")
        self.assertEqual(res.returncode, 1)
        lines = res.stdout.splitlines()
        self.assertIn("FAIL     INV-4  https://linear.app/acme/issue/INV-4  [unstarted] Accept link works on staging"
                      "  blocked by INV-5 (Question)", lines)
        self.assertTrue(any(l.startswith("FAIL     INV-6") and l.endswith("no blocker") for l in lines))
        self.assertTrue(any(l.startswith("UNKNOWN  INV-7") and "OUT-1 (type unknown)" in l for l in lines))
        self.assertFalse(any("INV-3" in l for l in lines[:-1]))
        self.assertIn("4 proof issue(s) checked against technical-task / Feature: 1 ok, 2 fail, 1 unknown", lines)

    def test_open_only_skips_closed_issues(self):
        g = ld.build_export(load(FAIL), URL, "acme")
        checked, failures, unknown = ld.check_types(g, "Proof", ["Feature"], open_only=True)
        self.assertEqual([n["identifier"] for n in failures], ["INV-4"])
        self.assertEqual(len(checked), 3)

    def test_absent_type_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            res = run_cli("check", self.export(PASS, d), "--type", "Bug", "--blocked-by", "Feature")
        self.assertEqual(res.returncode, 0)
        self.assertIn("no issue of type 'Bug'; types present: Feature, Proof, Question, Technical task", res.stderr)




class MilestoneBandTests(unittest.TestCase):
    def test_bands_follow_the_milestone_order_left_to_right(self):
        xs = card_xs(banded_svg())
        staging = [xs[i] for i in ("MS-1", "MS-2", "MS-6", "MS-7")]
        production = [xs[i] for i in ("MS-3", "MS-4", "MS-8")]
        nomile = [xs[i] for i in ("MS-5", "MS-9")]
        self.assertLess(max(staging), min(production))
        self.assertLess(max(production), min(nomile))

    def test_milestone_order_comes_from_the_data_not_from_the_names(self):
        data = load(MILESTONES)
        data["project"]["milestones"] = ["Production", "Staging"]
        xs = card_xs(banded_svg(data))
        self.assertLess(xs["MS-3"], xs["MS-1"])

    def test_one_dashed_separator_per_band_boundary(self):
        svg = banded_svg()
        seps = classed(svg, "ms-sep")
        self.assertEqual(len(seps), 2)  # Staging | Production | No milestone
        self.assertIn("stroke-dasharray", svg[svg.index(".ms-sep"):svg.index(".ms-sep") + 120])
        self.assertEqual(len(set(e.getAttribute("d") for e in seps)), 2)

    def test_headers_name_every_drawn_band_and_skip_empty_milestones(self):
        svg = banded_svg()
        heads = [h.firstChild.data for h in classed(svg, "ms-h")]
        self.assertEqual(heads, ["Staging", "Production", "No milestone"])

    def test_every_card_keeps_its_link(self):
        data = load(MILESTONES)
        g = ld.build_graph(data, False, "show", bands=True)
        links = hrefs(ld.render_svg(data, g, "acme", False))
        expected = {"https://linear.app/acme/issue/" + n for n in list(g["nodes"]) + g["isolated"]}
        self.assertEqual(set(links), expected)

    def test_isolated_chips_sit_in_the_band_of_their_milestone(self):
        data = load(MILESTONES)
        g = ld.build_graph(data, False, "drop", bands=True)
        xs = card_xs(ld.render_svg(data, g, "acme", False))
        self.assertLess(xs["MS-7"], xs["MS-3"])      # Staging chip left of Production's first column
        self.assertGreaterEqual(xs["MS-8"], xs["MS-3"] - 1)
        self.assertGreater(xs["MS-9"], xs["MS-4"])

    def test_chips_wrap_inside_their_band_and_the_svg_grows(self):
        data = load(MILESTONES)
        for k in range(30):
            data["issues"].append({"identifier": "ISO-%d" % k, "title": "t", "state": "unstarted", "parent": None,
                                   "milestone": "Staging", "labels": []})
        svg = banded_svg(data)
        xs = card_xs(svg)
        doc = minidom.parseString(svg)
        height = float(doc.documentElement.getAttribute("height"))
        base = float(minidom.parseString(banded_svg()).documentElement.getAttribute("height"))
        self.assertGreater(height, base)
        self.assertLess(max(xs["ISO-%d" % k] for k in range(30)) + ld.CHIP_W, xs["MS-3"])

    def test_external_issue_goes_to_the_no_milestone_band(self):
        xs = card_xs(banded_svg(external="show"))
        self.assertGreater(xs["OTHER-1"], xs["MS-4"])

    def test_backward_cross_band_edge_is_a_plain_blocking_edge(self):
        svg = banded_svg()
        paths = [p for p in classed(svg, "edge") if p.getAttribute("data-from") == "MS-3" and p.getAttribute("data-to") == "MS-6"]
        self.assertEqual(len(paths), 1)
        self.assertEqual(classed(svg, "cyc"), [])
        xs = card_xs(svg)
        self.assertGreater(xs["MS-3"], xs["MS-6"])  # drawn right to left

    def test_layers_are_computed_inside_each_band(self):
        g = ld.build_graph(load(MILESTONES), False, "drop", bands=True)
        self.assertEqual(g["layer"]["MS-1"], 0)
        self.assertEqual(g["layer"]["MS-2"], 1)
        self.assertEqual(g["layer"]["MS-6"], 0)   # blocked from another band only: first column of Staging band
        first_production = g["layer"]["MS-3"]
        self.assertEqual(g["layer"]["MS-4"], first_production + 1)
        self.assertGreater(first_production, g["layer"]["MS-2"])

    def test_no_milestone_data_renders_like_the_flat_layout(self):
        data = load(CYCLE)
        flat = ld.render_svg(data, ld.build_graph(data, False, "drop", bands=False), "acme", False)
        banded = ld.render_svg(data, ld.build_graph(data, False, "drop", bands=True), "acme", False)
        self.assertEqual(flat, banded)
        self.assertEqual(classed(banded, "ms-sep"), [])
        self.assertEqual(classed(banded, "ms-h"), [])

    def test_no_milestones_flag_gives_the_flat_layout(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.svg"), os.path.join(d, "b.svg")
            self.assertEqual(run_cli(URL, "--from-json", MILESTONES, "-o", a).returncode, 0)
            self.assertEqual(run_cli(URL, "--from-json", MILESTONES, "--no-milestones", "-o", b).returncode, 0)
            with open(a, encoding="utf-8") as fa, open(b, encoding="utf-8") as fb:
                sa, sb = fa.read(), fb.read()
            self.assertEqual(len(classed(sa, "ms-sep")), 2)
            self.assertEqual(classed(sb, "ms-sep"), [])
            self.assertEqual(classed(sb, "ms-h"), [])

    def test_from_json_without_project_milestones_derives_the_order(self):
        data = load(MILESTONES)
        del data["project"]["milestones"]
        self.assertEqual(ld.milestone_order(data), ["Production", "Staging"])  # sorted by name
        svg = banded_svg(data)
        self.assertEqual(len(classed(svg, "ms-sep")), 2)

    def test_hidden_isolated_drops_bands_that_only_had_chips(self):
        data = load(MILESTONES)
        data["issues"].append({"identifier": "MS-10", "title": "x", "state": "unstarted", "parent": None,
                               "milestone": "Empty milestone", "labels": []})
        self.assertEqual(len(classed(banded_svg(data), "ms-h")), 4)
        self.assertEqual(len(classed(banded_svg(data, hide_isolated=True), "ms-h")), 3)

    def test_export_lists_the_milestone_order(self):
        g = ld.build_export(load(MILESTONES), URL, "acme")
        self.assertEqual(g["project"]["milestones"], ["Staging", "Production", "Empty milestone"])
        data = load(MILESTONES)
        del data["project"]["milestones"]
        self.assertEqual(ld.build_export(data, URL, "acme")["project"]["milestones"], ["Production", "Staging"])

    def test_live_fetch_orders_milestones_by_sort_order(self):
        MilestoneStub.milestones = [{"name": "B", "sortOrder": 2, "targetDate": None},
                                    {"name": "A", "sortOrder": 1, "targetDate": None},
                                    {"name": "C", "sortOrder": 2, "targetDate": "2026-01-01"}]
        server = http.server.HTTPServer(("127.0.0.1", 0), MilestoneStub)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        os.environ["LINEAR_API_KEY"] = "k"
        try:
            data = ld.fetch_live("0123456789ab", "http://127.0.0.1:%d/graphql" % server.server_port)
        finally:
            del os.environ["LINEAR_API_KEY"]
            server.shutdown()
        self.assertEqual(data["project"]["milestones"], ["A", "C", "B"])

    def test_project_queries_ask_for_milestones(self):
        for q in (ld.QUERY_PROJECT_BY_FILTER, ld.QUERY_PROJECT_BY_ID):
            self.assertIn("projectMilestones", q)
            self.assertIn("sortOrder", q)


SEM_PASS = os.path.join(HERE, "fixtures", "semantics-pass.json")
SEM_FAIL = os.path.join(HERE, "fixtures", "semantics-fail.json")
SEM_STATE = os.path.join(HERE, "fixtures", "semantics-state-fail.json")
SEM_ENV = os.path.join(HERE, "fixtures", "semantics-env-fail.json")
# The engine tests run against a frozen model (the previous shipped one: Feature, lots); the shipped
# model has its own tests below (ShippedModelTests).
SEMANTICS = os.path.join(HERE, "fixtures", "model-legacy.json")
SHIPPED = os.path.join(HERE, "..", "..", "linear-semantics", "references", "semantics.json")
SEMANTICS_SKILL = os.path.join(HERE, "..", "..", "linear-semantics")
TEAM_KEYS = {"Product": ["INV"], "Technical": ["INV"]}


def _issue(ident, typ, milestone, state="unstarted", parent=None, estimate=None, env=None, body=None):
    labels = [{"name": typ, "group": "Type"}] + ([{"name": env, "group": "Environment"}] if env else [])
    return {"identifier": ident, "title": "%s %s" % (typ, ident), "state": state, "parent": parent, "milestone": milestone,
            "estimate": estimate, "labels": labels,
            "description": body if body is not None else "## In plain words, with an example\n\nA made-up case.\n"}


def _blocks(*pairs):
    return [{"type": "blocks", "from": a, "to": b} for a, b in pairs]


class ShippedModelTests(unittest.TestCase):
    """The shipped model: complexity, bug split into tasks, proofs split into sub-proofs, a digestible feature."""

    def setUp(self):
        self.model = ld.load_semantics(SHIPPED)

    def run_rules(self, issues, relations, milestones=("Invitations",)):
        raw = {"project": {"name": "Shipped (made up)", "milestones": list(milestones)}, "issues": issues, "relations": relations}
        g = ld.build_export(raw, URL, "acme")
        return {v.rule["id"]: (v.status, [n["identifier"] for n, _ in v.fail]) for v in ld.verify_graph(self.model, g)}

    def good(self):
        issues = [
            _issue("INV-1", "Bug", "Invitations"),
            _issue("INV-2", "Technical task", "Invitations", parent="INV-1", estimate=2),
            _issue("INV-3", "Technical task", "Invitations", estimate=3),
            _issue("INV-4", "Proof", "Invitations"),
            _issue("INV-5", "Proof", "Invitations", parent="INV-4"),
        ]
        rel = _blocks(("INV-2", "INV-4"), ("INV-3", "INV-4"))
        return issues, rel

    def test_the_shipped_model_loads_and_has_no_feature_or_improvement_type(self):
        ids = {t["id"] for t in self.model["generic"]["types"]}
        self.assertEqual(ids, {"Bug", "Blocker", "Question", "Research", "Proof", "Technical task"})
        self.assertEqual(self.model["binding"]["attributes"]["complexity"]["node_field"], "estimate")

    def test_a_well_formed_feature_passes_every_rule(self):
        out = self.run_rules(*self.good())
        bad = {k: v for k, v in out.items() if v[0] in ("FAIL", "WARN")}
        self.assertEqual(bad, {})

    def test_a_dev_ticket_without_complexity_fails(self):
        issues, rel = self.good()
        issues[2]["estimate"] = None
        self.assertEqual(self.run_rules(issues, rel)["change-has-complexity"], ("FAIL", ["INV-3"]))

    def test_a_dev_ticket_above_the_threshold_warns_unless_split_or_waived(self):
        issues, rel = self.good()
        issues[2]["estimate"] = 5
        self.assertEqual(self.run_rules(issues, rel)["complexity-max-unsplit"], ("WARN", ["INV-3"]))
        issues.append(_issue("INV-8", "Technical task", "Invitations", parent="INV-3", estimate=2))
        self.assertEqual(self.run_rules(issues, rel)["complexity-max-unsplit"][0], "PASS")
        issues.pop()
        issues[2]["description"] += "\n## Complexity\n\nAtomic: one migration that cannot be split.\n"
        self.assertEqual(self.run_rules(issues, rel)["complexity-max-unsplit"][0], "PASS")

    def test_planning_rules_ignore_finished_tickets(self):
        # TT-5176 case: a Done (or Canceled) ticket above the threshold, or without complexity, is not a planning defect
        for state in ("completed", "canceled"):
            issues, rel = self.good()
            issues[2]["estimate"] = 5
            issues[2]["state"] = state
            self.assertEqual(self.run_rules(issues, rel)["complexity-max-unsplit"], ("N/A", []), state)
            issues, rel = self.good()
            issues[2]["estimate"] = None
            issues[2]["state"] = state
            self.assertEqual(self.run_rules(issues, rel)["change-has-complexity"], ("PASS", []), state)

    def test_finished_dev_tickets_do_not_count_toward_feature_size_or_master(self):
        issues, rel = self.good()
        extra = [_issue("INV-%d" % (20 + i), "Technical task", "Invitations", estimate=1, state="completed") for i in range(9)]
        out = self.run_rules(issues + extra, rel)
        self.assertNotIn(out["feature-stays-digestible"][0], ("FAIL", "WARN"))
        self.assertNotIn(out["feature-has-one-master"][0], ("FAIL", "WARN"))
        # open tickets still count
        extra = [_issue("INV-%d" % (20 + i), "Technical task", "Invitations", estimate=1) for i in range(9)]
        out = self.run_rules(issues + extra, rel)
        self.assertEqual(out["feature-stays-digestible"][0], "WARN")
        self.assertEqual(out["feature-has-one-master"][0], "WARN")

    def test_a_done_ticket_still_fails_the_consistency_rules(self):
        issues, rel = self.good()
        issues[2]["state"] = "completed"
        issues[2]["estimate"] = 5
        rel = rel + _blocks(("INV-1", "INV-3"))
        out = self.run_rules(issues, rel)
        self.assertEqual(out["closed-needs-closed-blockers"], ("FAIL", ["INV-3"]))

    def test_a_bug_without_technical_task_fails(self):
        issues, rel = self.good()
        issues[1]["parent"] = None
        self.assertEqual(self.run_rules(issues, rel)["bug-split-into-tasks"], ("FAIL", ["INV-1"]))

    def test_a_top_level_proof_without_sub_proofs_fails_and_sub_proofs_are_not_held_to_the_proof_rules(self):
        issues, rel = self.good()
        issues.pop(4)  # drop INV-5, the sub-proof of INV-4
        out = self.run_rules(issues, rel)
        self.assertEqual(out["proof-has-subproofs"], ("FAIL", ["INV-4"]))
        good_issues, good_rel = self.good()
        out = self.run_rules(good_issues, good_rel)
        self.assertNotIn("INV-5", out["proof-blocked-by-whole-feature"][1])

    def test_a_proof_must_wait_for_every_dev_ticket_of_the_feature(self):
        issues, rel = self.good()
        rel = [r for r in rel if not (r["from"] == "INV-3" and r["to"] == "INV-4")]
        self.assertEqual(self.run_rules(issues, rel)["proof-blocked-by-whole-feature"], ("FAIL", ["INV-4"]))

    def test_a_done_proof_needs_its_sub_proofs_done(self):
        issues, rel = self.good()
        issues[3]["state"] = "completed"
        self.assertEqual(self.run_rules(issues, rel)["done-proof-needs-done-subproofs"], ("FAIL", ["INV-4"]))

    def test_a_done_ticket_cannot_be_blocked_by_an_open_one_whatever_its_type(self):
        issues, rel = self.good()
        issues[2]["state"] = "completed"          # INV-3 (Technical task) Done ...
        rel = rel + _blocks(("INV-1", "INV-3"))   # ... while the open Bug INV-1 blocks it
        self.assertEqual(self.run_rules(issues, rel)["closed-needs-closed-blockers"], ("FAIL", ["INV-3"]))
        issues[0]["state"] = "canceled"
        self.assertEqual(self.run_rules(issues, rel)["closed-needs-closed-blockers"][0], "PASS")

    def test_a_done_parent_needs_all_its_sub_issues_closed(self):
        issues, rel = self.good()
        issues[0]["state"] = "completed"          # the Bug INV-1 is Done, its fix INV-2 is not
        self.assertEqual(self.run_rules(issues, rel)["closed-parent-needs-closed-children"], ("FAIL", ["INV-1"]))
        issues[1]["state"] = "completed"
        self.assertEqual(self.run_rules(issues, rel)["closed-parent-needs-closed-children"][0], "PASS")

    def test_the_neighbourhood_follows_blocks_and_parent_links_both_ways_up_to_the_depth(self):
        issues, rel = self.good()
        raw = {"project": {"name": "x", "milestones": ["Invitations"]}, "issues": issues, "relations": rel}
        g = ld.build_export(raw, URL, "acme")
        self.assertEqual(ld.neighborhood(g, "INV-1", 0), {"INV-1"})
        self.assertEqual(ld.neighborhood(g, "INV-1", 1), {"INV-1", "INV-2"})                    # its sub-issue
        self.assertEqual(ld.neighborhood(g, "INV-1", 2), {"INV-1", "INV-2", "INV-4"})  # what INV-2 blocks
        self.assertEqual(ld.neighborhood(g, "INV-1", None), {"INV-%d" % i for i in range(1, 6)})
        with self.assertRaises(SystemExit):
            ld.neighborhood(g, "INV-99", 1)

    def test_a_feature_with_too_many_dev_tickets_warns(self):
        issues, rel = self.good()
        issues += [_issue("INV-%d" % (20 + i), "Technical task", "Invitations", estimate=1) for i in range(7)]
        out = self.run_rules(issues, rel)
        self.assertEqual(out["feature-stays-digestible"][0], "WARN")

    def test_two_top_level_dev_tickets_in_a_feature_warn_until_one_is_the_master(self):
        issues, rel = self.good()
        issues.append(_issue("INV-30", "Technical task", "Invitations", estimate=1))
        self.assertEqual(self.run_rules(issues, rel)["feature-has-one-master"][0], "WARN")
        for i in issues:                                  # the second ticket becomes a sub-issue of the first
            if i["identifier"] == "INV-30":
                i["parent"] = {"identifier": "INV-3"}
        self.assertNotIn(self.run_rules(issues, rel)["feature-has-one-master"][0], ("FAIL", "WARN"))

    def test_a_proof_needs_no_environment_and_none_is_mandatory(self):
        # one Proof, no Environment label, no Prod or Staging pair: nothing to flag
        out = self.run_rules(*self.good())
        self.assertEqual({k for k in out if "environment" in k or k.startswith("prod-")} - {"feature-not-named-after-environment"}, set())
        self.assertNotIn("environment", self.model["binding"]["attributes"])
        self.assertNotIn("environment", self.model["generic"]["attributes"])
        self.assertEqual(self.model["generic"]["reports"], [])

    def test_proofs_shown_in_different_places_do_not_wait_for_each_other(self):
        # made up: a fact shown in dev and a fact shown in prod, two top-level Proofs, no blocking between them
        issues, rel = self.good()
        issues += [_issue("INV-6", "Proof", "Invitations"), _issue("INV-7", "Proof", "Invitations", parent="INV-6")]
        rel += _blocks(("INV-2", "INV-6"), ("INV-3", "INV-6"))
        bad = {k: v for k, v in self.run_rules(issues, rel).items() if v[0] in ("FAIL", "WARN")}
        self.assertEqual(bad, {})

    def test_every_proof_still_waits_for_every_dev_ticket_of_the_feature(self):
        issues, rel = self.good()
        issues += [_issue("INV-6", "Proof", "Invitations"), _issue("INV-7", "Proof", "Invitations", parent="INV-6")]
        rel += _blocks(("INV-2", "INV-6"))   # INV-3 missing: partial proof
        self.assertEqual(self.run_rules(issues, rel)["proof-blocked-by-whole-feature"], ("FAIL", ["INV-6"]))

    def test_a_feature_named_after_an_environment_still_warns(self):
        issues, rel = self.good()
        out = self.run_rules(issues, rel, milestones=("Invitations", "Deposit on staging", "Productivity"))
        self.assertEqual(out["feature-not-named-after-environment"], ("WARN", ["Deposit on staging"]))

    def test_the_templates_ask_where_the_proof_is_shown(self):
        with open(os.path.join(SEMANTICS_SKILL, "templates", "tickets", "proof.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("Where it will be shown", text)
        self.assertNotIn("Environment** label", text)


class VerifyTests(unittest.TestCase):
    """The SHIPPED template (references/semantics.json) is one proposal among others: it must load and
    behave on its fixtures. The engine itself is proven independent of it in EngineTests."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.model = ld.load_semantics(SEMANTICS)
        self.model["binding"]["attributes"]["addressee"]["team_keys"] = TEAM_KEYS

    def graph(self, fixture):
        return ld.build_export(load(fixture), URL, "acme")

    def outcome(self, fixture, rule):
        (v,) = ld.verify_graph(self.model, self.graph(fixture), only=[rule])
        return v.status, [n["identifier"] for n, _ in v.fail], [n["identifier"] for n, _ in v.unknown]

    def semantics_file(self, model):
        path = os.path.join(self.dir.name, "semantics.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(model, fh)
        return path

    def graph_file(self, fixture):
        path = os.path.join(self.dir.name, "g.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.graph(fixture), fh)
        return path

    def test_every_rule_passes_on_the_passing_fixture(self):
        for r in self.model["generic"]["rules"]:
            with self.subTest(rule=r["id"]):
                self.assertEqual(self.outcome(SEM_PASS, r["id"])[0], "PASS")

    def test_each_rule_fails_on_the_right_issues(self):
        expected = {
            "one-type": ["INV-8", "INV-9"],
            "one-addressee-at-most": ["INV-5"],
            "addressee-on-waiting": ["INV-6"],
            "addressee-only-on-waiting": ["INV-7"],
            "waiting-in-addressee-team": ["TT-6"],
            "proof-blocked-by-change": ["INV-11"],
            "proof-blocked-by-whole-lot": ["INV-10", "INV-11"],
            "done-proof-needs-done-change": [],
            "one-environment-at-most": [], "proof-has-environment": [], "environment-only-on-proof": [],
            "lot-has-proof": [], "prod-proof-after-staging": [],
            "lot-not-named-after-environment": [], "lot-proved-on-each-environment": [],
            "change-recommends-proof": ["INV-2"],
            "required-sections": ["INV-4"],
        }
        self.assertEqual(set(expected), {r["id"] for r in self.model["generic"]["rules"]})
        for rule, fails in expected.items():
            if not fails:   # exercised on its own fixture, see the state tests below
                continue
            with self.subTest(rule=rule):
                status, failed, _ = self.outcome(SEM_FAIL, rule)
                self.assertEqual((status, failed), ("FAIL", fails))

    def test_unreadable_facts_are_unknown_not_failures(self):
        self.assertEqual(self.outcome(SEM_FAIL, "change-recommends-proof")[2], ["INV-3", "INV-4"])
        self.assertEqual(self.outcome(SEM_FAIL, "required-sections")[2], ["INV-3"])
        self.assertEqual(self.outcome(SEM_FAIL, "waiting-in-addressee-team")[2], ["INV-6"])

    def test_the_whole_lot_rule_names_the_missing_blockers(self):
        (v,) = ld.verify_graph(self.model, self.graph(SEM_FAIL), only=["proof-blocked-by-whole-lot"])
        reasons = {n["identifier"]: why for n, why in v.fail}
        self.assertEqual(reasons["INV-10"], "not blocked by INV-2 of lot 'Lot A'")
        self.assertEqual(reasons["INV-11"], "not blocked by INV-1, INV-2 of lot 'Lot A'")

    def test_a_waiver_needs_the_word_none_in_the_proof_section(self):
        facts = ld.body_facts("## In plain words, with an example\n\nx\n\n## Recommended proof\n\n« none », internal.")
        self.assertEqual(facts["sections"], ["In plain words, with an example", "Recommended proof"])
        self.assertEqual(facts["texts"]["Recommended proof"], "none , internal.")
        waiver = re.compile(next(r["waiver"]["match"] for r in ld.load_json(SEMANTICS)["generic"]["rules"] if "waiver" in r), re.I)
        self.assertTrue(waiver.search(facts["texts"]["Recommended proof"]))
        self.assertFalse(waiver.search(ld.body_facts("## Recommended proof\n\nLink to the Proof, none yet.")["texts"]["Recommended proof"]))
        self.assertNotIn("Recommended proof", ld.body_facts("## Impact\n\nx")["texts"])
        self.assertIsNone(ld.body_facts(None))

    def test_cli_pass_exits_zero_and_prints_one_line_per_rule(self):
        res = run_cli("verify", self.graph_file(SEM_PASS), "--semantics", self.semantics_file(self.model))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("PASS    one-type  (8 checked, 0 fail, 0 unknown)", res.stdout)
        self.assertIn("17 rule(s): 17 pass, 0 warn, 0 fail, 0 unknown, 0 n/a", res.stdout)

    def test_cli_issue_scope_reports_only_the_neighbourhood_and_depth_needs_an_issue(self):
        res = run_cli("verify", self.graph_file(SEM_FAIL), "--semantics", self.semantics_file(self.model),
                      "--issue", "INV-8", "--depth", "0")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("scope: INV-8 and its neighbours within 0 hop(s): 1 issue(s)", res.stdout)
        self.assertTrue(any(l.strip().startswith("FAIL     INV-8") for l in res.stdout.splitlines()))
        self.assertFalse(any(l.strip().startswith("UNKNOWN  INV-3") for l in res.stdout.splitlines()))
        self.assertNotIn("\nreport ", res.stdout)
        bad = run_cli("verify", self.graph_file(SEM_FAIL), "--semantics", self.semantics_file(self.model), "--depth", "2")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("--depth goes with an issue target", bad.stderr)

    def test_cli_without_target_or_session_asks_for_one(self):
        res = run_cli("verify")
        self.assertEqual(res.returncode, 2)
        self.assertIn("no target", res.stderr)

    def test_issue_references_are_read_from_ids_and_urls_only(self):
        self.assertEqual(ld.parse_issue_ref("tt-12"), (None, "TT-12"))
        self.assertEqual(ld.parse_issue_ref("https://linear.app/acme/issue/TT-12/some-slug"), ("acme", "TT-12"))
        self.assertIsNone(ld.parse_issue_ref("https://linear.app/acme/project/x-0123456789ab"))
        self.assertIsNone(ld.parse_issue_ref("deps.json"))

    def test_cli_fail_exits_one_and_lists_identifiers(self):
        res = run_cli("verify", self.graph_file(SEM_FAIL), "--semantics", self.semantics_file(self.model))
        self.assertEqual(res.returncode, 1)
        lines = res.stdout.splitlines()
        self.assertTrue(any(l.startswith("FAIL    one-type") for l in lines))
        self.assertTrue(any(l.strip().startswith("FAIL     INV-8") for l in lines))
        self.assertTrue(any(l.strip().startswith("UNKNOWN  INV-3") for l in lines))

    def test_default_semantics_leave_the_team_rule_unknown_and_strict_turns_it_into_a_failure(self):
        g = self.graph_file(SEM_PASS)
        res = run_cli("verify", g)
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("UNKNOWN waiting-in-addressee-team", res.stdout)
        self.assertEqual(run_cli("verify", g, "--strict").returncode, 1)

    def test_rule_filter_and_unknown_rule_id(self):
        g = self.graph_file(SEM_FAIL)
        res = run_cli("verify", g, "--rule", "one-addressee-at-most")
        self.assertEqual(res.returncode, 1)
        self.assertIn("1 rule(s): 0 pass, 0 warn, 1 fail", res.stdout)
        self.assertNotEqual(run_cli("verify", g, "--rule", "nope").returncode, 0)

    def test_a_done_proof_blocked_by_an_unfinished_dev_issue_fails(self):
        status, failed, unknown = self.outcome(SEM_STATE, "done-proof-needs-done-change")
        self.assertEqual((status, failed, unknown), ("FAIL", ["INV-3"], ["INV-5"]))   # INV-5: outside blocker, state unknown
        (v,) = ld.verify_graph(self.model, self.graph(SEM_STATE), only=["done-proof-needs-done-change"])
        self.assertIn("blocked by INV-1 (Technical task) still In Progress", dict((n["identifier"], w) for n, w in v.fail)["INV-3"])

    def test_the_environment_rules_fail_on_the_right_issues(self):
        expected = {
            "one-environment-at-most": ["ENV-6"],
            "proof-has-environment": ["ENV-4"],
            "environment-only-on-proof": ["ENV-5"],
            "lot-has-proof": ["Lot B", "Lot C"],
            "prod-proof-after-staging": ["ENV-3", "ENV-6"],
        }
        for rule, fails in expected.items():
            with self.subTest(rule=rule):
                status, failed, _ = self.outcome(SEM_ENV, rule)
                self.assertEqual((status, failed), ("FAIL", fails))

    def test_a_lot_without_a_proof_on_each_environment_is_raised(self):
        (v,) = ld.verify_graph(self.model, self.graph(SEM_ENV), only=["lot-proved-on-each-environment"])
        self.assertEqual(v.status, "WARN")
        self.assertEqual([(n["identifier"], why) for n, why in v.fail], [
            ("Lot B", "no Proof on Staging, Prod (lot: 2 issue(s))"), ("Lot C", "no Proof on Staging, Prod (lot: 0 issue(s))")])

    def test_the_environments_a_lot_concerns_can_be_narrowed(self):
        rules = self.overlay(rules=[{"id": "lot-proved-on-each-environment", "rule": "grouping-covers-attribute", "grouping": "lot",
                                     "subject": "Proof", "attribute": "environment", "values": ["Staging"]}])
        model = ld.load_semantics(SEMANTICS, [rules])
        (v,) = ld.verify_graph(model, self.graph(SEM_ENV), only=["lot-proved-on-each-environment"])
        self.assertEqual([(n["identifier"], why) for n, why in v.fail][-1][1], "no Proof on Staging (lot: 0 issue(s))")
        bad = self.overlay(rules=[{"id": "x", "rule": "grouping-covers-attribute", "grouping": "lot",
                                   "subject": "Proof", "attribute": "environment", "values": ["Moon"]}])
        with self.assertRaises(SystemExit):
            ld.load_semantics(SEMANTICS, [bad])

    def test_a_lot_named_after_an_environment_warns_from_the_configured_environments(self):
        g = self.graph(SEM_PASS)
        g["project"]["milestones"] = ["Invitations", "Deposit on staging", "Prod rollout", "Recette finale", "Productivity"]
        (v,) = ld.verify_graph(self.model, g, only=["lot-not-named-after-environment"])
        self.assertEqual(v.status, "WARN")
        self.assertEqual([n["identifier"] for n, _ in v.fail], ["Deposit on staging", "Prod rollout", "Recette finale"])
        (ok,) = ld.verify_graph(self.model, self.graph(SEM_PASS), only=["lot-not-named-after-environment"])
        self.assertEqual(ok.status, "PASS")
        # another environment list, another vocabulary: nothing hardcoded in the engine
        self.model["binding"]["attributes"]["environment"]["values"] = ["Dev", "Live"]
        self.model["binding"]["attributes"]["environment"]["aliases"] = {"Live": ["go-live"]}
        (v,) = ld.verify_graph(self.model, g, only=["lot-not-named-after-environment"])
        self.assertEqual(v.status, "PASS")
        g["project"]["milestones"] = ["Go-live of deposits"]
        (v,) = ld.verify_graph(self.model, g, only=["lot-not-named-after-environment"])
        self.assertEqual(v.status, "WARN")

    def test_warnings_never_set_a_failing_exit_code(self):
        ONLY = ("--rule", "lot-not-named-after-environment", "--rule", "lot-proved-on-each-environment")
        g = self.graph(SEM_PASS)
        g["project"]["milestones"] = ["Invitations", "Deposit on staging"]
        path = os.path.join(self.dir.name, "w.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(g, fh)
        res = run_cli("verify", path, "--semantics", self.semantics_file(self.model), *ONLY)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("WARN", res.stdout)
        self.assertIn("2 warn", res.stdout)
        res = run_cli("verify", path, "--semantics", self.semantics_file(self.model), *ONLY, "--json")
        self.assertIn('"status": "WARN"', res.stdout)
        res = run_cli("verify", path, "--semantics", self.semantics_file(self.model), *ONLY, "--strict")
        self.assertEqual(res.returncode, 0)

    def test_the_lot_report_reads_the_environment_from_the_proofs(self):
        (rp,) = ld.build_reports(self.model, self.graph(SEM_ENV))
        rows = {r["grouping"]: r["cells"] for r in rp["rows"]}
        self.assertEqual(rows["Lot A"]["Staging"], {"done": 1, "total": 2, "status": "pending"})
        self.assertEqual(rows["Lot A"]["Prod"], {"done": 0, "total": 2, "status": "pending"})
        self.assertEqual(rows["Lot C"]["Staging"]["status"], "none")
        done = ld.build_reports(self.model, self.graph(SEM_PASS))[0]["rows"][0]["cells"]
        self.assertEqual((done["Staging"]["total"], done["Prod"]["total"]), (1, 1))

    def test_the_text_report_prints_one_line_per_lot(self):
        res = run_cli("verify", self.graph_file(SEM_ENV), "--exit-zero")
        self.assertIn("report lot-environments", res.stdout)
        self.assertRegex(res.stdout, r"Lot A\s+Staging ⧗ 1/2   Prod ⧗ 0/2")
        self.assertRegex(res.stdout, r"Lot C\s+Staging - 0/0   Prod - 0/0")

    def test_open_only_does_not_hide_the_state_rule(self):
        (v,) = ld.verify_graph(self.model, self.graph(SEM_STATE), only=["done-proof-needs-done-change"], open_only=True)
        self.assertEqual([n["identifier"] for n, _ in v.fail], ["INV-3"])

    def overlay(self, **kw):
        path = os.path.join(self.dir.name, "rules.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(kw, fh)
        return path

    def test_an_overlay_adds_rules_and_a_milestone_rule_is_project_level(self):
        rules = self.overlay(rules=[
            {"id": "staging-milestone", "rule": "grouping-exists", "grouping": "lot", "match": "staging|invit"},
            {"id": "prod-milestone", "rule": "grouping-exists", "grouping": "lot", "match": "^release", "min": 1}])
        model = ld.load_semantics(SEMANTICS, [rules])
        v = {x.rule["id"]: x for x in ld.verify_graph(model, self.graph(SEM_STATE))}
        self.assertEqual(v["staging-milestone"].status, "FAIL")   # milestones: Lot A, Release
        self.assertEqual(v["prod-milestone"].status, "PASS")
        good = ld.verify_graph(model, self.graph(SEM_PASS), only=["staging-milestone"])[0]
        self.assertEqual(good.status, "PASS")                      # « Invitations »

    def test_a_strict_feature_proof_rule_refuses_the_none_waiver(self):
        rules = self.overlay(rules=[{"id": "change-recommends-proof", "rule": "linked-or-waived", "subject": "Feature",
                                     "relations": ["blocks", "related"], "object": "Proof", "waivable": False}])
        model = ld.load_semantics(SEMANTICS, [rules])    # same id: replaces the base rule
        (v,) = ld.verify_graph(model, self.graph(SEM_STATE), only=["change-recommends-proof"])
        self.assertEqual(sorted(n["identifier"] for n, _ in v.fail), ["INV-6"])

    def test_disable_and_bad_overlays_are_refused(self):
        model = ld.load_semantics(SEMANTICS, [self.overlay(disable=["one-type"])])
        self.assertNotIn("one-type", {r["id"] for r in model["generic"]["rules"]})
        for bad in (dict(disable=["nope"]), dict(extra=1), dict(rules=[{"rule": "grouping-exists"}]),
                    dict(rules=[{"id": "x", "rule": "grouping-exists", "grouping": "lot", "match": "("}]),
                    dict(rules=[{"id": "x", "rule": "blocked-by-any", "objects": "@change"}])):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                ld.load_semantics(SEMANTICS, [self.overlay(**bad)])

    def test_cli_rules_flag_and_starter_file(self):
        starter = os.path.join(self.dir.name, "starter.json")
        self.assertEqual(run_cli("verify", "--init-rules", starter).returncode, 0)
        self.assertNotEqual(run_cli("verify", "--init-rules", starter).returncode, 0)   # never overwrites
        res = run_cli("verify", self.graph_file(SEM_PASS), "--rules", starter)
        self.assertIn("FAIL    bug-has-proof", res.stdout)      # INV-6 is a Bug with no linked Proof
        res = run_cli("verify", self.graph_file(SEM_STATE), "--rules", starter)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("N/A     bug-has-proof", res.stdout)

    def test_the_vocabulary_is_closed(self):
        self.model["generic"]["rules"].append({"id": "x", "rule": "vibes", "subject": "Bug"})
        res = run_cli("verify", self.graph_file(SEM_PASS), "--semantics", self.semantics_file(self.model))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("unknown kind 'vibes'", res.stderr)

    def test_a_rule_naming_an_unknown_type_is_rejected(self):
        self.model["generic"]["rules"].append(
            {"id": "x", "rule": "blocked-by-any", "subject": "Epic", "objects": "@change"})
        res = run_cli("verify", self.graph_file(SEM_PASS), "--semantics", self.semantics_file(self.model))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("unknown type or role", res.stderr)

    def test_every_template_heading_required_by_the_model_exists_in_its_template(self):
        # the model's required sections must come from the template files, not from memory
        root = SEMANTICS_SKILL
        shipped = ld.load_semantics(SHIPPED)
        for t in shipped["generic"]["types"]:
            f = shipped["binding"]["templates"][t["id"]]["file"]
            with open(os.path.join(root, f), encoding="utf-8") as fh:
                heads = [ld.norm(h) for h in re.findall(r"(?m)^## (.+)$", fh.read())]
            for sec in t["required_sections"]:
                with self.subTest(type=t["id"], section=sec):
                    self.assertTrue(any(h.startswith(ld.norm(sec)) for h in heads))

    def test_generic_block_never_names_linear_label_groups(self):
        def strip(x):  # prose comments and anchors into ticket-types.md may name the tool
            if isinstance(x, dict):
                return {k: strip(v) for k, v in x.items() if k not in ("_comment", "source")}
            return [strip(v) for v in x] if isinstance(x, list) else x
        text = json.dumps(strip(self.model["generic"]))
        for word in ("Linear", "label", "milestone", "workspace"):
            with self.subTest(word=word):
                self.assertNotIn(word, text.replace("`", ""))


class MilestoneStub(http.server.BaseHTTPRequestHandler):
    milestones = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "projects(filter" in body["query"]:
            data = {"projects": {"nodes": [{"id": "u", "name": "P", "projectMilestones": {"nodes": self.milestones}}]}}
        else:
            data = {"project": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
        payload = json.dumps({"data": data}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    unittest.main()


ENGINE_MODEL = os.path.join(HERE, "fixtures", "engine-model.json")
ENGINE_RAW = os.path.join(HERE, "fixtures", "engine-raw.json")
ENGINE_EXPECTED = [
    ("a-wave-named-go", "(project)", "FAIL"),
    ("check-done-needs-code-done", "ZZ-5", "FAIL"),
    ("check-in-wave-of-code", "ZZ-5", "FAIL"),
    ("spike-under-story", "ZZ-3", "FAIL"),
    ("story-has-check", "ZZ-7", "FAIL"),
    ("story-has-spike-or-skip", "ZZ-7", "FAIL"),
    ("wave-has-check", "Later", "FAIL"),
]
VERIFY_FUNCTIONS = ("load_semantics", "apply_overlay", "retype", "resolve_types", "group_labels",
                    "verify_rule", "verify_graph", "verify_main")
BUSINESS_WORDS = ("proof", "feature", "bug", "addressee", "recommended", "lot", "improvement",
                  "question", "research", "technical", "waiting")


class EngineTests(unittest.TestCase):
    """The engine is independent of the model: a vocabulary shared with nothing in the shipped file
    (types Story/Spike/Check, label group Kind, grouping « wave ») yields an exact, deterministic list."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.graph_path = os.path.join(self.dir.name, "g.json")
        with open(self.graph_path, "w", encoding="utf-8") as fh:
            json.dump(ld.build_export(load(ENGINE_RAW), URL, "acme"), fh)

    def run_json(self, *extra):
        res = run_cli("verify", self.graph_path, "--semantics", ENGINE_MODEL, "--json", *extra)
        return res, json.loads(res.stdout)

    def test_the_list_of_inconsistencies_is_exact_and_deterministic(self):
        res, first = self.run_json()
        self.assertEqual([(f["rule"], f["issue"], f["status"]) for f in first["inconsistencies"]], ENGINE_EXPECTED)
        self.assertEqual(self.run_json()[1], first)
        self.assertEqual(res.stdout, self.run_json()[0].stdout)

    def test_a_report_is_declared_by_the_model(self):
        _, out = self.run_json()
        (rp,) = out["reports"]
        self.assertEqual((rp["id"], rp["by"]), ("wave-stages", ["Alpha", "Live"]))
        rows = {r["grouping"]: r["cells"] for r in rp["rows"]}
        self.assertEqual(rows["Wave 1"]["Live"], {"done": 1, "total": 1, "status": "done"})
        self.assertEqual(rows["Wave 1"]["Alpha"]["status"], "none")
        self.assertEqual(rows["Later"]["Live"]["status"], "none")

    def test_an_issue_typed_with_another_vocabulary_is_not_judged(self):
        _, out = self.run_json()
        self.assertNotIn("ZZ-6", {f["issue"] for f in out["inconsistencies"]})   # label Type=Proof means nothing here

    def test_a_finding_says_what_is_wrong(self):
        _, out = self.run_json()
        why = {(f["rule"], f["issue"]): f["reason"] for f in out["inconsistencies"]}
        self.assertEqual(why[("check-done-needs-code-done", "ZZ-5")], "is Done but blocked by ZZ-2 (Story) still Doing")
        self.assertEqual(why[("spike-under-story", "ZZ-3")], "no linked Story")
        self.assertIn("Wave 1 | Later", why[("a-wave-named-go", "(project)")])

    def test_it_reports_without_blocking_when_asked(self):
        self.assertEqual(self.run_json()[0].returncode, 1)
        self.assertEqual(self.run_json("--exit-zero")[0].returncode, 0)

    def test_the_text_report_names_the_model_it_ran(self):
        res = run_cli("verify", self.graph_path, "--semantics", ENGINE_MODEL, "--exit-zero")
        self.assertIn("model: " + ENGINE_MODEL, res.stdout)

    def test_the_engine_only_speaks_linear(self):
        model = load(ENGINE_MODEL)
        for label, edit in (
                ("relation", lambda m: m["generic"]["rules"][1].update(relations=["depends"])),
                ("grouping field", lambda m: m["binding"]["groupings"]["wave"].update(node_field="sprint")),
                ("state kind", lambda m: m["binding"]["states"].update(done_kinds=["shipped"]))):
            with self.subTest(label):
                broken = json.loads(json.dumps(model))
                edit(broken)
                path = os.path.join(self.dir.name, "m.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(broken, fh)
                res = run_cli("verify", self.graph_path, "--semantics", path)
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("Linear", res.stderr)

    def test_a_waiver_is_declared_by_the_rule_not_known_to_the_engine(self):
        model = load(ENGINE_MODEL)
        model["generic"]["rules"][3]["waiver"]["match"] = "^because"      # now ZZ-2 is waived and ZZ-1 is not
        path = os.path.join(self.dir.name, "m.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(model, fh)
        _, out = self.run_json("--semantics", path)   # the later --semantics wins
        waived = [f["issue"] for f in out["inconsistencies"] if f["rule"] == "story-has-spike-or-skip"]
        self.assertEqual(waived, ["ZZ-1"])            # ZZ-7 now says « because » (waived); ZZ-1 says « skip » (no longer)

    def test_verify_code_names_no_business_word(self):
        import ast
        import inspect
        for name in VERIFY_FUNCTIONS:
            tree = ast.parse(inspect.getsource(getattr(ld, name)).lstrip())
            doc = {id(n.body[0]) for n in ast.walk(tree)
                   if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}
            for node in ast.walk(tree):
                words = []
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc:
                    words.append(node.value)
                if isinstance(node, ast.Name):
                    words.append(node.id)
                for text in words:
                    for bad in BUSINESS_WORDS:
                        with self.subTest(function=name, text=text, word=bad):
                            self.assertNotIn(bad, text.lower())
