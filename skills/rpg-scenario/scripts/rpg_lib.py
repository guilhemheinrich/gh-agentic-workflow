"""Shared code for the rpg-scenario scripts: loading, shape checks, replay, export.

Standard library only. Formats and rules: FR-1 to FR-22 of the skill.
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import re
import sys
from pathlib import Path

STANCE = "rpg:stance"
STANCES = ("ally", "enemy", "neutral")
VISIBILITY = ("gm", "players")
KINDS = ("person", "group", "place", "secret", "party")
NODE_KEYS = ("id", "kind", "name", "visibility", "data")
EDGE_KEYS = ("id", "from", "to", "type", "stance", "visibility", "data")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp"}
DATA_TAG = '<script type="application/json" id="rpg-data">__RPG_DATA__</script>'
DEFAULT_TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "relationship-map.html"


class RpgError(Exception):
    """A problem to show to the user as one line, never as a traceback."""


def utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        raise RpgError(f"cannot read {path}: {exc}") from None


# -- Shape ------------------------------------------------------------------
# A schema is "str" | "bool" | "obj", a tuple of allowed strings, a one-item
# list (array of), a dict (object; "key?" is optional) or a checker function.

def _check(value, schema, owner, field, errors):
    def bad(what):
        errors.append((owner, f"{field or 'document'} must be {what}"))

    if schema == "str":
        if not isinstance(value, str):
            bad("a string")
    elif schema == "bool":
        if not isinstance(value, bool):
            bad("a boolean")
    elif schema == "obj":
        if not isinstance(value, dict):
            bad("an object")
    elif isinstance(schema, tuple):
        if not isinstance(value, str) or value not in schema:
            bad("one of " + ", ".join(schema))
    elif isinstance(schema, list):
        if not isinstance(value, list):
            return bad("an array")
        for index, item in enumerate(value):
            _check(item, schema[0], owner, f"{field}[{index}]", errors)
    elif isinstance(schema, dict):
        if not isinstance(value, dict):
            return bad("an object")
        if isinstance(value.get("id"), str):
            owner = value["id"]
        for key, sub in schema.items():
            name = key.rstrip("?")
            if name in value:
                _check(value[name], sub, owner, f"{field}.{name}".lstrip("."), errors)
            elif not key.endswith("?"):
                errors.append((owner, f"{field}.{name}".lstrip(".") + " is missing"))
    else:
        schema(value, owner, field, errors)


def _tagged(variants):
    """An object with exactly one key, naming which variant it is."""
    def checker(value, owner, field, errors):
        if not (isinstance(value, dict) and len(value) == 1 and next(iter(value)) in variants):
            errors.append((owner, f"{field} must have exactly one of: " + ", ".join(variants)))
            return
        key = next(iter(value))
        _check(value[key], variants[key], owner, f"{field}.{key}", errors)
    return checker


def _stance_condition(value, owner, field, errors):
    if not (isinstance(value, list) and len(value) == 3
            and all(isinstance(v, str) for v in value) and value[2] in STANCES):
        errors.append((owner, f"{field} must be [from, to, ally|enemy|neutral]"))


_EDGE = {"id": "str", "from": "str", "to": "str", "type": "str", "visibility": VISIBILITY,
         "stance?": "str", "apparent?": "str", "data?": "obj", "gm?": "obj"}
_EFFECTS = [_tagged({
    "set_stance": {"from": "str", "to": "str", "stance": "str", "apparent?": "str",
                   "visibility?": VISIBILITY},
    "add_edge": {"edge": _EDGE},
    "remove_edge": {"id": "str"},
    "reveal": {"id": "str"},
    "give_clue": {"id": "str"},
    "set_flag": {"name": "str"},
})]
_WHEN = [_tagged({"stance": _stance_condition, "revealed": "str", "clue": "str", "flag": "str"})]

MAP_SCHEMA = {
    "format": ("rpg-map/1",),
    "nodes": [{"id": "str", "kind": KINDS, "name": "str", "visibility": VISIBILITY,
               "data?": "obj", "gm?": "obj"}],
    "edges": [_EDGE],
}
SCENARIO_SCHEMA = {
    "format": ("rpg-scenario/1",),
    "start": "str",
    "keypoints": [{"id": "str", "summary": "str", "required": "bool", "situation": "str"}],
    "situations": [{
        "id": "str", "stakes": "str",
        "npcMoves": [{"text": "str", "when?": _WHEN}],
        "onEnter": _EFFECTS,
        "choices": [{"id": "str", "label": "str", "when?": _WHEN, "effects": _EFFECTS,
                     "leadsTo": "str"}],
        "checks": [{"id": "str", "trigger": "str", "skill": "str", "outcomes": [
            {"id": "str", "degree": "str", "text": "str", "effects": _EFFECTS,
             "leadsTo": "str"}]}],
    }],
    "revelations": [{"id": "str", "secret?": "str", "neededBefore": ["str"]}],
    "clues": [{"id": "str", "revelation": "str", "text": "str"}],
    "clock?": [{"id": "str", "text": "str", "signal": "str", "effects": _EFFECTS}],
}


def shape_errors(map_doc, scenario):
    """Return (id, message) pairs; an empty list means both documents can be walked."""
    errors = []
    _check(map_doc, MAP_SCHEMA, "map", "", errors)
    _check(scenario, SCENARIO_SCHEMA, "scenario", "", errors)
    return errors


def load_adventure(map_path, scenario_path):
    map_doc, scenario = load_json(map_path), load_json(scenario_path)
    errors = shape_errors(map_doc, scenario)
    if errors:
        owner, message = errors[0]
        raise RpgError(f"invalid format at {owner}: {message} (run validate.py)")
    return map_doc, scenario


# -- Replay (FR-12 to FR-16) ------------------------------------------------

class State:
    def __init__(self, map_doc):
        self.nodes = copy.deepcopy(map_doc["nodes"])
        self.edges = copy.deepcopy(map_doc["edges"])
        self.clues, self.flags = set(), set()

    def snapshot(self):
        return {"nodes": copy.deepcopy(self.nodes), "edges": copy.deepcopy(self.edges)}

    def stance(self, source, target):
        return next((e for e in self.edges if e["type"] == STANCE
                     and e["from"] == source and e["to"] == target), None)

    def holds(self, conditions):
        for condition in conditions:
            (kind, value), = condition.items()
            if kind == "stance":
                edge = self.stance(value[0], value[1])
                ok = edge is not None and edge.get("stance") == value[2]
            elif kind == "revealed":
                ok = any(x["id"] == value and x["visibility"] == "players"
                         for x in self.nodes + self.edges)
            else:
                ok = value in (self.clues if kind == "clue" else self.flags)
            if not ok:
                return False
        return True

    def apply(self, effects):
        for effect in effects:
            (kind, arg), = effect.items()
            if kind == "set_stance":
                old = self.stance(arg["from"], arg["to"])
                new = dict(old or {"id": f"st-{arg['from']}-{arg['to']}", "from": arg["from"],
                                   "to": arg["to"], "type": STANCE, "visibility": "gm"})
                new.pop("apparent", None)
                new.update({k: arg[k] for k in ("stance", "apparent", "visibility") if k in arg})
                if old is None:
                    self.edges.append(new)
                else:
                    self.edges[self.edges.index(old)] = new
            elif kind == "add_edge":
                edge = copy.deepcopy(arg["edge"])
                self.edges = [e for e in self.edges if e["id"] != edge["id"]] + [edge]
            elif kind == "remove_edge":
                # The edge may come from a branch not taken: then there is nothing to do.
                self.edges = [e for e in self.edges if e["id"] != arg["id"]]
            elif kind == "reveal":
                for item in self.nodes + self.edges:
                    if item["id"] == arg["id"]:
                        item["visibility"] = "players"
            elif kind == "give_clue":
                self.clues.add(arg["id"])
            else:
                self.flags.add(arg["name"])


def replay(map_doc, scenario, log):
    """Yield (log id or None, label, State) after `start`, then after each entry.

    The same State object is mutated and yielded again: take a snapshot to keep it.
    """
    if not isinstance(log, list) or not all(isinstance(i, str) for i in log):
        raise RpgError("route log must be a JSON array of ids")
    situations = {s["id"]: s for s in scenario["situations"]}
    clock = {c["id"]: c for c in scenario.get("clock", [])}

    def enter(situation_id):
        if situation_id not in situations:
            raise RpgError(f"unknown situation {situation_id!r}")
        state.apply(situations[situation_id]["onEnter"])
        return situations[situation_id]

    state = State(map_doc)
    current = enter(scenario["start"])
    resolved, finished = set(), False
    yield None, "Start", state

    for position, entry in enumerate(log, 1):
        where = f"route log entry {position} ({entry!r})"
        if entry in clock:
            state.apply(clock[entry]["effects"])
            yield entry, clock[entry]["text"], state
            continue
        if finished:
            raise RpgError(f"{where}: the scenario has ended, only clock steps may follow")
        choice = next((c for c in current["choices"] if c["id"] == entry), None)
        if choice is not None:
            if not state.holds(choice.get("when", [])):
                raise RpgError(f"{where}: the condition of this choice does not hold")
            step, label = choice, choice["label"]
        else:
            found = next(((k, o) for k in current["checks"] for o in k["outcomes"]
                          if o["id"] == entry), None)
            if found is None:
                raise RpgError(f"{where}: not a choice or outcome of situation {current['id']!r}")
            check, step = found
            if check["id"] in resolved:
                raise RpgError(f"{where}: check {check['id']!r} is already resolved")
            resolved.add(check["id"])
            label = step["text"]
        state.apply(step["effects"])
        if step["leadsTo"] == "end":
            finished = True
        elif step["leadsTo"] != "stay":
            current = enter(step["leadsTo"])
        yield entry, label, state


# -- Views and export -------------------------------------------------------

def _without_gm(value):
    if isinstance(value, dict):
        return {k: _without_gm(v) for k, v in value.items() if k != "gm"}
    if isinstance(value, list):
        return [_without_gm(v) for v in value]
    return value


def strip_for_players(world):
    """FR-6 and FR-22: remove (not hide) everything players must not get."""
    nodes = [_without_gm({k: n[k] for k in NODE_KEYS if k in n})
             for n in world["nodes"] if n["visibility"] == "players"]
    seen = {n["id"] for n in nodes}
    edges = []
    for edge in world["edges"]:
        if edge["visibility"] != "players" or edge["from"] not in seen or edge["to"] not in seen:
            continue
        kept = {k: edge[k] for k in EDGE_KEYS if k in edge}
        if "apparent" in edge:
            kept["stance"] = edge["apparent"]
        edges.append(_without_gm(kept))
    return {"nodes": nodes, "edges": edges}


def _image_uri(value, base: Path):
    if not isinstance(value, str):
        return None
    if value.startswith("data:"):
        return value
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", value) or value.startswith(("/", "\\")):
        return None
    try:
        path = (base / value).resolve()
        mime = IMAGE_TYPES.get(path.suffix.lower())
        if mime is None or not path.is_relative_to(base) or not path.is_file():
            return None
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    except (OSError, ValueError):
        return None


def embed_images(worlds, map_dir):
    """Replace data.image by a data URI, or remove it with one warning."""
    base, cache = Path(map_dir).resolve(), {}
    for world in worlds:
        for node in world["nodes"]:
            data = node.get("data")
            if not data or "image" not in data:
                continue
            value = data["image"]
            key = str(value)
            if key not in cache:
                cache[key] = _image_uri(value, base)
                if cache[key] is None:
                    print(f"WARNING: {node['id']}: image removed: {key[:200]!r}", file=sys.stderr)
            if cache[key] is None:
                del data["image"]
            else:
                data["image"] = cache[key]


def build_payload(view, map_doc, scenario, log, map_dir):
    if view == "players":
        for _, _, state in replay(map_doc, scenario, log):
            pass
        states = [{"step": None, "label": "", "map": strip_for_players(state.snapshot())}]
    else:
        states = [{"step": step, "label": label, "map": state.snapshot()}
                  for step, label, state in replay(map_doc, scenario, log)]
    embed_images([s["map"] for s in states], map_dir)
    payload = {"view": view, "states": states}
    lang = map_doc.get("lang") or scenario.get("lang")
    # A language tag only: this field must not carry prose into the player file.
    if isinstance(lang, str) and re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*", lang):
        payload["lang"] = lang
    return payload


def write_html(payload, template, output):
    try:
        html = Path(template).read_text(encoding="utf-8")
        if html.count(DATA_TAG) != 1:
            raise RpgError(f"template {template} must contain exactly one {DATA_TAG}")
        data = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
        tag = DATA_TAG.replace("__RPG_DATA__", data)
        Path(output).write_bytes(html.replace(DATA_TAG, tag).encode("utf-8"))
    except (OSError, UnicodeError) as exc:
        raise RpgError(f"cannot write the artifact: {exc}") from None


def export_main(view, argv=None):
    """Command line shared by export_players.py and render_gm.py."""
    utf8_streams()
    parser = argparse.ArgumentParser(description=f"Write the {view} relationship map.")
    parser.add_argument("map")
    parser.add_argument("scenario")
    parser.add_argument("--route", required=view == "players", help="JSON array of log ids")
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--template", default=str(DEFAULT_TEMPLATE))
    args = parser.parse_args(argv)
    try:
        map_doc, scenario = load_adventure(args.map, args.scenario)
        log = load_json(args.route) if args.route else []
        payload = build_payload(view, map_doc, scenario, log, Path(args.map).resolve().parent)
        write_html(payload, args.template, args.output)
    except (RpgError, RecursionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0
