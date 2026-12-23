"""linear_deps.py serve: a local web page that draws one Linear project's dependency SVG with live filters.

Standard library only. The Linear API key stays in this process (read from LINEAR_API_KEY); the
browser only talks to http://localhost:<port>. One project is shown at a time. The page lists the
projects the key's user belongs to (member or lead), then filters the chosen project by milestone
and by label; each change re-renders the SVG server side with the same renderer as the CLI, and the
page shows it in an iframe so the SVG's own hover preview keeps working.
"""
import http.server
import json
import os
import re
import sys
import threading
import time
import urllib.parse

import linear_deps as ld

# `python -I` drops the script directory from sys.path; the delivery resolver lives in the sibling skill
# (project_report.py does the same the other way round).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "linear-project-artifact", "scripts"))
import atlas_config  # noqa: E402
import delivery  # noqa: E402
import project_report  # noqa: E402

CACHE_TTL = 60  # seconds a fetched project is reused before the next request refetches it

QUERY_MY_PROJECTS = """
query($after: String) {
  viewer { id }
  projects(first: 100, after: $after, filter: {or: [
      {members: {isMe: {eq: true}}}, {lead: {isMe: {eq: true}}}]}) {
    pageInfo { hasNextPage endCursor }
    nodes { name slugId url state }
  }
}"""

QUERY_ONE_PROJECT = """
query($id: String!) { project(id: $id) { name slugId url state } }"""

DEFAULT_DB = os.path.join(os.path.expanduser("~"), ".cache", "linear-atlas", "linear.sqlite")
INACTIVE_PROJECT_STATES = ("completed", "canceled")
PINNED = []  # slugIds given with --project: listed even when the key's user is neither member nor lead
PIN_STORE = None  # the Store holding the projects added from the page (the "+" button); None with --no-db
SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # a project's slugId: it ends up as a key of the config file
MAX_MODEL_BYTES = 64 * 1024
MAX_DRAIN_BYTES = 1024 * 1024  # an oversized body is read (and dropped) up to here, so the 413 reaches the client
NO_DELIVERY = "vue Livraison indisponible sans cache"


def linear_creds_normalize(value):
    try:
        return ld.linear_creds.normalize_workspace(value)
    except ValueError as exc:
        raise SystemExit("error: %s" % exc)


def list_my_projects(api_url):
    key = ld.api_key()
    out, after = [], None
    while True:
        page = ld.gql(api_url, key, QUERY_MY_PROJECTS, {"after": after})["projects"]
        out.extend(project_row(p) for p in page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    seen = {p["slug"] for p in out}
    stored = PIN_STORE.pins() if PIN_STORE else []
    for slug in list(PINNED) + [s for s in stored if s not in PINNED]:
        if slug not in seen:
            node = ld.gql(api_url, key, QUERY_ONE_PROJECT, {"id": slug}).get("project")
            if not node:
                if slug in stored:  # a pin added from the page that was deleted since: skip it, keep the list up
                    continue
                raise SystemExit("error: pinned project %r not found" % slug)
            out.append(project_row(node))
            seen.add(node["slugId"])
    return sorted(out, key=lambda p: (not p["active"], p["name"].lower()))


def add_project(api_url, text):
    """Pin the project a Linear URL names, whatever route ends it (/overview, /issues, /updates...).

    Returns the project row. Raises ValueError with a message fit for the page."""
    if PIN_STORE is None:
        raise ValueError("the cache is off (--no-db): a project added from the page could not be kept")
    text = (text or "").strip()
    if not text:
        raise ValueError("paste the URL of a Linear project")
    if re.match(r"^https?://", text):
        try:
            workspace, slug = ld.parse_project_url(text)
        except SystemExit as exc:
            raise ValueError(str(exc))
        if ld.ACTIVE_WORKSPACE and workspace != ld.ACTIVE_WORKSPACE:
            raise ValueError("this serve follows the workspace %r, the URL is from %r" % (ld.ACTIVE_WORKSPACE, workspace))
    else:
        slug = text
    node = ld.gql(api_url, ld.api_key(), QUERY_ONE_PROJECT, {"id": slug}).get("project")
    if not node:
        raise ValueError("no Linear project found for %r" % slug)
    PIN_STORE.add_pin(node["slugId"])
    return project_row(node)


def project_row(p):
    state = p.get("state") or ""
    return {"name": p["name"], "slug": p["slugId"], "url": p["url"], "state": state,
            "active": state not in INACTIVE_PROJECT_STATES}


def sync_info(store, slug):
    """What the page shows about the cache's freshness: last pull time and the last error, if any."""
    row = store.project_row(slug) or {}
    state = store.get_state("project:" + (row.get("slug_id") or slug))
    return {"synced_at": row.get("synced_at"), "last_full_at": state.get("last_full_at"),
            "error": state.get("last_error")}


def facets(data):
    """The values the filters offer: milestones in project order, labels with their group, with counts."""
    ms = {}
    for i in data["issues"]:
        ms[i.get("milestone") or ""] = ms.get(i.get("milestone") or "", 0) + 1
    milestones = [{"name": n, "count": ms[n]} for n in ld.milestone_order(data) if n in ms]
    if "" in ms:
        milestones.append({"name": "", "count": ms[""]})
    lb = {}
    for i in data["issues"]:
        for l in i.get("labels") or []:
            e = lb.setdefault(l["name"], {"name": l["name"], "group": l.get("group"), "count": 0})
            e["count"] += 1
    labels = sorted(lb.values(), key=lambda e: ((e["group"] or "~").lower(), e["name"].lower()))
    pr = {}
    for i in data["issues"]:
        pr[i.get("priority") or 0] = pr.get(i.get("priority") or 0, 0) + 1
    priorities = [{"value": p, "name": ld.PRIORITY_NAMES.get(p, str(p)), "count": pr[p]}
                  for p in sorted(pr, key=lambda p: (p == 0, p))]   # urgent first, "no priority" last
    return {"milestones": milestones, "labels": labels, "priorities": priorities,
            "states": ld.state_facets(data["issues"])}


filter_data = ld.filter_data  # moved to linear_deps so the CLI can filter too


class ProjectCache:
    """In-memory reuse of a built project dict. `fetch(slug)` produces it (the live API, or the store);
    `on_refresh(slug)` runs first when the page's Refresh asks for a re-read (the store reconciles)."""

    def __init__(self, api_url, fetch=None, ttl=CACHE_TTL, on_refresh=None):
        self.api_url, self.fetch = api_url, fetch or (lambda slug: ld.fetch_live(slug, api_url))
        self.ttl, self.on_refresh = ttl, on_refresh
        self.items, self.lock = {}, threading.Lock()

    def get(self, slug, refresh=False):
        with self.lock:
            hit = self.items.get(slug)
            if hit and not refresh and time.time() - hit[0] < self.ttl:
                return hit[1]
        if refresh and self.on_refresh:
            self.on_refresh(slug)
        data = self.fetch(slug)  # outside the lock: one slow project must not block the others
        with self.lock:
            self.items[slug] = (time.time(), data)
        return data


def chain_refresh(jobs, backfill):
    """The page's Refresh also queues the project's delivery run, first: a failing Linear re-read (SystemExit)
    must not keep the delivery job from being queued."""
    def on_refresh(slug):
        jobs.refresh(slug)
        backfill(slug)
    return on_refresh


def render_filtered(data, workspace, milestones, labels, hide_isolated, show_external, neighbors=False,
                    priorities=None, states=None, expand=()):
    shown = filter_data(data, milestones, labels, neighbors, priorities, states, expand)
    graph = ld.build_graph(shown, False, "show" if show_external else "drop", bands=True)
    return ld.render_svg(shown, graph, workspace, hide_isolated, expandable=True)


def multi(params, name):
    """None when the parameter is absent (no filter), else the set of its values."""
    return set(params[name]) if name in params else None


def ints(values):
    """The integer values of a parameter set (non-numbers ignored); None stays None."""
    if values is None:
        return None
    return {int(v) for v in values if v.lstrip("-").isdigit()}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "linear-deps-serve"
    cache = None
    workspace = None
    allowed_hosts = ()
    sync_info = None   # slug -> {"synced_at", "last_full_at", "error"}; set when the cache is on
    config_path = None  # the atlas config file (None: atlas_config's own default); set by serve_main
    delivery = None    # the delivery_job.DeliveryJobs of this serve (open_project / model_saved / snapshot); None with --no-db

    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype):
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def fail(self, code, message):
        self.send(code, json.dumps({"error": message}), "application/json")

    def read_body(self, cap):
        """(bytes, None), or (None, (status, message)) for a bad Content-Length or a body over `cap`."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None, (400, "invalid Content-Length")
        if length < 0:
            return None, (400, "invalid Content-Length")
        if length > cap:
            left = min(length, MAX_DRAIN_BYTES)
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
            self.close_connection = True
            return None, (413, "body over %d KiB" % (cap // 1024))
        return self.rfile.read(length), None

    def guarded(self):
        """Host and Origin checks of the writes (DNS rebinding, foreign pages); None when fine, else (status, message)."""
        host = (self.headers.get("Host") or "").lower()
        origin = self.headers.get("Origin")
        if host not in self.allowed_hosts or (origin and urllib.parse.urlsplit(origin).netloc.lower() != host):
            return 403, "unexpected Host or Origin header"
        return None

    def do_PUT(self):
        refusal = self.guarded()
        if refusal:
            return self.fail(*refusal)
        url = urllib.parse.urlsplit(self.path)
        if url.path != "/api/delivery-model":
            return self.fail(404, "not found")
        if self.delivery is None:
            return self.fail(503, NO_DELIVERY)
        slug = (urllib.parse.parse_qs(url.query).get("project") or [""])[0]
        if not SLUG_RE.match(slug):
            return self.fail(400, "missing or invalid ?project=<slugId>")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return self.fail(415, "expected application/json")
        raw, problem = self.read_body(MAX_MODEL_BYTES)
        if problem:
            return self.fail(*problem)
        try:
            body = json.loads(raw or b"null")
        except ValueError:
            return self.fail(400, "the body is not valid JSON")
        if isinstance(body, dict) and "model" in body and "stages" not in body:
            body = body["model"]                      # the shape GET answers with is accepted back
        if not isinstance(body, dict):
            return self.fail(400, "the delivery model must be a JSON object")
        if "stages" not in body:                      # saving it would declare the default stages
            return self.fail(400, "the delivery model must name its stages")
        try:
            clean = delivery.normalize_model(body)
        except ValueError as exc:
            return self.fail(400, str(exc))
        try:
            clean = atlas_config.set_delivery(slug, clean, path=self.config_path)
            self.delivery.model_saved(slug)           # `pending` and queued BEFORE we answer: the next poll sees it
        except atlas_config.ConfigError as exc:
            return self.fail(500, str(exc))
        except Exception as exc:  # a storage error must answer, not drop the connection
            return self.fail(500, "could not save the delivery model: %s" % exc)
        self.send(200, json.dumps({"model": clean, "source": "config"}), "application/json")

    def delivery_route(self, path, params):
        """GET /api/delivery-model, /api/delivery and /report. Errors answer JSON (SystemExit: see do_GET)."""
        if self.delivery is None:
            return self.fail(503, NO_DELIVERY)
        slug = (params.get("project") or [""])[0]
        if not SLUG_RE.match(slug):
            return self.fail(400, "missing or invalid ?project=<slugId>")
        try:
            if path == "/api/delivery-model":
                model = atlas_config.get_delivery(slug, self.config_path)
                body = {"model": model or delivery.default_model(), "source": "config" if model else "default"}
                return self.send(200, json.dumps(body), "application/json")
            if path == "/api/delivery":
                snap = self.delivery.snapshot(slug)
                keys = ("status", "revision", "resolved_at", "error", "warnings")
                return self.send(200, json.dumps({k: snap[k] for k in keys}), "application/json")
            return self.report(slug, (params.get("refresh") or [""])[0] == "1")
        except atlas_config.ConfigError as exc:
            return self.fail(500, str(exc))
        except Exception as exc:  # not SystemExit: that is Linear trouble, a 502 in do_GET
            return self.fail(500, "delivery route failed: %s" % exc)

    def report(self, slug, refresh):
        """The project page with its delivery, from the stored snapshot (never resolved here)."""
        data = self.cache.get(slug, refresh=refresh)      # backfills a project never opened in the graph view
        row = self.delivery.store.project_row(slug)
        if row is None:
            return self.fail(404, "project %s is not in the cache" % slug)
        self.delivery.open_project(slug)                  # the first /report queues a run at once, then the interval
        snap = self.delivery.snapshot(slug)
        if snap["extras"] is None or snap["status"] == "pending":
            return self.send(200, status_page(snap, row["name"], slug), "text/html; charset=utf-8")
        export = ld.build_export(data, row["url"], self.workspace)
        payload = project_report.build_payload(export, project_report.compute(export), snap["extras"])
        source = snap["extras"].get("model_source")       # absent from snapshots stored before it existed
        payload["delivery"]["undeclared"] = (source == "default" if source
                                             else snap["extras"]["model"] == delivery.default_model())
        return self.send(200, project_report.render_html(payload, snap["extras"]["model"], "Linear"),
                         "text/html; charset=utf-8")

    def do_POST(self):
        host = (self.headers.get("Host") or "").lower()
        origin = self.headers.get("Origin")
        # a write: refuse DNS rebinding and any page that is not this one
        if host not in self.allowed_hosts or (origin and urllib.parse.urlsplit(origin).netloc.lower() != host):
            return self.fail(403, "unexpected Host or Origin header")
        if urllib.parse.urlsplit(self.path).path != "/api/projects":
            return self.fail(404, "not found")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return self.fail(415, "expected application/json")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(length, 4096)) or b"{}")
            row = add_project(self.cache.api_url, body.get("url") if isinstance(body, dict) else None)
        except (ValueError, TypeError) as exc:
            return self.fail(400, str(exc))
        except SystemExit as exc:
            return self.fail(502, str(exc))
        except Exception as exc:  # a storage error must answer, not drop the connection
            return self.fail(500, "could not keep the project: %s" % exc)
        self.send(200, json.dumps(row), "application/json")

    def do_GET(self):
        host = (self.headers.get("Host") or "").lower()
        if host not in self.allowed_hosts:  # refuse DNS rebinding: only the names we bound to
            return self.fail(403, "unexpected Host header")
        url = urllib.parse.urlsplit(self.path)
        params = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        one = lambda k, d="": (params.get(k) or [d])[0]  # noqa: E731
        try:
            if url.path == "/":
                return self.send(200, PAGE, "text/html; charset=utf-8")
            if url.path == "/api/projects":
                return self.send(200, json.dumps(list_my_projects(self.cache.api_url)), "application/json")
            if url.path in ("/api/delivery-model", "/api/delivery", "/report"):
                return self.delivery_route(url.path, params)
            slug = one("project")
            if url.path in ("/api/facets", "/graph.svg"):
                if not slug:
                    return self.fail(400, "missing ?project=<slugId>")
                data = self.cache.get(slug, refresh=one("refresh") == "1")
                if url.path == "/api/facets":
                    body = dict(facets(data), name=data["project"]["name"], issues=len(data["issues"]))
                    if self.sync_info:
                        body["sync"] = self.sync_info(slug)
                    return self.send(200, json.dumps(body), "application/json")
                svg = render_filtered(data, self.workspace, multi(params, "milestone"), multi(params, "label"),
                                      one("hide_isolated") == "1", one("external") == "1",
                                      one("neighbors", "1") == "1", ints(multi(params, "priority")),
                                      multi(params, "state"), params.get("expand") or ())
                return self.send(200, svg, "image/svg+xml")
        except SystemExit as exc:  # fetch_live and gql report API trouble this way
            return self.fail(502, str(exc))
        self.fail(404, "not found")


def status_page(snap, name, slug):
    """A small page for a project whose delivery has no result to show yet: running (it reloads itself, on the plain
    /report URL: reloading a `refresh=1` one would queue a run at every tick) or failed."""
    esc = lambda text: str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    if snap["status"] == "error" and snap["extras"] is None:
        head, line, refresh = "Livraison indisponible", "La résolution a échoué : %s" % esc(snap["error"]), ""
    else:
        head, line = "Livraison", "Livraison : résolution en cours…"
        refresh = '<meta http-equiv="refresh" content="3;url=/report?project=%s">' % urllib.parse.quote(slug, safe="")
    return ('<!doctype html><html lang="fr"><head><meta charset="utf-8">%s<title>%s</title></head>'
            '<body style="font:14px system-ui,sans-serif;margin:2em"><h1>%s</h1><p>%s</p></body></html>'
            % (refresh, esc(head), esc(name), line))


def serve_main(argv):
    import argparse
    ap = argparse.ArgumentParser(
        prog="linear_deps.py serve",
        description="Serve a local page: pick one of your Linear projects, filter it by milestone, priority, "
                    "status and label, and unroll the linked issues card by card.")
    ap.add_argument("--workspace", help="Linear workspace slug used for issue links (default: read from the first project)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to bind (default 127.0.0.1; use 0.0.0.0 only inside a container with a localhost-only port mapping)")
    ap.add_argument("--port", type=int, default=4420)
    ap.add_argument("--project", action="append", default=[], metavar="SLUG",
                    help="also list this project (its slugId, the hex tail of its URL) even if you are not a member; repeatable")
    ap.add_argument("--db", default=os.environ.get("LINEAR_TRACKER_DB") or DEFAULT_DB, metavar="PATH",
                    help="SQLite cache of the Linear data (default %s, or $LINEAR_TRACKER_DB); in Docker, mount "
                         "a writable volume there or the cache dies with the container" % DEFAULT_DB)
    ap.add_argument("--no-db", action="store_true", help="no cache: read Linear live on every refresh, as before")
    ap.add_argument("--sync-interval", type=int, default=60, metavar="SECONDS",
                    help="differential pull period (default 60; 0 = no background pull, Refresh still works)")
    ap.add_argument("--full-every", type=int, default=30, metavar="N",
                    help="every N-th pull re-reads each tracked project in full (default 30; 0 = never)")
    ap.add_argument("--delivery-interval", type=int, default=600, metavar="SECONDS",
                    help="how often an opened project's delivery is resolved again in the background (default 600; "
                         "0 = only on first open, Refresh and model save)")
    ap.add_argument("--config", metavar="PATH",
                    help="atlas config file holding each project's delivery model (default $LINEAR_ATLAS_CONFIG, "
                         "else %s)" % atlas_config.DEFAULT_PATH)
    ap.add_argument("--api-url", default=ld.API_URL, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    # one serve, one workspace: --workspace, else the one of a pinned project URL
    ld.ACTIVE_WORKSPACE = (linear_creds_normalize(args.workspace)
                           or next((ws for ws in (ld.linear_creds.workspace_from_url(p) for p in args.project) if ws), None))
    ld.api_key()  # fail now, naming the credential file to create
    Handler.config_path = atlas_config.config_path(args.config)

    global PIN_STORE
    PINNED[:] = args.project
    if not args.no_db:
        import linear_store
        import linear_sync
        import delivery_job
        store = linear_store.Store(args.db)
        PIN_STORE = store
    workspace = args.workspace
    if not workspace:
        projects = list_my_projects(args.api_url)
        workspace = ld.parse_project_url(projects[0]["url"])[0] if projects else ""
    if args.no_db:
        Handler.cache = ProjectCache(args.api_url)
    else:
        syncer = linear_sync.Syncer(store, args.api_url, args.sync_interval, args.full_every)
        jobs = delivery_job.DeliveryJobs(store, api_url=args.api_url, workspace=ld.ACTIVE_WORKSPACE,
                                         interval=args.delivery_interval, config_path=Handler.config_path)
        Handler.cache = ProjectCache(
            args.api_url, ttl=5,
            fetch=lambda slug: (syncer.ensure(slug), store.project_dict(slug))[1],
            on_refresh=chain_refresh(jobs, syncer.backfill))
        Handler.sync_info = staticmethod(lambda slug: sync_info(store, slug))
        Handler.delivery = jobs
        syncer.start()
        jobs.start()
        print("linear_deps serve: cache %s, pull every %ss, delivery every %ss"
              % (args.db, args.sync_interval or "never", args.delivery_interval or "never"))
    Handler.workspace = workspace
    Handler.allowed_hosts = tuple("%s:%d" % (h, args.port) for h in ("localhost", "127.0.0.1", "[::1]"))
    srv = http.server.ThreadingHTTPServer((args.host, args.port), Handler)
    print("linear_deps serve: http://localhost:%d  (workspace %s, Ctrl+C to stop)" % (args.port, workspace or "?"))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print()
    return 0


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Linear dependencies</title>
<style>
:root{--bg:#fff;--fg:#1d2330;--mute:#6b7688;--line:#d9dee7;--panel:#f6f8fb;--acc:#3b5bdb}
@media (prefers-color-scheme:dark){:root{--bg:#151922;--fg:#e6e9ef;--mute:#9aa5b8;--line:#2d3545;--panel:#1c2230;--acc:#7c93ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px system-ui,sans-serif;display:flex;flex-direction:column;height:100vh}
header{display:flex;gap:12px;align-items:center;padding:10px 16px;border-bottom:1px solid var(--line);flex-wrap:wrap}
select,button{font:inherit;color:var(--fg);background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:5px 9px}
button{cursor:pointer}
main{display:flex;flex:1;min-height:0}
aside{width:260px;overflow:auto;padding:12px 16px;border-right:1px solid var(--line);background:var(--panel)}
aside h2{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute);margin:14px 0 6px}
aside h2:first-child{margin-top:0}
label{display:flex;gap:6px;align-items:baseline;padding:2px 0;cursor:pointer}
label small{color:var(--mute);margin-left:auto}
.group{color:var(--mute);font-size:12px;margin-top:6px}
#view{flex:1;border:0;background:var(--bg)}
#msg{color:var(--mute);padding:6px 16px}
.err{color:#d6336c}
#viewsw{display:inline-flex}
#viewsw button{border-radius:0}
#viewsw button:first-child{border-radius:6px 0 0 6px}
#viewsw button:last-child{border-radius:0 6px 6px 0;border-left:0}
#viewsw button[aria-pressed=true]{background:var(--acc);color:#fff;border-color:var(--acc)}
#report{flex:1;border:0;background:var(--bg)}
body.deliv aside,body.deliv .graphonly{display:none}
body:not(.deliv) #report,body:not(.deliv) #modelbtn{display:none}
body.deliv #view{display:none}
#banner{padding:6px 16px;border-bottom:1px solid var(--line);background:var(--panel)}
#banner div{padding:1px 0}
#editor{position:fixed;top:0;right:0;bottom:0;width:440px;max-width:100vw;overflow:auto;padding:14px 16px;background:var(--bg);border-left:1px solid var(--line);box-shadow:-4px 0 12px rgba(0,0,0,.15);z-index:5}
#editor[hidden]{display:none}
#editor h2{font-size:15px;margin:0 0 10px;display:flex;gap:8px;align-items:center}
#editor h3{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute);margin:14px 0 6px}
#editor input,#editor select{font:inherit;color:var(--fg);background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:4px 7px;width:100%}
#editor input:disabled{opacity:.6;cursor:not-allowed}
.stage{border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:8px;display:grid;grid-template-columns:1fr 1fr;gap:6px}
.stage .wide{grid-column:1/-1}
.stage small{color:var(--mute);display:block}
.badge{font-size:11px;font-weight:400;padding:1px 7px;border-radius:9px;background:var(--panel);border:1px solid var(--line);color:var(--mute)}
#e-err{white-space:pre-wrap;margin:8px 0}
#e-repos{white-space:pre-wrap;background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:8px;font-size:12px;max-height:200px;overflow:auto}
@media (max-width:700px){main{flex-direction:column}aside{width:100%;max-height:35vh;border-right:0;border-bottom:1px solid var(--line)}}
</style></head><body>
<header>
  <strong>Linear dependencies</strong>
  <select id="project" aria-label="Project"></select>
  <span id="viewsw" role="group" aria-label="Vue">
    <button id="v-graph" aria-pressed="true" title="Graphe des dépendances">Graphe</button><button id="v-deliv" aria-pressed="false" title="Où en est la livraison de chaque ticket, par étape">Livraison</button>
  </span>
  <button id="modelbtn" title="Dire quelles branches comptent pour « en staging », « en prod »…">Modèle de livraison</button>
  <button id="addproject" title="Follow another Linear project: paste its URL (any tab: /overview, /issues, /updates...)">+</button>
  <label class="graphonly"><input type="checkbox" id="iso"> hide issues without dependency</label>
  <label class="graphonly" title="Also draw the issues one blocking link away from the filtered ones"><input type="checkbox" id="nb" checked> keep direct neighbors</label>
  <label class="graphonly"><input type="checkbox" id="ext"> show outside links</label>
  <button id="reset" class="graphonly" title="Fold back every card unrolled by hand: the view the filters alone give">Reset view</button>
  <button id="refresh" title="Refetch from Linear (keeps the filters and the unrolled cards)">Refresh</button>
  <span id="sync" title="Last pull from Linear into the local cache"></span>
  <span id="msg"></span>
</header>
<div id="banner" role="status" hidden></div>
<main>
  <aside id="filters"><div class="group">Pick a project.</div></aside>
  <iframe id="view" title="Dependency graph"></iframe>
  <iframe id="report" title="Livraison" hidden></iframe>
</main>
<section id="editor" aria-labelledby="e-title" hidden>
  <h2><span id="e-title">Modèle de livraison</span><span class="badge" id="e-default" hidden>par défaut</span></h2>
  <p class="group">Une étape est atteinte quand le commit de merge d'une PR est dans l'une de ses branches (et sous le tag, s'il y en a un). De la plus basse à la plus haute.</p>
  <h3>Étapes (1 à 4)</h3>
  <div id="e-stages"></div>
  <button id="e-addstage" type="button">Ajouter une étape</button>
  <h3>Types de tickets qui produisent du code</h3>
  <input id="e-code" aria-label="Types de tickets de code, séparés par des virgules" placeholder="Technical task, Feature, Bug">
  <h3>Ticket sans type</h3>
  <select id="e-untyped" aria-label="Un ticket sans type compte comme"><option value="code">compte comme du code</option><option value="other">ne compte pas</option></select>
  <div id="e-repos-box" hidden>
    <h3>Remplacements par dépôt (repos) — lecture seule</h3>
    <pre id="e-repos"></pre>
  </div>
  <div id="e-err" class="err" role="alert"></div>
  <p><button id="e-save" type="button">Enregistrer</button> <button id="e-close" type="button">Fermer</button></p>
</section>
<script>
const $ = id => document.getElementById(id);
// The view = base (what the filters select, plus their direct neighbours dimmed) + the cards unrolled by
// hand (`expanded`, in click order). Any filter change rebuilds the base and folds the unrolled cards back;
// Reset folds them back too; Refresh rereads Linear and keeps both.
const state = {milestones: new Set(), priorities: new Set(), states: new Set(), labels: new Set(), facets: null,
  expanded: [], focus: null};
const say = (t, err) => { $('msg').textContent = t || ''; $('msg').className = err ? 'err' : ''; };
async function api(path) {
  const r = await fetch(path);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || r.statusText);
  return body;
}
function query(refresh) {
  const q = new URLSearchParams({project: $('project').value});
  const f = state.facets;
  // an untouched category sends nothing (no filter); a partly ticked one sends only the ticked values
  if (state.milestones.size < f.milestones.length) state.milestones.forEach(m => q.append('milestone', m));
  if (state.priorities.size < f.priorities.length) state.priorities.forEach(p => q.append('priority', p));
  if (state.states.size < f.states.length) state.states.forEach(s => q.append('state', s));
  state.expanded.forEach(id => q.append('expand', id));
  if (state.labels.size) state.labels.forEach(l => q.append('label', l));
  if ($('iso').checked) q.set('hide_isolated', '1');
  if ($('ext').checked) q.set('external', '1');
  q.set('neighbors', $('nb').checked ? '1' : '0');
  if (refresh) q.set('refresh', '1');
  return q;
}
function draw(refresh) {
  if (!state.facets) return;
  if (state.milestones.size === 0 && state.facets.milestones.length) { $('view').srcdoc = ''; say('No milestone ticked.'); return; }
  if (state.priorities.size === 0 && state.facets.priorities.length) { $('view').srcdoc = ''; say('No priority ticked.'); return; }
  if (state.states.size === 0 && state.facets.states.length) { $('view').srcdoc = ''; say('No status ticked.'); return; }
  say('Drawing…');
  $('view').onload = () => say('');
  $('view').removeAttribute('srcdoc');   // a srcdoc attribute, even empty, wins over src: the graph would never come back
  $('reset').disabled = !state.expanded.length;
  $('reset').textContent = state.expanded.length ? 'Reset view (' + state.expanded.length + ')' : 'Reset view';
  // the hash re-centres the drawing on the card just unrolled (the iframe reloads at its top-left)
  $('view').src = '/graph.svg?' + query(refresh) + (state.focus ? '#focus=' + encodeURIComponent(state.focus) : '');
}
function rebase() { state.expanded = []; state.focus = null; draw(false); }   // a filter changed: new base
function box(kind, value, text, count, on, onchange) {
  const l = document.createElement('label');
  const c = document.createElement('input'); c.type = 'checkbox'; c.checked = on;
  c.onchange = () => { const s = state[kind]; c.checked ? s.add(value) : s.delete(value); if (onchange) onchange(); rebase(); };
  const s = document.createElement('span'); s.textContent = text;
  const n = document.createElement('small'); n.textContent = count;
  l.append(c, s, n); return l;
}
// A heading with a master "all / none" checkbox (milestones, priorities): ticks or unticks every
// box of the section in one redraw; it shows the in-between state when only some are ticked.
function section(a, title, kind, items) {
  const h = document.createElement('h2'), master = document.createElement('input');
  master.type = 'checkbox'; master.title = 'Tick / untick all';
  const t = document.createElement('span'); t.textContent = title;
  h.append(master, t); h.style.display = 'flex'; h.style.gap = '6px'; h.style.alignItems = 'center'; a.append(h);
  const inputs = [];
  const sync = () => { const n = state[kind].size; master.checked = n === items.length; master.indeterminate = n > 0 && n < items.length; };
  items.forEach(it => { const b = box(kind, it.value, it.text, it.count, state[kind].has(it.value), sync); inputs.push(b.firstChild); a.append(b); });
  sync();
  master.onchange = () => {
    state[kind] = new Set(master.checked ? items.map(it => it.value) : []);
    inputs.forEach(i => { i.checked = master.checked; }); master.indeterminate = false; rebase();
  };
}
async function load(refresh) {
  const slug = $('project').value; if (!slug) return;
  say('Loading the project from Linear…');
  try {
    const f = await api('/api/facets?project=' + encodeURIComponent(slug) + (refresh ? '&refresh=1' : ''));
    $('sync').textContent = f.sync ? (f.sync.error ? '⚠ ' + f.sync.error + ' · ' : '') +
      (f.sync.synced_at ? 'synced ' + new Date(f.sync.synced_at).toLocaleTimeString() : '') : '';
    // a Refresh keeps what was ticked (new values come ticked), a project change starts from everything ticked
    const old = refresh ? state.facets : null;
    const keep = (kind, values, before) => new Set(values.filter(v => !before || !before.includes(v) || state[kind].has(v)));
    state.milestones = keep('milestones', f.milestones.map(m => m.name), old && old.milestones.map(m => m.name));
    state.priorities = keep('priorities', f.priorities.map(p => String(p.value)), old && old.priorities.map(p => String(p.value)));
    state.states = keep('states', f.states.map(s => s.name), old && old.states.map(s => s.name));
    state.labels = old ? new Set([...state.labels].filter(l => f.labels.some(x => x.name === l))) : new Set();
    if (!old) { state.expanded = []; state.focus = null; }
    state.facets = f;
    const a = $('filters'); a.replaceChildren();
    section(a, 'Milestones', 'milestones', f.milestones.map(m => ({value: m.name, text: m.name || '(no milestone)', count: m.count})));
    section(a, 'Priority', 'priorities', f.priorities.map(p => ({value: String(p.value), text: p.name, count: p.count})));
    section(a, 'Status', 'states', f.states.map(s => ({value: s.name, text: s.name, count: s.count})));
    const h2 = document.createElement('h2'); h2.textContent = 'Labels (any of)'; a.append(h2);
    let group = Symbol();
    f.labels.forEach(l => {
      if (l.group !== group) { group = l.group; const g = document.createElement('div'); g.className = 'group'; g.textContent = l.group || 'Ungrouped'; a.append(g); }
      a.append(box('labels', l.name, l.name, l.count, state.labels.has(l.name)));
    });
    draw(false);
  } catch (e) { say(e.message, true); }
}
async function loadProjects(select) {
  const ps = await api('/api/projects');
  $('project').replaceChildren(...ps.map(p => { const o = document.createElement('option'); o.value = p.slug; o.textContent = p.name + (p.active ? '' : ' (' + p.state + ')'); return o; }));
  if (!ps.length) say('No project found for this API key.', true);
  let saved = select; try { saved = saved || localStorage.getItem('linear-deps-project'); } catch (e) {}
  if (saved && ps.some(p => p.slug === saved)) $('project').value = saved;
}
(async () => {
  try { await loadProjects(); await load(false); } catch (e) { say(e.message, true); }
})();
$('addproject').onclick = async () => {
  const url = prompt('URL of the Linear project to follow (any tab of it works):'); if (!url) return;
  try {
    say('Adding the project…');
    const r = await fetch('/api/projects', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({url})});
    const body = await r.json(); if (!r.ok) throw new Error(body.error || r.statusText);
    await loadProjects(body.slug);
    try { localStorage.setItem('linear-deps-project', body.slug); } catch (e) {}
    await load(false);
  } catch (e) { say(e.message, true); }
};
$('project').onchange = () => {
  try { localStorage.setItem('linear-deps-project', $('project').value); } catch (e) {}
  if (view.mode === 'deliv') { view.stale = true; closeEditor(); showDelivery(false); } else load(false);   // Livraison follows the picker
};
$('iso').onchange = $('ext').onchange = $('nb').onchange = () => rebase();
$('refresh').onclick = () => (view.mode === 'deliv' ? showDelivery(true) : load(true));
$('reset').onclick = () => rebase();
// ---- Livraison view: the artifact page for the project, its status banner and the model editor ----------------
const MAX_STAGES = 4;
const view = {mode: 'graph', rev: null, timer: null, stale: false};
const enc = () => encodeURIComponent($('project').value);
function banner(lines) {                                    // [{text, err}]; server text goes through textContent only
  const b = $('banner'); b.replaceChildren();
  lines.forEach(l => { const d = document.createElement('div'); d.textContent = l.text; if (l.err) d.className = 'err'; b.append(d); });
  b.hidden = !lines.length;
}
async function pollDelivery() {
  const slug = $('project').value;
  if (view.mode !== 'deliv' || !slug) return;
  try {
    const snap = await api('/api/delivery?project=' + encodeURIComponent(slug));
    if (view.mode !== 'deliv' || slug !== $('project').value) return;   // the view or the project changed meanwhile
    const lines = [];
    if (snap.status === 'pending') lines.push({text: 'Livraison : résolution en cours…'});
    if (snap.status === 'error') lines.push({text: 'Livraison : la dernière résolution a échoué : ' + (snap.error || 'erreur inconnue'), err: true});
    (snap.warnings || []).forEach(w => lines.push({text: 'Avertissement : ' + w}));
    banner(lines);
    if (view.rev !== null && snap.revision !== view.rev) $('report').src = '/report?project=' + encodeURIComponent(slug);
    view.rev = snap.revision;
  } catch (e) { banner([{text: 'Statut de la livraison indisponible : ' + e.message, err: true}]); }
}
async function showDelivery(refresh) {
  const slug = $('project').value; if (!slug) return;
  banner([]); view.rev = null;
  await pollDelivery();                                     // the revision the page we are about to load is at (or older than)
  $('report').hidden = false;
  $('report').src = '/report?project=' + encodeURIComponent(slug) + (refresh ? '&refresh=1' : '');
}
function setView(mode) {
  if (mode === view.mode) return;
  view.mode = mode;
  document.body.classList.toggle('deliv', mode === 'deliv');
  $('v-graph').setAttribute('aria-pressed', String(mode === 'graph'));
  $('v-deliv').setAttribute('aria-pressed', String(mode === 'deliv'));
  if (mode === 'deliv') {
    say(''); showDelivery(false);
    view.timer = setInterval(pollDelivery, 5000);
  } else {
    clearInterval(view.timer); view.timer = null; $('report').removeAttribute('src'); banner([]); closeEditor();
    if (view.stale) { view.stale = false; load(false); }    // the project changed while the graph was hidden
  }
}
$('v-graph').onclick = () => setView('graph');
$('v-deliv').onclick = () => setView('deliv');

// The editor works on the model the server answered with; fields it does not show (`repos`, `format`) go back untouched.
const ed = {model: null, source: null};
function repoStageIds(model) {
  const ids = new Set();
  Object.values(model.repos || {}).forEach(ov => Object.keys(ov || {}).forEach(k => ids.add(k)));
  return ids;
}
function field(label, f, value, cls) {
  const w = document.createElement('label'); w.style.display = 'block'; if (cls) w.className = cls;
  const t = document.createElement('small'); t.textContent = label;
  const i = document.createElement('input'); i.setAttribute('data-f', f); i.value = value || '';
  w.append(t, i); return w;
}
function stageRow(st, locked) {
  const row = document.createElement('div'); row.className = 'stage';
  const id = field('Identifiant (a-z, 0-9, _ -)', 'id', st.id), label = field('Libellé affiché', 'label', st.label);
  const br = field('Branches (séparées par des virgules)', 'branches', (st.branches || []).join(', '), 'wide');
  const tag = field('Tag (optionnel, ex. v*)', 'tag', st.tag || '', 'wide');
  const idInput = id.querySelector('input');
  idInput.disabled = locked;
  if (locked) idInput.title = "Cette étape est référencée par un remplacement par dépôt (repos) : elle ne peut être ni renommée ni supprimée tant que ce remplacement existe.";
  const rm = document.createElement('button'); rm.type = 'button'; rm.className = 'wide'; rm.textContent = 'Supprimer cette étape';
  rm.disabled = locked; if (locked) rm.title = idInput.title;
  rm.onclick = () => { row.remove(); syncStageButtons(); };
  row.append(id, label, br, tag, rm);
  return row;
}
function syncStageButtons() {
  const rows = $('e-stages').children.length;
  $('e-addstage').disabled = rows >= MAX_STAGES;
  Array.from($('e-stages').children).forEach(r => { const b = r.querySelector('button'); if (!b.title) b.disabled = rows <= 1; });
}
function renderEditor() {
  const m = ed.model, locked = repoStageIds(m);
  $('e-default').hidden = ed.source !== 'default';
  $('e-stages').replaceChildren(...(m.stages || []).map(st => stageRow(st, locked.has(st.id))));
  $('e-code').value = (m.code_types || []).join(', ');
  $('e-untyped').value = m.untyped || 'code';
  const repos = m.repos && Object.keys(m.repos).length ? JSON.stringify(m.repos, null, 2) : '';
  $('e-repos').textContent = repos; $('e-repos-box').hidden = !repos;
  syncStageButtons();
}
const csv = text => text.split(',').map(x => x.trim()).filter(Boolean);
function readEditor() {
  const m = structuredClone(ed.model);
  m.stages = Array.from($('e-stages').children).map(r => {
    const get = f => r.querySelector('[data-f=' + f + ']').value.trim();
    const st = {id: get('id'), label: get('label'), branches: csv(get('branches'))};
    if (get('tag')) st.tag = get('tag');
    return st;
  });
  m.code_types = csv($('e-code').value);
  m.untyped = $('e-untyped').value;
  return m;
}
function closeEditor() { $('editor').hidden = true; }
async function openEditor() {
  $('editor').hidden = false; $('e-err').textContent = '';
  try {
    const r = await api('/api/delivery-model?project=' + enc());
    ed.model = r.model; ed.source = r.source; renderEditor();
  } catch (e) { $('e-err').textContent = e.message; }
}
async function saveEditor() {
  $('e-err').textContent = '';
  try {
    const r = await fetch('/api/delivery-model?project=' + enc(), {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(readEditor())});
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(body.error || r.statusText);
    ed.model = body.model; ed.source = body.source; renderEditor();
    closeEditor();
    banner([{text: 'Livraison : résolution en cours…'}]);   // the server queued the run before answering
    pollDelivery();
  } catch (e) { $('e-err').textContent = e.message; }
}
$('modelbtn').onclick = openEditor;
$('e-close').onclick = closeEditor;
$('e-save').onclick = saveEditor;
$('e-addstage').onclick = () => {
  if ($('e-stages').children.length >= MAX_STAGES) return;
  $('e-stages').append(stageRow({id: '', label: '', branches: []}, false)); syncStageButtons();
};

// the graph glyph of a card, inside the iframe, asks to unroll that card's neighbours
window.addEventListener('message', ev => {
  if (ev.source !== $('view').contentWindow || ev.origin !== location.origin) return;
  const id = ev.data && ev.data.linearExpand; if (typeof id !== 'string' || !id) return;
  if (!state.expanded.includes(id)) state.expanded.push(id);
  state.focus = id; draw(false);
});
</script></body></html>
"""
