"""delivery — where each ticket's work has landed, and the project's activity curve (stdlib only).

Two deterministic facts the page shows next to Linear's own state, never left to a judgment:

* delivery   Linear attaches the pull requests (Bitbucket or GitHub) of a ticket. For each one, its
             provider says whether it is merged and with which commit, and whether that commit is
             contained in the staging / production branch (Bitbucket: `merge-base/<commit>..<branch>`;
             GitHub, through `gh api`: `compare/<commit>...<branch>`). A provider is a small class,
             see `Provider`.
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
`tag` glob is given, in a tag matching it (Bitbucket: its latest matching tag, tags being assumed to move forward
on one branch; GitHub: any matching tag, up to 30 candidates, its API not ordering tags). A project with a single branch declares a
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
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MODEL_FORMAT = "delivery-model/1"
BASE_LEVELS = ("none", "open", "merged")                  # below every stage, lowest first
BASE_LABELS = {"none": "Sans PR", "open": "PR ouverte (code pas mergé)", "merged": "Mergé, aucune étape atteinte"}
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
    # Ids a stage may not take: the fixed levels, plus the template's own not-delivered buckets
    # (a stage called "done" would collide with "done without code").
    reserved = BASE_LEVELS + ("done", "started", "todo")
    override_keys = ("branches", "tag")                  # what a per-repository override may change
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
        if not (isinstance(sid, str) and STAGE_ID_RE.match(sid)) or sid in reserved or sid in seen:
            errors.append("%s.id must be a unique string, lowercase [a-z0-9_-] and not one of %s"
                          % (where, "/".join(reserved)))
        if isinstance(sid, str):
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
    out = {"format": MODEL_FORMAT, "code_types": code_types, "untyped": untyped, "stages": clean}
    origins = raw.get("origins")
    if origins is not None:
        if not (isinstance(origins, list) and all(isinstance(o, str) and parse_origin(o) for o in origins)):
            raise ValueError("origins must be a list of `owner/repo`, `github:owner/repo` or repository URLs")
        out["origins"] = origins
    repos = raw.get("repos")
    if repos is not None:
        if not isinstance(repos, dict):
            raise ValueError("repos must map a repository name to per-stage overrides")
        ids = {c["id"] for c in clean}
        problems, kept = [], {}
        for name, ov in repos.items():
            if not isinstance(ov, dict):
                problems.append("repos[%s] must map existing stage ids to {branches, tag} objects" % name)
                continue
            kept[name] = {}
            for sid, patch in ov.items():
                at = "repos[%s].%s" % (name, sid)
                if sid not in ids or not isinstance(patch, dict):
                    problems.append("%s must be a {branches, tag} object of an existing stage id" % at)
                    continue
                extra = sorted(k for k in patch if k not in override_keys)
                if extra:
                    problems.append("%s may only set branches and tag, not %s" % (at, ", ".join(map(str, extra))))
                if "branches" in patch and not (isinstance(patch["branches"], list) and patch["branches"]
                                                and all(isinstance(b, str) and b for b in patch["branches"])):
                    problems.append("%s.branches must be a non-empty list of branch names" % at)
                if "tag" in patch and not (isinstance(patch["tag"], str) and patch["tag"]):
                    problems.append("%s.tag must be a tag glob such as v*" % at)
                kept[name][sid] = {k: patch[k] for k in override_keys if k in patch}
        if problems:
            raise ValueError("\n".join(problems))
        repos = kept
        out["repos"] = repos
    return out


def stages_for(model, ref):
    """The model's stages, with the per-repository override (model["repos"][<repo or owner/repo>]) applied.

    Stage ids and order stay global so levels compare across repositories; only the branches
    and tag that mean "reached" change. Made-up example: mail-manager releases from `release`
    instead of `main` -> {"repos": {"modelo-mail-manager": {"prod": {"branches": ["release"]}}}}."""
    repos = model.get("repos") or {}
    ov = repos.get("%s/%s" % ref) or repos.get(ref[1]) or {}
    return [dict(st, **ov.get(st["id"], {})) for st in model["stages"]]


def levels_of(model):
    return BASE_LEVELS + tuple(s["id"] for s in model["stages"])


def labels_of(model):
    return dict(BASE_LABELS, **{s["id"]: s["label"] for s in model["stages"]})


DEFAULT_CREDS = Path.home() / ".config" / "modelo-workspace" / "bitbucket"
MAX_TAG_CANDIDATES = 30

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


class ProviderUnavailable(Exception):
    """The provider cannot be used for the rest of the run (`gh` absent or not logged in, Bitbucket answering
    401/403/429/5xx or unreachable). The caller records it and the other providers carry on."""


class Provider:
    """What a Git host must offer to place a pull request. A provider is a small class:

    * class attributes `kind`, `url_re` (groups: owner, repo, number) and `url_fmt` (owner, repo, number);
    * `from_environment()`  an instance, or None when it cannot be used (no credentials, no CLI);
    * `pull_request(ref, number)`  {"state": OPEN|MERGED|DECLINED|..., "dest": branch|None,
      "commit": merge commit sha|None}, or None when the pull request is unreadable;
    * `tag_commits(ref, glob)`  commits of the tags matching the glob (a stage tests each of them);
    * `contains(ref, commit, branch)`  True when `commit` is an ancestor of (or is) `branch` (or a commit).

    `ref` is (owner, repo). Register the class in PROVIDER_CLASSES to make its URLs resolvable.
    """
    kind = ""
    url_re = None
    url_fmt = ""
    forge_prefix = ""      # repo key prefix in the forge MCP ("" for Bitbucket `WS/REPO`, "github:" for GitHub)
    web_fmt = ""           # repository web URL (owner, repo): the origin carried by the page
    unavailable_reason = "not available"

    @classmethod
    def from_environment(cls, creds_path=None):
        raise NotImplementedError

    def pull_request(self, ref, number):
        raise NotImplementedError

    def tag_commits(self, ref, glob):
        raise NotImplementedError

    def contains(self, ref, commit, branch):
        raise NotImplementedError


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


class Bitbucket(Provider):
    """Bitbucket Cloud REST, read-only, cached; `get` returns the JSON, or None for a 404 (anything else that
    is not a success raises ProviderUnavailable)."""
    kind = "bitbucket"
    url_re = re.compile(r"^https?://bitbucket\.org/([^/]+)/([^/]+)/pull-requests/(\d+)")
    url_fmt = "https://bitbucket.org/%s/%s/pull-requests/%d"
    web_fmt = "https://bitbucket.org/%s/%s"
    unavailable_reason = "no credentials (BB_EMAIL, BB_TOKEN)"
    API = "https://api.bitbucket.org/2.0"

    def __init__(self, email, token, api=API):
        self.auth = "Basic " + base64.b64encode(("%s:%s" % (email, token)).encode()).decode()
        self.api, self.cache = api, {}

    @classmethod
    def from_environment(cls, creds_path=None):
        creds = load_credentials(creds_path)
        return cls(*creds) if creds else None

    def get(self, path):
        if path in self.cache:
            return self.cache[path]
        req = urllib.request.Request(self.api + path, headers={"Authorization": self.auth})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code != 404:                       # 401/403 credentials, 429 quota, 5xx outage: nothing more to ask
                raise ProviderUnavailable("Bitbucket answered HTTP %d for %s" % (exc.code, path.split("?")[0]))
            data = None
        except urllib.error.URLError as exc:
            raise ProviderUnavailable("cannot reach Bitbucket: %s" % exc.reason)
        except (OSError, ValueError) as exc:          # read timeout, connection reset, a body that is not JSON
            raise ProviderUnavailable("Bitbucket answered unusably (%s)" % type(exc).__name__)
        self.cache[path] = data
        return data

    def pull_request(self, ref, number):
        ws, repo = ref
        info = self.get("/repositories/%s/%s/pullrequests/%d?fields=state,draft,destination.branch.name,merge_commit.hash"
                        % (ws, repo, number))
        if info is None:
            return None
        return {"state": info.get("state"),
                "dest": ((info.get("destination") or {}).get("branch") or {}).get("name"),
                "commit": (info.get("merge_commit") or {}).get("hash")}

    def tag_commits(self, ref, glob):
        """The commit of the most recent tag matching `glob` (tags are assumed to move forward on one branch)."""
        ws, repo = ref
        data = self.get("/repositories/%s/%s/refs/tags?sort=-target.date&pagelen=100&fields=values.name,values.target.hash"
                        % (ws, repo))
        for tag in (data or {}).get("values", []):
            if fnmatch.fnmatchcase(tag.get("name", ""), glob):
                sha = (tag.get("target") or {}).get("hash")
                return [sha] if sha else []
        return []

    def contains(self, ref, commit, branch):
        """The merge base of a commit and a branch is the commit itself when it is an ancestor."""
        ws, repo = ref
        base = self.get("/repositories/%s/%s/merge-base/%s..%s?fields=hash"
                        % (ws, repo, commit, urllib.parse.quote(branch, safe="")))
        return bool(base) and base["hash"].startswith(commit[:12])


def run_gh(argv):
    """Default runner of the GitHub provider: (returncode, stdout, stderr). A missing `gh` raises FileNotFoundError."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", timeout=60)
    except subprocess.TimeoutExpired:
        return 1, "", "gh timed out"
    return done.returncode, done.stdout, done.stderr


GITHUB_API = "https://api.github.com"


class _SameHostRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only within the API host, so the Authorization header never travels elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(urllib.parse.urljoin(req.full_url, newurl))
        if (old.scheme, old.netloc) != (new.scheme, new.netloc):
            return None                               # surfaces as an HTTPError, which the runner reports
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github_api_runner(token, api=GITHUB_API, timeout=60):
    """A runner for GitHub without the `gh` CLI (the serve container has none): `runner(["gh", "api", path])`
    -> (returncode, stdout, stderr) from `<api>/<path>` with `Authorization: Bearer <token>`.

    Same contract as the Bitbucket client: a 404 is an answer (code 1, "HTTP 404"; the provider reads it as
    "not found"); 401/403/429/5xx, any other non-success status, a timeout, a network error raise
    ProviderUnavailable HERE (the `gh` path has to infer it from stderr). Messages carry the path without its
    query string and never the token."""
    opener = urllib.request.build_opener(_SameHostRedirects)

    def runner(argv):
        path = argv[2]
        req = urllib.request.Request(api.rstrip("/") + "/" + path.lstrip("/"), headers={
            "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "linear-project-artifact-delivery"})
        shown = path.split("?")[0]
        try:
            with opener.open(req, timeout=timeout) as resp:
                return 0, resp.read().decode("utf-8", "replace"), ""
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 404:
                return 1, "", "HTTP 404: Not Found"
            raise ProviderUnavailable("GitHub answered HTTP %d for %s" % (exc.code, shown)) from None
        except urllib.error.URLError as exc:
            raise ProviderUnavailable("cannot reach GitHub: %s" % exc.reason) from None
        except OSError as exc:                        # read timeout, connection reset
            raise ProviderUnavailable("GitHub answered unusably (%s) for %s" % (type(exc).__name__, shown)) from None
    return runner


class GitHub(Provider):
    """GitHub through the `gh` CLI (`gh api`), or through the REST API with GH_TOKEN when `gh` is absent;
    read-only, cached; the CLI uses whatever it is logged in with."""
    kind = "github"
    url_re = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/pull/(\d+)")
    url_fmt = "https://github.com/%s/%s/pull/%d"
    forge_prefix = "github:"
    web_fmt = "https://github.com/%s/%s"
    unavailable_reason = "neither `gh` on PATH nor GH_TOKEN set, or not authenticated (gh auth login, GH_TOKEN)"
    AUTH_HINTS = ("gh auth login", "GH_TOKEN", "GITHUB_TOKEN", "HTTP 401", "authentication")

    def __init__(self, runner=run_gh):
        self.runner, self.cache = runner, {}

    @classmethod
    def from_environment(cls, creds_path=None):
        if shutil.which("gh"):
            return cls()
        token = os.environ.get("GH_TOKEN")
        return cls(runner=github_api_runner(token)) if token else None

    def get(self, path):
        """JSON of `gh api <path>`; None when this one call fails (404 included). ProviderUnavailable without gh or login."""
        if path in self.cache:
            return self.cache[path]
        try:
            code, out, err = self.runner(["gh", "api", path])
        except FileNotFoundError:
            raise ProviderUnavailable("`gh` not found on PATH")
        data = None
        if code == 0:
            try:
                data = json.loads(out)
            except ValueError:
                data = None
        elif "404" not in err and "Not Found" not in err and any(h in err for h in self.AUTH_HINTS):
            raise ProviderUnavailable("gh is not authenticated")
        self.cache[path] = data
        return data

    def pull_request(self, ref, number):
        owner, repo = ref
        info = self.get("repos/%s/%s/pulls/%d" % (owner, repo, number))
        if not info:
            return None
        if info.get("merged"):
            state = "MERGED"
        elif info.get("state") == "open":
            state = "OPEN"
        else:
            state = "DECLINED"
        return {"state": state, "dest": (info.get("base") or {}).get("ref"), "commit": info.get("merge_commit_sha")}

    def tag_commits(self, ref, glob):
        """Commits of every tag matching `glob`: the API gives no reliable newest-first order, so a stage accepts any."""
        owner, repo = ref
        tags = self.get("repos/%s/%s/tags?per_page=100" % (owner, repo)) or []
        return [(t.get("commit") or {}).get("sha") for t in tags
                if fnmatch.fnmatchcase(t.get("name", ""), glob) and (t.get("commit") or {}).get("sha")]

    def contains(self, ref, commit, branch):
        """The branch contains the commit when comparing commit...branch finds the branch ahead of it or identical."""
        owner, repo = ref
        cmp = self.get("repos/%s/%s/compare/%s...%s" % (owner, repo, commit, urllib.parse.quote(branch, safe="/")))
        return bool(cmp) and cmp.get("status") in ("ahead", "identical")


PROVIDER_CLASSES = (Bitbucket, GitHub)      # add a provider here: its url_re is then recognised


def parse_pr_url(url):
    """(kind, owner, repo, number) of a pull request URL a registered provider recognises, else None."""
    for cls in PROVIDER_CLASSES:
        m = cls.url_re.match(url or "")
        if m:
            return (cls.kind, m.group(1), m.group(2), int(m.group(3)))
    return None


def parse_origin(text):
    """(kind, owner, repo) of a declared origin: `owner/repo` (Bitbucket), `github:owner/repo`, or a repository /
    pull request URL a registered provider recognises; None when it is none of these."""
    text = (text or "").strip()
    for cls in PROVIDER_CLASSES:
        m = re.match(r"^https?://%s/([^/]+)/([^/#?]+?)(?:\.git)?(?:[/#?].*)?$" % re.escape(cls.web_fmt.split("/")[2]), text)
        if m:
            return (cls.kind, m.group(1), m.group(2))
        if cls.forge_prefix and text.startswith(cls.forge_prefix):
            m = re.match(r"^([^/\s]+)/([^/\s]+)$", text[len(cls.forge_prefix):])
            return (cls.kind, m.group(1), m.group(2)) if m else None
    m = re.match(r"^([^/:\s]+)/([^/:\s]+)$", text)
    return ("bitbucket", m.group(1), m.group(2)) if m else None


def origins_of(model, attachments):
    """{"owner/repo": {"key", "kind", "url"}} for every repository the page may ask the forge MCP about.

    The origins are what a viewer's local forge MCP matches against its own clones: no disk path, no secret.
    Sources: the PR URLs attached to the tickets, then the model's declared `origins` (they add; they never remove)."""
    found = {}
    for urls in attachments.values():
        for u in urls:
            p = parse_pr_url(u)
            if p:
                found["%s/%s" % p[1:3]] = p[:3]
    for text in model.get("origins") or []:
        p = parse_origin(text)
        if p:
            found.setdefault("%s/%s" % p[1:], p)
    out = {}
    for name, (kind, owner, repo) in sorted(found.items()):
        cls = next(c for c in PROVIDER_CLASSES if c.kind == kind)
        out[name] = {"key": "%s%s/%s" % (cls.forge_prefix, owner, repo), "kind": kind, "url": cls.web_fmt % (owner, repo)}
    return out


def pr_url(kind, owner, repo, number):
    for cls in PROVIDER_CLASSES:
        if cls.kind == kind:
            return cls.url_fmt % (owner, repo, number)
    return None


class Clients:
    """One lazily built provider per kind. `factories` {kind: callable() -> provider or None} replaces the defaults (tests).

    A provider that cannot be used is recorded one of two ways, never both:
    * `not_configured`  kinds with no factory or whose factory returned None (no credentials, no `gh`);
    * `failed`          {kind: reason} for providers that broke while running (Bitbucket 401, `gh` logged out)."""

    def __init__(self, creds_path=None, factories=None):
        self.factories = factories if factories is not None else {
            cls.kind: (lambda cls=cls: cls.from_environment(creds_path)) for cls in PROVIDER_CLASSES}
        self.built, self.warned = {}, set()
        self.not_configured, self.failed = set(), {}

    def get(self, kind, quiet=False):
        """The provider of `kind`, or None when unavailable (warned once on stderr unless `quiet`)."""
        if kind in self.failed:
            return None
        if kind not in self.built:
            factory = self.factories.get(kind)
            self.built[kind] = factory() if factory else None
            if self.built[kind] is None:
                self.not_configured.add(kind)
        if self.built[kind] is None and not quiet:
            self.warn(kind, "not configured: %s" % self.reason_not_configured(kind))
        return self.built[kind]

    @staticmethod
    def reason_not_configured(kind):
        return next((c for c in PROVIDER_CLASSES if c.kind == kind), Provider).unavailable_reason

    def mark_unavailable(self, kind, reason=None):
        """Record a runtime failure: the provider is dropped for the rest of the run."""
        self.built[kind] = None
        self.not_configured.discard(kind)
        self.failed[kind] = reason or "failed"
        self.warn(kind, "failed at runtime: %s" % self.failed[kind])

    def warn(self, kind, why):
        if kind not in self.warned:
            self.warned.add(kind)
            print("warning: %s provider unavailable (%s); its pull requests are not resolved" % (kind, why), file=sys.stderr)

    def why_unavailable(self, kind):
        """"runtime_failure" or "not_configured", for a provider `get` returned None for."""
        return "runtime_failure" if kind in self.failed else "not_configured"

    def any_available(self):
        return any(self.get(kind, quiet=True) is not None for kind in self.factories)


def stage_reached(provider, ref, commit, stage, branches=None):
    """Whether `commit` reached `stage`. `branches` {branch: bool} are answers already measured (no provider call
    for them); a branch missing from it is asked."""
    held = branches if branches is not None else {}
    if not any(held[b] if b in held else provider.contains(ref, commit, b) for b in stage["branches"]):
        return False
    if not stage.get("tag"):
        return True
    return any(provider.contains(ref, commit, t) for t in provider.tag_commits(ref, stage["tag"])[:MAX_TAG_CANDIDATES])


def pr_level(pr, clients, model):
    """The level of one pull request, with what was measured."""
    kind, owner, repo, number = pr
    ref = (owner, repo)
    entry = {"repo": "%s/%s" % ref, "id": number, "url": pr_url(kind, owner, repo, number)}
    provider = clients.get(kind)
    if provider is None:
        return dict(entry, state="UNKNOWN", level=None, note="provider unavailable", unavailable=clients.why_unavailable(kind))
    try:
        info = provider.pull_request(ref, number)
        if info is None:
            return dict(entry, state="UNKNOWN", level=None, note="pull request not readable")
        state = info.get("state")
        entry.update(state=state, dest=info.get("dest"))
        if state in ("DECLINED", "SUPERSEDED"):
            return dict(entry, level=None)           # abandoned work says nothing about delivery
        if state == "OPEN":
            return dict(entry, level="open")
        commit = info.get("commit")
        if not commit:
            return dict(entry, level="merged", note="merged without a merge commit; branches not checked")
        stages = stages_for(model, ref)
        branches = {}                                # every branch the stages name, each asked once
        for stage in stages:
            for b in stage["branches"]:
                if b not in branches:
                    branches[b] = bool(provider.contains(ref, commit, b))
        level, reached = "merged", {}
        for stage in stages:                         # ascending: the highest hit wins
            reached[stage["id"]] = stage_reached(provider, ref, commit, stage, branches)
            if reached[stage["id"]]:
                level = stage["id"]
    except ProviderUnavailable as exc:
        clients.mark_unavailable(kind, str(exc))
        return dict(entry, state="UNKNOWN", level=None, note="provider unavailable", unavailable="runtime_failure")
    return dict(entry, level=level, commit=commit[:12], branches=branches, stages=reached)


def ticket_delivery(urls, clients, model):
    prs = [p for p in (parse_pr_url(u) for u in urls) if p]
    seen, found = set(), []
    for p in prs:
        if p not in seen:
            seen.add(p)
            found.append(pr_level(p, clients, model))
    live = [e["level"] for e in found if e.get("level")]
    if not live:
        return {"level": "none", "partial": False, "prs": found}
    order = levels_of(model)
    ranks = [order.index(l) for l in live]
    return {"level": order[min(ranks)], "partial": min(ranks) != max(ranks), "prs": found}


def resolve(attachments, clients, model):
    """{identifier: delivery} for {identifier: [attachment urls]}."""
    return {i: ticket_delivery(urls, clients, model) for i, urls in sorted(attachments.items())}


def is_code(type_name, model, has_pr=False):
    """True when a ticket counts as code: it carries a live PR, else its type is a code type (case-insensitive),
    else (no type) the model's `untyped` default says so."""
    if has_pr:
        return True
    if type_name:
        return type_name.lower() in [t.lower() for t in model["code_types"]]
    return model.get("untyped", "code") != "other"


def has_live_pr(delivery_entry):
    return bool(delivery_entry) and any(p.get("level") for p in delivery_entry.get("prs") or [])


def rollup(nodes, deliveries, model):
    """Deliveries with parent tickets rolled up from their sub-issues. Pure, no I/O.

    nodes       {id: {"type": name|None, "parent": id|None}}
    deliveries  {id: delivery dict}; an id with none counts as {"level": "none", ...}

    A ticket with live PRs of its own keeps its delivery. Otherwise, with sub-issues, its level is the LOWEST
    level over its code children (a code child with no PR counts as "none"; non-code children are ignored),
    `partial` when they differ, and it carries `"via": "children"`, `"children": [ids]` with `prs` left empty.
    Recursive (a child that is itself a parent is resolved first) and cycle-safe.
    """
    order = levels_of(model)
    none = {"level": "none", "partial": False, "prs": []}
    kids = {}
    for ident, n in nodes.items():
        parent = n.get("parent")
        if parent in nodes and parent != ident:
            kids.setdefault(parent, []).append(ident)
    done, visiting = {}, set()

    def resolve_one(ident):
        if ident in done:
            return done[ident]
        own = deliveries.get(ident) or none
        if has_live_pr(own) or not kids.get(ident):
            done[ident] = own
            return own
        visiting.add(ident)
        used = []
        for child in sorted(kids[ident]):
            if child in visiting:
                continue                                        # cycle: this edge says nothing
            entry = resolve_one(child)
            if is_code(nodes[child].get("type"), model, has_live_pr(entry)) or entry.get("via") == "children":
                used.append((child, entry))
        visiting.discard(ident)
        if not used:
            done[ident] = own
            return own
        ranks = [order.index(e.get("level")) if e.get("level") in order else 0 for _, e in used]
        done[ident] = {"level": order[min(ranks)], "partial": min(ranks) != max(ranks), "prs": [],
                       "via": "children", "children": [c for c, _ in used]}
        return done[ident]

    return {ident: resolve_one(ident) for ident in nodes}


def fetch_extras(linear_deps, workspace, slug, api_url=None):
    """Per issue of the project: its attachment urls and its lifecycle timestamps (one paged read).
    `api_url` overrides the Linear endpoint (the serve daemon's --api-url)."""
    key = linear_deps.api_key(workspace)
    api = api_url or linear_deps.API_URL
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
