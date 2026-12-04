"""Runs the jsdom page tests (tests/browser/persistence.test.js) when Node and jsdom are available.

The default Docker command (python:3.12-slim) has no Node, so this test is skipped there; run
`sh skills/linear-project-artifact/tests/run-browser-tests.sh` for the full behavioural run.
Set JSDOM_NODE_PATH to a node_modules folder holding jsdom to run it on the host.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURE = SKILL.parent / "linear-atlas" / "tests" / "fixtures" / "linear-deps-milestones.json"
JS_TEST = SKILL / "tests" / "browser" / "persistence.test.js"
sys.path.insert(0, str(SKILL / "scripts"))

import project_report  # noqa: E402

NARRATIVE = {"status": "at_risk", "headline": "h", "summary": ["s"], "blockers": [], "risks": [], "next": []}


class PagePersistenceTest(unittest.TestCase):
    def test_sidebar_filters_and_remembered_selection(self):
        node = shutil.which("node")
        node_path = os.environ.get("JSDOM_NODE_PATH", "")
        if not node or not (Path(node_path) / "jsdom").is_dir():
            self.skipTest("needs node + jsdom (JSDOM_NODE_PATH); see tests/run-browser-tests.sh")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            project_report.main(["collect", "--from-json", str(FIXTURE), "--out", str(out)])
            (out / "narrative.json").write_text(json.dumps(NARRATIVE), encoding="utf-8")
            project_report.main(["build", "--out", str(out)])
            env = dict(os.environ, REPORT_HTML=str(out / "report.html"), NODE_PATH=node_path)
            run = subprocess.run([node, "--test", str(JS_TEST)], env=env, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
