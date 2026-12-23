"""project_report — facts and page for one Linear project (standard library only).

Two steps, so the facts and the judgment stay apart:

    collect   one read of the project (linear_deps.fetch_live, keys from ~/.config/linear)
              -> OUT/graph.json   the whole graph (linear-deps/1 export)
              -> OUT/project.svg  the dependency graph, standalone, for the developer (never put in the page)
              -> OUT/report.json  counts, progress, open blockers, cycles, unassigned work

    build     the agent's narrative (OUT/narrative.json, fixed keys) + the template
              -> OUT/report.html  one self-contained HTML document, ready to publish as an Artifact

`build` refuses a narrative that names an issue the project does not contain, so the
judgment chapter can only point at tickets that exist.

Usage (run from the repository root; Docker or python3 on the host):

    python3 skills/linear-project-artifact/scripts/project_report.py collect \
        "https://linear.app/<workspace>/project/<name>-<slugId>" --out linear-report
    python3 skills/linear-project-artifact/scripts/project_report.py build --out linear-report
    python3 skills/linear-project-artifact/scripts/project_report.py collect --from-json FILE --out DIR
"""
import argparse
import datetime
import json
import os
import sys
from collections import Counter
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
LINEAR_ATLAS_SCRIPTS = SKILL_DIR.parent / "linear-atlas" / "scripts"
TEMPLATE = SKILL_DIR / "templates" / "project-dashboard.html"
sys.path.insert(0, str(LINEAR_ATLAS_SCRIPTS))  # `python -I` drops the script directory from sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import atlas_config  # noqa: E402
import delivery  # noqa: E402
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


def parse_envs(items):
    """--env NAME=BRANCH[,BRANCH][@TAGGLOB], repeatable, lowest stage first -> a delivery model.

    NAME is free (develop, staging, prod, published...). Examples:
        --env develop=develop --env staging=main --env 'prod=main@v*'
    """
    stages = []
    for item in items:
        name, _, rule = item.partition("=")
        branches, _, tag = rule.partition("@")
        branches = [b for b in branches.split(",") if b]
        if not name or not branches:
            raise SystemExit("error: --env expects NAME=BRANCH[,BRANCH][@TAGGLOB], got %r" % item)
        stage = {"id": name, "label": "En " + name, "branches": branches}
        if tag:
            stage["tag"] = tag
        stages.append(stage)
    return {"stages": stages}


REFUSAL = """refused: no delivery model declared.
A silent default ("Mergé dans main") is wrong wherever staging and prod are not just `main`,
and it overwrites a correct published page. Declare the model one of these ways:
  1. --delivery-model FILE   (a model, or a JSON object with a `delivery` key; for a refresh,
                              the model read back from the live page's <script id="delivery-model">)
  2. --env NAME=BRANCH[,BRANCH][@TAGGLOB]   (repeatable, lowest stage first;
                              e.g. --env staging=staging --env 'prod=main@v*')
  3. a `delivery` entry for the project in the atlas config (--config, $LINEAR_ATLAS_CONFIG or
     ~/.config/linear-atlas/config.json; needs the project URL)
  4. a `delivery` key in ./.linear.json
A declared model names its `stages`; one without them is not a declaration.
Only when one stage "merged into main" is really the rule, pass --accept-default-model."""


def atlas_delivery(args):
    """The model the atlas config holds for this project, or None: no project URL, no `config` attribute
    (a caller that never offered the flag), no file, or no entry for the URL's slugId. Raises ConfigError."""
    url = getattr(args, "project_url", None)
    if not url or not hasattr(args, "config"):
        return None
    slug = linear_deps.parse_project_url(url)[1]
    return atlas_config.get_delivery(slug, atlas_config.config_path(args.config))


def load_model(args):
    """The delivery model and where it came from: (model, source). By precedence: --delivery-model FILE,
    --env, the atlas config for the URL's project (--config, $LINEAR_ATLAS_CONFIG or
    ~/.config/linear-atlas/config.json), `delivery` in ./.linear.json. With none of them the run is
    refused unless --accept-default-model.

    A file given to --delivery-model may be the model itself or a JSON object holding it under `delivery`
    (so the repository's .linear.json works as is, and so does the model read back from a published page).
    """
    raw, where = None, "default"
    if args.delivery_model:
        raw, where = json.loads(Path(args.delivery_model).read_text(encoding="utf-8")), args.delivery_model
    elif args.env:
        raw, where = parse_envs(args.env), "--env"
    else:
        try:
            raw = atlas_delivery(args)
        except atlas_config.ConfigError as exc:
            raise SystemExit("error: %s" % exc)
        if raw is not None:
            where = "atlas config"
        elif Path(".linear.json").is_file():
            raw, where = json.loads(Path(".linear.json").read_text(encoding="utf-8")), ".linear.json"
    if isinstance(raw, dict) and isinstance(raw.get("delivery"), dict):
        raw = raw["delivery"]
    elif where == ".linear.json":
        raw = None                                  # a .linear.json without a delivery key says nothing
    if raw is None or (isinstance(raw, dict) and "stages" not in raw):   # no stages: the default would fill them in
        if not getattr(args, "accept_default_model", False):
            raise SystemExit(REFUSAL)
        where = "default"
    if getattr(args, "origin", None):               # --origin adds repositories to those the PRs already reveal
        raw = dict(raw or {}, origins=list((raw or {}).get("origins") or []) + list(args.origin))
    try:
        return delivery.normalize_model(raw), where
    except ValueError as exc:
        raise SystemExit("error: delivery model (%s) refused:\n  %s" % (where, str(exc).replace("\n", "\n  ")))


def collect_extras(args, workspace, data, report, model, model_source):
    """Activity curve and delivery level of every ticket; delivery stays unresolved without any provider (Bitbucket, GitHub)."""
    if args.extras_json:
        raw = json.loads(Path(args.extras_json).read_text(encoding="utf-8"))
    elif args.from_json or not args.project_url:
        raw = {}
    else:
        raw = delivery.fetch_extras(linear_deps, workspace, linear_deps.parse_project_url(args.project_url)[1])
    clients = delivery.Clients(args.bitbucket_creds)
    resolved = bool(raw) and not args.no_delivery and clients.any_available()
    levels = {}
    if resolved:
        levels = delivery.resolve(delivery.attachments_of(raw), clients, model)
    elif raw and not args.no_delivery:
        print("warning: no delivery provider available (Bitbucket: BB_EMAIL, BB_TOKEN; GitHub: `gh` logged in); "
              "delivery not resolved", file=sys.stderr)
    counts = Counter(l["level"] for l in levels.values())
    report["delivery"] = {"resolved": resolved, "model": model, "model_source": model_source, "by_level": dict(counts)}
    origins = delivery.origins_of(model, delivery.attachments_of(raw))
    report["delivery"]["origins"] = sorted(origins)
    return {"resolved": resolved, "model": model, "model_source": model_source, "origins": origins, "delivery": levels,
            "activity": delivery.activity(raw), "resolved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes")}


def collect(args):
    out = Path(args.out)
    model, model_source = load_model(args)   # before any API read: an undeclared model fails fast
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
    extras = collect_extras(args, workspace, data, report, model, model_source)
    write(out / "project.svg", svg)
    write(out / "extras.json", json.dumps(extras, indent=1, ensure_ascii=False) + "\n")
    write(out / "graph.json", json.dumps(export, indent=1, ensure_ascii=False) + "\n")
    write(out / "report.json", json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    t = report["totals"]
    print("%s: %d issues, %d done (%d%%), %d open blockers, wrote %s"
          % (report["project"], t["total"], t["done"], t["progress_pct"], len(report["open_blockers"]), out))
    return 0


def filter_labels(labels):
    """Labels worth a filter: the "Type" group is already the Type filter, the rest reads group/name."""
    out = []
    for l in labels or []:
        group = (l.get("group") or "").strip()
        if group.lower() == linear_deps.TYPE_GROUP:
            continue
        out.append("%s/%s" % (group, l["name"]) if group else l["name"])
    return out


def validate_narrative(narrative, all_ids, milestones=()):
    """Every id the narrative names must be an issue of the project; the status must be a known value."""
    errors = []
    if narrative.get("status") not in STATUS_VALUES:
        errors.append("status must be one of %s" % ", ".join(STATUS_VALUES))
    if not str(narrative.get("headline", "")).strip():
        errors.append("headline is empty")
    for name in narrative.get("milestones", {}):
        if name not in milestones:
            errors.append("milestones: %r is not a milestone of the project" % name)
    for key in ("blockers", "risks"):
        for item in narrative.get(key, []):
            ident = item.get("id")
            if ident and ident not in all_ids:
                errors.append("%s: %s is not an issue of the project" % (key, ident))
    return errors


def build_payload(export, report, extras, narrative=None):
    """The page's data, from memory: tickets with their delivery (parents rolled up), activity, delivery model.

    `narrative` is the agent's prose (validated by the caller) or None, for a page that has none (the serve page).
    `report.generated` is filled when absent (only `collect` sets it); the caller's `report` is left untouched."""
    report = dict(report)
    report.setdefault("generated", datetime.date.today().isoformat())
    nodes = {n["identifier"]: {"title": n["title"], "url": n["url"], "state_name": n.get("state_name"),
                               "state": n.get("state"), "type": n.get("type"), "milestone": n.get("milestone"),
                               "assignee": n.get("assignee"), "parent": n.get("parent"),
                               "labels": filter_labels(n.get("labels"))}
             for n in export["nodes"] if not n["external"]}
    model = delivery.normalize_model(extras.get("model"))
    none = {"level": "none", "partial": False, "prs": []}
    levels = {ident: extras.get("delivery", {}).get(ident, none) for ident in nodes}
    if extras.get("resolved"):
        live = {i: n for i, n in nodes.items() if n.get("state") not in ("canceled", "duplicate")}   # dropped children say nothing
        levels = dict(levels, **delivery.rollup(live, levels, model))   # a parent without PR takes its code children's lowest level
    for ident, node in nodes.items():
        node["delivery"] = levels[ident] if extras.get("resolved") else None
    stamp = datetime.datetime.now().astimezone().isoformat(timespec="minutes") if narrative is not None else None  # when the prose was generated
    return {"report": report, "narrative": narrative, "nodes": nodes, "url": export["project"].get("url") or None,
            "narrative_at": stamp,
            "delivery": {"resolved": bool(extras.get("resolved")), "model": model,
                         "labels": delivery.labels_of(model), "resolved_at": extras.get("resolved_at")},
            "origins": extras.get("origins") or {},      # repositories the page may ask the viewer's forge MCP about
            "activity": extras.get("activity", [])}


def render_html(payload, model, linear_server):
    """One self-contained HTML document: the template filled with the payload and the delivery model."""
    blob = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8")
    if any(html.count(k) != 1 for k in ("__PAYLOAD__", "__TITLE__", "__LINEAR_SERVER__", "__DELIVERY_MODEL__", "__ORIGINS__")):
        raise SystemExit("error: template placeholders missing")
    title = payload["report"]["project"].replace("&", "&amp;").replace("<", "&lt;")
    model_blob = json.dumps(model, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("__TITLE__", title).replace("__PAYLOAD__", blob).replace("__DELIVERY_MODEL__", model_blob)
    html = html.replace("__ORIGINS__", json.dumps(payload.get("origins") or {}, ensure_ascii=False).replace("</", "<\\/"))
    server = json.dumps(linear_server)[1:-1].replace("</", "<\\/")      # it sits inside a <script>
    return html.replace("__LINEAR_SERVER__", server)


def build(args):
    out = Path(args.out)
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    export = json.loads((out / "graph.json").read_text(encoding="utf-8"))
    narrative = json.loads(Path(args.narrative or out / "narrative.json").read_text(encoding="utf-8"))
    all_ids = {n["identifier"] for n in export["nodes"] if not n["external"]}
    errors = validate_narrative(narrative, all_ids, report["milestones"])
    if errors:
        print("narrative refused:\n  " + "\n  ".join(errors), file=sys.stderr)
        return 1
    extras_path = out / "extras.json"
    extras = json.loads(extras_path.read_text(encoding="utf-8")) if extras_path.exists() else {}
    if not extras.get("model") or extras.get("model_source") in (None, "default"):
        if not args.accept_default_model:
            print(REFUSAL.replace("refused:", "build refused (re-run `collect` with a model):", 1), file=sys.stderr)
            return 1
    payload = build_payload(export, report, extras, narrative)
    payload["forge_server"] = args.forge_server
    html = render_html(payload, payload["delivery"]["model"], args.linear_server)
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
    c.add_argument("--delivery-model", metavar="FILE", help="delivery model JSON (or an object with a `delivery` key, e.g. .linear.json)")
    c.add_argument("--env", action="append", metavar="LEVEL=BRANCH", help="one stage, lowest first, free name: NAME=BRANCH[,BRANCH][@TAGGLOB]; repeatable")
    c.add_argument("--origin", action="append", metavar="REPO", help="add a repository the page may ask the forge MCP about (`owner/repo`, `github:owner/repo` or its URL); repeatable. Repositories of the attached PRs are always included")
    c.add_argument("--config", metavar="PATH", help="atlas config file holding the project's delivery model (default $LINEAR_ATLAS_CONFIG, else ~/.config/linear-atlas/config.json)")
    c.add_argument("--accept-default-model", action="store_true", help="allow the one-stage default model (merged into main) when none is declared")
    c.add_argument("--no-delivery", action="store_true", help="skip the delivery lookup (pull requests are not resolved)")
    c.add_argument("--no-bitbucket", dest="no_delivery", action="store_true", help=argparse.SUPPRESS)  # deprecated alias
    c.add_argument("--bitbucket-creds", metavar="FILE", help="KEY=VALUE file with BB_EMAIL and BB_TOKEN (default ~/.config/modelo-workspace/bitbucket); GitHub uses the `gh` login")
    c.add_argument("--extras-json", metavar="FILE", help="attachments and timestamps instead of the Linear API (tests)")
    c.set_defaults(fn=collect)
    b = sub.add_parser("build")
    b.add_argument("--out", default="linear-report")
    b.add_argument("--accept-default-model", action="store_true", help="build although the collected model is the undeclared one-stage default")
    b.add_argument("--linear-server", default="Linear", help="display name of the viewer's Linear connector (live layer)")
    b.add_argument("--forge-server", default="host:forge", help="name of the viewer's local forge MCP (live delivery layer)")
    b.add_argument("--narrative", metavar="FILE", help="default: OUT/narrative.json")
    b.set_defaults(fn=build)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
