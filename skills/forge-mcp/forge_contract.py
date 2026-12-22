"""Neutral forge contract: output validation and a fake provider (stdlib only)."""

from __future__ import annotations

import os
import re
import sys

PR_STATES = {"OPEN", "MERGED", "DECLINED", "SUPERSEDED"}
STATUS_STATES = {"SUCCESSFUL", "FAILED", "STOPPED", "INPROGRESS"}
ERROR_CODES = {
    "auth", "not_found", "forbidden", "rate_limited",
    "unsupported_host", "bad_input", "transport",
}
PR_KEYS = {"number", "state", "head", "dest_branch", "merge_commit", "title", "url"}


class ForgeError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def provider_of(repo: str) -> str:
    """Host of a repo key: `github:O/R` -> github, `gitlab:G/R` -> gitlab, `WS/R` -> bitbucket."""
    if repo.startswith("github:"):
        return "github"
    if repo.startswith("gitlab:"):
        return "gitlab"
    if "/" in repo and ":" not in repo:
        return "bitbucket"
    raise ForgeError("bad_input", f"not a repo key: {repo!r}")


def _check_pr_head(pr: object) -> list[str]:
    if not isinstance(pr, dict):
        return ["pr is not an object"]
    errs = [f"pr missing key {k}" for k in sorted(PR_KEYS - pr.keys())]
    if pr.get("state") not in PR_STATES:
        errs.append(f"pr.state {pr.get('state')!r} not in {sorted(PR_STATES)}")
    return errs


def validate_tool_output(tool: str, out: dict) -> list[str]:
    """Return the list of contract violations (empty when valid)."""
    if out.get("ok") is False:
        err = out.get("error") or {}
        if err.get("code") not in ERROR_CODES:
            return [f"error.code {err.get('code')!r} not in contract"]
        return [] if err.get("message") else ["error.message missing"]
    if out.get("ok") is not True:
        return ["ok must be true or false"]
    if tool == "forge_repo_from_remote":
        return [] if isinstance(out.get("repo"), str) else ["repo missing"]
    if tool == "forge_delivery":
        errs = []
        for p in out.get("prs") or []:
            if not {"repo", "id", "level"} <= p.keys():
                errs.append("each pr needs repo, id, level")
            elif p["level"] is not None and not isinstance(p["level"], str):
                errs.append("level must be a string or null")
        if not isinstance(out.get("clones"), dict):
            errs.append("clones missing")
        return errs or ([] if isinstance(out.get("prs"), list) else ["prs missing"])
    if tool == "forge_is_ancestor":
        return [] if isinstance(out.get("ancestor"), bool) else ["ancestor must be bool"]
    if tool == "forge_pr_for_branch":
        pr = out.get("pr", "absent")
        if pr is None:
            return []
        if not isinstance(pr, dict):
            return ["pr must be an object or null"]
        errs = [f"pr missing key {k}" for k in ("number", "state", "title", "url") if k not in pr]
        if pr.get("state") not in PR_STATES:
            errs.append(f"pr.state {pr.get('state')!r} invalid")
        return errs
    if tool == "forge_pr_status":
        errs = _check_pr_head(out.get("pr"))
        for s in out.get("statuses") or []:
            if s.get("state") not in STATUS_STATES:
                errs.append(f"status {s.get('name')!r} state {s.get('state')!r} invalid")
        if out.get("conflict") not in (True, False, None):
            errs.append("conflict must be bool or null")
        if "statuses" not in out:
            errs.append("statuses missing")
        return errs
    return [f"unknown tool {tool}"]


class FakeProvider:
    """Deterministic provider used to test the contract and the artifact offline."""

    def pr_for_branch(self, path: str, branch: str):
        if branch == "no-pr":
            return None
        return {"number": 42, "state": "OPEN", "title": "Add thing", "url": "https://example.test/pr/42"}

    def pr_status(self, path: str, number: int):
        if number == 404:
            raise ForgeError("not_found", "no such pull request")
        pr = {
            "number": number, "state": "MERGED", "head": "a" * 40, "dest_branch": "staging",
            "merge_commit": "b" * 40, "title": "Add thing", "url": "https://example.test/pr/42",
        }
        return {"pr": pr, "statuses": [{"name": "build", "state": "SUCCESSFUL", "url": None}], "conflict": False}


# Subprocess output of git/gh is UTF-8 whatever the console code page: decode it explicitly,
# or Python on Windows falls back to cp1252 and crashes on a byte it cannot map.
TEXT_KW = {"text": True, "encoding": "utf-8", "errors": "replace"}

_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_MSYS = re.compile(r"^/([A-Za-z])(?:/(.*))?$")


def native_abs_path(path: str, windows: "bool | None" = None) -> str:
    """Validate an absolute clone path and return the form the local `git` understands.

    POSIX: must start with `/`. Windows: `D:\\x`, `D:/x` and `\\\\host\\share` are absolute; an MSYS-style
    `/d/x` is rewritten to `D:/x` (native git reads `/d/x` as `D:\\d\\x`) unless that literal path exists.
    """
    if windows is None:
        windows = sys.platform == "win32"
    p = str(path)
    if not windows:
        if not p.startswith("/"):
            raise ForgeError("bad_input", "repo_path must be absolute (the server runs with cwd /)")
        return p
    if _DRIVE.match(p) or p.startswith("\\\\"):
        return p
    m = _MSYS.match(p)
    if m:
        if os.path.isdir(p):
            return p
        return f"{m.group(1).upper()}:/{m.group(2) or ''}"
    if p.startswith("/"):
        return p
    raise ForgeError("bad_input", "repo_path must be absolute (the server runs with cwd /)")
