#!/usr/bin/env python3
"""Deterministic check of the PR <-> Linear ticket links, in both directions.

  pr      a PR description links its tickets as markdown `[KEY](<issue url>)`, and each
          such ticket has the PR among its attachments (Linear's "Resources").
  issues  every code ticket that is done has a git-host PR/MR URL among its attachments.

Exit code: 0 no finding, 1 findings, 2 usage / API / other error. Python 3 standard library only;
`gh` is needed only for `pr --pr`. `--issues-json FILE` replaces every Linear call (offline, dry run).
"""
import argparse
import json
import re
import subprocess
import sys
import time
import os

# `python -I` drops the script's directory from sys.path; the sibling module needs it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import linear_deps  # noqa: E402

DEFAULT_TYPES = ("Technical task", "Bug")
KEY_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*-\d+\b")
FENCE_RE = re.compile(r"(```|~~~).*?(\1|\Z)", re.S)
TRAILER_RE = re.compile(r"^\s*(?:Refs|Part of|Fixes)\s*:?\s*(.+)$", re.I | re.M)
GIT_PR_RE = re.compile(
    r"https?://[^\s)\]>\"']*?(?:github\.com/[^/\s]+/[^/\s]+/pull/\d+"
    r"|/-/merge_requests/\d+"
    r"|bitbucket\.org/[^/\s]+/[^/\s]+/pull-requests/\d+)", re.I)
URL_RE = re.compile(r"https?://[^\s)\]>\"']+")

QUERY_ISSUE = """
query($id: String!) {
  issue(id: $id) {
    identifier url description
    state { name type }
    labels(first: 10) { nodes { name parent { name } } }
    children(first: 50) { nodes { identifier labels(first: 10) { nodes { name parent { name } } } } }
    attachments(first: 50) { nodes { url title sourceType } }
  }
}"""
QUERY_PROJECT_ISSUES = """
query($id: String!, $after: String) {
  project(id: $id) {
    issues(first: 25, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        identifier url description
        state { name type }
        labels(first: 10) { nodes { name parent { name } } }
        children(first: 50) { nodes { identifier labels(first: 10) { nodes { name parent { name } } } } }
        attachments(first: 50) { nodes { url title sourceType } }
      }
    }
  }
}"""


class Usage(Exception):
    """A usage, API or environment error: exit code 2."""


# ---------------------------------------------------------------- pure helpers

def strip_fences(text):
    return FENCE_RE.sub(" ", text or "")


def extract_key_sources(pr):
    """Ordered dict key -> set of sources. Keys are upper-cased and in order of appearance.
    Sources: "branch" and "trailer" are strong (the author named a ticket on purpose);
    "title" and "body" are weak (things like UTF-8 or SHA-256 match the key shape)."""
    found = {}

    def add(text, source):
        for m in KEY_RE.finditer(text or ""):
            found.setdefault(m.group(0).upper(), set()).add(source)

    add(pr.get("headRefName"), "branch")
    add(pr.get("title"), "title")
    add(strip_fences(pr.get("body")), "body")
    for c in pr.get("commits") or []:
        text = "%s\n%s" % (c.get("messageHeadline") or "", c.get("messageBody") or "")
        for m in TRAILER_RE.finditer(strip_fences(text)):
            add(m.group(1), "trailer")
    return found


def is_strong(sources):
    return bool(set(sources) & {"branch", "trailer"})


def extract_keys(pr):
    """Issue keys of a PR document, upper-cased, deduplicated, in order of appearance."""
    return list(extract_key_sources(pr))


def has_markdown_link(body, key):
    """`[KEY](https://linear.app/<ws>/issue/KEY...)`: visible text is the key, URL is that issue."""
    pattern = re.compile(r"\[%s\]\(\s*<?https://linear\.app/[^/\s)]+/issue/%s(?:[/?#][^)\s>]*)?>?\s*\)"
                         % (re.escape(key), re.escape(key)))
    return bool(pattern.search(strip_fences(body)))


def normalize_url(url):
    """Lower-case URL without query, fragment, trailing slash, trailing /files or /commits."""
    u = (url or "").strip().split("#", 1)[0].split("?", 1)[0].rstrip("/")
    u = re.sub(r"/(files|commits)$", "", u)
    return u.rstrip("/").lower()


def labels_of(issue):
    return linear_deps.gql_labels(issue)


def type_of(issue):
    return linear_deps.ticket_type(labels_of(issue))


def children_types(issue):
    return [linear_deps.ticket_type(labels_of(c)) for c in ((issue.get("children") or {}).get("nodes") or [])]


def exempt_from_attachment(issue, ttype):
    """A Bug whose Technical-task children carry the PRs."""
    return ttype == "Bug" and "Technical task" in children_types(issue)


def attachment_urls(issue):
    return [a.get("url") or "" for a in ((issue.get("attachments") or {}).get("nodes") or [])]


def finding(fid, ticket, message):
    return {"id": fid, "ticket": ticket, "message": message}


# ---------------------------------------------------------------- the two checks

def attachment_finding(key, issue, pr_url):
    """None when the PR is among the issue's attachments, else the finding."""
    target = normalize_url(pr_url)
    if any(normalize_url(u) == target for u in attachment_urls(issue)):
        return None
    detail = ""
    if any(normalize_url(u) == target for u in URL_RE.findall(issue.get("description") or "")):
        detail = " (only in description)"
    return finding("issue-lacks-pr-attachment", key,
                   "%s has no attachment for the PR %s%s" % (key, pr_url, detail))


def check_pr(pr, fetch, types=DEFAULT_TYPES, retries=0, wait=0, sleep=None, require_ticket=False):
    """Findings and skipped notes for one PR document. `fetch(key)` returns the issue or None."""
    sleep = sleep or time.sleep
    findings, skipped = [], []
    body, pr_url = pr.get("body") or "", pr.get("url") or ""
    pending = {}  # key -> issue, for the async attachment check
    checked = 0
    for key, sources in extract_key_sources(pr).items():
        issue = fetch(key)
        if issue is None:
            if is_strong(sources):
                findings.append(finding("issue-not-found", key, "%s: no such Linear issue" % key))
            else:
                skipped.append("%s ignored: no such Linear issue, probably not a ticket" % key)
            continue
        ttype = type_of(issue)
        if ttype not in types:
            skipped.append("%s skipped (type %s)" % (key, ttype or "none"))
            continue
        checked += 1
        if not has_markdown_link(body, key):
            findings.append(finding(
                "pr-body-lacks-link", key,
                "the PR description has no markdown link [%s](%s)" % (key, issue.get("url") or "<issue url>")))
        if not exempt_from_attachment(issue, ttype):
            pending[key] = issue
    attach = {}
    for attempt in range(retries + 1):
        if attempt:
            sleep(wait)
            for key in list(pending):
                fresh = fetch(key)
                if fresh is not None:
                    pending[key] = fresh
        attach = {k: attachment_finding(k, i, pr_url) for k, i in pending.items()}
        pending = {k: i for k, i in pending.items() if attach[k] is not None}
        if not pending:
            break
    findings.extend(f for f in attach.values() if f is not None)
    if require_ticket and not checked:
        findings.append(finding("pr-names-no-ticket", "-",
                                "the PR cites no Technical task or Bug ticket"))
    return findings, skipped


def check_done(issues, types=DEFAULT_TYPES, states=("completed",)):
    findings, skipped = [], []
    for key, issue in issues.items():
        state = (issue.get("state") or {}).get("type")
        if state not in states:
            skipped.append("%s skipped (state %s)" % (key, state or "none"))
            continue
        ttype = type_of(issue)
        if ttype not in types:
            skipped.append("%s skipped (type %s)" % (key, ttype or "none"))
            continue
        if exempt_from_attachment(issue, ttype):
            skipped.append("%s skipped (Bug fixed through its Technical-task children)" % key)
            continue
        if any(GIT_PR_RE.search(u) for u in attachment_urls(issue)):
            continue
        detail = " (only in description)" if GIT_PR_RE.search(issue.get("description") or "") else ""
        findings.append(finding("done-ticket-lacks-pr-attachment", key,
                                "%s is done but has no git-host PR/MR attachment%s" % (key, detail)))
    return findings, skipped


# ---------------------------------------------------------------- data sources

def load_issues_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Usage("cannot read --issues-json %s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise Usage("--issues-json must hold an object KEY -> issue")
    return {k.upper(): v for k, v in data.items()}


def live_fetcher(workspace, api_url):
    key = _api_key(workspace)

    def fetch(ident):
        try:
            node = linear_deps.gql(api_url, key, QUERY_ISSUE, {"id": ident})["issue"]
        except SystemExit as exc:
            if "not found" in str(exc.code).lower():
                return None
            raise Usage(str(exc.code))
        return node
    return fetch


def _api_key(workspace):
    try:
        return linear_deps.api_key(workspace)
    except SystemExit as exc:
        raise Usage(str(exc.code))


def live_project_issues(project_url, workspace, api_url):
    ws, slug = _parse_project(project_url)
    workspace = workspace or ws
    key = _api_key(workspace)
    try:
        nodes = linear_deps.gql(api_url, key, linear_deps.QUERY_PROJECT_BY_FILTER, {"slug": slug})["projects"]["nodes"]
        project = nodes[0] if nodes else linear_deps.gql(
            api_url, key, linear_deps.QUERY_PROJECT_BY_ID, {"id": slug}).get("project")
        if project is None:
            raise Usage("project not found for slug id %r" % slug)
        out, after = {}, None
        while True:
            page = linear_deps.gql(api_url, key, QUERY_PROJECT_ISSUES,
                                   {"id": project["id"], "after": after})["project"]["issues"]
            for n in page["nodes"]:
                out[n["identifier"].upper()] = n
            if not page["pageInfo"]["hasNextPage"]:
                return out
            after = page["pageInfo"]["endCursor"]
    except SystemExit as exc:
        raise Usage(str(exc.code))


def _parse_project(url):
    try:
        return linear_deps.parse_project_url(url)
    except SystemExit as exc:
        raise Usage(str(exc.code))


def gh_pr_json(pr, repo):
    cmd = ["gh", "pr", "view", pr, "--json", "title,body,headRefName,url,commits"]
    if repo:
        cmd += ["--repo", repo]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise Usage("the GitHub CLI `gh` is not installed; use --pr-json FILE instead")
    if proc.returncode != 0:
        raise Usage("gh pr view failed: %s" % proc.stderr.strip())
    return json.loads(proc.stdout)


# ---------------------------------------------------------------- CLI

def parse_types(text):
    return tuple(t.strip() for t in text.split(",") if t.strip()) if text else DEFAULT_TYPES


def build_parser():
    p = argparse.ArgumentParser(description="Check the PR <-> Linear ticket links.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--workspace", help="Linear workspace whose key to use (~/.config/linear/<workspace>.env)")
        sp.add_argument("--types", help="comma-separated code ticket types (default: Technical task,Bug)")
        sp.add_argument("--json", action="store_true", help="machine output")
        sp.add_argument("--issues-json", help="file KEY -> issue document; replaces every Linear call")
        sp.add_argument("--api-url", default=linear_deps.API_URL, help=argparse.SUPPRESS)

    pr = sub.add_parser("pr", help="check one PR against its tickets")
    pr.add_argument("--pr-json", help="`gh pr view --json title,body,headRefName,url,commits` document")
    pr.add_argument("--pr", help="PR url or number (needs gh)")
    pr.add_argument("--repo", help="owner/name, with --pr")
    pr.add_argument("--require-ticket", action="store_true",
                    help="fail (pr-names-no-ticket) when the PR cites no code ticket")
    pr.add_argument("--retries", type=int, default=0, help="re-fetch the attachments N more times (async Git integration)")
    pr.add_argument("--wait", type=float, default=0, help="seconds between retries")
    common(pr)

    iss = sub.add_parser("issues", help="check that done code tickets carry a git-host PR attachment")
    iss.add_argument("--issues", nargs="+", metavar="KEY")
    iss.add_argument("--project", help="Linear project url")
    iss.add_argument("--states", default="completed", help="comma-separated Linear state types (default: completed)")
    common(iss)
    return p


def run(args, sleep=None):
    types = parse_types(args.types)
    offline = load_issues_json(args.issues_json) if args.issues_json else None
    if args.cmd == "pr":
        if args.pr_json:
            try:
                with open(args.pr_json, encoding="utf-8") as fh:
                    pr = json.load(fh)
            except (OSError, ValueError) as exc:
                raise Usage("cannot read --pr-json %s: %s" % (args.pr_json, exc))
        elif args.pr:
            pr = gh_pr_json(args.pr, args.repo)
        else:
            raise Usage("pr needs --pr-json FILE or --pr <url-or-number>")
        fetch = (lambda k: offline.get(k.upper())) if offline is not None else live_fetcher(args.workspace, args.api_url)
        return check_pr(pr, fetch, types, args.retries, args.wait, sleep, args.require_ticket)
    states = tuple(s.strip() for s in args.states.split(",") if s.strip())
    if args.issues:
        keys = [k.upper() for k in args.issues]
        if offline is not None:
            issues = {k: offline[k] for k in keys if k in offline}
            missing = [k for k in keys if k not in offline]
        else:
            fetch = live_fetcher(args.workspace, args.api_url)
            issues, missing = {}, []
            for k in keys:
                node = fetch(k)
                if node is None:
                    missing.append(k)
                else:
                    issues[k] = node
        findings, skipped = check_done(issues, types, states)
        findings += [finding("issue-not-found", k, "%s: no such Linear issue" % k) for k in missing]
        return findings, skipped
    if args.project:
        issues = offline if offline is not None else live_project_issues(args.project, args.workspace, args.api_url)
        return check_done(issues, types, states)
    if offline is not None:
        return check_done(offline, types, states)
    raise Usage("issues needs --issues KEY [KEY...] or --project <url>")


def main(argv=None, sleep=None):
    args = build_parser().parse_args(argv)
    try:
        findings, skipped = run(args, sleep)
    except Usage as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"ok": not findings, "findings": findings, "skipped": skipped}, indent=2))
    else:
        for f in findings:
            print("%s: %s: %s" % (f["id"], f["ticket"], f["message"]))
        for s in skipped:
            print("note: " + s)
        if not findings:
            print("ok: no finding")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
