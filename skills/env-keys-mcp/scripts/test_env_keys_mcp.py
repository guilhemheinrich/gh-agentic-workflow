"""Tests for env_keys_mcp. Standard library only; needs git on PATH.

Run in Docker (python:3.12 ships git):
  docker run --rm -v "$PWD":/w -w /w python:3.12 \
    python -I -m unittest discover -s skills/env-keys-mcp/scripts -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import env_keys_mcp as m  # noqa: E402

SECRET = "sentinel-value-one-must-not-leak"
OTHER = "sentinel-value-two-must-not-leak"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.log = self.root / "audit.log"
        os.environ["ENV_KEYS_ROOTS"] = str(self.root)
        os.environ["ENV_KEYS_LOG"] = str(self.log)

    def tearDown(self):
        os.environ.pop("ENV_KEYS_ROOTS", None)
        os.environ.pop("ENV_KEYS_LOG", None)
        self._tmp.cleanup()

    def repo(self, name="proj", ignore=".env*\n!.env.example\n") -> Path:
        path = self.root / name
        path.mkdir()
        git(path, "init", "-q")
        (path / ".gitignore").write_text(ignore)
        return path

    def assertNoLeak(self, obj):
        blob = json.dumps(obj) if not isinstance(obj, str) else obj
        self.assertNotIn(SECRET, blob)
        self.assertNotIn(OTHER, blob)


class ParseTests(unittest.TestCase):
    def test_forms(self):
        text = (
            "# comment\n"
            "A=1\n"
            "export B='two words'  # note\n"
            'C="line1\nline2"\n'
            "D=\n"
            "A=2\n"
        )
        entries = m.parse_entries(text)
        self.assertEqual([e.key for e in entries], ["A", "B", "C", "D", "A"])
        self.assertEqual(entries[2].start, 3)
        self.assertEqual(entries[2].end, 4)
        self.assertEqual(entries[2].raw, '"line1\nline2"')
        self.assertTrue(m._is_empty(entries[3].raw))
        self.assertEqual(m.last_by_key(entries)["A"].raw, "2")

    def test_commented_assignment_ignored(self):
        self.assertEqual(m.parse_entries("# A=1\n"), [])


class ScanTests(Base):
    def test_lists_keys_never_values(self):
        repo = self.repo()
        (repo / ".env.staging").write_text(f"API_KEY={SECRET}\nEMPTY=\n")
        (repo / ".env.example").write_text("API_KEY=changeme\n")
        out = m.tool_scan({"root": str(self.root)})
        self.assertNoLeak(out)
        by_file = {Path(f["file"]).name: f for f in out["files"]}
        self.assertEqual([k["key"] for k in by_file[".env.staging"]["keys"]], ["API_KEY", "EMPTY"])
        self.assertEqual(by_file[".env.staging"]["git"], "ignored")
        self.assertTrue(by_file[".env.example"]["template"])
        self.assertTrue(by_file[".env.staging"]["keys"][1]["empty"])

    def test_key_pattern_and_skips(self):
        repo = self.repo()
        (repo / ".env").write_text("INGENEO_ID=1\nOTHER=2\n")
        nm = repo / "node_modules" / "x"
        nm.mkdir(parents=True)
        (nm / ".env").write_text("INGENEO_HIDDEN=1\n")
        out = m.tool_scan({"root": str(self.root), "key_pattern": "ingeneo_*"})
        self.assertEqual(len(out["files"]), 1)
        self.assertEqual([k["key"] for k in out["files"][0]["keys"]], ["INGENEO_ID"])

    def test_root_outside_allowed_refused(self):
        with self.assertRaises(m.GuardError):
            m.tool_scan({"root": "/"})
        with self.assertRaises(m.GuardError):
            m.tool_scan({"root": "relative/path"})


class CopyTests(Base):
    def test_copy_creates_and_never_leaks(self):
        repo = self.repo()
        src, dst = repo / ".env.staging", repo / ".env"
        src.write_text(f"API_KEY={SECRET}\nUNUSED=x\n")
        out = m.tool_copy({"from": str(src), "to": str(dst), "keys": ["API_KEY"]})
        self.assertNoLeak(out)
        self.assertEqual(out["results"], [{"key": "API_KEY", "as": "API_KEY", "action": "create"}])
        self.assertEqual(dst.read_text(), f"API_KEY={SECRET}\n")
        self.assertEqual(dst.stat().st_mode & 0o777, 0o600)
        self.assertNoLeak(self.log.read_text())

    def test_copy_preserves_quotes_and_multiline(self):
        repo = self.repo()
        src, dst = repo / ".env.a", repo / ".env.b"
        src.write_text('PEM="-----BEGIN\nabc\n-----END"\nQ=\'x y\'  # c\n')
        m.tool_copy({"from": str(src), "to": str(dst), "keys": ["PEM", "Q"]})
        self.assertEqual(dst.read_text(), src.read_text())

    def test_overwrite_needs_flag(self):
        repo = self.repo()
        src, dst = repo / ".env.a", repo / ".env.b"
        src.write_text(f"K={SECRET}\nSAME=1\n")
        dst.write_text(f"K={OTHER}\nSAME=1\nKEEP=z\n")
        out = m.tool_copy({"from": str(src), "to": str(dst), "keys": ["K", "SAME"]})
        self.assertEqual([r["action"] for r in out["results"]], ["skip-exists-differs", "skip-identical"])
        self.assertFalse(out["written"])
        self.assertEqual(dst.read_text(), f"K={OTHER}\nSAME=1\nKEEP=z\n")
        out = m.tool_copy({"from": str(src), "to": str(dst), "keys": ["K"], "overwrite": True})
        self.assertEqual(out["results"][0]["action"], "overwrite")
        self.assertEqual(dst.read_text(), f"K={SECRET}\nSAME=1\nKEEP=z\n")
        self.assertNoLeak(out)

    def test_dry_run_writes_nothing(self):
        repo = self.repo()
        src, dst = repo / ".env.a", repo / ".env.b"
        src.write_text(f"K={SECRET}\n")
        out = m.tool_copy({"from": str(src), "to": str(dst), "keys": ["K"], "dry_run": True})
        self.assertEqual(out["results"][0]["action"], "create")
        self.assertFalse(dst.exists())

    def test_rename_and_missing_key(self):
        repo = self.repo()
        src, dst = repo / ".env.a", repo / ".env.b"
        src.write_text(f"OLD={SECRET}\n")
        out = m.tool_copy({"from": str(src), "to": str(dst), "keys": ["OLD", "NOPE"],
                           "rename": {"OLD": "NEW"}})
        self.assertEqual([r["action"] for r in out["results"]], ["create", "missing-in-source"])
        self.assertEqual(dst.read_text(), f"NEW={SECRET}\n")

    def test_appends_after_missing_trailing_newline(self):
        repo = self.repo()
        src, dst = repo / ".env.a", repo / ".env.b"
        src.write_text("K=1\n")
        dst.write_text("A=0")
        m.tool_copy({"from": str(src), "to": str(dst), "keys": ["K"]})
        self.assertEqual(dst.read_text(), "A=0\nK=1\n")

    def test_refuses_target_not_gitignored(self):
        repo = self.repo(ignore="")
        src, dst = repo / ".env.a", repo / ".env.b"
        src.write_text(f"K={SECRET}\n")
        with self.assertRaises(m.GuardError) as ctx:
            m.tool_copy({"from": str(src), "to": str(dst), "keys": ["K"]})
        self.assertNoLeak(str(ctx.exception))
        self.assertFalse(dst.exists())

    def test_refuses_tracked_target(self):
        repo = self.repo()
        src, dst = repo / ".env.a", repo / ".env.b"
        src.write_text(f"K={SECRET}\n")
        dst.write_text("A=1\n")
        git(repo, "add", "-f", ".env.b")
        with self.assertRaises(m.GuardError):
            m.tool_copy({"from": str(src), "to": str(dst), "keys": ["K"]})

    def test_allows_target_outside_any_repo(self):
        plain = self.root / "plain"
        plain.mkdir()
        src, dst = plain / ".env.a", plain / ".env.b"
        src.write_text("K=1\n")
        out = m.tool_copy({"from": str(src), "to": str(dst), "keys": ["K"]})
        self.assertTrue(out["written"])

    def test_refuses_template_target_and_bad_names(self):
        repo = self.repo(ignore="")
        src = repo / ".env.a"
        src.write_text("K=1\n")
        for bad in (repo / ".env.example", repo / "notes.txt", self.root.parent / ".env"):
            with self.assertRaises(m.GuardError):
                m.tool_copy({"from": str(src), "to": str(bad), "keys": ["K"]})
        with self.assertRaises(m.GuardError):
            m.tool_copy({"from": str(src), "to": str(src), "keys": ["K"]})

    def test_refuses_symlink_escaping_roots(self):
        outside = Path(tempfile.mkdtemp()).resolve()
        try:
            (outside / ".env").write_text(f"K={SECRET}\n")
            repo = self.repo()
            (repo / ".env.link").symlink_to(outside / ".env")
            with self.assertRaises(m.GuardError):
                m.tool_copy({"from": str(repo / ".env.link"), "to": str(repo / ".env.b"), "keys": ["K"]})
        finally:
            (outside / ".env").unlink()
            outside.rmdir()


class CompareTests(Base):
    def test_compare_never_leaks(self):
        repo = self.repo()
        a, b = repo / ".env.a", repo / ".env.b"
        a.write_text(f"S=1\nD={SECRET}\nONLY_A=1\n")
        b.write_text(f"S=1\nD={OTHER}\nONLY_B=1\n")
        out = m.tool_compare({"a": str(a), "b": str(b)})
        self.assertNoLeak(out)
        self.assertEqual(out["same"], ["S"])
        self.assertEqual(out["different"], ["D"])
        self.assertEqual(out["only_in_a"], ["ONLY_A"])
        self.assertEqual(out["only_in_b"], ["ONLY_B"])


class ProtocolTests(Base):
    def rpc(self, *messages):
        proc = subprocess.run(
            [sys.executable, "-I", str(HERE / "env_keys_mcp.py")],
            input="\n".join(json.dumps(x) for x in messages) + "\n",
            capture_output=True, text=True, env={**os.environ},
        )
        return [json.loads(line) for line in proc.stdout.splitlines()], proc

    def test_roundtrip_and_no_leak_on_wire(self):
        repo = self.repo()
        (repo / ".env.a").write_text(f"K={SECRET}\n")
        replies, proc = self.rpc(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "copy", "arguments": {
                 "from": str(repo / ".env.a"), "to": str(repo / ".env.b"), "keys": ["K", "NOPE"]}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "scan", "arguments": {"root": "/etc"}}},
        )
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4])
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {"scan", "compare", "copy"})
        self.assertFalse(replies[2]["result"].get("isError"))
        self.assertTrue(replies[3]["result"]["isError"])
        self.assertNotIn(SECRET, proc.stdout)
        self.assertNotIn(SECRET, proc.stderr)
        self.assertEqual((repo / ".env.b").read_text(), f"K={SECRET}\n")


if __name__ == "__main__":
    unittest.main()
