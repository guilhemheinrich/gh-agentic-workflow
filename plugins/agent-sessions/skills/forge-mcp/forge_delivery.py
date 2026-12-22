"""forge_delivery - batch delivery level of pull requests, resolved on the user's own clones.

One call answers "how far did each of these PRs get" for several repositories at once, because
an artifact can only run ONE host tool call per click (measured on the probe). The artifact
sends origins (repo keys), never disk paths; this module finds the matching local clone.

Level of a PR, same vocabulary as the linear-project-artifact delivery model:
    None      unknown here (no clone, provider error): the caller keeps what it already had
    "open"    the PR is open
    "merged"  merged, but not into any stage branch
    <stage>   the highest stage whose branches contain the merge commit (and whose tag glob,
              when given, matches a tag containing it)
Declined or superseded PRs return level None with state set.
"""
from __future__ import annotations

import fnmatch
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from forge_contract import TEXT_KW, ForgeError

MAX_PRS = 300
SCAN_DEPTH = 3
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", ".cache"}
FETCH_MAX_AGE = 600          # seconds: a clone fetched more recently is trusted as is
FETCH_TIMEOUT = 20
WORKERS = 8


def default_roots() -> "list[Path]":
    env = os.environ.get("FORGE_CLONE_ROOTS")
    if env:
        return [Path(p).expanduser() for p in env.split(os.pathsep) if p]
    home = Path.home()
    return [home / "code", home / "lab"]


def _git(path: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, **TEXT_KW,
                          timeout=timeout, stdin=subprocess.DEVNULL)


def scan_clones(roots: "list[Path]", key_of_url: Callable[[str], "str | None"]) -> "dict[str, Path]":
    """{repo key: clone path} for every git clone (a `.git` directory) under the roots.

    Linked worktrees (a `.git` file) are skipped on purpose: they share the object store of the
    main clone, which is the one that gets fetched."""
    found: "dict[str, Path]" = {}

    def walk(d: Path, depth: int) -> None:
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            return
        if any(e.name == ".git" and e.is_dir(follow_symlinks=False) for e in entries):
            try:
                p = _git(d, "remote", "get-url", "origin", timeout=10)
            except (OSError, subprocess.SubprocessError):
                return
            key = key_of_url(p.stdout.strip()) if p.returncode == 0 else None
            if key:
                found.setdefault(key, d)
            return
        if depth >= SCAN_DEPTH:
            return
        for e in entries:
            if e.is_dir(follow_symlinks=False) and e.name not in SKIP_DIRS and not e.name.startswith("."):
                walk(Path(e.path), depth + 1)

    for r in roots:
        if r.is_dir():
            walk(r, 0)
    return found


def stages_for(model: dict, key: str) -> "list[dict]":
    """The model's stages with the per-repository override applied (`owner/repo` or `repo`)."""
    name = key.split(":", 1)[-1]
    repos = model.get("repos") or {}
    ov = repos.get(name) or repos.get(name.split("/")[-1]) or {}
    return [dict(st, **ov.get(st["id"], {})) for st in model["stages"]]


def check_model(model: object) -> dict:
    if not isinstance(model, dict) or not isinstance(model.get("stages"), list) or not model["stages"]:
        raise ForgeError("bad_input", "model.stages must be a non-empty list")
    for st in model["stages"]:
        if not (isinstance(st, dict) and isinstance(st.get("id"), str)
                and isinstance(st.get("branches"), list) and st["branches"]):
            raise ForgeError("bad_input", "each stage needs an id and a non-empty branches list")
        for ref in list(st["branches"]) + ([st["tag"]] if st.get("tag") else []):
            if not isinstance(ref, str) or ref.startswith("-"):
                raise ForgeError("bad_input", "branches and tags must be plain names")
    return model


def _fetch_age(clone: Path) -> "float | None":
    try:
        return time.time() - (clone / ".git" / "FETCH_HEAD").stat().st_mtime
    except OSError:
        return None


def refresh_clone(clone: Path, allow_fetch: bool) -> dict:
    """Fetch when the clone is stale (a local, bounded op; failure is reported, never raised)."""
    age = _fetch_age(clone)
    info = {"fetched": False, "age_s": None if age is None else int(age)}
    if not allow_fetch or (age is not None and age < FETCH_MAX_AGE):
        return info
    try:
        p = _git(clone, "fetch", "--quiet", "--tags", "origin", timeout=FETCH_TIMEOUT)
        info["fetched"] = p.returncode == 0
        if p.returncode != 0:
            info["fetch_error"] = "git fetch failed"
    except subprocess.TimeoutExpired:
        info["fetch_error"] = "git fetch timed out"
    except (OSError, subprocess.SubprocessError):
        info["fetch_error"] = "git fetch failed"
    age = _fetch_age(clone)
    info["age_s"] = None if age is None else int(age)
    return info


def _contains(clone: Path, commit: str, branch: str) -> bool:
    """Is `commit` in `origin/<branch>` (else the local branch, for a clone without that remote ref)?"""
    for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"):
        if _git(clone, "rev-parse", "--verify", "--quiet", ref).returncode == 0:
            return _git(clone, "merge-base", "--is-ancestor", commit, ref).returncode == 0
    return False


def _tag_hit(clone: Path, commit: str, glob: str) -> bool:
    p = _git(clone, "tag", "--contains", commit)
    return p.returncode == 0 and any(fnmatch.fnmatchcase(t, glob) for t in p.stdout.split())


def stage_level(clone: Path, commit: str, stages: "list[dict]") -> str:
    level = "merged"
    for st in stages:                                  # ascending: the highest hit wins
        if not any(_contains(clone, commit, b) for b in st["branches"]):
            continue
        if st.get("tag") and not _tag_hit(clone, commit, st["tag"]):
            continue
        level = st["id"]
    return level


def one_pr(pr: dict, model: dict, status: Callable[[str, int], dict], clones: "dict[str, Path]") -> dict:
    repo, number = pr["repo"], pr["id"]
    out = {"repo": repo, "id": number, "level": None}
    try:
        info = status(repo, number)["pr"]
    except ForgeError as e:
        return dict(out, state="UNKNOWN", note=e.code)
    state = info["state"]
    out["state"] = state
    if state in ("DECLINED", "SUPERSEDED"):
        return out
    if state == "OPEN":
        return dict(out, level="open")
    commit = info.get("merge_commit")
    if not commit:
        return dict(out, level="merged", note="merged without a merge commit")
    out["commit"] = commit[:12]
    clone = clones.get(repo)
    if clone is None:
        return dict(out, note="no local clone")
    try:
        return dict(out, level=stage_level(clone, commit, stages_for(model, repo)))
    except (OSError, subprocess.SubprocessError):
        return dict(out, note="git failed")


def compute(args: dict, status: Callable[[str, int], dict], roots: "list[Path]",
            key_of_url: Callable[[str], "str | None"]) -> dict:
    """args: {prs: [{repo: <forge key>, id: n}], model: {...}, fetch: bool (default true)}."""
    prs = args.get("prs")
    if not isinstance(prs, list) or not prs or len(prs) > MAX_PRS:
        raise ForgeError("bad_input", f"prs must be a list of 1 to {MAX_PRS} items")
    for p in prs:
        if not (isinstance(p, dict) and isinstance(p.get("repo"), str) and isinstance(p.get("id"), int)):
            raise ForgeError("bad_input", "each pr needs a repo key and an integer id")
    model = check_model(args.get("model"))
    wanted = sorted({p["repo"] for p in prs})
    clones = {k: v for k, v in scan_clones(roots, key_of_url).items() if k in wanted}
    with ThreadPoolExecutor(WORKERS) as ex:
        fetched = dict(zip(clones, ex.map(lambda c: refresh_clone(c, args.get("fetch", True) is not False),
                                          clones.values())))
        results = list(ex.map(lambda p: one_pr(p, model, status, clones), prs))
    return {"prs": results,
            "clones": {k: dict(fetched[k], found=True) for k in clones} | {k: {"found": False} for k in wanted if k not in clones},
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
