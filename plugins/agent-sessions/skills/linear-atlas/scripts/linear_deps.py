#!/usr/bin/env python3
"""Render the "blocks / blocked by" graph of a Linear project as a standalone SVG.

Usage:
    python linear_deps.py PROJECT_URL -o deps.svg [--json-out deps.json]   # key: see below
    python linear_deps.py check deps.json --type Proof --blocked-by "Technical task,Feature,Improvement,Bug"
    python linear_deps.py verify deps.json   # every rule of linear-semantics/references/semantics.json
    python linear_deps.py PROJECT_URL --from-json ../tests/fixtures/linear-deps-demo.json -o deps.svg   # offline

PROJECT_URL looks like https://linear.app/<workspace>/project/<name>-<slugId>.
Every box is a link to https://linear.app/<workspace>/issue/<IDENTIFIER>.
Standard library only. The API key is chosen by the workspace of PROJECT_URL (linear_creds.py):
~/.config/linear/<workspace>.env, else LINEAR_API_KEY, else ~/.config/linear/env. It is never printed.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from xml.sax.saxutils import escape, quoteattr

# `python -I` drops the script's directory from sys.path; the sibling module needs it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import linear_creds  # noqa: E402

API_URL = "https://api.linear.app/graphql"
PAGE_SIZE = 25      # issues per page; relations are capped at the same size to stay under the complexity limit
LABEL_PAGE = 10     # labels per issue
EXTERNAL_PAGE = 50  # outside issues per label lookup
BOX_W, BOX_H = 270, 86
GAP_X, GAP_Y = 110, 14
MARGIN = 24
TITLE_CHARS = 33
CHIP_W, CHIP_H = 96, 24

# Linear's priority numbers: 0 none, 1 urgent, 2 high, 3 medium, 4 low. A card gets a left-to-right
# tint of the priority's colour (none: no tint); the number is the one the API returns.
PRIORITY_NAMES = {0: "No priority", 1: "Urgent", 2: "High", 3: "Medium", 4: "Low"}
PRIORITY_COLORS = {1: "#e5484d", 2: "#f76b15", 3: "#e6b800", 4: "#3e8ed0"}

PROJECT_URL_RE =re.compile(r"^https?://linear\.app/([^/]+)/project/([^/?#]+)")

QUERY_PROJECT_BY_FILTER = """
query($slug: String!) {
  projects(filter: {slugId: {eq: $slug}}, first: 1) {
    nodes { id name projectMilestones(first: 50) { nodes { name sortOrder targetDate } } }
  }
}"""
QUERY_PROJECT_BY_ID = """
query($id: String!) {
  project(id: $id) { id name projectMilestones(first: 50) { nodes { name sortOrder targetDate } } }
}"""
QUERY_ISSUES = """
query($id: String!, $after: String) {
  project(id: $id) {
    issues(first: %d, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        identifier title
        priority priorityLabel
        estimate
        description
        state { type name color }
        assignee { displayName }
        parent { identifier }
        projectMilestone { name }
        labels(first: %d) { nodes { name parent { name } } }
        relations(first: %d) {
          pageInfo { hasNextPage }
          nodes { type relatedIssue { id identifier title } }
        }
        inverseRelations(first: %d) {
          pageInfo { hasNextPage }
          nodes { type issue { id identifier title } }
        }
      }
    }
  }
}""" % (PAGE_SIZE, LABEL_PAGE, PAGE_SIZE, PAGE_SIZE)
# Labels of issues outside the project, fetched by id once the project is read, so an
# external blocker still carries its ticket type.
QUERY_EXTERNAL_LABELS = """
query($ids: [ID!]) {
  issues(filter: {id: {in: $ids}}, first: %d) {
    nodes { identifier labels(first: %d) { nodes { name parent { name } } } }
  }
}""" % (EXTERNAL_PAGE, LABEL_PAGE)

# The eight ticket types of linear-semantics/references/ticket-types.md; a type is the label of the
# workspace label group "Type", or failing that a label named like one of these.
TICKET_TYPES = ("Bug", "Blocker", "Question", "Research", "Feature", "Improvement", "Proof", "Technical task")
TYPE_GROUP = "type"
# Directed relation types keep their direction; the others are an unordered pair.
DIRECTED = ("blocks", "duplicate")


QUERY_ORGANIZATION = "query { organization { urlKey } }"


def parse_project_url(url):
    m = PROJECT_URL_RE.match(url.strip())
    if not m:
        raise SystemExit("error: expected https://linear.app/<workspace>/project/<name>-<slugId>")
    workspace, last = m.group(1), m.group(2)
    tail = last.rsplit("-", 1)[-1]
    slug = tail if re.fullmatch(r"[0-9a-f]{8,}", tail) else last
    return workspace, slug


def gql(api_url, key, query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(
        api_url, data=body,
        headers={"Content-Type": "application/json", "Authorization": key},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise SystemExit("error: Linear API answered HTTP %d: %s" % (exc.code, detail))
    except urllib.error.URLError as exc:
        raise SystemExit("error: cannot reach the Linear API: %s" % exc.reason)
    if payload.get("errors"):
        msgs = "; ".join(e.get("message", "?") for e in payload["errors"])
        raise SystemExit("error: Linear API: " + msgs)
    return payload["data"]


# The workspace whose key api_key() uses when the caller names none (`serve` sets it).
ACTIVE_WORKSPACE = None


def api_key(workspace=None):
    """The Linear key of a workspace (linear_creds.resolve); exits with the file to create when none."""
    workspace = workspace or ACTIVE_WORKSPACE
    key = linear_creds.load_key(workspace)
    if not key:
        raise SystemExit("error: %s (or use --from-json)" % linear_creds.missing_message(workspace))
    return key


def not_found_message(api_url, key, workspace, slug):
    """"project not found", saying so when the key belongs to another workspace."""
    message = "error: project not found for slug id %r" % slug
    if workspace:
        try:
            org = (gql(api_url, key, QUERY_ORGANIZATION, {}).get("organization") or {}).get("urlKey") or ""
        except SystemExit:
            org = ""
        if org and org.lower() != workspace:
            message = ("error: project not found for slug id %r: the key used for workspace %r belongs to"
                       " workspace %r, which cannot see it; put a key made in %r in %s"
                       % (slug, workspace, org.lower(), workspace, linear_creds.display_path(workspace)))
    return message


def fetch_live(slug, api_url, descriptions=True, workspace=None):
    key = api_key(workspace)
    workspace = workspace or ACTIVE_WORKSPACE
    nodes = gql(api_url, key, QUERY_PROJECT_BY_FILTER, {"slug": slug})["projects"]["nodes"]
    project = nodes[0] if nodes else None
    if project is None:
        project = gql(api_url, key, QUERY_PROJECT_BY_ID, {"id": slug}).get("project")
    if project is None:
        raise SystemExit(not_found_message(api_url, key, workspace, slug))

    issues, relations, external, other_ids, truncated = [], set(), {}, {}, []
    after = None
    while True:
        query = QUERY_ISSUES if descriptions else QUERY_ISSUES.replace("        description\n", "", 1)
        page = gql(api_url, key, query, {"id": project["id"], "after": after})["project"]["issues"]
        for n in page["nodes"]:
            me = n["identifier"]
            issues.append({
                "identifier": me, "title": n["title"],
                "state": (n.get("state") or {}).get("type", ""),
                "state_name": (n.get("state") or {}).get("name"),
                "state_color": (n.get("state") or {}).get("color"),
                "assignee": (n.get("assignee") or {}).get("displayName"),
                "description_excerpt": excerpt(n.get("description")) if descriptions else None,
                "body": body_facts(n.get("description")) if descriptions else None,
                "parent": (n.get("parent") or {}).get("identifier"),
                "milestone": (n.get("projectMilestone") or {}).get("name"),
                "priority": n.get("priority") or 0,
                "estimate": n.get("estimate"),
                "priority_name": n.get("priorityLabel") or PRIORITY_NAMES[0],
                "labels": gql_labels(n),
            })
            if n["relations"]["pageInfo"]["hasNextPage"] or n["inverseRelations"]["pageInfo"]["hasNextPage"]:
                truncated.append(me)
            for r in n["relations"]["nodes"]:
                other = r["relatedIssue"]
                external[other["identifier"]] = other["title"]
                other_ids[other["identifier"]] = other.get("id")
                relations.add((r["type"], me, other["identifier"]))
            for r in n["inverseRelations"]["nodes"]:
                other = r["issue"]
                external[other["identifier"]] = other["title"]
                other_ids[other["identifier"]] = other.get("id")
                relations.add((r["type"], other["identifier"], me))
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    if truncated:
        print("warning: more than %d relations on %s; some links may be missing"
              % (PAGE_SIZE, ", ".join(truncated)), file=sys.stderr)
    inside = {i["identifier"] for i in issues}
    external = {k: v for k, v in external.items() if k not in inside}
    ids = sorted(other_ids[k] for k in external if other_ids.get(k))
    external_labels = {}
    for start in range(0, len(ids), EXTERNAL_PAGE):
        found = gql(api_url, key, QUERY_EXTERNAL_LABELS, {"ids": ids[start:start + EXTERNAL_PAGE]})["issues"]["nodes"]
        for n in found:
            external_labels[n["identifier"]] = gql_labels(n)
    return {
        "project": {"name": project["name"], "milestones": sort_milestones(
            ((project.get("projectMilestones") or {}).get("nodes")) or [])},
        "issues": issues,
        "relations": [{"type": t, "from": a, "to": b} for t, a, b in sorted(relations)],
        "external": external,
        "external_labels": external_labels,
    }


EXCERPT_CHARS = 500
MD_NOISE = [
    (re.compile(r"```.*?```", re.S), " "),                 # fenced code
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), " "),             # images
    (re.compile(r"\[([^\]]*)\]\([^)]*\)"), r"\1"),          # links keep their text
    (re.compile(r"<[^>]+>"), " "),                         # html tags
    (re.compile(r"https?://\S+"), " "),                    # bare urls
    (re.compile(r"(?m)^\s{0,3}(#{1,6}|>+|[-*+]\s+\[[ xX]\]|[-*+]|\d+[.)])\s+"), ""),  # heading, quote, list marks
    (re.compile(r"(\*\*|__|~~|`)"), ""),                    # emphasis and code marks
    (re.compile(r"(?m)^\s*([-*_]\s*){3,}$"), " "),          # horizontal rules
]


def excerpt(text, limit=EXCERPT_CHARS):
    """The beginning of a markdown description as plain text: noise stripped, whitespace collapsed."""
    if not text:
        return None
    for rx, sub in MD_NOISE:
        text = rx.sub(sub, text)
    text = " ".join(text.split())
    if len(text) <= limit:
        return text or None
    cut = text[:limit].rsplit(" ", 1)[0] if " " in text[:limit] else text[:limit]
    return cut.rstrip(" ,;:.") + "…"


def issue_excerpt(issue):
    """Normalized data may carry the excerpt (live fetch) or a raw description (MCP fallback)."""
    return issue.get("description_excerpt") or excerpt(issue.get("description"))


HEADING_RE = re.compile(r"(?m)^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
SECTION_TEXT_CHARS = 200


def body_facts(description):
    """What the semantic rules can read in a ticket body: its headings in order, and the opening text of
    each section (markdown noise stripped, cut short). A rule decides what a section's text means."""
    if not description:
        return None
    heads = [(m.start(), m.end(), m.group(1).strip()) for m in HEADING_RE.finditer(description)]
    texts = {}
    for i, (_, end, title) in enumerate(heads):
        nxt = heads[i + 1][0] if i + 1 < len(heads) else len(description)
        texts.setdefault(title, re.sub(r"[*_`«»\"'>\s]+", " ", description[end:nxt]).strip()[:SECTION_TEXT_CHARS])
    return {"sections": [t for _, _, t in heads], "texts": texts}


def issue_body(issue):
    """Normalized data carries `body` (live fetch) or a raw `description` (MCP fallback)."""
    return issue.get("body") or body_facts(issue.get("description"))


def drop_descriptions(data):
    for issue in data["issues"]:
        issue.pop("description", None)
        issue["body"] = None
        issue["description_excerpt"] = None


def gql_labels(node):
    return [{"name": l["name"], "group": (l.get("parent") or {}).get("name")}
            for l in (node.get("labels") or {}).get("nodes", [])]


def sort_milestones(nodes):
    """Milestone names in the project's own order: sortOrder, then targetDate, then name."""
    ordered = sorted(nodes, key=lambda m: (m.get("sortOrder") if m.get("sortOrder") is not None else float("inf"),
                                           m.get("targetDate") or "9999-12-31", m["name"]))
    return [m["name"] for m in ordered]


def milestone_order(data):
    """Milestone names in order: project.milestones when present, then any milestone only the
    issues mention (older --from-json files have none: those come out sorted by name)."""
    names = list(data["project"].get("milestones") or [])
    extra = {i.get("milestone") for i in data["issues"]} - set(names) - {None, ""}
    return names + sorted(extra)


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build_graph(data, include_related, external_mode, bands=False):
    """Return a dict describing nodes, layers, edges and counters; bands=True groups by milestone."""
    internal = {i["identifier"]: i for i in data["issues"]}
    ext_titles = data.get("external", {})
    block, related, dropped = set(), set(), 0
    for r in data["relations"]:
        a, b, t = r["from"], r["to"], r["type"]
        if t == "blocked_by":
            t, a, b = "blocks", b, a
        if a == b:
            continue
        if t == "blocks":
            target = block
        elif t == "related" and include_related:
            a, b = sorted((a, b))
            target = related
        else:
            continue
        if (a not in internal or b not in internal) and external_mode == "drop":
            dropped += 1
            continue
        target.add((a, b))

    touched = {x for e in block | related for x in e}
    nodes = {}
    for ident in touched:
        if ident in internal:
            nodes[ident] = dict(internal[ident], external=False)
        else:
            nodes[ident] = {"identifier": ident, "title": ext_titles.get(ident, ""),
                            "state": "", "parent": None, "external": True,
                            "labels": data.get("external_labels", {}).get(ident, [])}
    isolated = sorted((i for i in internal if i not in touched), key=sort_key)

    back = find_back_edges(nodes, block)
    dag = block - back
    band_list = band_layout(data, nodes, isolated, dag) if bands else None
    if band_list:
        layer, order, offset = {}, [], 0
        for b in band_list:
            for li, col in enumerate(b["cols"]):
                for ident in col:
                    layer[ident] = offset + li
            order += b["cols"]
            offset += len(b["cols"])
    else:
        layer = longest_path_layers(nodes, dag)
        order = order_layers(nodes, dag, layer)
    return {"nodes": nodes, "block": block, "related": related, "back": back, "bands": band_list,
            "layer": layer, "order": order, "isolated": isolated, "dropped": dropped}


def band_layout(data, nodes, isolated, dag):
    """One band per milestone that has an issue drawn, in milestone order, "No milestone" (None) last.

    Layers and the barycenter order are computed on the links inside the band only; a link between
    two bands never moves a card, it just spans them. Outside issues have no milestone.
    Returns None when no issue has a milestone (the flat layout then applies)."""
    ms = {i["identifier"]: (i.get("milestone") or None) for i in data["issues"]}
    of = lambda ident: ms.get(ident)  # noqa: E731
    names = milestone_order(data) + [None]
    used = {of(i) for i in list(nodes) + isolated}
    if used <= {None}:
        return None
    out = []
    for name in names:
        if name not in used:
            continue
        members = {i: nodes[i] for i in nodes if of(i) == name}
        sub = {(a, b) for a, b in dag if of(a) == name and of(b) == name}
        cols = order_layers(members, sub, longest_path_layers(members, sub)) if members else []
        out.append({"name": name, "cols": cols, "isolated": [i for i in isolated if of(i) == name]})
    return out


def sort_key(ident):
    m = re.match(r"^(.*?)-(\d+)$", ident)
    return (m.group(1), int(m.group(2))) if m else (ident, 0)


def find_back_edges(nodes, edges):
    """Iterative DFS; edges closing a cycle are returned so they can be drawn apart."""
    succ = defaultdict(list)
    for a, b in sorted(edges, key=lambda e: (sort_key(e[0]), sort_key(e[1]))):
        succ[a].append(b)
    color, back = {}, set()
    for start in sorted(nodes, key=sort_key):
        if color.get(start):
            continue
        color[start] = 1
        stack = [(start, iter(succ[start]))]
        while stack:
            node, it = stack[-1]
            for nxt in it:
                state = color.get(nxt, 0)
                if state == 0:
                    color[nxt] = 1
                    stack.append((nxt, iter(succ[nxt])))
                    break
                if state == 1:
                    back.add((node, nxt))
            else:
                color[node] = 2
                stack.pop()
    return back


def longest_path_layers(nodes, dag):
    preds, succ = defaultdict(set), defaultdict(set)
    for a, b in dag:
        preds[b].add(a)
        succ[a].add(b)
    layer = {n: 0 for n in nodes}
    indeg = {n: len(preds[n]) for n in nodes}
    queue = sorted((n for n in nodes if indeg[n] == 0), key=sort_key)
    while queue:
        n = queue.pop(0)
        for m in sorted(succ[n], key=sort_key):
            layer[m] = max(layer[m], layer[n] + 1)
            indeg[m] -= 1
            if indeg[m] == 0:
                queue.append(m)
    return layer


def order_layers(nodes, dag, layer):
    """Group nodes per layer and reduce crossings with a few barycenter sweeps."""
    layers = defaultdict(list)
    for n in sorted(nodes, key=sort_key):
        layers[layer[n]].append(n)
    depth = max(layers) if layers else 0
    preds, succ = defaultdict(list), defaultdict(list)
    for a, b in dag:
        preds[b].append(a)
        succ[a].append(b)

    def pos(l):
        return {n: i for i, n in enumerate(layers[l])}

    for _ in range(4):
        for l in range(1, depth + 1):
            p = pos(l - 1) if l - 1 in layers else {}
            layers[l].sort(key=lambda n: (bary(preds[n], p), sort_key(n)))
        for l in range(depth - 1, -1, -1):
            p = pos(l + 1) if l + 1 in layers else {}
            layers[l].sort(key=lambda n: (bary(succ[n], p), sort_key(n)))
    return [layers[l] for l in range(depth + 1)] if layers else []


def bary(neigh, p):
    xs = [p[n] for n in neigh if n in p]
    return sum(xs) / len(xs) if xs else 1e9


def clip(text, limit):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def issue_url(workspace, ident):
    return "https://linear.app/%s/issue/%s" % (workspace, ident)


def norm(name):
    return " ".join(re.split(r"[\s_-]+", (name or "").strip().lower()))


def norm_labels(labels):
    """Labels in the normalized data are {"name", "group"} dicts or bare names."""
    return [l if isinstance(l, dict) else {"name": l, "group": None} for l in labels or []]


def ticket_type(labels):
    """The label of the "Type" group, else a label named like one of the eight types, else None."""
    canonical = {norm(t): t for t in TICKET_TYPES}
    for l in labels:
        if norm(l.get("group")) == TYPE_GROUP:
            return canonical.get(norm(l["name"]), l["name"])
    for l in labels:
        if norm(l["name"]) in canonical:
            return canonical[norm(l["name"])]
    return None


def find_cycles(nodes, edges):
    """Strongly connected components of more than one issue (Tarjan, iterative)."""
    succ = defaultdict(list)
    for a, b in edges:
        succ[a].append(b)
    index, low, on_stack, stack, out, counter = {}, {}, set(), [], [], [0]
    for root in sorted(nodes, key=sort_key):
        if root in index:
            continue
        work = [(root, iter(sorted(succ[root], key=sort_key)))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, it = work[-1]
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter[0]
                    counter[0] += 1
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(sorted(succ[nxt], key=sort_key))))
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    comp = []
                    while True:
                        x = stack.pop()
                        on_stack.discard(x)
                        comp.append(x)
                        if x == node:
                            break
                    if len(comp) > 1:
                        out.append(sorted(comp, key=sort_key))
    return sorted(out, key=lambda c: sort_key(c[0]))


def build_export(data, project_url, workspace):
    """The whole graph as plain JSON for an agent: every relation, outside issues included."""
    internal = {i["identifier"]: i for i in data["issues"]}
    ext_titles = data.get("external", {})
    ext_labels = data.get("external_labels", {})
    edges = set()
    for r in data["relations"]:
        t, a, b = r["type"], r["from"], r["to"]
        if t == "blocked_by":
            t, a, b = "blocks", b, a
        if a == b:
            continue
        if t not in DIRECTED:
            a, b = sorted((a, b), key=sort_key)
        edges.add((t, a, b))
    edges = sorted(edges, key=lambda e: (e[0], sort_key(e[1]), sort_key(e[2])))

    idents = set(internal) | {x for _, a, b in edges for x in (a, b)}
    blockers, blocked = defaultdict(list), defaultdict(list)
    for t, a, b in edges:
        if t == "blocks":
            blocked[a].append(b)
            blockers[b].append(a)
    nodes = []
    for ident in sorted(idents, key=sort_key):
        src = internal.get(ident)
        labels = norm_labels(src.get("labels") if src else ext_labels.get(ident))
        nodes.append({
            "identifier": ident,
            "title": src["title"] if src else ext_titles.get(ident, ""),
            "url": issue_url(workspace, ident),
            "external": src is None,
            "state": src.get("state", "") if src else None,
            "state_name": src.get("state_name") if src else None,
            "state_color": src.get("state_color") if src else None,
            "assignee": src.get("assignee") if src else None,
            "description_excerpt": issue_excerpt(src) if src else None,
            "body": issue_body(src) if src else None,
            "parent": src.get("parent") if src else None,
            "estimate": src.get("estimate") if src else None,
            "milestone": src.get("milestone") if src else None,
            "type": ticket_type(labels),
            "labels": labels,
            "blocked_by": sorted(blockers[ident], key=sort_key),
            "blocks": sorted(blocked[ident], key=sort_key),
        })
    block_edges = [(a, b) for t, a, b in edges if t == "blocks"]
    return {
        "format": "linear-deps/1",
        "project": {"name": data["project"]["name"], "url": project_url, "milestones": milestone_order(data)},
        "nodes": nodes,
        "edges": [{"from": a, "to": b, "type": t} for t, a, b in edges],
        "cycles": find_cycles(idents, block_edges),
        "no_dependency": sorted((i for i in internal if not blockers[i] and not blocked[i]), key=sort_key),
    }


def check_types(graph, ticket, blocked_by, open_only=False, closed=("completed", "canceled"), top_level=False):
    """Every project issue of type `ticket` must be blocked by at least one issue of a type in `blocked_by`.

    Returns (checked, failures, unknown): a failure has no qualifying blocker and no blocker of unknown
    type; `unknown` has no qualifying blocker but at least one blocker whose type could not be read.
    """
    wanted = {norm(t) for t in blocked_by}
    by_id = {n["identifier"]: n for n in graph["nodes"]}
    checked, failures, unknown = [], [], []
    for n in graph["nodes"]:
        if n["external"] or norm(n["type"]) != norm(ticket) or (top_level and n.get("parent")):
            continue
        if open_only and n["state"] in closed:
            continue
        checked.append(n)
        types = [by_id[b]["type"] if b in by_id else None for b in n["blocked_by"]]
        if any(norm(t) in wanted for t in types if t):
            continue
        (unknown if None in types else failures).append(n)
    return checked, failures, unknown


def describe_blockers(graph, node):
    by_id = {n["identifier"]: n for n in graph["nodes"]}
    if not node["blocked_by"]:
        return "no blocker"
    return "blocked by " + ", ".join(
        "%s (%s)" % (b, (by_id.get(b) or {}).get("type") or "type unknown") for b in node["blocked_by"])


def check_main(argv):
    ap = argparse.ArgumentParser(
        prog="linear_deps.py check",
        description="Check that every issue of one ticket type is blocked by at least one issue of other types.")
    ap.add_argument("graph", help="JSON written by --json-out")
    ap.add_argument("--type", required=True, help='ticket type to check, e.g. "Proof"')
    ap.add_argument("--blocked-by", action="append", required=True, metavar="TYPES",
                    help='accepted blocker type(s); repeatable or comma-separated, e.g. "Technical task,Feature"')
    ap.add_argument("--open-only", action="store_true", help="skip completed and canceled issues of --type")
    args = ap.parse_args(argv)
    graph = load_json(args.graph)
    accepted = [t.strip() for v in args.blocked_by for t in v.split(",") if t.strip()]
    checked, failures, unknown = check_types(graph, args.type, accepted, args.open_only)
    for n in failures:
        print("FAIL     %s  %s  [%s] %s  %s" % (n["identifier"], n["url"], n["state"], n["title"],
                                                describe_blockers(graph, n)))
    for n in unknown:
        print("UNKNOWN  %s  %s  [%s] %s  %s" % (n["identifier"], n["url"], n["state"], n["title"],
                                                describe_blockers(graph, n)))
    print("%d %s issue(s) checked against %s: %d ok, %d fail, %d unknown"
          % (len(checked), args.type, " / ".join(accepted), len(checked) - len(failures) - len(unknown),
             len(failures), len(unknown)))
    if not checked:
        print("note: no issue of type %r; types present: %s" % (
            args.type, ", ".join(sorted({n["type"] for n in graph["nodes"] if n["type"]})) or "none"),
            file=sys.stderr)
    return 1 if failures or unknown else 0


# --- verify: the semantic model of linear-semantics/references/semantics.json run against the exported graph -------
def _default_semantics():
    """The semantic model lives in the sibling skill `linear-semantics`; LINEAR_SEMANTICS overrides it."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.environ.get("LINEAR_SEMANTICS", ""),
        os.path.join(here, "..", "..", "linear-semantics", "references", "semantics.json"),
        os.path.join(os.path.expanduser("~"), ".agents", "skills", "linear-semantics", "references", "semantics.json"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return candidates[1]


DEFAULT_SEMANTICS = _default_semantics()
RULE_KINDS = ("attribute-cardinality", "attribute-required", "attribute-only-on", "team-matches-attribute",
              "blocked-by-any", "blocked-by-all-in-grouping", "linked-or-waived", "linked-to", "requires-sections",
              "closed-requires-blockers-closed", "grouping-exists", "grouping-contains",
              "grouping-covers-attribute", "grouping-name-forbids",
              "estimate-required", "estimate-max-unsplit", "grouping-max-members", "closed-requires-children-closed")
# The ONLY facts the engine reads from Linear: the low-level ontology every business model sits on.
# A binding or a rule naming anything else (a `sprint` field, a `depends` relation) is refused at load.
LINEAR_LAYER = {
    "node_fields": ("milestone", "parent"),                   # grouping of issues: project milestone, parent issue
    "relations": ("blocks", "related", "parent", "child"),    # blocks/related between issues; sub-issue of / has sub-issue
    "scalar_fields": ("estimate",),                           # a number the model reads as an attribute (complexity)
    "state_kinds": ("triage", "backlog", "unstarted", "started", "completed", "canceled"),
}
LOCAL_RULES = os.path.join(".claude", "linear", "rules.json")   # picked up from the working directory
STATE_RULES = ("closed-requires-blockers-closed", "closed-requires-children-closed")             # about closed issues: --open-only must not hide them


def attribute_words_regex(spec):
    """Whole-word regex over the values of an attribute and their `aliases` (binding): the vocabulary
    comes from the model, so a project with Dev / Pprod / Live lists its own."""
    words = set(spec.get("values", []))
    for alias in (spec.get("aliases") or {}).values():
        words |= set(alias)
    return r"(?<![\w])(%s)(?![\w])" % "|".join(sorted((re.escape(w) for w in words), key=len, reverse=True))


def deep_merge(base, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def apply_overlay(model, overlay, path):
    """A user's rules file: `rules` are appended (an existing id is replaced), `disable` drops ids by name,
    `binding` is merged into the tracker binding (e.g. a map from an attribute value to team keys)."""
    unknown = sorted(set(overlay) - {"format", "_comment", "rules", "disable", "binding"})
    if unknown:
        raise SystemExit("error: %s: unknown key(s) %s (allowed: rules, disable, binding)" % (path, ", ".join(unknown)))
    rules = model["generic"]["rules"]
    gone = set(overlay.get("disable", []))
    missing = sorted(gone - {r["id"] for r in rules} - {r.get("id") for r in overlay.get("rules", [])})
    if missing:
        raise SystemExit("error: %s: `disable` names no rule %s" % (path, ", ".join(missing)))
    rules[:] = [r for r in rules if r["id"] not in gone]
    for r in overlay.get("rules", []):
        if "id" not in r:
            raise SystemExit("error: %s: a rule has no `id`" % path)
        r.setdefault("source", path)
        rules[:] = [x for x in rules if x["id"] != r["id"]] + [r]
    deep_merge(model["binding"], overlay.get("binding", {}))
    return model


def load_semantics(path, overlays=()):
    """Read and validate the model: a closed rule vocabulary, known types, roles and attributes.
    `overlays` are the user's rules files, applied before validation so their rules are checked too."""
    model = load_json(path)
    for extra in overlays:
        if model.get("generic") and model.get("binding"):
            apply_overlay(model, load_json(extra), extra)
    gen, bind = model.get("generic"), model.get("binding")
    if not isinstance(gen, dict) or not isinstance(bind, dict):
        raise SystemExit("error: %s needs a `generic` and a `binding` object" % path)
    ids = {t["id"] for t in gen["types"]}
    roles = set(gen.get("roles", {}))

    def types_of(spec, where):
        out = resolve_types(spec, gen)
        if spec != "*" and not out <= {norm(i) for i in ids}:
            raise SystemExit("error: %s: unknown type or role in %r (%s)" % (path, spec, where))
        return out
    seen = set()
    for r in gen["rules"]:
        where = "rule %r" % r.get("id")
        if r.get("id") in seen:
            raise SystemExit("error: %s: duplicate %s" % (path, where))
        seen.add(r.get("id"))
        if r.get("severity", "error") not in ("error", "warning"):
            raise SystemExit("error: %s: %s has severity %r (expected error or warning)" % (path, where, r.get("severity")))
        if r.get("rule") not in RULE_KINDS:
            raise SystemExit("error: %s: %s uses unknown kind %r (known: %s)" % (path, where, r.get("rule"), ", ".join(RULE_KINDS)))
        for key in ("subject", "objects", "types", "object"):
            if key in r:
                types_of(r[key], where)
        for key in ("attribute",):
            if key in r and (r[key] not in gen["attributes"] or r[key] not in bind["attributes"]):
                raise SystemExit("error: %s: %s uses attribute %r with no binding" % (path, where, r[key]))
        if r.get("grouping") and r["grouping"] not in bind.get("groupings", {}):
            raise SystemExit("error: %s: %s uses grouping %r with no binding" % (path, where, r["grouping"]))
        for rel in r.get("relations", []):
            if rel not in LINEAR_LAYER["relations"]:
                raise SystemExit("error: %s: %s uses relation %r, Linear offers %s" % (
                    path, where, rel, ", ".join(LINEAR_LAYER["relations"])))
        if "waiver" in r and not (isinstance(r["waiver"], dict) and {"section", "match"} <= set(r["waiver"])):
            raise SystemExit("error: %s: %s `waiver` needs `section` and `match`" % (path, where))
        for key in ("where", "objects_where"):
            w = r.get(key)
            if w is not None:
                spec = bind["attributes"].get(w.get("attribute")) if isinstance(w, dict) else None
                if not spec or norm(w.get("value")) not in {norm(x) for x in spec.get("values", [])}:
                    raise SystemExit("error: %s: %s `%s` needs an attribute of the binding and one of its values" % (path, where, key))
        if r["rule"] in ("estimate-required", "estimate-max-unsplit"):
            spec = bind["attributes"].get(r.get("attribute")) or {}
            if spec.get("node_field") not in LINEAR_LAYER["scalar_fields"]:
                raise SystemExit("error: %s: %s needs an `attribute` bound to a node_field among %s" % (
                    path, where, ", ".join(LINEAR_LAYER["scalar_fields"])))
        if r["rule"] in ("estimate-max-unsplit", "grouping-max-members") and not isinstance(r.get("max"), int):
            raise SystemExit("error: %s: %s needs an integer `max`" % (path, where))
        if r["rule"] in ("grouping-contains", "grouping-covers-attribute", "grouping-max-members") and (not r.get("grouping") or "subject" not in r):
            raise SystemExit("error: %s: %s needs `grouping` and `subject`" % (path, where))
        if r["rule"] == "grouping-covers-attribute":
            spec = bind["attributes"].get(r.get("attribute")) or {}
            bad = sorted({norm(x) for x in r.get("values", [])} - {norm(x) for x in spec.get("values", [])})
            if not r.get("attribute") or bad:
                raise SystemExit("error: %s: %s needs an `attribute` of the binding and `values` among its values (unknown: %s)" % (
                    path, where, ", ".join(bad) or "no attribute"))
        if r["rule"] == "grouping-name-forbids" and r.get("attribute") and not r.get("match"):
            if not r.get("grouping"):
                raise SystemExit("error: %s: %s needs a `grouping`" % (path, where))
        elif r["rule"] in ("grouping-exists", "grouping-name-forbids"):
            try:
                re.compile(r.get("match", ""))
            except re.error as err:
                raise SystemExit("error: %s: %s has a bad `match` regex: %s" % (path, where, err))
            if not r.get("match") or not r.get("grouping"):
                raise SystemExit("error: %s: %s needs `grouping` and `match`" % (path, where))
        elif r["rule"] != "attribute-cardinality" and not any(k in r for k in ("subject", "types")):
            raise SystemExit("error: %s: %s needs a `subject`" % (path, where))
    for rp in gen.get("reports", []):
        if rp.get("grouping") not in bind.get("groupings", {}) or rp.get("by") not in bind.get("attributes", {}):
            raise SystemExit("error: %s: report %r needs a bound `grouping` and a bound attribute in `by`" % (path, rp.get("id")))
        types_of(rp.get("subject", "*"), "report %r" % rp.get("id"))
    for name, g in bind.get("groupings", {}).items():
        if g.get("node_field") not in LINEAR_LAYER["node_fields"]:
            raise SystemExit("error: %s: grouping %r binds to %r, Linear offers %s" % (
                path, name, g.get("node_field"), ", ".join(LINEAR_LAYER["node_fields"])))
    bound = bind.get("attributes", {}).get("type")
    if not bound or not bound.get("label_group") or {norm(v) for v in bound.get("values", [])} != {norm(i) for i in ids}:
        raise SystemExit("error: %s: binding.attributes.type needs a label_group and values equal to the type ids" % path)
    for kind in bind.get("states", {}).get("done_kinds", []) + bind.get("states", {}).get("ignored_kinds", []):
        if kind not in LINEAR_LAYER["state_kinds"]:
            raise SystemExit("error: %s: state kind %r is not a Linear state type" % (path, kind))
    for t in gen["types"]:
        for rl in t.get("roles", []):
            if rl not in roles:
                raise SystemExit("error: %s: type %r has undeclared role %r" % (path, t["id"], rl))
    return model


def resolve_types(spec, gen):
    """A rule names types as one id, a list, `@role` (every type with that role) or `*` (every type)."""
    if spec == "*":
        return {norm(t["id"]) for t in gen["types"]}
    out = set()
    for item in [spec] if isinstance(spec, str) else spec:
        if item.startswith("@"):
            out |= {norm(t["id"]) for t in gen["types"] if item[1:] in t.get("roles", [])}
        else:
            out.add(norm(item))
    return out


def retype(graph, model):
    """Give every node its business type: the label of the bound group, else a bare label named like a type.
    The export's own `type` comes from a fixed vocabulary; here the model decides."""
    spec = model["binding"]["attributes"]["type"]
    canon = {norm(v): v for v in spec["values"]}
    for n in graph["nodes"]:
        n["type"] = None
        for l in n["labels"]:
            if norm(l.get("group")) == norm(spec["label_group"]):
                n["type"] = canon.get(norm(l["name"]), l["name"])
                break
        else:
            n["type"] = next((canon[norm(l["name"])] for l in n["labels"] if norm(l["name"]) in canon), None)
    return graph


def group_labels(node, group):
    return [l for l in node["labels"] if norm(l.get("group")) == norm(group)]


class Verdict:
    """What one rule found: issues checked, and a reason per failing or undecidable issue."""

    def __init__(self, rule):
        self.rule, self.checked, self.fail, self.unknown = rule, [], [], []

    @property
    def warns(self):
        """A rule declared `severity: warning` reports as WARN: it advises, a human acts, it never fails a run."""
        return self.rule.get("severity") == "warning"

    @property
    def status(self):
        return ("WARN" if self.warns else "FAIL") if self.fail else "UNKNOWN" if self.unknown else "PASS" if self.checked else "N/A"


def verify_rule(rule, model, graph, open_only=False):
    gen, bind = model["generic"], model["binding"]
    by_id = {n["identifier"]: n for n in graph["nodes"]}
    ignored = set(bind.get("states", {}).get("ignored_kinds", []))
    closed = ignored | set(bind.get("states", {}).get("done_kinds", []))
    v = Verdict(rule)
    kind = rule["rule"]

    def has_value(n, w):
        group = bind["attributes"][w["attribute"]]["label_group"]
        return any(norm(l["name"]) == norm(w["value"]) for l in group_labels(n, group))

    def scope(types, where=None):
        wanted = resolve_types(types, gen)
        for n in graph["nodes"]:
            if n["external"] or (open_only and kind not in STATE_RULES and n["state"] in closed):
                continue
            if rule.get("top_level") and n.get("parent"):
                continue
            if norm(n["type"]) in wanted and (not where or has_value(n, where)):
                yield n

    def untyped():
        return [n for n in graph["nodes"] if not n["external"] and not n["type"]]

    if kind == "attribute-cardinality":
        group = bind["attributes"][rule["attribute"]]["label_group"]
        for n in graph["nodes"]:
            if n["external"] or (open_only and n["state"] in closed):
                continue
            v.checked.append(n)
            count = len(group_labels(n, group))
            if count < rule["min"] or count > rule["max"]:
                v.fail.append((n, "%d label(s) of group %s, expected %d..%d (%s)" % (
                    count, group, rule["min"], rule["max"], ", ".join(l["name"] for l in group_labels(n, group)) or "none")))
    elif kind == "attribute-required":
        group = bind["attributes"][rule["attribute"]]["label_group"]
        for n in scope(rule["subject"]):
            v.checked.append(n)
            if not group_labels(n, group):
                v.fail.append((n, "%s has no %s label" % (n["type"], group)))
    elif kind == "attribute-only-on":
        group = bind["attributes"][rule["attribute"]]["label_group"]
        allowed = resolve_types(rule["types"], gen)
        for n in graph["nodes"]:
            if n["external"] or not group_labels(n, group) or (open_only and n["state"] in closed):
                continue
            v.checked.append(n)
            if not n["type"]:
                v.unknown.append((n, "carries a %s label but its type is unreadable" % group))
            elif norm(n["type"]) not in allowed:
                v.fail.append((n, "%s carries %s %s" % (n["type"], group, group_labels(n, group)[0]["name"])))
    elif kind == "team-matches-attribute":
        group = bind["attributes"][rule["attribute"]]["label_group"]
        keys = bind["attributes"][rule["attribute"]].get("team_keys", {})
        for n in scope(rule["subject"]):
            v.checked.append(n)
            labels = group_labels(n, group)
            team = n["identifier"].rsplit("-", 1)[0]
            if not labels:
                v.unknown.append((n, "no %s label, so no team to expect" % group))
            elif not keys.get(labels[0]["name"]):
                v.unknown.append((n, "binding.attributes.%s.team_keys has no team for %r (team %s)" % (
                    rule["attribute"], labels[0]["name"], team)))
            elif team not in keys[labels[0]["name"]]:
                v.fail.append((n, "%s %s expects team %s, issue is in %s" % (
                    rule["attribute"], labels[0]["name"], "/".join(keys[labels[0]["name"]]), team)))
    elif kind == "blocked-by-any":
        accepted = sorted(resolve_types(rule["objects"], gen))
        checked, failures, unknown = check_types(graph, rule["subject"], accepted, open_only, closed, bool(rule.get("top_level")))
        v.checked = checked
        v.fail = [(n, describe_blockers(graph, n)) for n in failures]
        v.unknown = [(n, describe_blockers(graph, n)) for n in unknown]
    elif kind == "blocked-by-all-in-grouping":
        field = bind["groupings"][rule["grouping"]]["node_field"]
        members = resolve_types(rule["objects"], gen)
        for n in scope(rule["subject"], rule.get("where")):
            v.checked.append(n)
            group_name = n.get(field)
            if not group_name:
                v.unknown.append((n, "no %s, so nothing to compare" % rule["grouping"]))
                continue
            need = [m for m in graph["nodes"] if not m["external"] and m.get(field) == group_name and norm(m["type"]) in members
                    and (not rule.get("objects_where") or has_value(m, rule["objects_where"]))
                    and m["state"] not in ignored and m["identifier"] != n["identifier"]]
            missing = [m["identifier"] for m in need if m["identifier"] not in n["blocked_by"]]
            blind = [m["identifier"] for m in untyped() if m.get(field) == group_name]
            if missing:
                v.fail.append((n, "not blocked by %s of %s %r" % (", ".join(missing), rule["grouping"], group_name)))
            elif blind:
                v.unknown.append((n, "%s %r holds %s with no readable type" % (rule["grouping"], group_name, ", ".join(blind))))
    elif kind in ("linked-or-waived", "linked-to"):
        targets = resolve_types(rule["object"], gen)
        for n in scope(rule["subject"]):
            if n["state"] in ignored:
                continue
            v.checked.append(n)
            me = n["identifier"]
            peers = set()
            for e in graph["edges"]:
                if e["type"] == "blocks" and "blocks" in rule["relations"] and e["from"] == me:
                    peers.add(e["to"])
                elif e["type"] == "related" and "related" in rule["relations"] and me in (e["from"], e["to"]):
                    peers.add(e["to"] if e["from"] == me else e["from"])
            if "parent" in rule["relations"] and n.get("parent"):
                peers.add(n["parent"])
            if "child" in rule["relations"]:
                peers |= {m["identifier"] for m in graph["nodes"] if m.get("parent") == me}
            linked = [x for x in peers if norm((by_id.get(x) or {}).get("type")) in targets]
            if linked:
                continue
            wv = rule.get("waiver") if kind == "linked-or-waived" and rule.get("waivable", True) else None
            if not wv:
                v.fail.append((n, "no linked %s" % rule["object"]))
                continue
            body = n.get("body")
            if body is None or "texts" not in body:
                v.unknown.append((n, "no linked %s, and the body is not in the export, so a waiver cannot be read" % rule["object"]))
                continue
            text = next((t for h, t in body["texts"].items() if norm(h).startswith(norm(wv["section"]))), None)
            if text is None:
                v.unknown.append((n, "no linked %s, and the body has no %s section to read a waiver from" % (rule["object"], wv["section"])))
            elif not re.search(wv["match"], text, re.I):
                v.fail.append((n, "no linked %s and no waiver in its %s section" % (rule["object"], wv["section"])))
    elif kind == "closed-requires-blockers-closed":
        done = set(bind.get("states", {}).get("done_kinds", ["completed"]))
        wanted = resolve_types(rule.get("objects", "*"), gen)
        for n in scope(rule["subject"]):
            v.checked.append(n)
            if n["state"] not in done:
                continue
            for b in n["blocked_by"]:
                m = by_id.get(b) or {}
                if m.get("state") in done or m.get("state") in ignored:
                    continue
                if m.get("external") or m.get("state") is None:
                    v.unknown.append((n, "%s is outside the project, its state is not in the export" % b))
                elif m.get("type") is None and "*" not in rule.get("objects", "*"):
                    v.unknown.append((n, "%s is %s and its type is unreadable" % (b, m.get("state_name") or m["state"])))
                elif m.get("type") is None or norm(m["type"]) in wanted:
                    v.fail.append((n, "is %s but blocked by %s (%s) still %s" % (
                        n["state_name"] or n["state"], b, m.get("type") or "no type", m.get("state_name") or m["state"])))
    elif kind == "estimate-required":
        field = bind["attributes"][rule["attribute"]]["node_field"]
        for n in scope(rule["subject"]):
            if n["state"] in closed:      # planning-only: a finished ticket cannot be estimated after the fact
                continue
            v.checked.append(n)
            if n.get(field) in (None, 0):
                v.fail.append((n, "%s has no %s (Linear %s)" % (n["type"], rule["attribute"], field)))
    elif kind == "estimate-max-unsplit":
        # a ticket above `max` must be split into sub-issues, unless its body waives it (section + regex)
        field = bind["attributes"][rule["attribute"]]["node_field"]
        for n in scope(rule["subject"]):
            if n["state"] in closed or not isinstance(n.get(field), (int, float)) or n[field] <= rule["max"]:   # planning-only: skip Done and Canceled
                continue
            v.checked.append(n)
            if any(m.get("parent") == n["identifier"] for m in graph["nodes"]):
                continue
            wv = rule.get("waiver")
            body = n.get("body")
            text = next((t for h, t in (body or {}).get("texts", {}).items() if wv and norm(h).startswith(norm(wv["section"]))), None)
            if text is not None and re.search(wv["match"], text, re.I):
                continue
            v.fail.append((n, "%s %s is above %d and has no sub-issue: split it, or waive it in its %s section" % (
                rule["attribute"], n[field], rule["max"], (wv or {}).get("section", "body"))))
    elif kind == "grouping-max-members":
        # a grouping (milestone) holding more than `max` open `subject` tickets is probably cut too coarsely;
        # planning-only, so finished (Done or Canceled) tickets are not counted
        field = bind["groupings"][rule["grouping"]]["node_field"]
        wanted = resolve_types(rule["subject"], gen)
        names = list(graph.get("project", {}).get("milestones") or []) if field == "milestone" else []
        names += sorted({n.get(field) for n in graph["nodes"] if n.get(field) and n.get(field) not in names})
        for name in names:
            members = [m for m in graph["nodes"] if not m["external"] and m.get(field) == name and m["state"] not in closed
                       and norm(m["type"]) in wanted and not (rule.get("top_level") and m.get("parent"))]
            holder = {"identifier": name, "state": "-", "title": rule["grouping"]}
            v.checked.append(holder)
            if len(members) > rule["max"]:
                v.fail.append((holder, "%d %s ticket(s)%s, above %d: %s" % (
                    len(members), rule["subject"], " at top level" if rule.get("top_level") else "", rule["max"],
                    rule.get("advice") or "cut the %s smaller" % rule["grouping"])))
    elif kind == "closed-requires-children-closed":
        done = set(bind.get("states", {}).get("done_kinds", ["completed"]))
        for n in scope(rule["subject"]):
            v.checked.append(n)
            if n["state"] not in done:
                continue
            open_kids = [m["identifier"] for m in graph["nodes"] if m.get("parent") == n["identifier"]
                         and m["state"] not in done and m["state"] not in ignored]
            if open_kids:
                v.fail.append((n, "is %s but sub-issue(s) %s are still open" % (n["state_name"] or n["state"], ", ".join(open_kids))))
    elif kind == "grouping-exists":
        names = graph.get("project", {}).get("milestones") or []
        project = {"identifier": "(project)", "state": "-", "title": graph.get("project", {}).get("name", "")}
        v.checked.append(project)
        found = [m for m in names if re.search(rule["match"], m, re.I)]
        if len(found) < rule.get("min", 1):
            v.fail.append((project, "%d %s matching /%s/ (need %d); the project has: %s" % (
                len(found), bind["groupings"][rule["grouping"]]["linear"], rule["match"], rule.get("min", 1),
                " | ".join(names) or "none")))
    elif kind == "grouping-contains":
        field = bind["groupings"][rule["grouping"]]["node_field"]
        wanted = resolve_types(rule["subject"], gen)
        names = list(graph.get("project", {}).get("milestones") or []) if field == "milestone" else []
        names += sorted({n.get(field) for n in graph["nodes"] if n.get(field) and n.get(field) not in names})
        for name in names:
            members = [m for m in graph["nodes"] if not m["external"] and m.get(field) == name and m["state"] not in ignored]
            holder = {"identifier": name, "state": "-", "title": rule["grouping"]}
            v.checked.append(holder)
            found = [m for m in members if norm(m["type"]) in wanted]
            if len(found) >= rule.get("min", 1):
                continue
            blind = [m["identifier"] for m in members if not m["type"]]
            if blind:
                v.unknown.append((holder, "holds %s with no readable type" % ", ".join(blind)))
            else:
                v.fail.append((holder, "%d of %s (need %d) among %d issue(s)" % (
                    len(found), "/".join(sorted({t["id"] for t in gen["types"] if norm(t["id"]) in wanted})) or "?",
                    rule.get("min", 1), len(members))))
    elif kind == "grouping-covers-attribute":
        # every grouping (milestone) holds a `subject` ticket for each value of `attribute` (default: every bound value)
        field = bind["groupings"][rule["grouping"]]["node_field"]
        wanted = resolve_types(rule["subject"], gen)
        spec = bind["attributes"][rule["attribute"]]
        values = rule.get("values") or spec["values"]
        names = list(graph.get("project", {}).get("milestones") or []) if field == "milestone" else []
        names += sorted({n.get(field) for n in graph["nodes"] if n.get(field) and n.get(field) not in names})
        for name in names:
            members = [m for m in graph["nodes"] if not m["external"] and m.get(field) == name and m["state"] not in ignored]
            holder = {"identifier": name, "state": "-", "title": rule["grouping"]}
            v.checked.append(holder)
            missing = [val for val in values if not any(
                norm(m["type"]) in wanted and has_value(m, {"attribute": rule["attribute"], "value": val}) for m in members)]
            blind = [m["identifier"] for m in members if not m["type"]]
            if missing and blind:
                v.unknown.append((holder, "no %s on %s, but %s has no readable type" % (rule["subject"], ", ".join(missing), ", ".join(blind))))
            elif missing:
                v.fail.append((holder, "no %s on %s (%s: %d issue(s))" % (rule["subject"], ", ".join(missing), rule["grouping"], len(members))))
    elif kind == "grouping-name-forbids":
        # a grouping (milestone) name must not match `match`: e.g. a lot is never named after an environment
        field = bind["groupings"][rule["grouping"]]["node_field"]
        names = list(graph.get("project", {}).get("milestones") or []) if field == "milestone" else []
        names += sorted({n.get(field) for n in graph["nodes"] if n.get(field) and n.get(field) not in names})
        pattern = rule.get("match") or attribute_words_regex(bind["attributes"][rule["attribute"]])
        for name in names:
            holder = {"identifier": name, "state": "-", "title": rule["grouping"]}
            v.checked.append(holder)
            hit = re.search(pattern, name, re.I)
            if hit:
                v.fail.append((holder, "%s name %r contains %r, a value of the %s attribute" % (rule["grouping"], name, hit.group(0), rule.get("attribute", "match"))))
    elif kind == "requires-sections":
        types = {norm(t["id"]): t for t in gen["types"]}
        for n in scope(rule["subject"]):
            required = types[norm(n["type"])].get("required_sections", [])
            body = n.get("body")
            v.checked.append(n)
            if body is None:
                v.unknown.append((n, "body not in the export (no description)"))
                continue
            heads = [norm(h) for h in body["sections"]]
            missing = [s for s in required if not any(h.startswith(norm(s)) for h in heads)]
            first = required and heads and not heads[0].startswith(norm(required[0]))
            if missing:
                v.fail.append((n, "missing section(s): %s" % ", ".join(missing)))
            elif first:
                v.fail.append((n, "first section is %r, expected %r" % (body["sections"][0], required[0])))
    return v


def build_reports(model, graph):
    """Per grouping (milestone), per value of an attribute: how many of the subject tickets are closed.
    A report is declared by the model (`generic.reports`), so the engine names no environment."""
    gen, bind = model["generic"], model["binding"]
    done = set(bind.get("states", {}).get("done_kinds", []))
    out = []
    for rp in gen.get("reports", []):
        field = bind["groupings"][rp["grouping"]]["node_field"]
        group = bind["attributes"][rp["by"]]["label_group"]
        values = bind["attributes"][rp["by"]]["values"]
        wanted = resolve_types(rp["subject"], gen)
        names = list(graph.get("project", {}).get("milestones") or []) if field == "milestone" else []
        names += sorted({n.get(field) for n in graph["nodes"] if n.get(field) and n.get(field) not in names})
        rows = []
        for name in names:
            cells = {}
            for val in values:
                mine = [n for n in graph["nodes"] if not n["external"] and n.get(field) == name and norm(n["type"]) in wanted
                        and not (rp.get("top_level") and n.get("parent"))
                        and any(norm(l["name"]) == norm(val) for l in group_labels(n, group))]
                finished = sum(1 for n in mine if n["state"] in done)
                cells[val] = {"done": finished, "total": len(mine),
                              "status": "none" if not mine else "done" if finished == len(mine) else "pending"}
            rows.append({"grouping": name, "cells": cells})
        out.append({"id": rp["id"], "text": rp.get("text", ""), "by": values, "rows": rows})
    return out


def verify_graph(model, graph, only=None, open_only=False):
    rules = [r for r in model["generic"]["rules"] if not only or r["id"] in only]
    retype(graph, model)
    return [verify_rule(r, model, graph, open_only) for r in rules]


STARTER_RULES = """{
  "format": "ticket-semantics-rules/1",
  "_comment": "Your own rules, merged onto linear-semantics/references/semantics.json by `linear_deps.py verify --rules THIS_FILE`. Kinds: see SKILL.md, « Writing your own rules ». Types are ids (\\"Proof\\"), roles (\\"@change\\") or \\"*\\".",
  "rules": [
    {"id": "bug-has-proof", "rule": "linked-to",
     "subject": "Bug", "relations": ["blocks", "related"], "object": "Proof",
     "text": "Every Bug is linked to a Proof that the fix works."}
  ],
  "disable": [],
  "binding": {}
}
"""


ISSUE_REF_RE = re.compile(r"^(?:https?://linear\.app/([^/]+)/issue/)?([A-Za-z][A-Za-z0-9]*-\d+)(?:[/?#].*)?$")
QUERY_ISSUE_PROJECT = "query($id: String!) { issue(id: $id) { identifier project { slugId url } } }"
SESSION_ENV = ("LW_SESSION", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID")


def parse_issue_ref(text):
    """(workspace or None, IDENT) for `TT-123` or an issue URL; None for anything else."""
    m = ISSUE_REF_RE.match(text.strip())
    return (m.group(1), m.group(2).upper()) if m else None


def issue_project(ident, api_url, workspace=None):
    """(workspace, project slugId) of the project an issue belongs to."""
    issue = gql(api_url, api_key(workspace), QUERY_ISSUE_PROJECT, {"id": ident}).get("issue")
    if not issue:
        raise SystemExit("error: Linear has no issue %s" % ident)
    project = issue.get("project")
    if not project:
        raise SystemExit("error: %s belongs to no project: nothing to verify" % ident)
    m = PROJECT_URL_RE.match(project.get("url") or "")
    return (m.group(1) if m else workspace), project["slugId"]


def session_subscription(session):
    """(kind, target, workspace) of the first open `lw` subscription of a session, project before issue."""
    import subprocess
    lw = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lw")
    res = subprocess.run([sys.executable, lw, "list", "--session", session, "--json"], capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit("error: lw list failed: %s" % (res.stderr.strip() or res.stdout.strip()))
    rows = json.loads(res.stdout or "[]")
    for kind in ("project", "issue"):
        for r in rows:
            if r.get("kind") == kind:
                return kind, r["target"], r.get("workspace")
    return None


def neighborhood(graph, seed, depth):
    """Identifiers within `depth` hops of `seed` (None = whole connected component), over the blocking
    links (both ways) and the parent / sub-issue links, outside issues included."""
    near = defaultdict(set)
    for n in graph["nodes"]:
        me = n["identifier"]
        for other in list(n.get("blocked_by") or []) + list(n.get("blocks") or []) + ([n["parent"]] if n.get("parent") else []):
            near[me].add(other)
            near[other].add(me)
    if seed not in {n["identifier"] for n in graph["nodes"]}:
        raise SystemExit("error: %s is not in this project's graph" % seed)
    seen, frontier, hops = {seed}, {seed}, 0
    while frontier and (depth is None or hops < depth):
        frontier = {o for x in frontier for o in near[x]} - seen
        seen |= frontier
        hops += 1
    return seen


def restrict_verdicts(verdicts, keep):
    """The same verdicts, reduced to the issues in `keep` (rules are still judged on the whole project)."""
    for v in verdicts:
        v.checked = [n for n in v.checked if n["identifier"] in keep]
        v.fail = [(n, why) for n, why in v.fail if n["identifier"] in keep]
        v.unknown = [(n, why) for n, why in v.unknown if n["identifier"] in keep]
    return verdicts


def verify_main(argv):
    ap = argparse.ArgumentParser(
        prog="linear_deps.py verify",
        description="Run every rule of the semantic model (linear-semantics/references/semantics.json) against an exported graph, offline.")
    ap.add_argument("graph", nargs="?", help="JSON written by --json-out, a Linear project URL, an issue (TT-123 or its URL: its project is fetched and only the issue and its neighbours are reported), fetched live with LINEAR_API_KEY; "
                                             "omitted: the project of --session's `lw` subscription")
    ap.add_argument("--depth", default=None, metavar="N|all",
                    help="with an issue: how many blocking / parent links away to report (default 1; `all` = the whole connected graph)")
    ap.add_argument("--issue", default=None, metavar="TT-123",
                    help="report only this issue and its neighbours (rules are still judged on the whole project); works with any target, a graph JSON included")
    ap.add_argument("--session", default=None, metavar="ID",
                    help="agent session whose `lw` subscription names the project to verify when no target is given (default: $%s)" % ", $".join(SESSION_ENV))
    ap.add_argument("--semantics", default=DEFAULT_SEMANTICS, metavar="FILE", help="semantic model (default: linear-semantics/references/semantics.json)")
    ap.add_argument("--rules", action="append", default=[], metavar="FILE",
                    help="your own rules file, merged onto the model (repeatable; %s is read when present)" % LOCAL_RULES)
    ap.add_argument("--init-rules", metavar="FILE", help="write a commented starter rules file and stop")
    ap.add_argument("--api-url", default=API_URL, help=argparse.SUPPRESS)
    ap.add_argument("--rule", action="append", metavar="ID", help="run only this rule id (repeatable)")
    ap.add_argument("--open-only", action="store_true", help="skip completed and canceled issues")
    ap.add_argument("--strict", action="store_true", help="exit non-zero on UNKNOWN as well as FAIL")
    ap.add_argument("--exit-zero", action="store_true", help="report only: always exit 0 (nothing is blocked)")
    ap.add_argument("--json", action="store_true",
                    help="print the inconsistencies as a sorted JSON list of {rule, status, issue, state, title, reason}")
    args = ap.parse_args(argv)
    if args.init_rules:
        if os.path.exists(args.init_rules):
            raise SystemExit("error: %s exists, not overwritten" % args.init_rules)
        with open(args.init_rules, "w", encoding="utf-8") as fh:
            fh.write(STARTER_RULES)
        print("wrote %s" % args.init_rules)
        return 0
    overlays = list(args.rules) + ([LOCAL_RULES] if os.path.isfile(LOCAL_RULES) and LOCAL_RULES not in args.rules else [])
    model = load_semantics(args.semantics, overlays)
    target, seed, workspace, slug = args.graph, None, None, None
    if not target:
        session = args.session or next((os.environ[k] for k in SESSION_ENV if os.environ.get(k)), None)
        sub = session_subscription(session) if session else None
        if not sub:
            ap.error("no target: give a project URL, an issue (TT-123) or a graph JSON, or run inside a session subscribed to a project (`lw subscribe`)")
        kind, ref, workspace = sub
        if kind == "project":
            slug = ref
        else:
            seed = parse_issue_ref(ref)[1]
            workspace, slug = issue_project(seed, args.api_url, workspace)
    elif os.path.isfile(target):
        graph = load_json(target)
    elif parse_issue_ref(target):
        workspace, seed = parse_issue_ref(target)
        workspace, slug = issue_project(seed, args.api_url, workspace)
    elif re.match(r"https?://", target):
        workspace, slug = parse_project_url(target)
    else:
        raise SystemExit("error: %s is not a file, a project URL or an issue" % target)
    if slug:
        data = fetch_live(slug, args.api_url, descriptions=True, workspace=workspace)
        graph = build_export(data, "https://linear.app/%s/project/%s" % (workspace or "-", slug), workspace)
    if args.issue:
        seed = args.issue.strip().upper()
    if seed is None and args.depth is not None:
        ap.error("--depth goes with an issue target")
    depth = None if args.depth == "all" else int(args.depth or 1)
    keep = neighborhood(graph, seed, depth) if seed else None
    known = {r["id"] for r in model["generic"]["rules"]}
    bad = sorted(set(args.rule or []) - known)
    if bad:
        raise SystemExit("error: unknown rule id(s) %s; known: %s" % (", ".join(bad), ", ".join(sorted(known))))
    verdicts = verify_graph(model, graph, args.rule, args.open_only)
    if keep is not None:
        restrict_verdicts(verdicts, keep)
    fails = sum(1 for v in verdicts if v.fail and not v.warns)
    warns = sum(1 for v in verdicts if v.fail and v.warns)
    unknowns = sum(1 for v in verdicts if not v.fail and v.unknown)
    code = 0 if args.exit_zero else 1 if fails or (args.strict and unknowns) else 0
    if args.json:
        found = [{"rule": v.rule["id"], "status": label, "issue": n["identifier"], "state": n["state"],
                  "title": n["title"], "reason": why}
                 for v in verdicts for label, items in (("WARN" if v.warns else "FAIL", v.fail), ("UNKNOWN", v.unknown)) for n, why in items]
        found.sort(key=lambda f: (f["rule"], sort_key(f["issue"]), f["status"]))
        json.dump({"semantics": args.semantics, "rules_files": overlays, "inconsistencies": found,
                   "scope": None if keep is None else {"issue": seed, "depth": depth, "issues": sorted(keep, key=sort_key)},
                   "reports": [] if keep is not None else build_reports(model, graph)},
                  sys.stdout, indent=1, ensure_ascii=False)
        print()
        return code
    print("model: %s%s" % (args.semantics, "".join("  +  " + o for o in overlays)))
    if keep is not None:
        print("scope: %s and its neighbours within %s hop(s): %d issue(s)" % (seed, "any number of" if depth is None else depth, len(keep)))
    for v in verdicts:
        print("%-7s %s  (%d checked, %d %s, %d unknown)  %s" % (
            v.status, v.rule["id"], len(v.checked), len(v.fail), "warn" if v.warns else "fail", len(v.unknown), v.rule.get("text", "")))
        for label, items in (("WARN" if v.warns else "FAIL", v.fail), ("UNKNOWN", v.unknown)):
            for n, why in items:
                print("    %-8s %s  [%s] %s  %s" % (label, n["identifier"], n["state"], n["title"], why))
    print("%d rule(s): %d pass, %d warn, %d fail, %d unknown, %d n/a" % (
        len(verdicts), sum(v.status == "PASS" for v in verdicts), warns, fails, unknowns, sum(v.status == "N/A" for v in verdicts)))
    glyph = {"done": "✔", "pending": "⧗", "none": "-"}
    for rp in ([] if keep is not None else build_reports(model, graph)):
        print("\nreport %s  %s" % (rp["id"], rp["text"]))
        for row in rp["rows"]:
            print("  %-48s %s" % (row["grouping"][:48], "   ".join(
                "%s %s %d/%d" % (v, glyph[c["status"]], c["done"], c["total"]) for v, c in row["cells"].items())))
    return code


# Linear's own state code: each workflow state carries its team's colour (`state.color`), and its
# type gives the icon. The fallback colours, used only when the data has no colour (offline
# fixtures), are Linear's defaults per type. The legend is built from the same functions.
STATE_ORDER = ("triage", "backlog", "unstarted", "started", "completed", "canceled")
FALLBACK_COLORS = {"triage": "#fc7840", "backlog": "#bec2c8", "unstarted": "#e2e2e2", "started": "#f2c94c",
                   "completed": "#5e6ad2", "canceled": "#95a2b3"}
FALLBACK_NAMES = {"triage": "Triage", "backlog": "Backlog", "unstarted": "Todo", "started": "In Progress",
                  "completed": "Done", "canceled": "Canceled"}
OTHER_COLOR = "#95a2b3"
HEX_RE = re.compile(r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$")

STYLE = """
svg { --bg:#f5f6f8; --fg:#151a22; --muted:#5a6372; --edge:#4a5262; --cycle:#c2330f; --card:#ffffff;
  --chip:#f0f2f5; --hatch:#d5d9e0; }
@media (prefers-color-scheme: dark) { svg { --bg:#11151b; --fg:#e8ebf0; --muted:#9aa3b2; --edge:#a8b0be;
  --cycle:#ff8a65; --card:#1a1f27; --chip:#252b35; --hatch:#2f3642; } }
text { font-family: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif; fill: var(--fg); }
.bg { fill: var(--bg); }
.h { font-size: 16px; font-weight: 600; } .sub { font-size: 12px; fill: var(--muted); }
.id { font-family: "IBM Plex Mono", ui-monospace, Menlo, monospace; font-size: 11.5px; font-weight: 500; }
.ttl { font-size: 12.5px; } .tag { font-family: "IBM Plex Mono", ui-monospace, Menlo, monospace; font-size: 10.5px; fill: var(--muted); }
.meta { font-size: 10.5px; fill: var(--muted); }
.box { fill: var(--card); stroke-width: 1.5; }
.backlog .box { stroke-dasharray: 5 3; }
.canceled .ttl { text-decoration: line-through; fill: var(--muted); }
.ext .box { fill: url(#hatch); stroke: var(--muted); }
.ext .ttl, .ext .id { fill: var(--muted); }
.chip rect { fill: var(--chip); stroke: var(--muted); stroke-width: .6; } .chip text { font-size: 10px; }
.tchip rect { fill: var(--chip); stroke: var(--fg); stroke-width: 1.1; } .tchip text { font-size: 10px; font-weight: 700; }
.xchip rect { fill: var(--bg); stroke: var(--muted); stroke-width: .8; stroke-dasharray: 1 1.5; }
.xchip text { font-size: 10px; font-style: italic; fill: var(--muted); }
.ms-sep { stroke: var(--muted); stroke-width: 1.2; stroke-dasharray: 6 5; fill: none; opacity: .7; }
.ms-h { font-size: 11px; font-weight: 600; fill: var(--muted); letter-spacing: .02em; }
a:hover .box { stroke-width: 2.6; }
.edge { stroke: var(--edge); stroke-width: 1.4; fill: none; opacity: .8; }
.rel { stroke: var(--muted); stroke-width: 1.1; stroke-dasharray: 2 3; fill: none; }
.cyc { stroke: var(--cycle); stroke-width: 1.8; stroke-dasharray: 6 3; fill: none; }
.arrow { fill: var(--edge); } .arrow-c { fill: var(--cycle); }
.warn { font-size: 12px; fill: var(--cycle); font-weight: 600; }
.lg { font-size: 11px; fill: var(--muted); }
.focus a[data-id] > g, .focus path[data-to] { opacity: .15; transition: opacity .12s; }
.focus a.hl0 > g, .focus a.hl1 > g, .focus path.hl1 { opacity: 1; } .focus a.hl2 > g, .focus path.hl2 { opacity: .7; }
a.hl0 .box { stroke-width: 3.2; } a.hl1 .box { stroke-width: 2.6; }
path.hl1 { stroke: var(--fg); stroke-width: 2.8; opacity: 1; } path.hl2 { stroke-width: 2; }
.pinned a[data-id]:not(.hl0):not(.hl1):not(.hl2) > g, .pinned path[data-to]:not(.hl1):not(.hl2) { opacity: .06; }
a.ctx > g { opacity: .4; } path.ctx:not(.hl1):not(.hl2) { opacity: .25; }
.ctx-lg .box { stroke: var(--muted); opacity: .4; }
.grow { cursor: pointer; } .grow rect { fill: var(--chip); stroke: var(--muted); stroke-width: .8; }
.grow line { stroke: var(--fg); stroke-width: 1.3; } .grow circle { fill: var(--card); stroke: var(--fg); stroke-width: 1.3; }
.grow:hover rect { fill: var(--fg); } .grow:hover line, .grow:hover circle { stroke: var(--bg); }
.grow:hover circle { fill: var(--fg); }
.open { cursor: pointer; } .open rect { fill: var(--chip); stroke: var(--muted); stroke-width: .8; }
.open path { fill: none; stroke: var(--fg); stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
.open:hover rect { fill: var(--fg); } .open:hover path { stroke: var(--bg); }
"""
CHAR_W = 6.1        # rough width of one 10-11px character, to fit text without a layout engine
CHIP_CHAR_W = 5.5   # the same for the 10px chip text
CHIP_PAD = 6


def state_kind(node):
    """The state type that picks the icon and the outline: one of STATE_ORDER, "other" or "ext"."""
    if node.get("external"):
        return "ext"
    if not node.get("state"):
        return "unstarted"      # normalized data written before states were fetched
    return node["state"] if node["state"] in STATE_ORDER else "other"


def state_look(node):
    """(kind, colour, name): colour from Linear when present and well formed, else the type default."""
    kind = state_kind(node)
    if kind == "ext":
        return kind, None, None
    color = node.get("state_color")
    if not (isinstance(color, str) and HEX_RE.match(color)):
        color = FALLBACK_COLORS.get(kind, OTHER_COLOR)
    name = node.get("state_name") or FALLBACK_NAMES.get(kind) or node.get("state") or "Unknown state"
    return kind, color, name


def state_glyph(kind, color, cx, cy, r=6):
    """Linear's status icon: dashed circle, empty circle, half-filled, filled with a check or a cross."""
    c = "stroke:%s" % color
    f = "fill:%s" % color
    if kind == "backlog":
        return ('<circle cx="%.1f" cy="%.1f" r="%.1f" style="fill:none;%s;stroke-width:1.6;stroke-dasharray:2 1.7"/>'
                % (cx, cy, r, c))
    if kind == "started":
        return ('<circle cx="%.1f" cy="%.1f" r="%.1f" style="fill:none;%s;stroke-width:1.6"/>'
                '<path d="M%.1f %.1f A%.1f %.1f 0 0 1 %.1f %.1f Z" style="%s"/>'
                % (cx, cy, r, c, cx, cy - r + 2, r - 2, r - 2, cx, cy + r - 2, f))
    if kind in ("completed", "canceled"):
        mark = ("M%.1f %.1f l2.2 2.2 l4 -4.4" % (cx - 3.2, cy) if kind == "completed"
                else "M%.1f %.1f l5 5 M%.1f %.1f l-5 5" % (cx - 2.5, cy - 2.5, cx + 2.5, cy - 2.5))
        return ('<circle cx="%.1f" cy="%.1f" r="%.1f" style="%s"/>'
                '<path d="%s" style="fill:none;stroke:#ffffff;stroke-width:1.6;stroke-linecap:round"/>'
                % (cx, cy, r, f, mark))
    if kind == "triage":
        return ('<circle cx="%.1f" cy="%.1f" r="%.1f" style="fill:none;%s;stroke-width:1.6"/>'
                '<circle cx="%.1f" cy="%.1f" r="2.4" style="%s"/>' % (cx, cy, r, c, cx, cy, f))
    return '<circle cx="%.1f" cy="%.1f" r="%.1f" style="fill:none;%s;stroke-width:1.6"/>' % (cx, cy, r, c)


def card_labels(node):
    """(type, other labels as "group/name" or "name"); the type is shown once, as its own chip."""
    labels = norm_labels(node.get("labels"))
    kind = ticket_type(labels)
    rest = []
    for l in labels:
        if norm(l.get("group")) == TYPE_GROUP or (kind and not l.get("group") and norm(l["name"]) == norm(kind)):
            continue
        rest.append("%s/%s" % (l["group"], l["name"]) if l.get("group") else l["name"])
    return kind, rest


def card_tooltip(ident, n):
    kind, rest = card_labels(n)
    lines = ["%s: %s" % (ident, n["title"] or "(outside this project)")]
    facts = [("State", n.get("state_name") or n.get("state")), ("Type", kind),
             ("Priority", n.get("priority_name") if n.get("priority") else None),
             ("Assignee", n.get("assignee")), ("Milestone", n.get("milestone")), ("Parent", n.get("parent")),
             ("Labels", ", ".join(rest))]
    lines += ["%s: %s" % (k, v) for k, v in facts if v]
    text = issue_excerpt(n)
    if text:
        lines += ["", clip(text, 240)]
    return "\n".join(lines)


def fit_chips(names, width):
    """[(index or None, text, width)]: the chips that fit on one line, then a "+N" chip for the rest."""
    out, x = [], 0
    for i, name in enumerate(names):
        label = clip(name, 26)
        w = len(label) * CHIP_CHAR_W + 2 * CHIP_PAD
        more = len(names) - i - 1
        reserve = (len("+%d" % more) * CHIP_CHAR_W + 2 * CHIP_PAD + 4) if more else 0
        if x + w + reserve > width:
            more = "+%d" % (len(names) - i)
            out.append((None, more, len(more) * CHIP_CHAR_W + 2 * CHIP_PAD))
            break
        out.append((i, label, w))
        x += w + 4
    return out


def legend_items(graph, isolated, cards):
    """Every marker actually drawn: one entry per state (type, colour, name) present, then the rest."""
    states = {}
    for n in list(graph["nodes"].values()) + [dict(n, external=False) for n in isolated]:
        kind, color, name = state_look(n)
        if kind != "ext":
            states[(kind, color.lower(), name)] = None
    order = {k: i for i, k in enumerate(STATE_ORDER + ("other",))}
    items = [("state", (kind, color), name)
             for kind, color, name in sorted(states, key=lambda t: (order[t[0]], t[2]))]
    if any(n["external"] for n in graph["nodes"].values()):
        items.append(("ext", None, "outside the project (hatched)"))
    if graph["block"] - graph["back"]:
        items.append(("line", "edge", "A blocks B (arrow)"))
    if graph["related"]:
        items.append(("line", "rel", "related (dotted)"))
    if graph["back"]:
        items.append(("line", "cyc", "link closing a cycle"))
    if any(k for k, _ in cards):
        items.append(("chip", "tchip", "ticket type"))
    if any(r for _, r in cards):
        items.append(("chip", "chip", "label"))
    if graph["block"]:
        items.append(("line", "edge hl1", "on click: direct link"))
        items.append(("line", "edge hl2", "on click: further along the chain"))
    if any(n.get("context") for n in graph["nodes"].values()):
        items.append(("ctx", None, "linked to a filtered issue (dimmed)"))
    return items


PEEK_DELAY_MS = 200

# The hover preview: a panel drawn by a small inline script from data embedded at generation
# time (the SVG cannot call Linear when viewed). Viewers that block scripts keep <title>.
PEEK_CSS = """
.peek { font: 12px/1.45 "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif; color: var(--fg);
  background: var(--card); border: 1px solid var(--muted); border-left: 4px solid var(--muted); border-radius: 8px;
  padding: 10px 12px; box-shadow: 0 6px 24px #0004; box-sizing: border-box; width: 380px; }
.peek .pid { font: 500 11.5px "IBM Plex Mono", ui-monospace, Menlo, monospace; display: flex; align-items: center; gap: 6px; }
.peek .pid span { margin-left: auto; color: var(--muted); font-weight: 400; }
.peek .pttl { font-weight: 600; font-size: 13px; margin: 4px 0 2px; }
.peek .pmeta { color: var(--muted); font-size: 11px; }
.peek .pchips { margin: 6px 0 2px; display: flex; flex-wrap: wrap; gap: 4px; }
.peek .pchips b, .peek .pchips i { font-size: 10px; border-radius: 8px; padding: 1px 7px; background: var(--chip);
  border: 1px solid var(--muted); font-style: normal; font-weight: 400; }
.peek .pchips b { font-weight: 700; border-color: var(--fg); }
.peek .pdesc { margin-top: 6px; white-space: normal; overflow-wrap: anywhere; }
.peek .pnone { margin-top: 6px; color: var(--muted); font-style: italic; }
"""

PEEK_JS = """(function () {
  var data = JSON.parse(document.getElementById('peek-data').textContent);
  var svg = document.documentElement, NS = 'http://www.w3.org/2000/svg', XH = 'http://www.w3.org/1999/xhtml';
  var timer = null, fo = null;
  function el(tag, cls, text) { var e = document.createElementNS(XH, tag); if (cls) e.className = cls;
    if (text) e.textContent = text; return e; }
  function toSvg(x, y) { var p = svg.createSVGPoint(); p.x = x; p.y = y;
    return p.matrixTransform(svg.getScreenCTM().inverse()); }
  function hide() { clearTimeout(timer); if (fo) { fo.remove(); fo = null; shrink(); } }
  function show(d, ev) {
    hide();
    fo = document.createElementNS(NS, 'foreignObject');
    fo.setAttribute('width', 380); fo.setAttribute('height', 10); fo.setAttribute('pointer-events', 'none');
    var box = el('div', 'peek'); if (d.color) box.style.borderLeftColor = d.color;
    var head = el('div', 'pid');
    var g = document.createElementNS(NS, 'svg'); g.setAttribute('width', 14); g.setAttribute('height', 14);
    g.setAttribute('viewBox', '-7 -7 14 14'); g.innerHTML = d.glyph; head.appendChild(g);
    head.appendChild(document.createTextNode(d.id)); if (d.parent) head.appendChild(el('span', '', 'sub-issue of ' + d.parent));
    box.appendChild(head); box.appendChild(el('div', 'pttl', d.title));
    var meta = [d.state, d.assignee, d.milestone].filter(Boolean).join(' · ');
    if (meta) box.appendChild(el('div', 'pmeta', meta));
    if (d.type || d.labels.length) { var c = el('div', 'pchips');
      if (d.type) c.appendChild(el('b', '', d.type));
      d.labels.forEach(function (l) { c.appendChild(el('i', '', l)); }); box.appendChild(c); }
    box.appendChild(d.text ? el('div', 'pdesc', d.text) : el('div', 'pnone', 'No description.'));
    fo.appendChild(box); svg.appendChild(fo);
    var h = box.offsetHeight + 2; fo.setAttribute('height', h);
    var a = toSvg(0, 0), b = toSvg(window.innerWidth, window.innerHeight), p = toSvg(ev.clientX, ev.clientY);
    var right = Math.min(b.x, base[2]), bottom = Math.min(b.y, base[1]);
    var x = p.x + 16, y = p.y + 16;
    if (x + 380 > right) x = p.x - 396; if (y + h > bottom) y = bottom - h - 8;
    x = Math.max(a.x + 8, x); y = Math.max(a.y + 8, y);
    fo.setAttribute('x', x); fo.setAttribute('y', y);
    if (y + h + 8 > vb.height) grow(y + h + 8);   // a small graph: let the drawing grow under the panel
  }
  var vb = svg.viewBox.baseVal, base = [svg.getAttribute('height'), vb.height, vb.width], saved = null, pinned = null, cam = 0;
  function grow(hgt) { if (saved) return; svg.setAttribute('height', hgt); svg.setAttribute('viewBox', '0 0 ' + vb.width + ' ' + hgt); }
  function shrink() { if (!saved && svg.getAttribute('height') != base[0]) { svg.setAttribute('height', base[0]);
    svg.setAttribute('viewBox', '0 0 ' + vb.width + ' ' + base[1]); } }
  var cards = {}, links = Array.prototype.slice.call(document.querySelectorAll('path[data-to]'));
  Array.prototype.forEach.call(document.querySelectorAll('a[data-id]'), function (a) { cards[a.getAttribute('data-id')] = a; });
  var lit = [];
  function mark(e, cls) { e.classList.add(cls); lit.push([e, cls]); }
  function focus(id, d) {   // the card, what blocks it directly, and the rest of the chain upstream
    var one = {}, two = {}; d.blockers.forEach(function (b) { one[b] = 1; }); d.upstream.forEach(function (b) { two[b] = 1; });
    svg.classList.add('focus'); if (cards[id]) mark(cards[id], 'hl0');
    d.blockers.forEach(function (b) { if (cards[b]) mark(cards[b], 'hl1'); });
    d.upstream.forEach(function (b) { if (cards[b]) mark(cards[b], 'hl2'); });
    links.forEach(function (e) { if (!e.hasAttribute('data-blocks')) return;
      var f = e.getAttribute('data-from'), t = e.getAttribute('data-to');
      if (t === id && one[f]) mark(e, 'hl1'); else if ((one[t] || two[t]) && (one[f] || two[f])) mark(e, 'hl2'); });
  }
  function unfocus() { svg.classList.remove('focus'); lit.forEach(function (x) { x[0].classList.remove(x[1]); }); lit = []; }
  // Click on a card: pin its connections (what blocks it and what it blocks, along the whole chain), fade the
  // rest and move the viewBox so they all sit centred in the window, as one camera move. Click again, click the
  // background or press Escape to go back where the page was.
  var next = {};
  links.forEach(function (e) { if (!e.hasAttribute('data-blocks')) return;
    var f = e.getAttribute('data-from'); (next[f] = next[f] || []).push(e.getAttribute('data-to')); });
  function downstream(id) {
    var direct = (next[id] || []).filter(function (x) { return x !== id; }), seen = {}, todo = direct.slice(), rest = [];
    direct.forEach(function (x) { seen[x] = 1; });
    while (todo.length) { (next[todo.pop()] || []).forEach(function (x) {
      if (!seen[x] && x !== id) { seen[x] = 1; rest.push(x); todo.push(x); } }); }
    return {direct: direct, rest: rest};
  }
  function view() { var v = svg.viewBox.baseVal; return [v.x, v.y, v.width, v.height]; }
  function go(to, done) {
    clearTimeout(cam); var from = view(), t0 = null;   // timers, not requestAnimationFrame: that one stops in a hidden tab
    function step(t) {
      if (t0 === null) t0 = t; var k = Math.min(1, (t - t0) / 380);
      k = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
      svg.setAttribute('viewBox', from.map(function (a, i) { return a + (to[i] - a) * k; }).join(' '));
      if (k < 1) cam = setTimeout(function () { step(performance.now()); }, 16); else if (done) done();
    }
    step(performance.now());
  }
  function fit(ids) {   // the viewBox that centres these cards; never magnified past 1:1
    var x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9, pad = 48;
    ids.forEach(function (i) { var r = cards[i].querySelector('rect.box').getBBox();
      x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y); x1 = Math.max(x1, r.x + r.width); y1 = Math.max(y1, r.y + r.height); });
    var W = window.innerWidth || 1280, H = window.innerHeight || 800, w = Math.max(x1 - x0 + 2 * pad, W), h = w * H / W;   // 0 in a hidden pane
    if (h < y1 - y0 + 2 * pad) { h = y1 - y0 + 2 * pad; w = h * W / H; }
    return [(x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - h / 2, w, h];
  }
  function pin(id, d) {
    hide(); unfocus(); focus(id, d);
    var dn = downstream(id), ids = [id].concat(d.blockers, d.upstream, dn.direct, dn.rest), set = {};
    ids.forEach(function (i) { set[i] = 1; });
    dn.direct.forEach(function (b) { if (cards[b]) mark(cards[b], 'hl1'); });
    dn.rest.forEach(function (b) { if (cards[b]) mark(cards[b], 'hl2'); });
    links.forEach(function (e) { if (!e.hasAttribute('data-blocks') || e.classList.contains('hl1')) return;
      var f = e.getAttribute('data-from'), t = e.getAttribute('data-to');
      if (f === id && set[t]) mark(e, 'hl1'); else if (set[f] && set[t]) mark(e, 'hl2'); });
    if (!saved) { saved = {x: window.scrollX, y: window.scrollY, w: svg.getAttribute('width'), h: svg.getAttribute('height'),
        vb: svg.getAttribute('viewBox')};
      svg.setAttribute('width', window.innerWidth); svg.setAttribute('height', window.innerHeight);
      svg.setAttribute('viewBox', [saved.x, saved.y, window.innerWidth, window.innerHeight].join(' ')); }
    svg.classList.add('pinned'); pinned = id;
    go(fit(ids.filter(function (i) { return cards[i]; })));
  }
  function leave() {
    if (!pinned) return; pinned = null; unfocus(); svg.classList.remove('pinned');
    var s = saved; go([s.x, s.y, window.innerWidth, window.innerHeight], function () {
      svg.setAttribute('width', s.w); svg.setAttribute('height', s.h); svg.setAttribute('viewBox', s.vb);
      window.scrollTo(s.x, s.y); saved = null; });
  }
  svg.addEventListener('click', function (ev) { if (pinned && !(ev.target.closest && ev.target.closest('a[data-id]'))) leave(); });
  document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') leave(); });
  // The graph glyph asks the page around (the serve page's iframe) to unroll this card's neighbours.
  Array.prototype.forEach.call(document.querySelectorAll('.grow'), function (g) {
    g.addEventListener('click', function (ev) { ev.preventDefault(); ev.stopPropagation();
      if (window.parent !== window) window.parent.postMessage({linearExpand: g.getAttribute('data-expand')}, location.origin); });
  });
  var want = /[#&]focus=([^&]+)/.exec(location.hash), card = want && cards[decodeURIComponent(want[1])];
  if (card) setTimeout(function () { card.scrollIntoView({block: 'center', inline: 'center'}); }, 0);
  Array.prototype.forEach.call(document.querySelectorAll('.open'), function (g) {
    g.addEventListener('click', function (ev) { ev.preventDefault(); ev.stopPropagation();
      window.open(g.getAttribute('data-href'), '_blank', 'noopener'); });
  });
  Array.prototype.forEach.call(document.querySelectorAll('a[data-id]'), function (a) {
    var d = data[a.getAttribute('data-id')]; if (!d) return;
    var t = a.querySelector('title'); if (t) t.remove();   // the panel replaces the native tooltip
    var last = null;
    a.addEventListener('mouseenter', function (ev) { last = ev; clearTimeout(timer);   // hover previews, only a click lights
      timer = setTimeout(function () { show(d, last); }, %d); });
    a.addEventListener('mousemove', function (ev) { last = ev; });
    a.addEventListener('mouseleave', function () { hide(); });
    a.addEventListener('click', function (ev) {
      if (ev.metaKey || ev.ctrlKey || ev.shiftKey) return;                 // a modified click still opens the issue
      if (pinned === d.id) { ev.preventDefault(); leave(); return; }
      if (!d.blockers.length && !(next[d.id] || []).length) return;        // nothing connected: follow the link as before
      ev.preventDefault(); pin(d.id, d);
    });
  });
})();""" % PEEK_DELAY_MS


NO_CHAIN = {"blockers": [], "upstream": []}


def upstream_chains(graph):
    """For every drawn issue: its direct blockers, and the blockers further up the chain.

    Breadth-first over "blocks" links, back edges included, with a visited set, so a cycle ends
    instead of looping; the issue itself is never its own upstream.
    """
    preds = defaultdict(set)
    for a, b in graph["block"]:
        preds[b].add(a)
    out = {}
    for ident in graph["nodes"]:
        direct = preds[ident] - {ident}
        seen, todo = set(direct), list(direct)
        while todo:
            for p in preds[todo.pop()]:
                if p not in seen and p != ident:
                    seen.add(p)
                    todo.append(p)
        out[ident] = {"blockers": sorted(direct, key=sort_key), "upstream": sorted(seen - direct, key=sort_key)}
    return out


def peek_entry(ident, n):
    kind, rest = card_labels(n)
    skind, color, name = state_look(n)
    return {"id": ident, "title": n.get("title") or "(outside this project)",
            "state": name if skind != "ext" else "outside this project", "color": color,
            "glyph": state_glyph(skind, color or "#95a2b3", 0, 0),
            "assignee": n.get("assignee"), "milestone": n.get("milestone"), "parent": n.get("parent"),
            "type": kind, "labels": rest, "text": issue_excerpt(n)}


def peek_script(peek):
    """The preview data as JSON with <, > and & escaped, so it can never close the CDATA section."""
    blob = json.dumps(peek, ensure_ascii=False, sort_keys=True)
    blob = blob.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return ('<script type="application/json" id="peek-data"><![CDATA[%s]]></script>'
            '<script><![CDATA[%s]]></script>' % (blob, PEEK_JS))


def issue_state_name(issue):
    """The status name Linear displays for a project issue ("In Review"), the value the status filter matches."""
    return state_look(dict(issue, external=False))[2]


def state_facets(issues):
    """The statuses present, in Linear's workflow order (triage .. canceled), with their colour and count."""
    seen = {}
    for i in issues:
        kind, color, name = state_look(dict(i, external=False))
        e = seen.setdefault(name, {"name": name, "kind": kind, "color": color, "count": 0})
        e["count"] += 1
    rank = {k: n for n, k in enumerate(STATE_ORDER)}
    return sorted(seen.values(), key=lambda e: (rank.get(e["kind"], len(STATE_ORDER)), e["name"].lower()))


def filter_data(data, milestones, labels, neighbors=False, priorities=None, states=None, expand=()):
    """The view = a base (the issues matching every filter) plus the issues unrolled around it.

    Seeds are the issues in one of `milestones` ("" means none), carrying one of `labels`, with one of
    `priorities` and one of the status names `states`; None means no filter on that field. With
    `neighbors`, the issues one blocking link away from a seed are drawn too, and each id in `expand`
    (a card unrolled by hand) adds its own neighbours. Every issue drawn that is not a seed is a copy
    flagged `context` (drawn dimmed); the input dicts are never touched, the server caches them.
    Links kept are those touching a seed or an expanded issue; links to issues not drawn become
    external links, which the renderer drops or shows. `expandable` counts, for each drawn issue, its
    blocking neighbours in the project that are not drawn yet.
    """
    seeds = set()
    for i in data["issues"]:
        if milestones is not None and (i.get("milestone") or "") not in milestones:
            continue
        if labels is not None and not ({l["name"] for l in i.get("labels") or []} & labels):
            continue
        if priorities is not None and (i.get("priority") or 0) not in priorities:
            continue
        if states is not None and issue_state_name(i) not in states:
            continue
        seeds.add(i["identifier"])
    internal = {i["identifier"] for i in data["issues"]}
    near = defaultdict(set)
    for r in data["relations"]:
        if r["type"] in ("blocks", "blocked_by") and r["from"] != r["to"]:
            near[r["from"]].add(r["to"])
            near[r["to"]].add(r["from"])
    expanded = {e for e in expand if e in internal}
    hubs = seeds | expanded
    kept = set(hubs)
    for h in (hubs if neighbors else expanded):
        kept |= near[h] & internal
    out = dict(data, issues=[i if i["identifier"] in seeds else dict(i, context=True)
                             for i in data["issues"] if i["identifier"] in kept])
    out["external"] = dict(data.get("external", {}))
    out["external_labels"] = dict(data.get("external_labels", {}))
    for i in data["issues"]:
        if i["identifier"] not in kept:
            out["external"][i["identifier"]] = i["title"]
            out["external_labels"][i["identifier"]] = i.get("labels") or []
    out["relations"] = [r for r in data["relations"] if r["from"] in hubs or r["to"] in hubs]
    out["expandable"] = {k: len((near[k] & internal) - kept) for k in kept if (near[k] & internal) - kept}
    return out


def render_svg(data, graph, workspace, hide_isolated, expandable=False):
    nodes, layers = graph["nodes"], graph["order"]
    isolated_ids = [] if hide_isolated else graph["isolated"]
    internal = {i["identifier"]: i for i in data["issues"]}
    isolated = [internal[i] for i in isolated_ids]
    cards = [card_labels(n) for n in nodes.values()]

    banded = bool(graph.get("bands"))
    if banded:
        shown = [dict(b, iso=[internal[i] for i in b["isolated"]] if not hide_isolated else []) for b in graph["bands"]]
        shown = [b for b in shown if b["cols"] or b["iso"]]
    else:
        shown = [{"name": None, "cols": layers, "iso": isolated}]
    bx = MARGIN
    for b in shown:                       # a band is as wide as its columns (one column at least when banded)
        n = max(len(b["cols"]), 1) if banded else len(b["cols"])
        b["x"], b["w"] = bx, n * BOX_W + max(0, n - 1) * GAP_X
        bx += b["w"] + GAP_X
    graph_w = (bx - GAP_X - MARGIN) if shown and shown[0]["w"] else 0
    width = max(MARGIN * 2 + graph_w, 640)

    legend = legend_items(graph, isolated, cards)
    lg_pos, lx, ly = [], MARGIN, 70
    for item in legend:
        w_item = 34 + len(item[2]) * CHAR_W + 18
        if lx + w_item > width - MARGIN and lx > MARGIN:
            lx, ly = MARGIN, ly + 20
        lg_pos.append((item, lx, ly))
        lx += w_item
    top = (ly + 26) if legend else 62
    head_y = top
    if banded:
        top += 24                         # room for the milestone headers

    tallest = max((len(l) for l in layers), default=0)
    graph_h = tallest * BOX_H + max(0, tallest - 1) * GAP_Y
    pos = {}
    for b in shown:
        for li, col in enumerate(b["cols"]):
            col_h = len(col) * BOX_H + max(0, len(col) - 1) * GAP_Y
            y0 = (graph_h - col_h) / 2
            for ri, ident in enumerate(col):
                pos[ident] = (b["x"] + li * (BOX_W + GAP_X), top + y0 + ri * (BOX_H + GAP_Y))

    strip_top = top + graph_h + 40
    for b in shown:                       # chips wrap inside their band (the whole width when flat)
        b["per_row"] = max(1, int((b["w"] if banded else width - 2 * MARGIN) // (CHIP_W + 8)))
        b["rows"] = (len(b["iso"]) + b["per_row"] - 1) // b["per_row"]
    strip_rows = max((b["rows"] for b in shown), default=0)
    strip_h = (30 + strip_rows * (CHIP_H + 8)) if strip_rows else 0
    height = strip_top + strip_h + 60

    out = []
    w = out.append
    w('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
      'width="%d" height="%d" viewBox="0 0 %d %d" role="img" aria-label=%s>'
      % (width, height, width, height, quoteattr("Dependency graph of " + data["project"]["name"])))
    w("<title>%s</title>" % escape("Dependencies: " + data["project"]["name"]))
    w("<style>%s</style>" % (STYLE + PEEK_CSS))
    w('<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">'
      '<path class="arrow" d="M0 0 L10 5 L0 10 z"/></marker>'
      '<marker id="ac" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">'
      '<path class="arrow-c" d="M0 0 L10 5 L0 10 z"/></marker>'
      '<pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
      '<rect width="6" height="6" style="fill:var(--card)"/><rect width="2.2" height="6" style="fill:var(--hatch)"/>'
      '</pattern>%s</defs>' % "".join(
          '<linearGradient id="pr%d" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="%s" stop-opacity=".42"/>'
          '<stop offset="1" stop-color="%s" stop-opacity="0"/></linearGradient>' % (p, c, c)
          for p, c in sorted(PRIORITY_COLORS.items())))
    w('<rect class="bg" width="100%" height="100%"/>')
    w('<text class="h" x="%d" y="28">%s</text>' % (MARGIN, escape(data["project"]["name"])))
    n_edges = len(graph["block"])
    w('<text class="sub" x="%d" y="46">%d issues in dependency chains, %d blocking links; arrow = blocks, left to right</text>'
      % (MARGIN, len(nodes), n_edges))

    w('<g class="legend">')
    for (kind, cls, text), x, y in lg_pos:
        if kind == "state":
            w(state_glyph(cls[0], cls[1], x + 13, y - 4))
        elif kind == "ext":
            w('<g class="ext"><rect class="box" x="%d" y="%d" width="26" height="14" rx="4"/></g>' % (x, y - 11))
        elif kind == "ctx":
            w('<g class="ctx-lg"><rect class="box" x="%d" y="%d" width="26" height="14" rx="4"/></g>' % (x, y - 11))
        elif kind == "line":
            marker = ' marker-end="url(#ac)"' if cls == "cyc" else (' marker-end="url(#ar)"' if "edge" in cls else "")
            w('<path class="%s" d="M%d %d L%d %d"%s/>' % (cls, x, y - 4, x + 26, y - 4, marker))
        else:
            w('<g class="%s"><rect x="%d" y="%d" width="26" height="14" rx="7"/></g>' % (cls, x, y - 11))
        w('<text class="lg" x="%d" y="%d">%s</text>' % (x + 34, y, escape(text)))
    w("</g>")

    if banded:
        for i, b in enumerate(shown):
            w('<text class="ms-h" x="%.1f" y="%.1f">%s</text>'
              % (b["x"], head_y + 10, escape(clip(b["name"] or "No milestone", int(b["w"] / CHAR_W)))))
            if i:
                sx = b["x"] - GAP_X / 2
                w('<path class="ms-sep" d="M%.1f %.1f L%.1f %.1f"/>'
                  % (sx, head_y - 6, sx, (strip_top + strip_h - 8) if strip_h else (top + graph_h + 12)))

    def edge_path(a, b):
        (x1, y1), (x2, y2) = pos[a], pos[b]
        if x2 > x1:
            sx, sy, ex, ey = x1 + BOX_W, y1 + BOX_H / 2, x2, y2 + BOX_H / 2
        elif x2 < x1:                       # back edge pointing left
            sx, sy, ex, ey = x1, y1 + BOX_H / 2, x2 + BOX_W, y2 + BOX_H / 2
        else:                               # same layer (cycle remnant)
            sx, sy, ex, ey = x1 + BOX_W, y1 + BOX_H / 2, x2 + BOX_W, y2 + BOX_H / 2
            off = 60
            return "M%.1f %.1f C %.1f %.1f, %.1f %.1f, %.1f %.1f" % (sx, sy, sx + off, sy, ex + off, ey, ex, ey)
        dx = max(30, abs(ex - sx) / 2)
        sign = 1 if ex >= sx else -1
        return "M%.1f %.1f C %.1f %.1f, %.1f %.1f, %.1f %.1f" % (sx, sy, sx + sign * dx, sy, ex - sign * dx, ey, ex, ey)

    dim = {k for k, n in nodes.items() if n.get("context")}

    def ctx(a, b):
        return " ctx" if a in dim or b in dim else ""

    for a, b in sorted(graph["related"]):
        if a in pos and b in pos:
            w('<path class="rel%s" d="%s" data-from=%s data-to=%s><title>related</title></path>'
              % (ctx(a, b), edge_path(a, b), quoteattr(a), quoteattr(b)))
    for a, b in sorted(graph["block"] - graph["back"]):
        w('<path class="edge%s" d="%s" marker-end="url(#ar)" data-from=%s data-to=%s data-blocks="1">'
          '<title>%s blocks %s</title></path>' % (ctx(a, b), edge_path(a, b), quoteattr(a), quoteattr(b), a, b))
    for a, b in sorted(graph["back"]):
        w('<path class="cyc%s" d="%s" marker-end="url(#ac)" data-from=%s data-to=%s data-blocks="1">'
          '<title>cycle: %s blocks %s</title></path>' % (ctx(a, b), edge_path(a, b), quoteattr(a), quoteattr(b), a, b))

    peek = {}
    chains = upstream_chains(graph)

    def box(ident, x, y):
        n = nodes[ident]
        url = issue_url(workspace, ident)
        kind, rest = card_labels(n)
        skind, color, _ = state_look(n)
        peek[ident] = dict(peek_entry(ident, n), **chains.get(ident, NO_CHAIN))
        hidden = (data.get("expandable") or {}).get(ident, 0) if expandable else 0
        w('<a href=%s xlink:href=%s target="_blank" rel="noopener" data-id=%s%s><g class="%s">'
          % (quoteattr(url), quoteattr(url), quoteattr(ident), ' class="ctx"' if ident in dim else "", skind))
        w('<title>%s</title>' % escape(card_tooltip(ident, n)))
        stroke = ' style="stroke:%s"' % color if color else ""
        w('<rect class="box" x="%.1f" y="%.1f" width="%d" height="%d" rx="8"%s/>' % (x, y, BOX_W, BOX_H, stroke))
        if n.get("priority") in PRIORITY_COLORS and not n.get("external"):
            w('<rect x="%.1f" y="%.1f" width="%d" height="%d" rx="8" fill="url(#pr%d)" pointer-events="none"/>'
              % (x, y, BOX_W, BOX_H, n["priority"]))
        if color:
            w('<rect x="%.1f" y="%.1f" width="4" height="%d" rx="2" style="fill:%s"/>'
              % (x + 1.5, y + 8, BOX_H - 16, color))
            w(state_glyph(skind, color, x + 18, y + 14))
        w('<text class="id" x="%.1f" y="%.1f">%s</text>' % (x + (30 if color else 12), y + 18, escape(ident)))
        if n.get("parent"):
            w('<text class="tag" x="%.1f" y="%.1f" text-anchor="end">↳ %s</text>'
              % (x + BOX_W - (58 if hidden else 34), y + 18, escape(n["parent"])))
        w('<text class="ttl" x="%.1f" y="%.1f">%s</text>'
          % (x + 12, y + 36, escape(clip(n["title"], TITLE_CHARS) if n["title"] else "outside this project")))
        meta = " · ".join(v for v in (n.get("state_name"), n.get("assignee"), n.get("milestone")) if v)
        if meta:
            w('<text class="meta" x="%.1f" y="%.1f">%s</text>'
              % (x + 12, y + 53, escape(clip(meta, int((BOX_W - 24) / CHAR_W)))))
        chips = ([("xchip", "external")] if n.get("external") else []) + \
            ([("tchip", kind)] if kind else []) + [("chip", r) for r in rest]
        cx = x + 10
        fitted = fit_chips([c[1] for c in chips], BOX_W - 20)
        for i, label, cw in fitted:
            cls = chips[i][0] if i is not None else "chip"
            w('<g class="%s"><rect x="%.1f" y="%.1f" width="%.1f" height="16" rx="8"/>'
              '<text x="%.1f" y="%.1f">%s</text></g>' % (cls, cx, y + 62, cw, cx + CHIP_PAD, y + 74, escape(label)))
            cx += cw + 4
        # The click on the card focuses its connections (see PEEK_JS); this chip is how to open the issue.
        w('<g class="open" data-href=%s><title>Open in Linear</title><rect x="%.1f" y="%.1f" width="20" height="20" rx="5"/>'
          '<path d="M%.1f %.1f L%.1f %.1f M%.1f %.1f H%.1f V%.1f"/></g>'
          % (quoteattr(url), x + BOX_W - 28, y + 6, x + BOX_W - 22, y + 20, x + BOX_W - 14, y + 12,
             x + BOX_W - 20, y + 12, x + BOX_W - 14, y + 18))
        if hidden:   # a small graph glyph: unroll the neighbours not drawn yet (the serve page redraws)
            gx, gy = x + BOX_W - 52, y + 6
            w('<g class="grow" data-expand=%s><title>Show %d linked issue(s) not drawn yet</title>'
              '<rect x="%.1f" y="%.1f" width="20" height="20" rx="5"/>'
              '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"/>'
              '<circle cx="%.1f" cy="%.1f" r="2.6"/><circle cx="%.1f" cy="%.1f" r="2.3"/><circle cx="%.1f" cy="%.1f" r="2.3"/></g>'
              % (quoteattr(ident), hidden, gx, gy, gx + 6, gy + 10, gx + 14, gy + 5, gx + 6, gy + 10, gx + 14, gy + 15,
                 gx + 6, gy + 10, gx + 14, gy + 5, gx + 14, gy + 15))
        w("</g></a>")

    for ident, (x, y) in sorted(pos.items(), key=lambda kv: sort_key(kv[0])):
        box(ident, x, y)

    if graph["back"]:
        w('<text class="warn" x="%d" y="%d">Cycle detected: %d blocking link(s) drawn dashed in red close a loop.</text>'
          % (MARGIN, int(strip_top - 14), len(graph["back"])))

    for band in shown:
        if not band["iso"]:
            continue
        w('<text class="sub" x="%d" y="%d">No dependency (%d issues)</text>' % (band["x"], strip_top + 4, len(band["iso"])))
        for i, issue in enumerate(band["iso"]):
            ident = issue["identifier"]
            r, c = divmod(i, band["per_row"])
            x = band["x"] + c * (CHIP_W + 8)
            y = strip_top + 16 + r * (CHIP_H + 8)
            url = issue_url(workspace, ident)
            n = dict(issue, external=False)
            skind, color, _ = state_look(n)
            peek[ident] = dict(peek_entry(ident, n), **chains.get(ident, NO_CHAIN))
            w('<a href=%s xlink:href=%s target="_blank" rel="noopener" data-id=%s><g class="%s"><title>%s</title>'
              '<rect class="box" x="%d" y="%d" width="%d" height="%d" rx="6" style="stroke:%s"/>%s'
              '<text class="id" x="%d" y="%d">%s</text></g></a>'
              % (quoteattr(url), quoteattr(url), quoteattr(ident), skind, escape(card_tooltip(ident, n)),
                 x, y, CHIP_W, CHIP_H, color, state_glyph(skind, color, x + 13, y + 12, 5),
                 x + 24, y + 16, escape(ident)))

    notes = []
    if graph["dropped"]:
        notes.append("%d link(s) to issues outside this project not shown (use --external show)" % graph["dropped"])
    if hide_isolated and graph["isolated"]:
        notes.append("%d issue(s) without dependency hidden" % len(graph["isolated"]))
    if notes:
        w('<text class="sub" x="%d" y="%d">%s</text>' % (MARGIN, height - 24, escape("; ".join(notes))))
    w(peek_script(peek))
    w("</svg>")
    return "\n".join(out) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["check"]:
        return check_main(argv[1:])
    if argv[:1] == ["verify"]:
        return verify_main(argv[1:])
    if argv[:1] == ["serve"]:
        # `python -I` drops the script's directory from sys.path; the sibling module needs it back.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import linear_serve  # imported late: it imports this module back
        return linear_serve.serve_main(argv[1:])
    ap = argparse.ArgumentParser(
        description="Render a Linear project's issue dependencies as a clickable SVG (and JSON with --json-out).",
        epilog='Then: linear_deps.py check deps.json --type Proof --blocked-by "Technical task,Feature" '
               "lists the issues of one type not blocked by any issue of the accepted types.")
    ap.add_argument("project_url", help="https://linear.app/<workspace>/project/<name>-<slugId>")
    ap.add_argument("-o", "--output", default="deps.svg", help="SVG file to write (default: deps.svg)")
    ap.add_argument("--json-out", metavar="FILE",
                    help="also write the graph as JSON for agents (nodes, edges, cycles); see `check`")
    ap.add_argument("--from-json", metavar="FILE", help="read normalized data from FILE instead of calling the API")
    ap.add_argument("--include-related", action="store_true", help="also draw 'related' links (dotted)")
    ap.add_argument("--external", choices=("drop", "show"), default="drop",
                    help="links to issues outside the project: drop (default, counted) or show as dashed boxes")
    ap.add_argument("--hide-isolated", action="store_true", help="hide issues that have no dependency")
    ap.add_argument("--no-milestones", action="store_true",
                    help="flat layout: do not group issues in one band per project milestone")
    ap.add_argument("--no-descriptions", action="store_true",
                    help="do not fetch or embed description excerpts (hover preview, JSON); for SVGs that get shared")
    ap.add_argument("--state", action="append", metavar="NAME",
                    help='draw only the issues in this status ("In Progress"; repeatable), plus their direct '
                         "neighbours dimmed; the --json-out export stays the whole project")
    ap.add_argument("--no-neighbors", action="store_true",
                    help="with --state: do not draw the linked issues outside the filter")
    ap.add_argument("--api-url", default=API_URL, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    workspace, slug = parse_project_url(args.project_url)
    data = (load_json(args.from_json) if args.from_json
            else fetch_live(slug, args.api_url, descriptions=not args.no_descriptions, workspace=workspace))
    if args.no_descriptions:
        drop_descriptions(data)
    shown = filter_data(data, None, None, not args.no_neighbors, states=set(args.state)) if args.state else data
    graph = build_graph(shown, args.include_related, args.external, bands=not args.no_milestones)
    svg = render_svg(shown, graph, workspace, args.hide_isolated)
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(svg)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(build_export(data, args.project_url.strip(), workspace), fh, indent=1, ensure_ascii=False)
            fh.write("\n")

    print("%s: %d issues, %d in chains, %d blocking links, %d without dependency, wrote %s"
          % (data["project"]["name"], len(shown["issues"]), len(graph["nodes"]), len(graph["block"]),
             len(graph["isolated"]), args.output))
    if graph["dropped"]:
        print("note: %d link(s) to issues outside the project dropped (use --external show)" % graph["dropped"])
    if graph["back"]:
        print("warning: cycle detected; back edges: " + ", ".join("%s->%s" % e for e in sorted(graph["back"])),
              file=sys.stderr)
    if args.json_out:
        print("wrote " + args.json_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
