"""project_report — facts and page for one Linear project (standard library only).

Two steps, so the facts and the judgment stay apart:

    collect   one read of the project (linear_deps.fetch_live, keys from ~/.config/linear)
              -> OUT/graph.json   the whole graph (linear-deps/1 export)
              -> OUT/project.svg  the clickable dependency graph (standalone SVG)
              -> OUT/report.json  counts, progress, open blockers, cycles, unassigned work

    build     the agent's narrative (OUT/narrative.json, fixed keys) + the template
              -> OUT/report.html  one self-contained page, ready for the Artifact tool

`build` refuses a narrative that names an issue the project does not contain, so the
judgment chapter can only point at tickets that exist.

Usage (run from the repository root, Docker only):

    python3 skills/linear-project-artifact/scripts/project_report.py collect \
        "https://linear.app/<workspace>/project/<name>-<slugId>" --out linear-report
    python3 skills/linear-project-artifact/scripts/project_report.py build --out linear-report
    python3 skills/linear-project-artifact/scripts/project_report.py collect --from-json FILE --out DIR
"""
import argparse
import datetime
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
LINEAR_ATLAS_SCRIPTS = SKILL_DIR.parent / "linear-atlas" / "scripts"
TEMPLATE = SKILL_DIR / "templates" / "project-dashboard.html"
sys.path.insert(0, str(LINEAR_ATLAS_SCRIPTS))  # `python -I` drops the script directory from sys.path

import linear_deps  # noqa: E402  (imported after the path is set)

CLOSED_TYPES = ("completed", "canceled", "duplicate")
STATUS_VALUES = ("on_track", "at_risk", "blocked")
NO_MILESTONE = "Sans jalon"


def is_open(node):
    return node.get("state") not in CLOSED_TYPES


def compute(export):
    """Facts only: what the graph says, no judgment. Every list is ordered for reading."""
    nodes = [n for n in export["nodes"] if not n["external"]]
    by_id = {n["identifier"]: n for n in nodes}
    milestones = list(export["project"].get("milestones") or [])
    for n in nodes:
        if n.get("milestone") and n["milestone"] not in milestones:
            milestones.append(n["milestone"])
    if any(not n.get("milestone") for n in nodes):
        milestones.append(NO_MILESTONE)

    def summary(group):
        states = Counter(n["state"] for n in group)
        total = len(group)
        canceled = states.get("canceled", 0) + states.get("duplicate", 0)  # out of the denominator
        done = states.get("completed", 0)
        return {
            "total": total,
            "by_state_type": dict(states),
            "done": done,
            "open": sum(1 for n in group if is_open(n)),
            "progress_pct": round(100 * done / (total - canceled)) if total - canceled else 0,
        }

    open_blockers = []
    for n in nodes:
        if not is_open(n):
            continue
        blocked_open = [b for b in n["blocks"] if b in by_id and is_open(by_id[b])]
        if blocked_open:
            open_blockers.append({"id": n["identifier"], "title": n["title"], "url": n["url"],
                                  "milestone": n.get("milestone"), "state_name": n.get("state_name"),
                                  "blocks_open": blocked_open})
    open_blockers.sort(key=lambda b: (-len(b["blocks_open"]), b["id"]))

    waiting = []
    for n in nodes:
        if not is_open(n):
            continue
        open_by = [b for b in n["blocked_by"] if b in by_id and is_open(by_id[b])]
        if open_by:
            waiting.append({"id": n["identifier"], "title": n["title"], "url": n["url"],
                            "waiting_on": open_by})

    return {
        "project": export["project"]["name"],
        "milestones": milestones,
        "totals": summary(nodes),
        "by_milestone": {m: summary([n for n in nodes if (n.get("milestone") or NO_MILESTONE) == m])
                         for m in milestones},
        "by_type": dict(Counter(n.get("type") or "Sans type" for n in nodes)),
        "by_status": dict(Counter(n.get("state_name") or "?" for n in nodes)),
        "open_blockers": open_blockers,
        "waiting": waiting,
        "unassigned_open": [{"id": n["identifier"], "title": n["title"], "url": n["url"]}
                            for n in nodes if is_open(n) and not n.get("assignee")],
        "cycles": export.get("cycles", []),
        "no_dependency": export.get("no_dependency", []),
    }


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def collect(args):
    out = Path(args.out)
    if args.from_json:
        data = linear_deps.load_json(args.from_json)
        url, workspace = args.project_url or "", None
        if args.project_url:
            workspace, _ = linear_deps.parse_project_url(args.project_url)
    else:
        if not args.project_url:
            raise SystemExit("error: collect needs the project URL (or --from-json FILE)")
        url = args.project_url.strip()
        workspace, slug = linear_deps.parse_project_url(url)
        data = linear_deps.fetch_live(slug, linear_deps.API_URL, descriptions=False, workspace=workspace)
    graph = linear_deps.build_graph(data, False, "drop", bands=True)
    svg = linear_deps.render_svg(data, graph, workspace, False)
    export = linear_deps.build_export(data, url, workspace)
    report = compute(export)
    report["generated"] = datetime.date.today().isoformat()
    write(out / "project.svg", svg)
    write(out / "graph.json", json.dumps(export, indent=1, ensure_ascii=False) + "\n")
    write(out / "report.json", json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    t = report["totals"]
    print("%s: %d issues, %d done (%d%%), %d open blockers, wrote %s"
          % (report["project"], t["total"], t["done"], t["progress_pct"], len(report["open_blockers"]), out))
    return 0


def validate_narrative(narrative, all_ids):
    """Every id the narrative names must be an issue of the project; the status must be a known value."""
    errors = []
    if narrative.get("status") not in STATUS_VALUES:
        errors.append("status must be one of %s" % ", ".join(STATUS_VALUES))
    if not str(narrative.get("headline", "")).strip():
        errors.append("headline is empty")
    for key in ("blockers", "risks"):
        for item in narrative.get(key, []):
            ident = item.get("id")
            if ident and ident not in all_ids:
                errors.append("%s: %s is not an issue of the project" % (key, ident))
    return errors


SCRIPT_RE = re.compile(r"<script\b.*?</script>", re.S)


def inline_svg(svg):
    """The standalone SVG made safe to sit inside an HTML page: scripts removed.

    Its hover preview and click-to-pin scripts assume the SVG is the whole document (they bind to
    `document.documentElement` and fit the drawing to the window). Inside a page that breaks, so the
    inline copy keeps the boxes as plain links and the interactive file is published next to the
    page and opened on its own (`project.svg`).
    """
    cleaned = SCRIPT_RE.sub("", svg)
    if "<svg" not in cleaned or "<script" in cleaned:
        raise SystemExit("error: linear_deps SVG changed shape; update inline_svg()")
    return cleaned


def build(args):
    out = Path(args.out)
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    export = json.loads((out / "graph.json").read_text(encoding="utf-8"))
    narrative = json.loads(Path(args.narrative or out / "narrative.json").read_text(encoding="utf-8"))
    all_ids = {n["identifier"] for n in export["nodes"] if not n["external"]}
    errors = validate_narrative(narrative, all_ids)
    if errors:
        print("narrative refused:\n  " + "\n  ".join(errors), file=sys.stderr)
        return 1
    nodes = {n["identifier"]: {"title": n["title"], "url": n["url"], "state_name": n.get("state_name"),
                               "state": n.get("state"), "type": n.get("type"), "milestone": n.get("milestone"),
                               "assignee": n.get("assignee"), "labels": [l["name"] for l in n.get("labels") or []],
                               "blocked_by": n["blocked_by"], "blocks": n["blocks"]}
             for n in export["nodes"] if not n["external"]}
    payload = {"report": report, "narrative": narrative, "nodes": nodes, "url": export["project"].get("url") or None}
    blob = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    svg = inline_svg((out / "project.svg").read_text(encoding="utf-8"))
    html = TEMPLATE.read_text(encoding="utf-8")
    if any(html.count(k) != 1 for k in ("__PAYLOAD__", "__GRAPH_SVG__", "__TITLE__")):
        raise SystemExit("error: template placeholders missing")
    title = report["project"].replace("&", "&amp;").replace("<", "&lt;")
    html = html.replace("__TITLE__", title).replace("__PAYLOAD__", blob).replace("__GRAPH_SVG__", svg)
    write(out / "report.html", html)
    print("wrote " + str(out / "report.html"))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("project_url", nargs="?")
    c.add_argument("--from-json", metavar="FILE", help="normalized data instead of the API (tests, demos)")
    c.add_argument("--out", default="linear-report")
    c.set_defaults(fn=collect)
    b = sub.add_parser("build")
    b.add_argument("--out", default="linear-report")
    b.add_argument("--narrative", metavar="FILE", help="default: OUT/narrative.json")
    b.set_defaults(fn=build)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
