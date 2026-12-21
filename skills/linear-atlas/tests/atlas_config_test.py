"""Tests for scripts/atlas_config.py: the per-project config file that holds a delivery model.

Run through the Docker command in SKILL.md. Never reads the real ~/.config/linear-atlas:
every test points the module at a temp directory.
"""
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import atlas_config  # noqa: E402

MODEL = {"stages": [
    {"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
    {"id": "prod", "label": "En prod", "branches": ["main"], "tag": "v*"}]}
SLUG = "484d7fc79130"


class AtlasConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "linear-atlas" / "config.json"
        self.saved_env = os.environ.pop(atlas_config.ENV_VAR, None)

    def tearDown(self):
        os.environ.pop(atlas_config.ENV_VAR, None)
        if self.saved_env is not None:
            os.environ[atlas_config.ENV_VAR] = self.saved_env
        self.tmp.cleanup()

    def listing(self):
        """Directory content without the lock sidecar (writers keep it; it is never deleted)."""
        return sorted(p.name for p in self.path.parent.iterdir() if not p.name.endswith(".lock"))

    def test_round_trip_creates_the_directory_and_a_readable_file(self):
        self.assertIsNone(atlas_config.get_delivery(SLUG, self.path))       # no file yet: nothing declared
        written = atlas_config.set_delivery(SLUG, MODEL, self.path)
        self.assertEqual(atlas_config.get_delivery(SLUG, self.path), written)
        self.assertEqual([s["id"] for s in written["stages"]], ["staging", "prod"])
        on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["format"], "linear-atlas-config/1")
        self.assertEqual(on_disk["projects"][SLUG]["delivery"]["format"], "delivery-model/1")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o644)
        self.assertEqual(self.listing(), ["config.json"])   # no temp file left

    def test_a_project_without_an_entry_reads_none(self):
        atlas_config.set_delivery(SLUG, MODEL, self.path)
        self.assertIsNone(atlas_config.get_delivery("ffffffffffff", self.path))

    def test_invalid_models_are_refused_and_nothing_is_written(self):
        bad = {
            "reserved id done": {"stages": [{"id": "done", "label": "x", "branches": ["main"]}]},
            "reserved id started": {"stages": [{"id": "started", "label": "x", "branches": ["main"]}]},
            "reserved id todo": {"stages": [{"id": "todo", "label": "x", "branches": ["main"]}]},
            "non-string id": {"stages": [{"id": ["a"], "label": "x", "branches": ["main"]}]},
            "override key id": dict(MODEL, repos={"r": {"prod": {"id": "other"}}}),
            "override branches null": dict(MODEL, repos={"r": {"prod": {"branches": None}}}),
            "override empty branches": dict(MODEL, repos={"r": {"prod": {"branches": []}}}),
            "override tag not a string": dict(MODEL, repos={"r": {"prod": {"tag": 3}}}),
        }
        for name, model in bad.items():
            with self.subTest(name), self.assertRaises(ValueError):
                atlas_config.set_delivery(SLUG, model, self.path)
        self.assertFalse(self.path.exists())

    def test_valid_overrides_are_kept(self):
        model = dict(MODEL, repos={"mail": {"prod": {"branches": ["release"], "tag": "r*"}, "staging": {}}})
        written = atlas_config.set_delivery(SLUG, model, self.path)
        self.assertEqual(written["repos"]["mail"]["prod"], {"branches": ["release"], "tag": "r*"})
        self.assertEqual(atlas_config.get_delivery(SLUG, self.path), written)

    def test_malformed_file_is_reported_and_left_untouched(self):
        self.path.parent.mkdir(parents=True)
        for text in ("{not json", "[]", '{"format": "other/9", "projects": {}}', '{"format": "linear-atlas-config/1", "projects": []}', ""):
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(text), self.assertRaises(atlas_config.ConfigError) as ctx:
                atlas_config.set_delivery(SLUG, MODEL, self.path)
            self.assertIsInstance(ctx.exception, ValueError)
            self.assertIn(str(self.path), str(ctx.exception))
            self.assertEqual(self.path.read_text(encoding="utf-8"), text)
            with self.assertRaises(atlas_config.ConfigError):
                atlas_config.get_delivery(SLUG, self.path)
            self.assertEqual(self.listing(), ["config.json"])

    def test_a_stored_invalid_model_is_a_config_error_on_read(self):
        self.path.parent.mkdir(parents=True)
        doc = {"format": "linear-atlas-config/1", "projects": {SLUG: {"delivery": {"stages": [{"id": "done", "label": "x", "branches": ["m"]}]}}}}
        self.path.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(atlas_config.ConfigError):
            atlas_config.get_delivery(SLUG, self.path)

    def test_two_threads_writing_two_projects_both_survive(self):
        errors = []

        def write(slug, branch):
            try:
                for _ in range(20):
                    model = {"stages": [{"id": "live", "label": "Live", "branches": [branch]}]}
                    atlas_config.set_delivery(slug, model, self.path)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=write, args=("aaaaaaaaaaaa", "trunk")),
                   threading.Thread(target=write, args=("bbbbbbbbbbbb", "release"))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(atlas_config.get_delivery("aaaaaaaaaaaa", self.path)["stages"][0]["branches"], ["trunk"])
        self.assertEqual(atlas_config.get_delivery("bbbbbbbbbbbb", self.path)["stages"][0]["branches"], ["release"])

    def test_two_processes_writing_two_projects_both_survive(self):
        import subprocess
        code = ("import sys; sys.path.insert(0, %r); import atlas_config\n"
                "slug, branch, path = sys.argv[1:]\n"
                "for _ in range(25):\n"
                "    atlas_config.set_delivery(slug, {'stages': [{'id': 'live', 'label': 'L', 'branches': [branch]}]}, path)\n"
                % str(HERE.parent / "scripts"))
        procs = [subprocess.Popen([sys.executable, "-I", "-c", code, slug, branch, str(self.path)], stderr=subprocess.PIPE, text=True)
                 for slug, branch in (("aaaaaaaaaaaa", "trunk"), ("bbbbbbbbbbbb", "release"), ("cccccccccccc", "main"))]
        for proc in procs:
            _, err = proc.communicate()
            self.assertEqual(proc.returncode, 0, err)
        for slug, branch in (("aaaaaaaaaaaa", "trunk"), ("bbbbbbbbbbbb", "release"), ("cccccccccccc", "main")):
            self.assertEqual(atlas_config.get_delivery(slug, self.path)["stages"][0]["branches"], [branch])

    def test_other_projects_and_unknown_keys_are_preserved(self):
        self.path.parent.mkdir(parents=True)
        doc = {"format": "linear-atlas-config/1", "future": {"x": 1},
               "projects": {"cccccccccccc": {"delivery": MODEL, "note": "keep"}, SLUG: {"note": "mine"}}}
        self.path.write_text(json.dumps(doc), encoding="utf-8")
        atlas_config.set_delivery(SLUG, MODEL, self.path)
        after = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(after["future"], {"x": 1})
        self.assertEqual(after["projects"]["cccccccccccc"], doc["projects"]["cccccccccccc"])
        self.assertEqual(after["projects"][SLUG]["note"], "mine")
        self.assertIn("delivery", after["projects"][SLUG])

    def test_get_is_lock_free_and_works_on_a_read_only_directory(self):
        atlas_config.set_delivery(SLUG, MODEL, self.path)
        before = sorted(p.name for p in self.path.parent.iterdir())
        (self.path.parent / "config.json.lock").unlink()                  # a reader must not need it, nor recreate it
        before.remove("config.json.lock")
        os.chmod(self.path.parent, 0o555)
        try:
            self.assertIsNotNone(atlas_config.get_delivery(SLUG, self.path))
        finally:
            os.chmod(self.path.parent, 0o755)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), before)   # get created no lockfile

    def test_path_precedence_cli_then_env_then_default(self):
        self.assertEqual(atlas_config.config_path(), atlas_config.DEFAULT_PATH)
        os.environ[atlas_config.ENV_VAR] = "/env/config.json"
        self.assertEqual(atlas_config.config_path(), Path("/env/config.json"))
        self.assertEqual(atlas_config.config_path("/cli/config.json"), Path("/cli/config.json"))
        os.environ[atlas_config.ENV_VAR] = ""
        self.assertEqual(atlas_config.config_path(), atlas_config.DEFAULT_PATH)   # an empty variable is unset

    def test_default_path_is_under_the_home_config_dir(self):
        self.assertEqual(atlas_config.DEFAULT_PATH, Path.home() / ".config" / "linear-atlas" / "config.json")

    def test_get_and_set_honour_the_environment_variable(self):
        os.environ[atlas_config.ENV_VAR] = str(self.path)
        atlas_config.set_delivery(SLUG, MODEL)
        self.assertTrue(self.path.is_file())
        self.assertIsNotNone(atlas_config.get_delivery(SLUG))


if __name__ == "__main__":
    unittest.main()
