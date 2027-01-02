#!/usr/bin/env python3
"""Tests for the rpg-scenario scripts.

    python skills/rpg-scenario/scripts/test_rpg.py
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

import rpg_lib  # noqa: E402
from validate import two_disjoint_paths, validate  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
EXAMPLE = SCRIPTS.parent / "references" / "example"
MAP = json.loads((EXAMPLE / "map.json").read_text(encoding="utf-8"))
SCENARIO = json.loads((EXAMPLE / "scenario.json").read_text(encoding="utf-8"))
TEMPLATE = f"<!doctype html><!-- __RPG_DATA__ --><body>{rpg_lib.DATA_TAG}</body>"


def find(items, ident):
    return next(i for i in items if i["id"] == ident)


def node(m, ident):
    return find(m["nodes"], ident)


def edge(m, ident):
    return find(m["edges"], ident)


def sit(s, ident):
    return find(s["situations"], ident)


def choice(s, ident):
    return find([c for x in s["situations"] for c in x["choices"]], ident)


def outcome(s, ident):
    return find([o for x in s["situations"] for k in x["checks"] for o in k["outcomes"]], ident)


def clue(ident):
    return {"give_clue": {"id": ident}}


def run(m, s):
    return validate(m, s)


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        self.m, self.s = copy.deepcopy(MAP), copy.deepcopy(SCENARIO)

    def assert_errors(self, *expected):
        """Every (code, id) is reported, and no other code is."""
        problems = [p for p in run(self.m, self.s) if p[0] == "ERROR"]
        got = {(p[1], p[2]) for p in problems}
        for pair in expected:
            self.assertIn(pair, got, problems)
        self.assertEqual({p[1] for p in problems}, {c for c, _ in expected}, problems)

    def assert_valid(self):
        self.assertEqual([p for p in run(self.m, self.s) if p[0] == "ERROR"], [])

    def test_example_is_valid(self):
        self.assertEqual(run(self.m, self.s), [])

    # -- dangling ids -------------------------------------------------------
    def test_dangling_edge_end(self):
        edge(self.m, "e-inn")["to"] = "nowhere-place"
        self.assert_errors(("DANGLING", "nowhere-place"))

    def test_dangling_leads_to(self):
        choice(self.s, "ch-pay")["leadsTo"] = "sit-ghost"
        self.assert_errors(("DANGLING", "sit-ghost"))

    def test_dangling_start_and_keypoint_situation(self):
        self.s["start"] = "sit-ghost"
        self.s["keypoints"][1]["situation"] = "sit-phantom"
        self.assert_errors(("DANGLING", "sit-ghost"), ("DANGLING", "sit-phantom"))

    def test_dangling_effect_refs(self):
        choice(self.s, "ch-pay")["effects"] = [
            clue("cl-ghost"), {"reveal": {"id": "n-ghost"}}, {"remove_edge": {"id": "e-ghost"}}]
        self.assert_errors(("DANGLING", "cl-ghost"), ("DANGLING", "n-ghost"), ("DANGLING", "e-ghost"))

    def test_dangling_condition(self):
        sit(self.s, "sit-hearing")["npcMoves"][1]["when"] = [{"revealed": "x-ghost"}]
        self.assert_errors(("DANGLING", "x-ghost"))

    def test_dangling_revelation_refs(self):
        self.s["revelations"][0]["neededBefore"].append("k-ghost")
        self.s["revelations"][0]["secret"] = "inn"
        self.assert_errors(("DANGLING", "k-ghost"), ("DANGLING", "inn"))

    def test_edges_created_by_effects_are_known(self):
        choice(self.s, "ch-pay")["effects"] = [{"add_edge": {"edge": {
            "id": "e-new", "from": "innkeeper", "to": "collector", "type": "foaf:knows",
            "visibility": "players"}}}]
        choice(self.s, "ch-follow")["when"] = [{"revealed": "e-new"}]
        choice(self.s, "ch-read")["effects"] += [
            {"remove_edge": {"id": "e-new"}}, {"reveal": {"id": "st-collector-party"}}]
        self.assert_valid()

    # -- duplicate ids and format --------------------------------------------
    def test_duplicate_node_edge_id(self):
        edge(self.m, "e-inn")["id"] = "inn"
        self.assert_errors(("DUPLICATE", "inn"))

    def test_duplicate_choice_clock_id(self):
        self.s["clock"][0]["id"] = "ch-pay"
        self.assert_errors(("DUPLICATE", "ch-pay"))

    def test_id_not_kebab_case(self):
        choice(self.s, "ch-pay")["id"] = "Ch_Pay"
        self.assert_errors(("FORMAT", "Ch_Pay"))

    def test_missing_key(self):
        del sit(self.s, "sit-road")["stakes"]
        self.assert_errors(("FORMAT", "sit-road"))

    def test_check_needs_success_and_failure(self):
        check = sit(self.s, "sit-levy")["checks"][0]
        for outcomes in (check["outcomes"][:1], []):
            with self.subTest(outcomes=len(outcomes)):
                check["outcomes"] = outcomes
                if not outcomes:
                    # The success clue is gone with the outcomes: give it on entry.
                    sit(self.s, "sit-levy")["onEnter"] = [clue("cl-unease")]
                self.assert_errors(("FORMAT", "c-insight"))

    def test_dangling_other_refs(self):
        cases = {
            "x-revelation": lambda s: s["clues"].append(
                {"id": "cl-extra", "revelation": "x-revelation", "text": "t"}),
            "x-clue": lambda s: choice(s, "ch-follow").update(when=[{"clue": "x-clue"}]),
            "x-who": lambda s: choice(s, "ch-follow").update(
                when=[{"stance": ["x-who", "party", "ally"]}]),
            "x-node": lambda s: choice(s, "ch-pay").update(effects=[
                {"set_stance": {"from": "x-node", "to": "party", "stance": "ally"}}]),
        }
        for ident, breaks in cases.items():
            with self.subTest(ident=ident):
                self.setUp()
                breaks(self.s)
                self.assert_errors(("DANGLING", ident))

    # -- FR-4 and FR-5 -------------------------------------------------------
    def test_tie_wrong_kinds(self):
        for ident, change in (("e-inn", {"to": "collector"}), ("e-employ", {"to": "inn"}),
                              ("e-concerns", {"to": "party"}), ("e-employ", {"type": "foaf:member"}),
                              ("e-knows", {"to": "steward"}), ("e-inn", {"type": "rpg:relates"})):
            with self.subTest(ident=ident, change=change):
                self.setUp()
                edge(self.m, ident).update(change)
                self.assert_errors(("TIE", ident))

    def test_tie_certainty(self):
        edge(self.m, "e-knows")["data"]["certainty"] = "maybe"
        self.assert_errors(("TIE", "e-knows"))

    def test_stance_value_apparent_id_and_kinds(self):
        for change in ({"stance": "friend"}, {"apparent": "friend"}, {"id": "st-wrong"},
                       {"to": "inn", "id": "st-innkeeper-inn"}):
            with self.subTest(change=change):
                self.setUp()
                target = edge(self.m, "st-innkeeper-party")
                target.update(change)
                self.assert_errors(("TIE", target["id"]))

    def test_second_stance_for_a_pair(self):
        self.m["edges"].append(dict(edge(self.m, "st-collector-steward")))
        self.assert_errors(("DUPLICATE", "st-collector-steward"))

    def test_set_stance_effect_is_checked(self):
        choice(self.s, "ch-pay")["effects"] = [
            {"set_stance": {"from": "collector", "to": "inn", "stance": "ally"}}]
        self.assert_errors(("TIE", "st-collector-inn"))

    def test_add_edge_effect_is_checked(self):
        for change in ({"type": "foaf:knows", "to": "inn"},
                       {"type": "rpg:stance", "stance": "ally"}):
            with self.subTest(change=change):
                self.setUp()
                added = {"id": "e-new", "from": "innkeeper", "to": "collector",
                         "visibility": "gm", **change}
                choice(self.s, "ch-pay")["effects"] = [{"add_edge": {"edge": added}}]
                self.assert_errors(("TIE", "e-new"))

    # -- person fields ------------------------------------------------------
    def test_person_fields(self):
        for part, field in (("data", "role"), ("data", "appearance"), ("gm", "history"),
                            ("gm", "wants"), ("gm", "fears"), ("gm", "voiceLine")):
            with self.subTest(field=field):
                self.setUp()
                del node(self.m, "collector")[part][field]
                self.assert_errors(("PERSON", "collector"))

    # -- exits, targets and cycles -------------------------------------------
    def test_exit_needs_an_unconditional_choice(self):
        road = sit(self.s, "sit-road")
        for c in road["choices"]:
            c["when"] = [{"flag": "x"}]
        road["checks"] = [{"id": "c-road", "trigger": "t", "skill": "s", "outcomes": [
            {"id": f"o-road-{d}", "degree": d, "text": d, "effects": [], "leadsTo": "sit-hearing"}
            for d in ("success", "failure")]}]
        self.assert_errors(("EXIT", "sit-road"))

    def test_exit_stay_does_not_count(self):
        # The hearing's only choice staying put leaves no way out.
        choice(self.s, "ch-expose")["leadsTo"] = "stay"
        self.assert_errors(("EXIT", "sit-hearing"))

    def test_cycle(self):
        sit(self.s, "sit-road")["choices"].append(
            {"id": "ch-loop", "label": "l", "when": [{"flag": "x"}], "effects": [],
             "leadsTo": "sit-levy"})
        self.assert_errors(("CYCLE", "sit-levy"))

    def test_self_loop_is_a_cycle(self):
        sit(self.s, "sit-road")["choices"].append(
            {"id": "ch-loop", "label": "l", "effects": [], "leadsTo": "sit-road"})
        self.assert_errors(("CYCLE", "sit-road"))

    # -- keypoints ------------------------------------------------------------
    def test_bypass(self):
        # A way to `end` that skips the keypoint is also a dead end for it.
        sit(self.s, "sit-road")["choices"].append(
            {"id": "ch-quit", "label": "q", "when": [{"flag": "x"}], "effects": [],
             "leadsTo": "end"})
        self.assert_errors(("BYPASS", "k-truth"), ("DEADEND", "ch-quit"))

    def test_bypass_wrong_order(self):
        self.s["keypoints"].reverse()
        self.assert_errors(("BYPASS", "k-levy"), ("DEADEND", "ch-expose"), ("ROUTES", "k-levy"))

    def test_deadend_failure_outcome(self):
        outcome(self.s, "o-insight-failure")["leadsTo"] = "end"
        self.assert_errors(("DEADEND", "o-insight-failure"), ("BYPASS", "k-truth"))

    def test_optional_keypoint_without_bypass_route(self):
        self.s["keypoints"][0]["required"] = False
        self.assert_errors(("OPTIONAL", "k-levy"))

    def test_optional_keypoint_with_a_route_around(self):
        self.s["keypoints"].insert(
            1, {"id": "k-road", "summary": "r", "required": False, "situation": "sit-road"})
        self.assert_valid()

    def test_routes_single_path(self):
        choice(self.s, "ch-refuse")["leadsTo"] = "sit-road"
        self.assert_errors(("ROUTES", "k-truth"))

    def test_routes_direct_edge_does_not_count(self):
        choice(self.s, "ch-refuse")["leadsTo"] = "sit-hearing"
        # Keep enough clues on the shortened route.
        choice(self.s, "ch-refuse")["effects"] += [clue("cl-seal"), clue("cl-date")]
        self.assert_errors(("ROUTES", "k-truth"))

    def test_routes_condition_is_not_a_way_forward(self):
        choice(self.s, "ch-pay")["when"] = [{"flag": "x"}]
        sit(self.s, "sit-levy")["choices"].append(
            {"id": "ch-other", "label": "o", "effects": [], "leadsTo": "sit-seizure"})
        self.assert_errors(("ROUTES", "k-truth"))

    def test_disjoint_paths_survive_a_greedy_trap(self):
        graph = {"a": ["x", "s"], "x": ["y", "u"], "y": ["b"], "u": ["v"], "v": ["b"],
                 "s": ["t"], "t": ["y"], "b": []}
        self.assertTrue(two_disjoint_paths(graph, "a", "b"))
        graph["s"] = []
        self.assertFalse(two_disjoint_paths(graph, "a", "b"))

    # -- clues ------------------------------------------------------------
    def test_too_few_clues(self):
        choice(self.s, "ch-follow")["effects"] = []
        choice(self.s, "ch-wait")["effects"] = [{"set_flag": {"name": "x"}}]
        self.assert_errors(("CLUES", "r-forgery"))

    def test_clues_only_from_success(self):
        outcome(self.s, "o-insight-success")["effects"] = [
            clue("cl-unease"), clue("cl-ink"), clue("cl-manor")]
        sit(self.s, "sit-road")["onEnter"] = []
        choice(self.s, "ch-follow")["effects"] = []
        choice(self.s, "ch-wait")["effects"] = [{"set_flag": {"name": "x"}}]
        self.assert_errors(("CLUES", "r-forgery"))
        self.assertIn("successful", run(self.m, self.s)[0][3])

    def test_target_on_enter_and_clock_do_not_count(self):
        choice(self.s, "ch-follow")["effects"] = []
        choice(self.s, "ch-wait")["effects"] = [{"set_flag": {"name": "x"}}]
        sit(self.s, "sit-hearing")["onEnter"] = [clue("cl-manor")]
        self.s["clock"][0]["effects"].append(clue("cl-date"))
        self.assert_errors(("CLUES", "r-forgery"))

    # -- leaks, clock, warnings ------------------------------------------------
    def test_leak_in_map(self):
        edge(self.m, "e-employ")["visibility"] = "players"
        self.assert_errors(("LEAK", "e-employ"))

    def test_leak_through_effect(self):
        self.s["clock"][0]["effects"][0]["set_stance"]["visibility"] = "players"
        self.assert_errors(("LEAK", "st-steward-party"))

    def test_empty_clock(self):
        self.s["clock"] = []
        self.assert_errors(("CLOCK", "clock"))
        del self.s["clock"]
        self.assert_errors(("CLOCK", "clock"))

    def test_same_choice_warning(self):
        choice(self.s, "ch-follow")["effects"] = []
        sit(self.s, "sit-road")["onEnter"].append(clue("cl-manor"))
        self.assertEqual([p[:3] for p in run(self.m, self.s)],
                         [("WARNING", "SAMECHOICE", "ch-wait")])

    # -- robustness -------------------------------------------------------
    def test_never_raises_on_mutated_documents(self):
        def paths(value, prefix=()):
            items = value.items() if isinstance(value, dict) else \
                enumerate(value) if isinstance(value, list) else ()
            for key, child in items:
                yield prefix + (key,)
                yield from paths(child, prefix + (key,))

        for index, original in enumerate((MAP, SCENARIO)):
            for path in paths(original):
                for replacement in (None, [], {}, 1, "x", "stay", "end", KeyError):
                    docs = [copy.deepcopy(MAP), copy.deepcopy(SCENARIO)]
                    parent = docs[index]
                    for key in path[:-1]:
                        parent = parent[key]
                    if replacement is KeyError:
                        del parent[path[-1]]
                    else:
                        parent[path[-1]] = replacement
                    with self.subTest(path=path, value=replacement):
                        validate(*docs)
        for junk in (None, [], 1, "x"):
            validate(junk, junk)


class ReplayTest(unittest.TestCase):
    def final(self, log, scenario=SCENARIO, m=MAP):
        for _, _, state in rpg_lib.replay(m, scenario, log):
            pass
        return state

    def test_refuse(self):
        state = self.final(["ch-refuse"])
        self.assertEqual(state.stance("collector", "party")["stance"], "enemy")
        self.assertEqual(state.stance("collector", "party")["visibility"], "players")
        self.assertEqual(state.clues, {"cl-seal"})

    def test_clock_before_and_after_end(self):
        state = self.final(["clk-burn", "ch-pay", "ch-wait", "ch-expose", "clk-burn"])
        burned = state.stance("steward", "party")
        self.assertEqual((burned["stance"], burned["visibility"]), ("enemy", "gm"))
        self.assertEqual(node(state.snapshot(), "forged-clause")["visibility"], "players")
        self.assertIn("cl-ink", state.clues)

    def test_stay_does_not_reenter(self):
        scenario = copy.deepcopy(SCENARIO)
        sit(scenario, "sit-levy")["onEnter"] = [{"set_stance": {
            "from": "party", "to": "collector", "stance": "neutral"}}]
        outcome(scenario, "o-insight-success")["effects"] = [
            {"remove_edge": {"id": "st-party-collector"}}]
        state = self.final(["o-insight-success"], scenario)
        self.assertIsNone(state.stance("party", "collector"))

    def test_set_stance_drops_apparent_and_keeps_visibility(self):
        scenario = copy.deepcopy(SCENARIO)
        choice(scenario, "ch-pay")["effects"] = [
            {"set_stance": {"from": "innkeeper", "to": "party", "stance": "neutral"}}]
        result = self.final(["ch-pay"], scenario).stance("innkeeper", "party")
        self.assertNotIn("apparent", result)
        self.assertEqual(result["visibility"], "players")

    def test_invalid_logs(self):
        scenario = copy.deepcopy(SCENARIO)
        choice(scenario, "ch-pay")["when"] = [{"flag": "never"}]
        for log, s in ((["ch-follow"], SCENARIO), (["ghost"], SCENARIO), ([1], SCENARIO),
                       ({}, SCENARIO), (["ch-pay"], scenario),
                       (["o-insight-success", "o-insight-failure"], SCENARIO),
                       (["ch-pay", "ch-wait", "ch-expose", "ch-expose"], SCENARIO)):
            with self.subTest(log=log), self.assertRaises(rpg_lib.RpgError):
                self.final(log, s)


def gm_strings(value, inside=False):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from gm_strings(child, inside or key == "gm")
    elif isinstance(value, list):
        for child in value:
            yield from gm_strings(child, inside)
    elif inside and isinstance(value, str):
        yield value


class CliTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        (self.dir / "t.html").write_text(TEMPLATE, encoding="utf-8")

    def write(self, name, value):
        path = self.dir / name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def cli(self, script, *args):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *args],
                                capture_output=True, encoding="utf-8")
        self.assertNotIn("Traceback", result.stderr)
        return result

    def export(self, script, log, m=MAP, scenario=SCENARIO):
        out = self.dir / "out.html"
        args = [self.write("map.json", m), self.write("scenario.json", scenario),
                "-o", str(out), "--template", str(self.dir / "t.html")]
        if log is not None:
            args += ["--route", self.write("log.json", log)]
        result = self.cli(script, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        html = out.read_text(encoding="utf-8")
        data = re.search(r'id="rpg-data">(.*?)</script>', html, re.S).group(1)
        self.assertNotIn("<", data)
        return html, json.loads(data), result

    def test_player_export(self):
        for log in ([], ["ch-refuse"]):
            with self.subTest(log=log):
                html, payload, _ = self.export("export_players.py", log)
                self.assertEqual(payload["view"], "players")
                self.assertEqual(len(payload["states"]), 1)
                state = payload["states"][0]
                self.assertEqual((state["step"], state["label"]), (None, ""))
                world = state["map"]
                self.assertEqual({n["id"] for n in world["nodes"]},
                                 {"party", "collector", "innkeeper", "inn"})
                self.assertTrue(all(n["visibility"] == "players" for n in world["nodes"]))
                self.assertTrue(all("gm" not in x for x in world["nodes"] + world["edges"]))
                ids = {e["id"] for e in world["edges"]}
                expected = {"e-inn", "st-innkeeper-party"}
                self.assertEqual(ids, expected | ({"st-collector-party"} if log else set()))
                self.assertEqual(edge(world, "st-innkeeper-party")["stance"], "ally")
                for text in [*gm_strings(MAP), "apparent", "steward", "forged", "ch-", "sit-",
                             "cl-", "clk-", "set_stance"]:
                    self.assertNotIn(text, html)

    def test_player_export_after_reveal(self):
        _, payload, _ = self.export("export_players.py", ["ch-pay", "ch-wait", "ch-expose"])
        world = payload["states"][0]["map"]
        self.assertEqual(node(world, "forged-clause")["data"]["truth"], "The steward wrote the clause")
        self.assertNotIn("e-concerns", {e["id"] for e in world["edges"]})

    def test_gm_render(self):
        _, payload, _ = self.export("render_gm.py", ["ch-refuse", "clk-burn"])
        self.assertEqual([s["step"] for s in payload["states"]], [None, "ch-refuse", "clk-burn"])
        self.assertEqual(payload["states"][1]["label"], "If they refuse")
        first, last = payload["states"][0]["map"], payload["states"][-1]["map"]
        self.assertEqual(edge(first, "st-innkeeper-party")["apparent"], "ally")
        self.assertIn("gm", node(first, "collector"))
        self.assertNotIn("st-collector-party", {e["id"] for e in first["edges"]})
        self.assertIn("st-steward-party", {e["id"] for e in last["edges"]})
        _, payload, _ = self.export("render_gm.py", None)
        self.assertEqual(len(payload["states"]), 1)

    def test_images_and_escaping(self):
        outside = self.dir / "secret.png"
        outside.write_bytes(b"x")
        (self.dir / "adv").mkdir()
        (self.dir / "adv" / "ok.PNG").write_bytes(b"x")
        (self.dir / "adv" / "no.svg").write_bytes(b"x")
        m = copy.deepcopy(MAP)
        node(m, "inn")["name"] = "</script><b>é"
        cases = {"ok.PNG": "data:image/png;base64,eA==", "data:image/gif;base64,AA": None,
                 "../secret.png": "", str(outside): "", "http://example.test/a.png": "",
                 "no.svg": "", "missing.png": ""}
        for value, expected in cases.items():
            with self.subTest(value=value):
                node(m, "collector")["data"]["image"] = value
                out = self.dir / "out.html"
                result = self.cli(
                    "render_gm.py", self.write("adv/map.json", m),
                    self.write("adv/scenario.json", SCENARIO), "-o", str(out),
                    "--template", str(self.dir / "t.html"))
                self.assertEqual(result.returncode, 0, result.stderr)
                data = re.search(r'id="rpg-data">(.*?)</script>',
                                 out.read_text(encoding="utf-8"), re.S).group(1)
                world = json.loads(data)["states"][0]["map"]
                self.assertEqual(node(world, "inn")["name"], "</script><b>é")
                got = node(world, "collector")["data"].get("image", "")
                self.assertEqual(got, value if expected is None else expected)
                self.assertEqual("WARNING" in result.stderr, expected == "")

    def test_validate_cli(self):
        ok = self.cli("validate.py", str(EXAMPLE / "map.json"), str(EXAMPLE / "scenario.json"))
        self.assertEqual((ok.returncode, ok.stdout), (0, ""))
        s = copy.deepcopy(SCENARIO)
        choice(s, "ch-pay")["leadsTo"] = "sit-é"
        bad = self.cli("validate.py", str(EXAMPLE / "map.json"), self.write("s.json", s))
        self.assertEqual(bad.returncode, 1)
        self.assertIn("ERROR DANGLING sit-é: ", bad.stdout)
        (self.dir / "broken.json").write_text("{", encoding="utf-8")
        broken = self.cli("validate.py", str(self.dir / "broken.json"), str(self.dir / "absent"))
        self.assertEqual(broken.returncode, 1)
        self.assertTrue(broken.stdout.startswith("ERROR FORMAT input: "))

    def test_export_errors(self):
        maps = [str(EXAMPLE / "map.json"), str(EXAMPLE / "scenario.json")]
        tail = ["-o", str(self.dir / "o.html"), "--template", str(self.dir / "t.html")]
        bad_log = self.cli("export_players.py", *maps, "--route",
                           self.write("log.json", ["ch-follow"]), *tail)
        self.assertEqual(bad_log.returncode, 1)
        self.assertIn("ch-follow", bad_log.stderr)
        bad_map = self.cli("render_gm.py", self.write("m.json", {"nodes": 1}), maps[1], *tail)
        self.assertEqual(bad_map.returncode, 1)
        (self.dir / "t.html").write_text("<html></html>", encoding="utf-8")
        self.assertEqual(self.cli("render_gm.py", *maps, *tail).returncode, 1)


if __name__ == "__main__":
    unittest.main()
