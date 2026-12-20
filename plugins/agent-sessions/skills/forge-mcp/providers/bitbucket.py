"""Bitbucket Cloud provider (REST over 443, stdlib only, read only).

Mapping follows skills/pr-watch/scripts/lib/bitbucket.sh. Key form: `WS/REPO`.
The credential (BB_EMAIL, BB_TOKEN) is read from ~/.config/modelo-workspace/bitbucket
and only ever goes into an Authorization header: never argv, never an error message.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from forge_contract import ForgeError

API_BASE = "https://api.bitbucket.org/2.0"
CRED_FILE = Path.home() / ".config" / "modelo-workspace" / "bitbucket"

# transport(url) -> (http_code, body_text, retry_after_seconds_or_None)
Transport = Callable[[str], "tuple[int, str, int | None]"]


def load_credential(path: Path = CRED_FILE) -> "tuple[str, str] | None":
    """(email, token) from the credential file or the environment, else None."""
    env = {k: os.environ[k] for k in ("BB_EMAIL", "BB_TOKEN") if k in os.environ}
    if len(env) < 2 and path.is_file():
        for line in path.read_text().splitlines():
            m = re.match(r"\s*(?:export\s+)?(BB_EMAIL|BB_TOKEN)=(.*)$", line)
            if m:
                env.setdefault(m.group(1), m.group(2).strip().strip("'\""))
    if env.get("BB_EMAIL") and env.get("BB_TOKEN"):
        return env["BB_EMAIL"], env["BB_TOKEN"]
    return None


def urllib_transport(cred: "tuple[str, str] | None") -> Transport:
    class _KeepAuthSameHost(urllib.request.HTTPRedirectHandler):
        # Bitbucket answers a PR diffstat with a 302 to the same host; urllib
        # drops Authorization on redirect unless we carry it over ourselves.
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            new = super().redirect_request(req, fp, code, msg, headers, newurl)
            if new is not None and urllib.parse.urlparse(newurl).netloc == urllib.parse.urlparse(req.full_url).netloc:
                auth = req.get_header("Authorization")
                if auth:
                    new.add_unredirected_header("Authorization", auth)
            return new

    opener = urllib.request.build_opener(_KeepAuthSameHost)

    def call(url: str) -> "tuple[int, str, int | None]":
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        if cred:
            raw = f"{cred[0]}:{cred[1]}".encode()
            req.add_header("Authorization", "Basic " + base64.b64encode(raw).decode())
        try:
            with opener.open(req, timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace"), None
        except urllib.error.HTTPError as e:
            ra = e.headers.get("Retry-After") if e.headers else None
            return e.code, "", int(ra) if ra and ra.isdigit() else None
        except (urllib.error.URLError, TimeoutError, OSError):
            return 0, "", None

    return call


class BitbucketProvider:
    host = "bitbucket"

    def __init__(self, transport: "Transport | None" = None, sleep: Callable[[float], None] = time.sleep,
                 cred_path: Path = CRED_FILE) -> None:
        self._cred = load_credential(cred_path) if transport is None else ("x", "x")
        self._transport = transport or urllib_transport(self._cred)
        self._sleep = sleep

    # -- repo keys -------------------------------------------------------
    @staticmethod
    def repo_from_url(url: str) -> "str | None":
        m = re.search(r"bitbucket\.org[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
        return f"{m.group(1)}/{m.group(2)}" if m else None

    def check_credential(self) -> "str | None":
        if self._cred:
            return None
        return f"set BB_EMAIL and BB_TOKEN in {CRED_FILE} (scopes: read:repository, read:pullrequest)"

    # -- transport -------------------------------------------------------
    def _get(self, path_or_url: str) -> dict:
        if not self._cred:
            raise ForgeError("auth", "no Bitbucket credential loaded")
        url = path_or_url if path_or_url.startswith("http") else f"{API_BASE}/{path_or_url}"
        code, body, retry_after = self._transport(url)
        if code == 429:
            self._sleep(min(retry_after if retry_after is not None else 30, 60))
            code, body, retry_after = self._transport(url)
        if 200 <= code < 300:
            try:
                return json.loads(body) if body else {}
            except ValueError:
                raise ForgeError("transport", "Bitbucket answered 2xx with a non-JSON body") from None
        raise ForgeError(
            {401: "auth", 403: "forbidden", 404: "not_found", 429: "rate_limited"}.get(code, "transport"),
            f"Bitbucket answered HTTP {code}" if code else "Bitbucket unreachable (port 443)",
        )

    @staticmethod
    def _repo(key: str) -> str:
        if not re.fullmatch(r"[^/:\s]+/[^/:\s]+", key):
            raise ForgeError("bad_input", f"not a Bitbucket repo key: {key!r}")
        return key

    # -- tools -----------------------------------------------------------
    def pr_for_branch(self, key: str, branch: str) -> "dict | None":
        q = urllib.parse.quote(f'source.branch.name="{branch}" AND state="OPEN"', safe="")
        data = self._get(f"repositories/{self._repo(key)}/pullrequests?q={q}&pagelen=1")
        values = data.get("values") or []
        return self._pr_short(values[0]) if values else None

    def pr_status(self, key: str, number: int) -> dict:
        base = f"repositories/{self._repo(key)}"
        pr = self._get(f"{base}/pullrequests/{int(number)}")
        head = (pr.get("source") or {}).get("commit", {}).get("hash")
        statuses = []
        if head:
            for s in self._get(f"{base}/commit/{head}/statuses?pagelen=100").get("values") or []:
                statuses.append({"name": s.get("name") or s.get("key"), "state": s.get("state"), "url": s.get("url")})
        return {"pr": self._pr_full(pr), "statuses": statuses, "conflict": self._conflict(base, pr)}

    def _conflict(self, base: str, pr: dict) -> "bool | None":
        if pr.get("state") != "OPEN":
            return None  # a merged or declined PR has no live conflict
        data = self._get(f"{base}/pullrequests/{pr['id']}/diffstat?pagelen=500")
        return any(v.get("status") == "merge conflict" for v in data.get("values") or [])

    # -- shapes ----------------------------------------------------------
    @staticmethod
    def _pr_short(pr: dict) -> dict:
        return {
            "number": pr["id"], "state": pr["state"], "title": pr.get("title", ""),
            "url": ((pr.get("links") or {}).get("html") or {}).get("href"),
        }

    @classmethod
    def _pr_full(cls, pr: dict) -> dict:
        out = cls._pr_short(pr)
        out.update({
            "head": ((pr.get("source") or {}).get("commit") or {}).get("hash"),
            "dest_branch": ((pr.get("destination") or {}).get("branch") or {}).get("name"),
            "merge_commit": (pr.get("merge_commit") or {}).get("hash"),
        })
        return out
