"""Tests for scripts/pr_link_check.py: offline, no network, no gh, no sleeping."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "pr_link_check.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
import pr_link_check as plc  # noqa: E402

PR_URL = "https://github.com/acme/shop/pull/12"


def issue(key, ttype="Technical task", state="started", attachments=(), children=(), description="", ws="acme"):
    return {
        "identifier": key,
        "url": "https://linear.app/%s/issue/%s/some-slug" % (ws, key.lower()),
        "description": description,
        "state": {"name": state, "type": state},
        "labels": {"nodes": [{"name": ttype, "parent": {"name": "Type"}}]},
        "children": {"nodes": [{"identifier": c, "labels": {"nodes": [{"name": t, "parent": {"name": "Type"}}]}}
                               for c, t in children]},
        "attachments": {"nodes": [{"url": u, "title": "PR", "sourceType": "github"} for u in attachments]},
    }


def link(key, ws="acme"):
    return "[%s](https://linear.app/%s/issue/%s/slug)" % (key, ws, key)


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = plc.main(list(args), sleep=lambda s: None)
        except SystemExit as exc:  # argparse
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def tmp_json(data):
    fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(data, fh)
    fh.close()
    return fh.name


class KeyTests(unittest.TestCase):
    def test_branch_lowercase_is_uppercased(self):
        self.assertEqual(plc.extract_keys({"headRefName": "feature/tt-12-thing"}), ["TT-12"])

    def test_code_fence_ignored(self):
        body = "Fixes " + link("TT-1") + "\n```\nTT-99 in code\n```\n~~~\nTT-98\n~~~\n"
        self.assertEqual(plc.extract_keys({"body": body}), ["TT-1"])

    def test_trailers_and_dedupe_order(self):
        pr = {"headRefName": "x/tt-2", "title": "feat: TT-2 and TT-3",
              "commits": [{"messageHeadline": "wip", "messageBody": "Refs: TT-4, TT-2\nPart of TT-5\nFixes: TT-6"}]}
        self.assertEqual(plc.extract_keys(pr), ["TT-2", "TT-3", "TT-4", "TT-5", "TT-6"])

    def test_commit_body_without_trailer_ignored(self):
        pr = {"commits": [{"messageHeadline": "wip", "messageBody": "mentions TT-7 in prose"}]}
        self.assertEqual(plc.extract_keys(pr), [])


class LinkTests(unittest.TestCase):
    def test_correct_link(self):
        self.assertTrue(plc.has_markdown_link("see " + link("TT-1"), "TT-1"))
        self.assertTrue(plc.has_markdown_link("[TT-1](https://linear.app/acme/issue/TT-1)", "TT-1"))

    def test_bare_key_fails(self):
        self.assertFalse(plc.has_markdown_link("Fixes TT-1", "TT-1"))

    def test_bare_url_fails(self):
        self.assertFalse(plc.has_markdown_link("https://linear.app/acme/issue/TT-1/slug", "TT-1"))

    def test_wrong_text_fails(self):
        self.assertFalse(plc.has_markdown_link("[the ticket](https://linear.app/acme/issue/TT-1/slug)", "TT-1"))

    def test_wrong_issue_url_fails(self):
        self.assertFalse(plc.has_markdown_link("[TT-1](https://linear.app/acme/issue/TT-2/slug)", "TT-1"))

    def test_link_in_fence_does_not_count(self):
        self.assertFalse(plc.has_markdown_link("```\n" + link("TT-1") + "\n```", "TT-1"))


class UrlTests(unittest.TestCase):
    def test_normalisation(self):
        base = PR_URL
        for variant in (base + "/", base + "/files", base + "/commits", base + "?diff=split", base + "#issue-1",
                        base + "/files?w=1", base.upper()):
            self.assertEqual(plc.normalize_url(variant), plc.normalize_url(base), variant)

    def test_other_pr_differs(self):
        self.assertNotEqual(plc.normalize_url(PR_URL), plc.normalize_url("https://github.com/acme/shop/pull/123"))


def fetch_from(issues):
    return lambda k: issues.get(k)


class PrCheckTests(unittest.TestCase):
    def pr(self, body, **kw):
        return dict({"title": "feat", "body": body, "headRefName": "feature/tt-1-x", "url": PR_URL, "commits": []}, **kw)

    def ids(self, findings):
        return sorted((f["id"], f["ticket"]) for f in findings)

    def test_all_good(self):
        f, s = plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": issue("TT-1", attachments=[PR_URL + "/files"])}))
        self.assertEqual((f, s), ([], []))

    def test_body_lacks_link(self):
        f, _ = plc.check_pr(self.pr("Fixes TT-1"), fetch_from({"TT-1": issue("TT-1", attachments=[PR_URL])}))
        self.assertEqual(self.ids(f), [("pr-body-lacks-link", "TT-1")])

    def test_attachment_missing(self):
        f, _ = plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": issue("TT-1")}))
        self.assertEqual(self.ids(f), [("issue-lacks-pr-attachment", "TT-1")])
        self.assertNotIn("description", f[0]["message"])

    def test_attachment_only_in_description(self):
        i = issue("TT-1", description="PR: " + PR_URL)
        f, _ = plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": i}))
        self.assertEqual(self.ids(f), [("issue-lacks-pr-attachment", "TT-1")])
        self.assertIn("only in description", f[0]["message"])

    def test_other_pr_attached_fails(self):
        i = issue("TT-1", attachments=["https://github.com/acme/shop/pull/13"])
        f, _ = plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": i}))
        self.assertEqual(self.ids(f), [("issue-lacks-pr-attachment", "TT-1")])

    def test_type_skipped(self):
        f, s = plc.check_pr(self.pr("TT-1"), fetch_from({"TT-1": issue("TT-1", ttype="Proof")}))
        self.assertEqual(f, [])
        self.assertEqual(s, ["TT-1 skipped (type Proof)"])

    def test_types_override(self):
        f, _ = plc.check_pr(self.pr("TT-1"), fetch_from({"TT-1": issue("TT-1", ttype="Proof")}), types=("Proof",))
        self.assertEqual(self.ids(f), [("issue-lacks-pr-attachment", "TT-1"), ("pr-body-lacks-link", "TT-1")])

    def test_issue_not_found(self):
        f, _ = plc.check_pr(self.pr(""), fetch_from({}))
        self.assertEqual(self.ids(f), [("issue-not-found", "TT-1")])

    def test_bug_with_task_children_exempt_from_attachment_only(self):
        bug = issue("TT-1", ttype="Bug", children=[("TT-2", "Technical task")])
        f, _ = plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": bug}))
        self.assertEqual(f, [])
        f, _ = plc.check_pr(self.pr("TT-1"), fetch_from({"TT-1": bug}))
        self.assertEqual(self.ids(f), [("pr-body-lacks-link", "TT-1")])

    def test_bug_without_task_children_not_exempt(self):
        bug = issue("TT-1", ttype="Bug", children=[("TT-2", "Question")])
        f, _ = plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": bug}))
        self.assertEqual(self.ids(f), [("issue-lacks-pr-attachment", "TT-1")])

    def test_retry_succeeds_on_second_fetch(self):
        calls, sleeps = [], []

        def fetch(key):
            calls.append(key)
            return issue(key, attachments=[PR_URL] if len(calls) >= 2 else [])
        f, _ = plc.check_pr(self.pr(link("TT-1")), fetch, retries=3, wait=20, sleep=sleeps.append)
        self.assertEqual(f, [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps, [20])

    def test_retry_exhausted(self):
        sleeps = []
        f, _ = plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": issue("TT-1")}), retries=2, wait=5,
                            sleep=sleeps.append)
        self.assertEqual(self.ids(f), [("issue-lacks-pr-attachment", "TT-1")])
        self.assertEqual(sleeps, [5, 5])

    def test_no_retry_by_default(self):
        sleeps = []
        plc.check_pr(self.pr(link("TT-1")), fetch_from({"TT-1": issue("TT-1")}), sleep=sleeps.append)
        self.assertEqual(sleeps, [])


class WeakStrongTests(unittest.TestCase):
    def pr(self, **kw):
        return dict({"title": "t", "body": "", "headRefName": "main", "url": PR_URL, "commits": []}, **kw)

    def test_sources(self):
        src = plc.extract_key_sources(self.pr(headRefName="x/tt-1", body="UTF-8", commits=[
            {"messageHeadline": "h", "messageBody": "Refs: TT-2"}]))
        self.assertEqual(src, {"TT-1": {"branch"}, "UTF-8": {"body"}, "TT-2": {"trailer"}})

    def test_weak_unknown_is_a_note(self):
        f, s = plc.check_pr(self.pr(body="encoded as UTF-8"), fetch_from({}))
        self.assertEqual(f, [])
        self.assertEqual(s, ["UTF-8 ignored: no such Linear issue, probably not a ticket"])

    def test_strong_unknown_branch_and_trailer(self):
        f, _ = plc.check_pr(self.pr(headRefName="feature/zz-9-x"), fetch_from({}))
        self.assertEqual([(x["id"], x["ticket"]) for x in f], [("issue-not-found", "ZZ-9")])
        f, _ = plc.check_pr(self.pr(commits=[{"messageHeadline": "h", "messageBody": "Fixes: ZZ-8"}]), fetch_from({}))
        self.assertEqual([(x["id"], x["ticket"]) for x in f], [("issue-not-found", "ZZ-8")])

    def test_require_ticket(self):
        pr = self.pr(body="UTF-8")
        self.assertEqual(plc.check_pr(pr, fetch_from({}))[0], [])
        f, _ = plc.check_pr(pr, fetch_from({}), require_ticket=True)
        self.assertEqual([(x["id"], x["ticket"]) for x in f], [("pr-names-no-ticket", "-")])
        proof = {"TT-1": issue("TT-1", ttype="Proof")}
        f, _ = plc.check_pr(self.pr(headRefName="tt-1"), fetch_from(proof), require_ticket=True)
        self.assertEqual([x["id"] for x in f], ["pr-names-no-ticket"])

    def test_cli_exit_codes(self):
        pr_file = tmp_json(self.pr(body="UTF-8"))
        iss = tmp_json({})
        self.addCleanup(os.unlink, pr_file)
        self.addCleanup(os.unlink, iss)
        self.assertEqual(run_cli("pr", "--pr-json", pr_file, "--issues-json", iss)[0], 0)
        self.assertEqual(run_cli("pr", "--pr-json", pr_file, "--issues-json", iss, "--require-ticket")[0], 1)
        br = tmp_json(self.pr(headRefName="zz-9"))
        self.addCleanup(os.unlink, br)
        self.assertEqual(run_cli("pr", "--pr-json", br, "--issues-json", iss)[0], 1)


class DoneTests(unittest.TestCase):
    def check(self, url=None, **kw):
        i = issue("TT-1", state="completed", attachments=[url] if url else [], **kw)
        return plc.check_done({"TT-1": i})

    def test_pr_shapes_pass(self):
        for url in ("https://github.com/o/r/pull/5",
                    "https://gitlab.example.com/group/sub/proj/-/merge_requests/9",
                    "https://bitbucket.org/ws/repo/pull-requests/3"):
            self.assertEqual(self.check(url)[0], [], url)

    def test_non_pr_attachment_fails(self):
        f, _ = self.check("https://github.com/o/r/issues/5")
        self.assertEqual([x["id"] for x in f], ["done-ticket-lacks-pr-attachment"])

    def test_no_attachment_fails_and_description_detail(self):
        f, _ = self.check()
        self.assertEqual(len(f), 1)
        self.assertNotIn("description", f[0]["message"])
        f, _ = self.check(description="merged in https://github.com/o/r/pull/5")
        self.assertIn("only in description", f[0]["message"])

    def test_state_filter(self):
        i = issue("TT-1", state="started")
        f, _ = plc.check_done({"TT-1": i})
        self.assertEqual(f, [])
        f, _ = plc.check_done({"TT-1": i}, states=("started",))
        self.assertEqual(len(f), 1)

    def test_type_skip_and_bug_exemption(self):
        f, s = plc.check_done({"TT-1": issue("TT-1", ttype="Proof", state="completed")})
        self.assertEqual((f, len(s)), ([], 1))
        bug = issue("TT-2", ttype="Bug", state="completed", children=[("TT-3", "Technical task")])
        f, s = plc.check_done({"TT-2": bug})
        self.assertEqual((f, len(s)), ([], 1))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.pr_file = tmp_json({"title": "t", "body": link("TT-1"), "headRefName": "x", "url": PR_URL, "commits": []})
        self.addCleanup(os.unlink, self.pr_file)

    def issues_file(self, data):
        path = tmp_json(data)
        self.addCleanup(os.unlink, path)
        return path

    def test_exit_0_and_json_shape(self):
        iss = self.issues_file({"TT-1": issue("TT-1", attachments=[PR_URL])})
        code, out, _ = run_cli("pr", "--pr-json", self.pr_file, "--issues-json", iss, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"ok": True, "findings": [], "skipped": []})

    def test_exit_1_with_findings(self):
        iss = self.issues_file({"TT-1": issue("TT-1")})
        code, out, _ = run_cli("pr", "--pr-json", self.pr_file, "--issues-json", iss, "--json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["ok"])
        self.assertEqual(set(data["findings"][0]), {"id", "ticket", "message"})
        self.assertEqual(data["findings"][0]["id"], "issue-lacks-pr-attachment")

    def test_human_output(self):
        iss = self.issues_file({"TT-1": issue("TT-1")})
        code, out, _ = run_cli("pr", "--pr-json", self.pr_file, "--issues-json", iss)
        self.assertEqual(code, 1)
        self.assertIn("issue-lacks-pr-attachment: TT-1", out)

    def test_exit_2_usage(self):
        iss = self.issues_file({})
        self.assertEqual(run_cli("pr", "--issues-json", iss)[0], 2)
        self.assertEqual(run_cli("pr", "--pr-json", "/nonexistent.json", "--issues-json", iss)[0], 2)
        self.assertEqual(run_cli("issues", "--states", "completed")[0], 2)
        self.assertEqual(run_cli("--bogus")[0], 2)

    def test_issues_subcommand(self):
        iss = self.issues_file({
            "TT-1": issue("TT-1", state="completed", attachments=["https://github.com/o/r/pull/1"]),
            "TT-2": issue("TT-2", state="completed"),
            "TT-3": issue("TT-3", state="started"),
        })
        code, out, _ = run_cli("issues", "--issues-json", iss, "--json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual([f["ticket"] for f in data["findings"]], ["TT-2"])
        code, out, _ = run_cli("issues", "--issues", "tt-1", "--issues-json", iss, "--json")
        self.assertEqual(code, 0)

    def test_help(self):
        for argv in (["--help"], ["pr", "--help"], ["issues", "--help"]):
            self.assertEqual(run_cli(*argv)[0], 0)


if __name__ == "__main__":
    unittest.main()
