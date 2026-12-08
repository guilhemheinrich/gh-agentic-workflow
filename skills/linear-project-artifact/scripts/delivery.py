"""delivery — where each ticket's work has landed, and the project's activity curve (stdlib only).

Two deterministic facts the page shows next to Linear's own state, never left to a judgment:

* delivery   Linear attaches the Bitbucket pull requests of a ticket. For each one, Bitbucket
             says whether it is merged and with which commit; `merge-base/<commit>..<branch>`
             answers whether that commit is contained in the staging / production branch
             (the merge base of a commit and a branch is the commit itself when it is an ancestor).
* activity   cumulative scope / started / done per day, rebuilt from the issues' own timestamps
             (Linear's project graph is not exposed as an image or a stable API).

What "delivered" means is a DELIVERY MODEL, declared by the project, never guessed:

    {"format": "delivery-model/1",
     "code_types": ["Technical task", "Feature", "Bug"],      # ticket types that produce code
     "untyped": "code",                                       # a ticket with no type: "code" | "other"
     "stages": [                                              # ascending, 1 to 4
       {"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
       {"id": "prod",    "label": "En prod",    "branches": ["main"], "tag": "v*"}]}

A stage is reached when the PR's merge commit is contained in ANY of its `branches` and, when a
`tag` glob is given, in the latest tag matching it (tags are assumed to move forward on one
branch, so the latest tag is the only one to test). A project with a single branch declares a
single stage; nothing else is shown. Stage ids are free names (develop, staging, prod, published...), 1 to 4 of them. Around the stages, three fixed levels: no PR, PR open (code
not merged yet) and merged outside every stage branch (a feature or release branch).

A ticket's level is the LOWEST level over its live pull requests (conservative: a ticket with
two PRs is in production only when both are), with `partial` set when they differ.
"""
import base64
import datetime
import fnmatch
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MODEL_FORMAT = "delivery-model/1"
BASE_LEVELS = ("none", "open", "merged")                  # below every stage, lowest first
BASE_LABELS = {"none": "Sans PR", "open": "PR ouverte (code pas mergé)", "merged": "Mergé hors branches de déploiement"}
CODE_TYPES = ("Technical task", "Feature", "Bug", "Improvement")   # a Question or a Proof never merges code
MAX_STAGES = 4
STAGE_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,23}$")


def default_model():
    """One deployment branch: the only question is "is it merged into main"."""
    return {"format": MODEL_FORMAT, "code_types": list(CODE_TYPES), "untyped": "code",
            "stages": [{"id": "main", "label": "Mergé dans main", "branches": ["main"]}]}


def normalize_model(raw):
    """A complete, valid delivery model from a possibly partial one; ValueError lists every problem."""
    if raw is None:
        return default_model()
    if not isinstance(raw, dict):
        raise ValueError("the delivery model must be a JSON object")
    errors, base = [], default_model()
    code_types = raw.get("code_types", base["code_types"])
    if not (isinstance(code_types, list) and all(isinstance(t, str) and t for t in code_types)):
        errors.append("code_types must be a list of ticket type names")
    untyped = raw.get("untyped", base["untyped"])
    if untyped not in ("code", "other"):
        errors.append('untyped must be "code" or "other"')
    stages = raw.get("stages", base["stages"])
    if not isinstance(stages, list) or not 1 <= len(stages) <= MAX_STAGES:
        errors.append("stages must be a list of 1 to %d stages, lowest first" % MAX_STAGES)
        stages = []
    seen, clean = set(), []
    for i, st in enumerate(stages):
        where = "stages[%d]" % i
        if not isinstance(st, dict):
            errors.append("%s must be an object" % where)
            continue
        sid, label, branches, tag = st.get("id"), st.get("label"), st.get("branches"), st.get("tag")
        if not (isinstance(sid, str) and STAGE_ID_RE.match(sid)) or sid in BASE_LEVELS or sid in seen:
            errors.append("%s.id must be unique, lowercase [a-z0-9_-] and not none/open/merged" % where)
        seen.add(sid)
        if not (isinstance(label, str) and label.strip()):
            errors.append("%s.label is empty" % where)
        if not (isinstance(branches, list) and branches and all(isinstance(b, str) and b for b in branches)):
            errors.append("%s.branches must be a non-empty list of branch names" % where)
        if tag is not None and not (isinstance(tag, str) and tag):
            errors.append("%s.tag must be a tag glob such as v*" % where)
        clean.append({k: v for k, v in (("id", sid), ("label", label), ("branches", branches), ("tag", tag)) if v is not None})
    if errors:
        raise ValueError("\n".join(errors))
    return {"format": MODEL_FORMAT, "code_types": code_types, "untyped": untyped, "stages": clean}


def levels_of(model):
    return BASE_LEVELS + tuple(s["id"] for s in model["stages"])


def labels_of(model):
    return dict(BASE_LABELS, **{s["id"]: s["label"] for s in model["stages"]})


BITBUCKET_API = "https://api.bitbucket.org/2.0"
DEFAULT_CREDS = Path.home() / ".config" / "modelo-workspace" / "bitbucket"
PR_RE = re.compile(r"^https?://bitbucket\.org/([^/]+)/([^/]+)/pull-requests/(\d+)")

QUERY_EXTRAS = """
query($id: String!, $after: String) {
  project(id: $id) {
    issues(first: 50, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        identifier createdAt startedAt completedAt canceledAt
        attachments(first: 25) { nodes { url } }
      }
    }
  }
}"""


def parse_pr_url(url):
    m = PR_RE.match(url or "")
    return (m.group(1), m.group(2), int(m.group(3))) if m else None


def load_credentials(path=None):
    """(email, token) from BB_EMAIL / BB_TOKEN, else from a KEY=VALUE file; None when absent."""
    email, token = os.environ.get("BB_EMAIL"), os.environ.get("BB_TOKEN")
    if not (email and token):
        p = Path(path) if path else DEFAULT_CREDS
        if p.is_file():
            for line in p.read_text(encoding="utf-8").splitlines():
                k, _, v = line.strip().partition("=")
                if k.replace("export ", "").strip() == "BB_EMAIL":
                    email = v.strip().strip("'\"")
                if k.replace("export ", "").strip() == "BB_TOKEN":
                    token = v.strip().strip("'\"")
    return (email, token) if email and token else None


class Bitbucket:
    """Read-only client with a cache; `get` returns the JSON, or None for a 404."""

    def __init__(self, email, token, api=BITBUCKET_API):
        self.auth = "Basic " + base64.b64encode(("%s:%s" % (email, token)).encode()).decode()
        self.api, self.cache = api, {}

    def get(self, path):
        if path in self.cache:
            return self.cache[path]
        req = urllib.request.Request(self.api + path, headers={"Authorization": self.auth})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                data = None
            else:
                raise SystemExit("error: Bitbucket answered HTTP %d for %s" % (exc.code, path.split("?")[0]))
        except urllib.error.URLError as exc:
            raise SystemExit("error: cannot reach Bitbucket: %s" % exc.reason)
        self.cache[path] = data
        return data

    def pull_request(self, ws, repo, number):
        return self.get("/repositories/%s/%s/pullrequests/%d?fields=state,draft,destination.branch.name,merge_commit.hash"
                        % (ws, repo, number))

    def latest_tag(self, ws, repo, pattern):
        """Commit hash of the most recent tag whose name matches the glob `pattern`, or None."""
        data = self.get("/repositories/%s/%s/refs/tags?sort=-target.date&pagelen=100&fields=values.name,values.target.hash"
                        % (ws, repo))
        for tag in (data or {}).get("values", []):
            if fnmatch.fnmatchcase(tag.get("name", ""), pattern):
                return (tag.get("target") or {}).get("hash")
        return None

    def contains(self, ws, repo, commit, branch):
        """True when `commit` is an ancestor of (or is) the tip of `branch` (or a commit hash)."""
        base = self.get("/repositories/%s/%s/merge-base/%s..%s?fields=hash"
                        % (ws, repo, commit, urllib.parse.quote(branch, safe="")))
        return bool(base) and base["hash"].startswith(commit[:12])


def stage_reached(client, ws, repo, commit, stage):
    if not any(client.contains(ws, repo, commit, b) for b in stage["branches"]):
        return False
    if not stage.get("tag"):
        return True
    tagged = client.latest_tag(ws, repo, stage["tag"])
    return bool(tagged) and client.contains(ws, repo, commit, tagged)


def pr_level(pr, client, model):
    """The level of one pull request, with what was measured."""
    ws, repo, number = pr
    info = client.pull_request(ws, repo, number)
    entry = {"repo": "%s/%s" % (ws, repo), "id": number, "url": "https://bitbucket.org/%s/%s/pull-requests/%d" % (ws, repo, number)}
    if info is None:
        return dict(entry, state="UNKNOWN", level=None, note="pull request not readable")
    state = info.get("state")
    entry.update(state=state, dest=((info.get("destination") or {}).get("branch") or {}).get("name"))
    if state in ("DECLINED", "SUPERSEDED"):
        return dict(entry, level=None)           # abandoned work says nothing about delivery
    if state == "OPEN":
        return dict(entry, level="open")
    commit = (info.get("merge_commit") or {}).get("hash")
    if not commit:
        return dict(entry, level="merged", note="merged without a merge commit; branches not checked")
    level = "merged"
    for stage in model["stages"]:                # ascending: the highest hit wins
        if stage_reached(client, ws, repo, commit, stage):
            level = stage["id"]
    return dict(entry, level=level, commit=commit[:12])


def ticket_delivery(urls, client, model):
    prs = [p for p in (parse_pr_url(u) for u in urls) if p]
    seen, found = set(), []
    for p in prs:
        if p not in seen:
            seen.add(p)
            found.append(pr_level(p, client, model))
    live = [e["level"] for e in found if e.get("level")]
    if not live:
        return {"level": "none", "partial": False, "prs": found}
    order = levels_of(model)
    ranks = [order.index(l) for l in live]
    return {"level": order[min(ranks)], "partial": min(ranks) != max(ranks), "prs": found}


def resolve(attachments, client, model):
    """{identifier: delivery} for {identifier: [attachment urls]}."""
    return {i: ticket_delivery(urls, client, model) for i, urls in sorted(attachments.items())}


def fetch_extras(linear_deps, workspace, slug):
    """Per issue of the project: its attachment urls and its lifecycle timestamps (one paged read)."""
    key = linear_deps.api_key(workspace)
    api = linear_deps.API_URL
    nodes = linear_deps.gql(api, key, linear_deps.QUERY_PROJECT_BY_FILTER, {"slug": slug})["projects"]["nodes"]
    project = nodes[0] if nodes else linear_deps.gql(api, key, linear_deps.QUERY_PROJECT_BY_ID, {"id": slug}).get("project")
    if project is None:
        raise SystemExit(linear_deps.not_found_message(api, key, workspace, slug))
    out, after = {}, None
    while True:
        page = linear_deps.gql(api, key, QUERY_EXTRAS, {"id": project["id"], "after": after})["project"]["issues"]
        for n in page["nodes"]:
            out[n["identifier"]] = {
                "created": n.get("createdAt"), "started": n.get("startedAt"),
                "completed": n.get("completedAt"), "canceled": n.get("canceledAt"),
                "attachments": [a["url"] for a in (n.get("attachments") or {}).get("nodes", []) if a.get("url")]}
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


def day(stamp):
    return stamp[:10] if stamp else None


def activity(extras, today=None):
    """Cumulative step series [{d, scope, started, done}], one point per day where something changed.

    scope   issues created and not canceled     started  issues that were started (done ones included)
    done    issues completed
    """
    today = today or datetime.date.today().isoformat()
    events = {}
    for e in extras.values():
        canceled = day(e.get("canceled"))
        for kind, stamp in (("scope", e.get("created")), ("started", e.get("started")), ("done", e.get("completed"))):
            d = day(stamp)
            if d:
                events.setdefault(d, {"scope": 0, "started": 0, "done": 0})[kind] += 1
        if canceled:
            events.setdefault(canceled, {"scope": 0, "started": 0, "done": 0})["scope"] -= 1
    series, total = [], {"scope": 0, "started": 0, "done": 0}
    for d in sorted(events):
        for k in total:
            total[k] += events[d][k]
        series.append(dict(d=d, **total))
    if series and series[-1]["d"] != today:
        series.append(dict(series[-1], d=today))
    return series


def attachments_of(extras):
    return {i: e["attachments"] for i, e in extras.items() if e.get("attachments")}
