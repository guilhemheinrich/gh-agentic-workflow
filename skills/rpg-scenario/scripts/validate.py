#!/usr/bin/env python3
"""Validate a map and a scenario (FR-17, FR-18).

Prints one line per problem, `ERROR <CODE> <id>: message` or `WARNING ...`,
and exits 1 when there is an error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from rpg_lib import STANCE, STANCES, RpgError, load_json, shape_errors, utf8_streams

KEBAB = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
ACTORS = ("person", "group", "party")
TIES = {  # type: allowed (from kind, to kind) pairs
    "foaf:knows": {("person", "person")},
    "rpg:member_of": {("person", "group"), ("group", "group")},
    "rpg:is_in": {(k, "place") for k in ACTORS},
    "rpg:part_of": {("place", "place"), ("group", "group")},
    "rpg:knows_secret": {(k, "secret") for k in ACTORS},
    "rpg:concerns": {("secret", k) for k in ("person", "group", "place")},
}


class Report:
    def __init__(self):
        self.problems = []

    def add(self, code, ident, message, severity="ERROR"):
        # An id is untrusted text: it must not break the one-line-per-problem output.
        ident = re.sub(r"\s+", "_", str(ident))[:100] or "(empty)"
        problem = (severity, code, ident, " ".join(str(message).split()))
        if problem not in self.problems:
            self.problems.append(problem)

    def has(self, code):
        return any(p[1] == code for p in self.problems)


def effect_lists(scenario):
    """Yield (owner id, effects) for every place an effect can appear."""
    for s in scenario["situations"]:
        yield s["id"], s["onEnter"]
        for choice in s["choices"]:
            yield choice["id"], choice["effects"]
        for check in s["checks"]:
            for outcome in check["outcomes"]:
                yield outcome["id"], outcome["effects"]
    for step in scenario.get("clock", []):
        yield step["id"], step["effects"]


def effects_of(scenario, kind):
    for owner, effects in effect_lists(scenario):
        for effect in effects:
            if kind in effect:
                yield owner, effect[kind]


def transitions(situation):
    """Every choice and outcome of a situation."""
    yield from situation["choices"]
    for check in situation["checks"]:
        yield from check["outcomes"]


def check_ids(report, map_doc, scenario):
    situations = scenario["situations"]
    checks = [k for s in situations for k in s["checks"]]
    namespaces = {
        "node or edge": map_doc["nodes"] + map_doc["edges"],
        "choice, outcome or clock step": [t for s in situations for t in transitions(s)]
        + scenario.get("clock", []),
        "check": checks,
        "situation": situations,
        "keypoint": scenario["keypoints"],
        "revelation": scenario["revelations"],
        "clue": scenario["clues"],
    }
    added = [arg["edge"] for _, arg in effects_of(scenario, "add_edge")]
    for name, items in namespaces.items():
        seen = set()
        for item in items:
            if item["id"] in seen:
                report.add("DUPLICATE", item["id"], f"{name} id used twice")
            seen.add(item["id"])
    for item in [x for items in namespaces.values() for x in items] + added:
        if not KEBAB.fullmatch(item["id"]):
            report.add("FORMAT", item["id"], "id is not ASCII kebab-case")
    for check in checks:
        degrees = {o["degree"] for o in check["outcomes"]}
        for degree in ("success", "failure"):
            if degree not in degrees:
                report.add("FORMAT", check["id"], f"the check has no {degree} outcome")
    for s in situations:
        if s["id"] in ("stay", "end"):
            report.add("FORMAT", s["id"], "reserved word used as a situation id")


def check_edge(report, edge, kinds):
    ident, kind_of = edge["id"], edge["type"]
    missing = [edge[k] for k in ("from", "to") if edge[k] not in kinds]
    for ref in missing:
        report.add("DANGLING", ref, f"unknown node in edge {ident}")
    if kind_of == STANCE:
        if edge.get("stance") not in STANCES:
            report.add("TIE", ident, "stance must be ally, enemy or neutral")
        if "apparent" in edge and edge["apparent"] not in STANCES:
            report.add("TIE", ident, "apparent must be ally, enemy or neutral")
        if ident != f"st-{edge['from']}-{edge['to']}":
            report.add("TIE", ident, f"stance id must be st-{edge['from']}-{edge['to']}")
    elif "stance" in edge or "apparent" in edge:
        report.add("TIE", ident, "only a stance edge carries stance or apparent")
    if missing:
        return
    pair = (kinds[edge["from"]], kinds[edge["to"]])
    if kind_of == STANCE:
        ok = pair[0] in ACTORS and pair[1] in ACTORS
    elif kind_of == "rpg:relates":
        ok = bool({"group", "party"} & set(pair))
    elif kind_of.startswith("rel:") and len(kind_of) > 4:
        ok = pair == ("person", "person")
    else:
        ok = pair in TIES.get(kind_of, ())
    if not ok:
        report.add("TIE", ident, f"{kind_of} is not allowed from {pair[0]} to {pair[1]}")
    if kind_of == "rpg:knows_secret" and edge.get("data", {}).get("certainty") not in ("knows", "suspects"):
        report.add("TIE", ident, "data.certainty must be knows or suspects")


def check_world(report, map_doc, scenario):
    """Edges, references, person fields and player-visible leaks."""
    nodes = {n["id"]: n for n in map_doc["nodes"]}
    kinds = {i: n["kind"] for i, n in nodes.items()}
    edges = {e["id"]: e for e in map_doc["edges"]}

    pairs = set()
    for edge in map_doc["edges"]:
        check_edge(report, edge, kinds)
        if edge["type"] == STANCE:
            if (edge["from"], edge["to"]) in pairs:
                report.add("DUPLICATE", edge["id"], "second stance for the same ordered pair")
            pairs.add((edge["from"], edge["to"]))

    # Edges that effects create: later effects and conditions may refer to them.
    created = []
    for _, arg in effects_of(scenario, "add_edge"):
        edge = arg["edge"]
        if edge["type"] == STANCE:
            report.add("TIE", edge["id"], "add_edge cannot add a stance edge, use set_stance")
            continue
        check_edge(report, edge, kinds)
        if edge["id"] in nodes or edges.get(edge["id"], edge) != edge:
            report.add("DUPLICATE", edge["id"], "add_edge reuses an existing id")
        edges.setdefault(edge["id"], edge)
        created.append(edge)
    for _, arg in effects_of(scenario, "set_stance"):
        edge = {**arg, "id": f"st-{arg['from']}-{arg['to']}", "type": STANCE}
        check_edge(report, edge, kinds)
        if edge["id"] in nodes or edges.get(edge["id"], edge)["type"] != STANCE:
            report.add("DUPLICATE", edge["id"], "set_stance id is already used")
        edges.setdefault(edge["id"], {**edge, "visibility": arg.get("visibility", "gm")})
        created.append(edge)

    for owner, arg in effects_of(scenario, "remove_edge"):
        if arg["id"] not in edges:
            report.add("DANGLING", arg["id"], f"unknown edge in remove_edge of {owner}")
    for owner, arg in effects_of(scenario, "reveal"):
        if arg["id"] not in edges and arg["id"] not in nodes:
            report.add("DANGLING", arg["id"], f"unknown node or edge in reveal of {owner}")

    clues = {c["id"] for c in scenario["clues"]}
    for owner, arg in effects_of(scenario, "give_clue"):
        if arg["id"] not in clues:
            report.add("DANGLING", arg["id"], f"unknown clue given by {owner}")
    for s in scenario["situations"]:
        for item in s["npcMoves"] + s["choices"]:
            for condition in item.get("when", []):
                (kind, value), = condition.items()
                if kind == "stance":
                    missing = [v for v in value[:2] if v not in nodes]
                elif kind == "revealed":
                    missing = [] if value in nodes or value in edges else [value]
                elif kind == "clue":
                    missing = [] if value in clues else [value]
                else:
                    missing = []
                for ref in missing:
                    report.add("DANGLING", ref, f"unknown id in a condition of {s['id']}")

    revelations = {r["id"] for r in scenario["revelations"]}
    keypoints = {k["id"] for k in scenario["keypoints"]}
    for revelation in scenario["revelations"]:
        secret = revelation.get("secret")
        if secret is not None and kinds.get(secret) != "secret":
            report.add("DANGLING", secret, f"{revelation['id']} names no secret node")
        for ref in revelation["neededBefore"]:
            if ref not in keypoints:
                report.add("DANGLING", ref, f"unknown keypoint in {revelation['id']}")
    for clue in scenario["clues"]:
        if clue["revelation"] not in revelations:
            report.add("DANGLING", clue["revelation"], f"unknown revelation in clue {clue['id']}")

    for node in map_doc["nodes"]:
        if node["kind"] != "person":
            continue
        for part, fields in (("data", ("role", "appearance")),
                             ("gm", ("history", "wants", "fears", "voiceLine"))):
            for field in fields:
                value = node.get(part, {}).get(field)
                if not isinstance(value, str) or not value.strip():
                    report.add("PERSON", node["id"], f"{part}.{field} is missing")

    # An edge made visible by an effect leaks if an endpoint stays hidden for good.
    revealed = {arg["id"] for _, arg in effects_of(scenario, "reveal")}
    hidden = {i for i, n in nodes.items() if n["visibility"] == "gm"}
    shown = [e for e in map_doc["edges"] if e["visibility"] == "players"]
    for edge in shown:
        if {edge["from"], edge["to"]} & hidden:
            report.add("LEAK", edge["id"], "player-visible edge touches a gm node")
    later = [e for e in created if e.get("visibility") == "players"]
    later += [edges[i] for i in revealed if i in edges]
    for edge in later:
        if {edge["from"], edge["to"]} & (hidden - revealed):
            report.add("LEAK", edge["id"], "edge shown to players touches a node never revealed")

    if not scenario.get("clock"):
        report.add("CLOCK", "clock", "the clock is empty")

    for s in scenario["situations"]:
        if not any(not c.get("when") and c["leadsTo"] != "stay" for c in s["choices"]):
            report.add("EXIT", s["id"], "no unconditional choice that leaves the situation")


# -- Graph rules ------------------------------------------------------------

def check_targets(report, scenario):
    """Report bad situation references; return False when the graph cannot be built."""
    ids = [s["id"] for s in scenario["situations"]]
    known = set(ids)
    ok = len(ids) == len(known)
    refs = [("start", scenario["start"])]
    refs += [(k["id"], k["situation"]) for k in scenario["keypoints"]]
    for owner, ref in refs:
        if ref not in known:
            report.add("DANGLING", ref, f"unknown situation in {owner}")
            ok = False
    for s in scenario["situations"]:
        for t in transitions(s):
            if t["leadsTo"] not in known | {"stay", "end"}:
                report.add("DANGLING", t["leadsTo"], f"unknown leadsTo of {t['id']}")
                ok = False
    used = set()
    for keypoint in scenario["keypoints"]:
        if keypoint["situation"] in used:
            report.add("DUPLICATE", keypoint["id"], "two keypoints share one situation")
            ok = False
        used.add(keypoint["situation"])
    return ok


def topological_order(graph):
    """Kahn's algorithm; the nodes left out sit on or after a cycle."""
    indegree = {node: 0 for node in graph}
    for targets in graph.values():
        for target in targets:
            if target in indegree:
                indegree[target] += 1
    order = [node for node, degree in indegree.items() if not degree]
    for node in order:  # grows while iterating
        for target in graph[node]:
            if target in indegree:
                indegree[target] -= 1
                if not indegree[target]:
                    order.append(target)
    return order


def reaches(graph, source, goal, avoid=None):
    seen, todo = set(), [source]
    while todo:
        node = todo.pop()
        if node == goal and node != avoid:
            return True
        if node in seen or node == avoid:
            continue
        seen.add(node)
        todo.extend(graph.get(node, ()))
    return False


def two_disjoint_paths(graph, source, sink):
    """Two paths with no intermediate node in common, each with at least one.

    Max flow with unit capacity per intermediate node; the direct edge is ignored.
    """
    residual = {}

    def link(a, b):
        residual.setdefault(a, {})[b] = 1
        residual.setdefault(b, {}).setdefault(a, 0)

    def enter(node):
        return (node, "in")

    def leave(node):
        return (node, "out")

    for node, targets in graph.items():
        if node not in (source, sink):
            link(enter(node), leave(node))
        for target in targets:
            if (node, target) != (source, sink):
                link(leave(node), enter(target))

    for _ in range(2):
        parents, todo = {leave(source): None}, [leave(source)]
        for node in todo:
            for target, capacity in residual.get(node, {}).items():
                if capacity and target not in parents:
                    parents[target] = node
                    todo.append(target)
        node = enter(sink)
        if node not in parents:
            return False
        while parents[node] is not None:
            residual[parents[node]][node] -= 1
            residual[node][parents[node]] += 1
            node = parents[node]
    return True


def check_graph(report, scenario):
    situations = {s["id"]: s for s in scenario["situations"]}
    start = scenario["start"]

    def target(s, t):
        return s if t["leadsTo"] == "stay" else t["leadsTo"]

    every = {i: {t["leadsTo"] for t in transitions(s) if t["leadsTo"] != "stay"}
             for i, s in situations.items()}
    forward = {i: {t["leadsTo"] for t in transitions(s)
                   if t["leadsTo"] != "stay" and not t.get("when")}
               for i, s in situations.items()}

    order = topological_order(every)
    if len(order) != len(situations):
        # Name a situation that can reach itself, not one merely downstream.
        for i in sorted(set(situations) - set(order)):
            if any(reaches(every, t, i) for t in every[i]):
                report.add("CYCLE", i, "the situation can be reached again")
                return

    required = [k for k in scenario["keypoints"] if k["required"]]
    for first, second in zip(required, required[1:]):
        if not two_disjoint_paths(forward, first["situation"], second["situation"]):
            report.add("ROUTES", second["id"], f"fewer than two separate routes from {first['id']}")

    for keypoint in scenario["keypoints"]:
        if not keypoint["required"] and not reaches(every, start, "end", keypoint["situation"]):
            report.add("OPTIONAL", keypoint["id"], "no route goes around this optional keypoint")

    def passed(situation, index):
        if index < len(required) and required[index]["situation"] == situation:
            return index + 1
        return index

    # BYPASS and DEADEND walk (situation, number of required keypoints passed).
    todo = [(start, passed(start, 0))]
    seen = set(todo)
    for situation, index in todo:
        for t in transitions(situations[situation]):
            goal = target(situation, t)
            if index < len(required):
                wanted = required[index]["situation"]
                if goal == "end":
                    report.add("BYPASS", required[index]["id"], f"{t['id']} ends without it")
                if goal != wanted and not reaches(forward, goal, wanted):
                    report.add("DEADEND", t["id"], f"{required[index]['id']} can no longer be reached")
            if goal in situations and goal != situation:
                state = (goal, passed(goal, index))
                if state not in seen:
                    seen.add(state)
                    todo.append(state)

    check_clues(report, scenario, situations, every, order)


def check_clues(report, scenario, situations, every, order):
    keypoints = {k["id"]: k for k in scenario["keypoints"]}
    for revelation in scenario["revelations"]:
        wanted = {c["id"] for c in scenario["clues"] if c["revelation"] == revelation["id"]}

        def given(effects):
            return {e["give_clue"]["id"] for e in effects if "give_clue" in e} & wanted

        for ref in revelation["neededBefore"]:
            if ref not in keypoints:
                continue
            goal = keypoints[ref]["situation"]
            # offers[s]: distinct (all clues, clues available without a success)
            # collected over the routes from start to s.
            offers = {scenario["start"]: {(frozenset(), frozenset())}}
            for i in order:
                if i == goal or i not in offers:
                    continue
                s = situations[i]
                always, safe = given(s["onEnter"]), given(s["onEnter"])
                for check in s["checks"]:
                    for outcome in check["outcomes"]:
                        always |= given(outcome["effects"])
                        if outcome["degree"] != "success":
                            safe |= given(outcome["effects"])
                for nxt in every[i] - {"end"}:
                    extra, extra_safe = set(always), set(safe)
                    for choice in s["choices"]:
                        if choice["leadsTo"] in ("stay", nxt):
                            extra |= given(choice["effects"])
                            extra_safe |= given(choice["effects"])
                    for found, found_safe in offers[i]:
                        total, total_safe = found | extra, found_safe | extra_safe
                        # A route that already has enough can never fail: one
                        # marker stands for all of them.
                        if len(total) >= 3 and total_safe:
                            total, total_safe = frozenset(wanted), frozenset(wanted)
                        offers.setdefault(nxt, set()).add((total, total_safe))
            for found, found_safe in offers.get(goal, ()):
                if len(found) < 3:
                    report.add("CLUES", revelation["id"],
                               f"a route to {ref} offers only {len(found)} clue(s), 3 needed")
                    break
                if not found_safe:
                    report.add("CLUES", revelation["id"],
                               f"a route to {ref} offers clues only on a successful check")
                    break


def check_same_choices(report, scenario):
    for s in scenario["situations"]:
        seen = {}
        for choice in s["choices"]:
            key = (choice["leadsTo"], json.dumps(choice["effects"], sort_keys=True))
            if key in seen:
                report.add("SAMECHOICE", choice["id"], f"same target and effects as {seen[key]}",
                           "WARNING")
            seen.setdefault(key, choice["id"])


def validate(map_doc, scenario):
    """Return a list of (severity, code, id, message)."""
    report = Report()
    for ident, message in shape_errors(map_doc, scenario):
        report.add("FORMAT", ident, message)
    if report.problems:
        return report.problems
    check_ids(report, map_doc, scenario)
    check_world(report, map_doc, scenario)
    if check_targets(report, scenario):
        check_graph(report, scenario)
    check_same_choices(report, scenario)
    return report.problems


def main(argv=None):
    utf8_streams()
    parser = argparse.ArgumentParser(description="Validate a map and a scenario.")
    parser.add_argument("map")
    parser.add_argument("scenario")
    args = parser.parse_args(argv)
    try:
        problems = validate(load_json(args.map), load_json(args.scenario))
    except (RpgError, RecursionError) as exc:
        problems = [("ERROR", "FORMAT", "input", " ".join(str(exc).split()))]
    for severity, code, ident, message in problems:
        print(f"{severity} {code} {ident}: {message}")
    return 1 if any(p[0] == "ERROR" for p in problems) else 0


if __name__ == "__main__":
    sys.exit(main())
