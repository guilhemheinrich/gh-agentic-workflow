"""Tests for clip.py. Run: python3 -m unittest -v (from this directory)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import importlib.util

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("clip", HERE / "clip.py")
clip = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clip)

SID = "11111111-2222-3333-4444-555555555555"


class ClipTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "meta.sqlite")

    def tearDown(self):
        self.tmp.cleanup()

    def run_clip(self, *args, session=SID):
        argv = ["--db", self.db, "--harness", "claude-code"]
        if session:
            argv += ["--session", session]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = clip.main(argv + list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def listed(self):
        return json.loads(self.run_clip("list")[1])

    def test_add_ref_and_note_get_sequential_ids(self):
        self.run_clip("add-ref", "https://linear.app/x/TT-1", "--title", "Ticket source")
        self.run_clip("add-note", "keep API v2 until January")
        clips = self.listed()
        self.assertEqual([c["id"] for c in clips], ["c1", "c2"])
        self.assertEqual(clips[0], {"id": "c1", "kind": "ref", "title": "Ticket source", "url": "https://linear.app/x/TT-1"})
        self.assertEqual(clips[1]["text"], "keep API v2 until January")

    def test_same_url_retitles_without_new_id(self):
        self.run_clip("add-ref", "https://a.example/1", "--title", "Old")
        self.run_clip("add-ref", "https://a.example/1", "--title", "New")
        clips = self.listed()
        self.assertEqual(len(clips), 1)
        self.assertEqual((clips[0]["id"], clips[0]["title"]), ("c1", "New"))

    def test_ids_are_never_reused_after_clear(self):
        self.run_clip("add-note", "one")
        self.run_clip("clear", "c1")
        self.run_clip("add-note", "two")
        self.assertEqual([c["id"] for c in self.listed()], ["c2"])

    def test_clear_one_kind_and_all(self):
        self.run_clip("add-ref", "https://a.example/1", "--title", "A")
        self.run_clip("add-note", "n1")
        self.run_clip("add-ref", "file:///Users/x/ROADMAP.md", "--title", "ROADMAP")
        removed = json.loads(self.run_clip("clear", "refs")[1])["removed"]
        self.assertEqual(len(removed), 2)
        self.assertEqual([c["kind"] for c in self.listed()], ["note"])
        self.run_clip("clear", "all")
        self.assertEqual(self.listed(), [])

    def test_clear_unknown_id_fails_and_keeps_clips(self):
        self.run_clip("add-note", "n1")
        code, _, err = self.run_clip("clear", "c9")
        self.assertEqual(code, 2)
        self.assertIn("no clip with id", err)
        self.assertEqual(len(self.listed()), 1)

    def test_rejects_non_url_ref_and_empty_inputs(self):
        self.assertEqual(self.run_clip("add-ref", "not-a-url", "--title", "T")[0], 2)
        self.assertEqual(self.run_clip("add-ref", "https://a.example", "--title", "  ")[0], 2)
        self.assertEqual(self.run_clip("add-note", "   ")[0], 2)
        self.assertEqual(self.listed(), [])

    def test_sessions_are_isolated(self):
        self.run_clip("add-note", "mine")
        self.assertEqual(json.loads(self.run_clip("list", session="other-session")[1]), [])

    def test_clips_are_visible_to_session_meta_get(self):
        self.run_clip("add-note", "visible to hooks")
        sm = clip.load_session_meta()
        conn = sm.connect(Path(self.db))
        value = sm.read(conn, "claude-code", SID, "clips")
        self.assertEqual(value[0]["text"], "visible to hooks")

    def test_help_needs_no_session(self):
        code, out, _ = self.run_clip("help", session=None)
        self.assertEqual(code, 0)
        self.assertIn("/clip clear all", out)

    def test_store_commands_need_a_session(self):
        self.assertEqual(self.run_clip("list", session=None)[0], 2)


if __name__ == "__main__":
    unittest.main()
