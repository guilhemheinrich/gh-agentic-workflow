"""Windows regressions: drive-letter clone paths and non-cp1252 UTF-8 output of gh/git."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import forge_mcp  # noqa: E402
from forge_contract import ForgeError, native_abs_path  # noqa: E402
from providers.github import GitHubProvider, subprocess_runner  # noqa: E402


class NativePathTest(unittest.TestCase):
    def test_windows_drive_and_unc_paths_are_absolute(self):
        for p in ("D:\\code\\repo", "d:/code/repo", "\\\\host\\share\\repo"):
            self.assertEqual(native_abs_path(p, windows=True), p)

    def test_windows_msys_path_becomes_a_drive_path(self):
        self.assertEqual(native_abs_path("/d/code/repo", windows=True), "D:/code/repo")
        self.assertEqual(native_abs_path("/c", windows=True), "C:/")

    def test_relative_is_rejected_everywhere(self):
        for win in (True, False):
            for p in ("relative", "code\\repo", "./x"):
                with self.assertRaises(ForgeError) as c:
                    native_abs_path(p, windows=win)
                self.assertEqual(c.exception.code, "bad_input")

    def test_posix_unchanged(self):
        self.assertEqual(native_abs_path("/home/u/repo", windows=False), "/home/u/repo")
        with self.assertRaises(ForgeError):
            native_abs_path("D:\\code\\repo", windows=False)

    def test_tools_accept_the_native_path_of_a_real_clone(self):
        # Exercises the whole tool with the path form of the running OS (D:\... on Windows).
        with tempfile.TemporaryDirectory() as d:
            sh = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)  # noqa: E731
            sh("init", "-q", "-b", "main")
            sh("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
            sh("remote", "add", "origin", "git@github.com:o/r.git")
            sha = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
            self.assertEqual(forge_mcp.call_tool("forge_repo_from_remote", {"repo_path": d})["repo"], "github:o/r")
            out = forge_mcp.call_tool("forge_is_ancestor", {"repo_path": d, "commit": sha, "ref": "main"})
            self.assertTrue(out["ok"] and out["ancestor"], out)


class Utf8DecodingTest(unittest.TestCase):
    def test_runner_decodes_utf8_not_the_locale_codepage(self):
        # 0x8d is undefined in cp1252: with the locale default, text=True crashes on Windows.
        code = "import sys; sys.stdout.buffer.write('{\"a\": \"\u00e9\u20ac\u2713 \ud83d\ude00\"}'.encode('utf-8'))"
        rc, out, _ = subprocess_runner(sys.executable)(["-c", code])
        self.assertEqual(rc, 0)
        self.assertIn("\u2713", out)

    def test_runner_requests_utf8_with_replacement(self):
        with mock.patch("providers.github.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "{}", "")
            subprocess_runner("gh")(["api", "x"])
        kw = run.call_args.kwargs
        self.assertEqual((kw["encoding"], kw["errors"]), ("utf-8", "replace"))

    def test_pr_status_survives_utf8_payload(self):
        calls = []

        def run(args):
            calls.append(args)
            return 0, '{"title": "caf\u00e9 \u2713", "number": 1, "state": "open", "html_url": "u"}', ""

        pr = GitHubProvider(runner=run).pr_status("github:o/r", 1)["pr"]
        self.assertEqual(pr["title"], "caf\u00e9 \u2713")

    def test_local_git_helper_requests_utf8(self):
        with mock.patch("forge_mcp.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "", "")
            forge_mcp._git(["status"])
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")


if __name__ == "__main__":
    unittest.main()
