#!/usr/bin/env python3
"""env-keys-mcp: a local MCP server that inventories dotenv keys and moves
values between dotenv files WITHOUT ever returning a value to the caller.

Tools (stdio, newline-delimited JSON-RPC, standard library only):
  scan     key names + the file they live in, under an allowed root
  compare  which keys two dotenv files share, and whether the values match
  copy     copy values between dotenv files, server-side

Guarantee: no tool output, error message or log line contains a value. The
only things that cross the boundary are key names, paths, line numbers and
booleans ("empty", "same").

Guardrails (see SKILL.md): allowed roots only, dotenv file names only, copy
targets must be git-ignored (or outside any repo), templates are never
written, writes are atomic and journaled without values.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

SERVER_NAME = "env-keys-mcp"
SERVER_VERSION = "0.1.0"

SKIP_DIRS = {
    "node_modules", "dist", "build", "vendor", "target", "__pycache__",
    "venv", "site-packages", "coverage",
}
TEMPLATE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".tpl")
KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
MAX_FILES = 2000
MAX_FILE_BYTES = 1_000_000


class GuardError(Exception):
    """A refusal. The message never contains a value."""


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

def allowed_roots() -> list[Path]:
    raw = os.environ.get("ENV_KEYS_ROOTS")
    parts = raw.split(os.pathsep) if raw else ["~/code", "~/lab"]
    return [Path(p).expanduser().resolve() for p in parts if p.strip()]


def journal_path() -> Path:
    return Path(os.environ.get("ENV_KEYS_LOG", "~/.claude/env-keys-mcp.log")).expanduser()


def journal(event: dict, *, strict: bool) -> None:
    """Append one JSON line (never a value). strict=True fails closed."""
    try:
        path = journal_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **event})
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        if strict:
            raise GuardError("cannot write the audit journal; refusing to write")


# --------------------------------------------------------------------------
# Path guards
# --------------------------------------------------------------------------

def is_dotenv_name(name: str) -> bool:
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def is_template(name: str) -> bool:
    return name.endswith(TEMPLATE_SUFFIXES)


def _under_roots(real: Path) -> bool:
    return any(real == r or r in real.parents for r in allowed_roots())


def guard_dir(raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise GuardError("path must be absolute")
    real = path.resolve()
    if not _under_roots(real):
        raise GuardError(f"{real} is outside the allowed roots")
    if not real.is_dir():
        raise GuardError(f"{real} is not a directory")
    return real


def guard_file(raw: str, *, must_exist: bool) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise GuardError("path must be absolute")
    real = path.resolve()
    if not _under_roots(real):
        raise GuardError(f"{real} is outside the allowed roots")
    if not is_dotenv_name(real.name):
        raise GuardError(f"{real.name} is not a dotenv file name")
    if must_exist and not real.is_file():
        raise GuardError(f"{real} does not exist")
    return real


def git_ignore_state(path: Path) -> str:
    """'ignored' | 'not-ignored' | 'not-a-repo' | 'unknown'."""
    parent = path.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    try:
        res = subprocess.run(
            ["git", "-C", str(parent), "check-ignore", "-q", "--", str(path)],
            capture_output=True, timeout=10, env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if res.returncode == 0:
        return "ignored"
    if res.returncode == 1:
        return "not-ignored"
    if res.returncode == 128 and b"not a git repository" in res.stderr:
        return "not-a-repo"
    return "unknown"


# --------------------------------------------------------------------------
# Dotenv parsing
# --------------------------------------------------------------------------

@dataclass
class Entry:
    key: str
    start: int   # first line index
    end: int     # last line index (multi-line quoted values)
    raw: str     # everything after "=", verbatim (quotes, inline comment)


def _closes(text: str, quote: str) -> bool:
    escaped = False
    for ch in text:
        if quote == '"':
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
        if ch == quote:
            return True
    return False


def parse_entries(text: str) -> list[Entry]:
    lines = text.splitlines(keepends=True)
    out: list[Entry] = []
    i = 0
    while i < len(lines):
        first = lines[i]
        match = KEY_RE.match(first)
        if not match or first.lstrip().startswith("#"):
            i += 1
            continue
        end = i
        rest = first[match.end():].lstrip()
        if rest[:1] in ('"', "'") and not _closes(rest[1:], rest[0]):
            j = i + 1
            while j < len(lines) and not _closes(lines[j], rest[0]):
                j += 1
            end = min(j, len(lines) - 1)
        block = "".join(lines[i:end + 1])
        raw = block[match.end():].rstrip("\r\n")
        out.append(Entry(match.group(1), i, end, raw))
        i = end + 1
    return out


def _is_empty(raw: str) -> bool:
    value = raw.strip()
    if value[:1] not in ('"', "'"):
        value = value.split(" #")[0].strip()
    return value in ("", '""', "''")


def read_entries(path: Path) -> list[Entry]:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise GuardError(f"{path.name} is larger than {MAX_FILE_BYTES} bytes")
    return parse_entries(path.read_text(encoding="utf-8", errors="replace"))


def last_by_key(entries: list[Entry]) -> dict[str, Entry]:
    return {e.key: e for e in entries}  # dotenv semantics: the last one wins


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------

def tool_scan(args: dict) -> dict:
    root = guard_dir(args.get("root", ""))
    pattern = args.get("key_pattern")
    include_templates = bool(args.get("include_templates", True))
    files = []
    seen = 0
    truncated = False
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            if not is_dotenv_name(name):
                continue
            if is_template(name) and not include_templates:
                continue
            seen += 1
            if seen > MAX_FILES:
                truncated = True
                break
            path = Path(dirpath) / name
            if path.is_symlink() or not path.is_file():
                continue
            try:
                entries = read_entries(path)
            except GuardError:
                continue
            keys = [
                {"key": e.key, "line": e.start + 1, "empty": _is_empty(e.raw)}
                for e in entries
                if not pattern or fnmatch.fnmatch(e.key.lower(), pattern.lower())
            ]
            if not keys:
                continue
            files.append({
                "file": str(path),
                "template": is_template(name),
                "git": git_ignore_state(path),
                "keys": keys,
            })
        if truncated:
            break
    journal({"tool": "scan", "root": str(root), "pattern": pattern, "files": len(files)},
            strict=False)
    return {"root": str(root), "files": files, "truncated": truncated}


def tool_compare(args: dict) -> dict:
    a = guard_file(args.get("a", ""), must_exist=True)
    b = guard_file(args.get("b", ""), must_exist=True)
    ea, eb = last_by_key(read_entries(a)), last_by_key(read_entries(b))
    common = sorted(set(ea) & set(eb))
    result = {
        "a": str(a),
        "b": str(b),
        "only_in_a": sorted(set(ea) - set(eb)),
        "only_in_b": sorted(set(eb) - set(ea)),
        "same": [k for k in common if ea[k].raw.strip() == eb[k].raw.strip()],
        "different": [k for k in common if ea[k].raw.strip() != eb[k].raw.strip()],
    }
    journal({"tool": "compare", "a": str(a), "b": str(b)}, strict=False)
    return result


def _atomic_write(path: Path, text: str) -> None:
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    fd, tmp = tempfile.mkstemp(prefix=".env-keys-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _apply(text: str, key: str, raw: str, replace_entry: Entry | None) -> str:
    block = f"{key}={raw}\n"
    if replace_entry is None:
        if text and not text.endswith("\n"):
            text += "\n"
        return text + block
    lines = text.splitlines(keepends=True)
    lines[replace_entry.start:replace_entry.end + 1] = [block]
    return "".join(lines)


def tool_copy(args: dict) -> dict:
    keys = args.get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
        raise GuardError("keys must be a non-empty list of key names")
    rename = args.get("rename") or {}
    if not isinstance(rename, dict):
        raise GuardError("rename must be an object {sourceKey: targetKey}")
    overwrite = bool(args.get("overwrite", False))
    dry_run = bool(args.get("dry_run", False))

    src = guard_file(args.get("from", ""), must_exist=True)
    dst = guard_file(args.get("to", ""), must_exist=False)
    if src == dst:
        raise GuardError("source and target are the same file")
    if is_template(dst.name):
        raise GuardError(f"{dst.name} is a template; templates are never written")
    state = git_ignore_state(dst)
    if state not in ("ignored", "not-a-repo"):
        raise GuardError(
            f"{dst.name} is not git-ignored (git state: {state}); "
            "refusing to write a secret where it could be committed"
        )

    source = last_by_key(read_entries(src))
    text = dst.read_text(encoding="utf-8", errors="replace") if dst.exists() else ""
    results = []
    new_text = text
    for key in keys:
        target_key = rename.get(key, key)
        if not isinstance(target_key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", target_key):
            raise GuardError(f"invalid target key name for {key}")
        if key not in source:
            results.append({"key": key, "action": "missing-in-source"})
            continue
        existing = last_by_key(parse_entries(new_text)).get(target_key)
        raw = source[key].raw
        if existing is None:
            action = "create"
        elif existing.raw.strip() == raw.strip():
            action = "skip-identical"
        elif overwrite:
            action = "overwrite"
        else:
            action = "skip-exists-differs"
        if action in ("create", "overwrite") and not dry_run:
            new_text = _apply(new_text, target_key, raw, existing)
        results.append({"key": key, "as": target_key, "action": action})

    written = (not dry_run) and new_text != text
    journal({
        "tool": "copy", "from": str(src), "to": str(dst), "dry_run": dry_run,
        "results": results, "written": written,
    }, strict=written)
    if written:
        _atomic_write(dst, new_text)
    return {"from": str(src), "to": str(dst), "dry_run": dry_run,
            "written": written, "results": results}


TOOLS = {
    "scan": {
        "fn": tool_scan,
        "description": (
            "List dotenv files under an allowed root with the KEY NAMES they hold "
            "(never values). Each file reports git state: 'ignored' means safe as a copy target."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Absolute directory, e.g. ~/code expanded."},
                "key_pattern": {"type": "string", "description": "Optional case-insensitive glob on key names, e.g. 'INGENEO_*'."},
                "include_templates": {"type": "boolean", "description": "Include .env.example-style files (default true)."},
            },
            "required": ["root"],
        },
    },
    "compare": {
        "fn": tool_compare,
        "description": "Compare two dotenv files: keys only in a, only in b, and shared keys whose values are the same or different. Never returns a value.",
        "schema": {
            "type": "object",
            "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
            "required": ["a", "b"],
        },
    },
    "copy": {
        "fn": tool_copy,
        "description": (
            "Copy values of the named keys from one dotenv file to another, server-side. "
            "The target must be git-ignored (or outside any repo) and must not be a template. "
            "Existing keys with a different value are kept unless overwrite=true. "
            "Returns per-key actions only, never values. Use dry_run=true to preview."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "from": {"type": "string"},
                "to": {"type": "string"},
                "keys": {"type": "array", "items": {"type": "string"}},
                "rename": {"type": "object", "description": "Optional {sourceKey: targetKey}."},
                "overwrite": {"type": "boolean"},
                "dry_run": {"type": "boolean"},
            },
            "required": ["from", "to", "keys"],
        },
    },
}


# --------------------------------------------------------------------------
# MCP stdio transport
# --------------------------------------------------------------------------

def call_tool(name: str, args: dict) -> dict:
    tool = TOOLS.get(name)
    if tool is None:
        return {"isError": True, "content": [{"type": "text", "text": f"unknown tool {name}"}]}
    try:
        payload = tool["fn"](args or {})
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=2)}]}
    except GuardError as exc:
        return {"isError": True, "content": [{"type": "text", "text": f"refused: {exc}"}]}
    except Exception as exc:  # never echo exc text: it could quote file content
        return {"isError": True, "content": [{"type": "text", "text": f"internal error ({type(exc).__name__})"}]}


def handle(message: dict) -> dict | None:
    method = message.get("method")
    msg_id = message.get("id")
    if msg_id is None:
        return None  # notification
    if method == "initialize":
        version = (message.get("params") or {}).get("protocolVersion", "2025-03-26")
        result = {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
    elif method == "tools/list":
        result = {"tools": [
            {"name": n, "description": t["description"], "inputSchema": t["schema"]}
            for n, t in TOOLS.items()
        ]}
    elif method == "tools/call":
        params = message.get("params") or {}
        result = call_tool(params.get("name", ""), params.get("arguments") or {})
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(message)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
