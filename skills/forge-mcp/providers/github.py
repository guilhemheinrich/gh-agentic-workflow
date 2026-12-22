"""GitHub provider through the `gh` CLI (read only, stdlib only).

Mapping follows skills/pr-watch/scripts/lib/github.sh. Key form: `github:OWNER/REPO`.
`gh` owns the credential (keyring or GH_TOKEN): this module never sees or prints a token.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Callable

from forge_contract import TEXT_KW, ForgeError

# runner(args) -> (returncode, stdout, stderr)
Runner = Callable[["list[str]"], "tuple[int, str, str]"]

# The desktop app launches servers with a minimal PATH: look in the usual places.
_EXTRA_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"


def find_gh() -> "str | None":
    return shutil.which("gh", path=os.environ.get("PATH", "") + os.pathsep + _EXTRA_PATH)


def subprocess_runner(gh: str) -> Runner:
    def run(args: "list[str]") -> "tuple[int, str, str]":
        try:
            p = subprocess.run([gh, *args], capture_output=True, **TEXT_KW, timeout=45, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 124, "", "timeout"
        except OSError as e:
            return 127, "", str(e)
        return p.returncode, p.stdout, p.stderr

    return run


def _ci_state_from_check(run: dict) -> str:
    if run.get("status") != "completed":
        return "INPROGRESS"
    c = run.get("conclusion")
    if c in ("success", "neutral", "skipped"):
        return "SUCCESSFUL"
    if c == "cancelled":
        return "STOPPED"
    return "FAILED"


def _ci_state_from_status(state: str) -> str:
    return {"success": "SUCCESSFUL", "pending": "INPROGRESS"}.get(state, "FAILED")


class GitHubProvider:
    host = "github"

    def __init__(self, runner: "Runner | None" = None) -> None:
        self._gh = None
        if runner is None:
            self._gh = find_gh()
            runner = subprocess_runner(self._gh) if self._gh else (lambda _a: (127, "", "gh not found"))
        else:
            self._gh = "gh"
        self._run = runner

    # -- repo keys -------------------------------------------------------
    @staticmethod
    def repo_from_url(url: str) -> "str | None":
        m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
        return f"github:{m.group(1)}/{m.group(2)}" if m else None

    def check_credential(self) -> "str | None":
        if not self._gh:
            return "install the GitHub CLI (brew install gh) and run `gh auth login`"
        rc, _, _ = self._run(["auth", "status"])
        return None if rc == 0 else "run `gh auth login` (or set GH_TOKEN)"

    # -- transport -------------------------------------------------------
    def _get(self, path: str):
        rc, out, err = self._run(["api", "-H", "Accept: application/vnd.github+json", path])
        if rc == 0:
            try:
                return json.loads(out) if out.strip() else {}
            except ValueError:
                raise ForgeError("transport", "gh returned a non-JSON body") from None
        if rc == 127:
            raise ForgeError("auth", "GitHub CLI (gh) not found")
        m = re.search(r"HTTP (\d{3})", err)
        http = int(m.group(1)) if m else 0
        low = err.lower()
        if http == 403 and "rate limit" in low:
            code = "rate_limited"
        elif "gh auth login" in low or ("authentication" in low and http in (0, 401)):
            code = "auth"
        else:
            code = {401: "auth", 403: "forbidden", 404: "not_found", 429: "rate_limited"}.get(http, "transport")
        # err can hold a URL but never a token; keep the message to the status only.
        raise ForgeError(code, f"GitHub answered HTTP {http}" if http else "gh failed (see `gh auth status`)")

    @staticmethod
    def _repo(key: str) -> str:
        m = re.fullmatch(r"github:([^/:\s]+/[^/:\s]+)", key)
        if not m:
            raise ForgeError("bad_input", f"not a GitHub repo key: {key!r}")
        return m.group(1)

    # -- tools -----------------------------------------------------------
    def pr_for_branch(self, key: str, branch: str) -> "dict | None":
        repo = self._repo(key)
        owner = repo.split("/")[0]
        head = f"{owner}:{branch}".replace(" ", "")
        data = self._get(f"repos/{repo}/pulls?state=open&per_page=1&head={_q(head)}")
        return self._pr_short(data[0]) if data else None

    def pr_status(self, key: str, number: int) -> dict:
        repo = self._repo(key)
        pr = self._get(f"repos/{repo}/pulls/{int(number)}")
        head = (pr.get("head") or {}).get("sha")
        statuses = []
        if head:
            checks = self._get(f"repos/{repo}/commits/{head}/check-runs?per_page=100")
            for c in checks.get("check_runs") or []:
                statuses.append({"name": c.get("name"), "state": _ci_state_from_check(c),
                                 "url": c.get("html_url")})
            combined = self._get(f"repos/{repo}/commits/{head}/status?per_page=100")
            for s in combined.get("statuses") or []:
                statuses.append({"name": s.get("context"), "state": _ci_state_from_status(s.get("state", "")),
                                 "url": s.get("target_url")})
        return {"pr": self._pr_full(pr), "statuses": statuses, "conflict": self._conflict(pr)}

    # -- shapes ----------------------------------------------------------
    @staticmethod
    def _state(pr: dict) -> str:
        if pr.get("merged") or pr.get("merged_at"):
            return "MERGED"
        return "DECLINED" if pr.get("state") == "closed" else "OPEN"

    @staticmethod
    def _conflict(pr: dict) -> "bool | None":
        if pr.get("merged") or pr.get("state") == "closed":
            return None
        if pr.get("mergeable") is None:
            return None  # GitHub computes it lazily, a few seconds after a push
        return pr["mergeable"] is False or pr.get("mergeable_state") == "dirty"

    @classmethod
    def _pr_short(cls, pr: dict) -> dict:
        return {"number": pr["number"], "state": cls._state(pr), "title": pr.get("title", ""),
                "url": pr.get("html_url")}

    @classmethod
    def _pr_full(cls, pr: dict) -> dict:
        out = cls._pr_short(pr)
        merged = out["state"] == "MERGED"
        out.update({
            "head": (pr.get("head") or {}).get("sha"),
            "dest_branch": (pr.get("base") or {}).get("ref"),
            "merge_commit": pr.get("merge_commit_sha") if merged else None,
        })
        return out


def _q(s: str) -> str:
    from urllib.parse import quote
    return quote(s, safe=":")
