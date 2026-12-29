"""Tests for scripts/exact_sha_verdict.py + collector (GMA-784).

Report-only exact-SHA verdict check: replay fixtures, planted failures,
CLI exit behavior, collector sanitization, and the report-only workflow file.
Stdlib only; no network.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import exact_sha_verdict as esv  # noqa: E402
from scripts import collect_exact_sha_snapshot as collector  # noqa: E402
from scripts import review_policy as rp  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "exact_sha_verdict"
REPLAY_DIR = FIXTURES / "replay"
PLANTED_DIR = FIXTURES / "planted"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "exact-sha-verdict.yml"

REPLAY_NAMES = [
    "agent-bootstrap-77",
    "agent-bootstrap-78",
    "agent-bootstrap-79",
    "gville-110",
    "gville-111",
    "packet-96",
    "re-crm-poc-100",
    "re-crm-poc-101",
    "re-crm-poc-102",
    "re-crm-poc-99",
]
SKIP_LINE = "path-filter skip: .github/workflows/phase2-template-render.yml"
HEAD = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
OTHER = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


def load_fixture(directory: Path, name: str) -> dict:
    return json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))


def verdict_body(sha: str, decision: str = "APPROVE", round_no: int = 1,
                 review: str = "rev-1", impl: str = "impl-1") -> str:
    return (
        f"Verdict: {decision} @{sha} (round {round_no}/2, grok-4.7 high)\n"
        f"Implementer-Model: qwen/qwen4-max\n"
        f"Implementer-Session: {impl}\n"
        f"Review-Session: {review}"
    )


def base_snapshot(**overrides) -> dict:
    snap = {
        "repo": "agent-bootstrap",
        "pr": 1,
        "head_sha": HEAD,
        "base_ref": "main",
        "comments": [{"id": 1, "created_at": "2026-12-27T05:00:00Z",
                      "body": verdict_body(HEAD)}],
        "check_runs": [],
        "workflow_runs": [],
        "changed_files": ["scripts/example.py"],
        "path_filters": [],
    }
    snap.update(overrides)
    return snap


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = esv.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def planted_report(name: str) -> dict:
    return esv.evaluate(load_fixture(PLANTED_DIR, name))


def workflow_run(run_id: int = 1001, suite: int = 101,
                 path: str = ".github/workflows/ci.yml", event: str = "pull_request",
                 status: str = "completed", conclusion: str = "success") -> dict:
    return {"id": run_id, "check_suite_id": suite, "path": path, "event": event,
            "head_sha": HEAD, "created_at": "2026-12-27T04:59:00Z",
            "status": status, "conclusion": conclusion}


def actions_check(name: str = "unit", suite: int = 101, status: str = "completed",
                  conclusion: str = "success") -> dict:
    return {"name": name, "head_sha": HEAD, "status": status, "conclusion": conclusion,
            "app_slug": "github-actions", "check_suite_id": suite,
            "details_url": f"https://github.com/o/r/actions/runs/{suite}/job/1"}


class ReplayTests(unittest.TestCase):
    def test_all_ten_replay_fixtures_pass(self):
        for name in REPLAY_NAMES:
            with self.subTest(fixture=name):
                report = esv.evaluate(load_fixture(REPLAY_DIR, name))
                self.assertEqual(report["result"], "pass", report)
                self.assertEqual(report["a"], "pass")
                self.assertEqual(report["b"], "pass")
                self.assertEqual(report["c"], "pass")

    def test_replay_directory_has_exactly_ten_snapshots(self):
        self.assertEqual(sorted(p.stem for p in REPLAY_DIR.glob("*.json")), REPLAY_NAMES)

    def test_gville_fixtures_print_path_filter_skip(self):
        for name in ("gville-110", "gville-111"):
            with self.subTest(fixture=name):
                report = esv.evaluate(load_fixture(REPLAY_DIR, name))
                self.assertIn(SKIP_LINE, report["path_filter_skips"])
                self.assertEqual(report["c"], "pass")

    def test_agent_bootstrap_fixtures_exclude_skipped_push_advisory(self):
        for name in ("agent-bootstrap-77", "agent-bootstrap-78", "agent-bootstrap-79"):
            with self.subTest(fixture=name):
                snap = load_fixture(REPLAY_DIR, name)
                skipped = [
                    c for c in snap["check_runs"]
                    if c["name"] == "pr-body-format-advisory" and c["conclusion"] == "skipped"
                ]
                self.assertTrue(skipped, "fixture must contain a skipped push advisory")
                push_suites = {
                    r["check_suite_id"] for r in snap["workflow_runs"] if r["event"] == "push"
                }
                for check in skipped:
                    self.assertIn(check["check_suite_id"], push_suites)
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "pass")
                kept_names = {c["name"] for c in report["checks"]["kept"]}
                self.assertIn("pr-body-format-advisory", kept_names)
                for check in report["checks"]["kept"]:
                    self.assertNotEqual(check["conclusion"], "skipped")

    def test_re_crm_99_latest_revise_at_head_passes(self):
        report = esv.evaluate(load_fixture(REPLAY_DIR, "re-crm-poc-99"))
        self.assertEqual(report["result"], "pass")
        self.assertEqual(report["verdict"]["decision"], "REVISE")
        self.assertEqual(report["verdict"]["sha"], "69131cc5e0847716914811b6f37760fd649539de")

    def test_round_three_of_two_passes(self):
        for name in ("agent-bootstrap-79", "re-crm-poc-101"):
            with self.subTest(fixture=name):
                report = esv.evaluate(load_fixture(REPLAY_DIR, name))
                self.assertEqual(report["result"], "pass")
                self.assertEqual(report["verdict"]["round"], 3)
                self.assertEqual(report["verdict"]["cap"], 2)


class PlantedVerdictTests(unittest.TestCase):
    def test_stale_sha_fails_a(self):
        report = planted_report("stale-sha")
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_self_review_same_session_fails_b(self):
        report = planted_report("self-review-same-session")
        self.assertEqual(report["a"], "pass")
        self.assertEqual(report["b"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertTrue(any("same_session" in e for e in report["b_errors"]))

    def test_self_review_same_model_fails_b(self):
        report = planted_report("self-review-same-model")
        self.assertEqual(report["b"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_no_verdict_fails_a_and_b(self):
        report = planted_report("no-verdict")
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["b"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_malformed_verdict_fails_a(self):
        report = planted_report("malformed-verdict")
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertTrue(report["a_errors"])

    def test_latest_verdict_wins(self):
        report = planted_report("latest-verdict-wins")
        self.assertEqual(report["result"], "pass")
        self.assertEqual(report["verdict"]["sha"], HEAD)
        self.assertEqual(report["verdict"]["round"], 2)

    def test_later_non_verdict_comment_does_not_replace_verdict(self):
        report = planted_report("later-non-verdict")
        self.assertEqual(report["result"], "pass")
        self.assertEqual(report["verdict"]["sha"], HEAD)

    def test_sort_uses_id_when_created_at_ties(self):
        snap = base_snapshot(comments=[
            {"id": 2, "created_at": "2026-12-27T06:00:00Z", "body": verdict_body(HEAD, round_no=2)},
            {"id": 1, "created_at": "2026-12-27T06:00:00Z", "body": verdict_body(OTHER)},
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["verdict"]["sha"], HEAD)
        self.assertEqual(report["result"], "pass")

    def test_short_head_sha_fails_a(self):
        report = planted_report("short-head-sha")
        self.assertEqual(report["a"], "fail")
        self.assertTrue(any("40" in e for e in report["a_errors"]))

    def test_uppercase_head_sha_fails_a(self):
        snap = base_snapshot(head_sha=HEAD.upper(),
                             comments=[{"id": 1, "created_at": "2026-12-27T05:00:00Z",
                                        "body": verdict_body(HEAD)}])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")

    def test_revise_at_head_passes_a(self):
        snap = base_snapshot(comments=[{"id": 1, "created_at": "2026-12-27T05:00:00Z",
                                        "body": verdict_body(HEAD, decision="REVISE")}])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "pass")
        self.assertEqual(report["result"], "pass")

    def test_seven_char_verdict_sha_prefix_matches_full_head(self):
        snap = base_snapshot(comments=[{"id": 1, "created_at": "2026-12-27T05:00:00Z",
                                        "body": verdict_body(HEAD[:7])}])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "pass")


class PlantedCheckTests(unittest.TestCase):
    def test_red_check_fails_c(self):
        report = planted_report("red-check")
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_skipped_pull_request_check_fails_c(self):
        report = planted_report("skipped-check")
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_cancelled_pull_request_check_fails_c(self):
        report = planted_report("cancelled-check")
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_push_skipped_check_does_not_fail(self):
        report = planted_report("push-skipped")
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["result"], "pass")

    def test_cursor_checks_and_reporter_excluded(self):
        report = planted_report("cursor-and-reporter-excluded")
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["result"], "pass")
        kept_names = {c["name"] for c in report["checks"]["kept"]}
        self.assertEqual(kept_names, {"unit"})

    def test_unjoinable_actions_check_warns_and_fails_c(self):
        report = planted_report("unjoinable-check")
        self.assertEqual(report["c"], "fail")
        self.assertTrue(any("event" in w for w in report["warnings"]))

    def test_details_url_run_id_join(self):
        report = planted_report("details-url-join")
        self.assertEqual(report["c"], "fail")
        self.assertFalse(any("event" in w for w in report["warnings"]))

    def test_unfinished_check_makes_c_pending(self):
        report = planted_report("pending-check")
        self.assertEqual(report["c"], "pending")
        self.assertEqual(report["result"], "pending")

    def test_failure_wins_over_pending(self):
        report = planted_report("failure-beats-pending")
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_older_pull_request_run_of_same_workflow_is_kept(self):
        report = planted_report("older-pr-run-failure")
        self.assertEqual(report["c"], "fail")
        kept = report["checks"]["kept"]
        self.assertEqual(len(kept), 2)
        self.assertIn("failure", {c["conclusion"] for c in kept})

    def test_check_on_other_sha_is_not_kept(self):
        snap = base_snapshot(
            check_runs=[{"name": "unit", "head_sha": OTHER, "status": "completed",
                         "conclusion": "failure", "app_slug": "github-actions",
                         "check_suite_id": 101, "details_url": ""}],
            workflow_runs=[{"id": 1001, "check_suite_id": 101, "path": ".github/workflows/ci.yml",
                            "event": "pull_request", "head_sha": OTHER,
                            "created_at": "2026-12-27T04:59:00Z",
                            "status": "completed", "conclusion": "failure"}],
        )
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["checks"]["kept"], [])

    def test_non_actions_check_is_not_kept(self):
        snap = base_snapshot(
            check_runs=[{"name": "external-lint", "head_sha": HEAD, "status": "completed",
                         "conclusion": "failure", "app_slug": "some-app",
                         "check_suite_id": 101, "details_url": ""}],
        )
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")


class RunLevelCheckTests(unittest.TestCase):
    def test_bad_run_without_check_runs_fails_c_and_warns(self):
        for conclusion in sorted(esv.BAD_CONCLUSIONS):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any(conclusion in w and "no check runs" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_unfinished_run_without_check_runs_is_pending(self):
        for status in ("queued", "in_progress"):
            with self.subTest(status=status):
                snap = base_snapshot(workflow_runs=[
                    workflow_run(status=status, conclusion=None)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "pending")
                self.assertEqual(report["result"], "pending")

    def test_run_with_check_runs_does_not_add_no_check_runs_warning(self):
        snap = base_snapshot(check_runs=[actions_check()],
                             workflow_runs=[workflow_run()])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_warn_conclusions_warn_without_failing(self):
        for conclusion in ("timed_out", "action_required", "startup_failure"):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(
                    check_runs=[actions_check(conclusion=conclusion)],
                    workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "pass")
                self.assertEqual(report["result"], "pass")
                self.assertTrue(any(conclusion in w for w in report["warnings"]),
                                report["warnings"])

    def test_run_warn_conclusion_without_check_runs_warns_not_fails(self):
        for conclusion in ("timed_out", "action_required", "startup_failure"):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "pass")
                self.assertTrue(any(conclusion in w for w in report["warnings"]),
                                report["warnings"])

    def test_bad_push_run_without_check_runs_is_ignored(self):
        snap = base_snapshot(workflow_runs=[workflow_run(event="push", conclusion="failure")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_excluded_reporter_run_does_not_fail(self):
        snap = base_snapshot(workflow_runs=[
            workflow_run(path=".github/workflows/exact-sha-verdict.yml", conclusion="failure")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_bad_run_on_other_sha_is_ignored(self):
        run = workflow_run(conclusion="failure")
        run["head_sha"] = OTHER
        report = esv.evaluate(base_snapshot(workflow_runs=[run]))
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_bad_run_wins_over_pending_run(self):
        snap = base_snapshot(workflow_runs=[
            workflow_run(conclusion="failure"),
            workflow_run(run_id=1002, suite=102, status="queued", conclusion=None)])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_run_conclusion_failure_with_green_check_warns_not_fails(self):
        snap = base_snapshot(check_runs=[actions_check()],
                             workflow_runs=[workflow_run(conclusion="failure")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertTrue(any("failure" in w for w in report["warnings"]),
                        report["warnings"])


class PathFilterTests(unittest.TestCase):
    def test_matched_filter_has_no_skip_line(self):
        report = planted_report("path-filter-matched")
        self.assertEqual(report["path_filter_skips"], [])
        self.assertEqual(report["result"], "pass")

    def test_pull_request_run_present_suppresses_skip(self):
        snap = load_fixture(PLANTED_DIR, "path-filter-matched")
        snap["changed_files"] = ["src/lib/other.ts"]
        snap["workflow_runs"].append({
            "id": 1002, "check_suite_id": 102,
            "path": ".github/workflows/phase2-template-render.yml",
            "event": "pull_request", "head_sha": HEAD,
            "created_at": "2026-12-27T04:59:00Z", "status": "completed",
            "conclusion": "success",
        })
        report = esv.evaluate(snap)
        self.assertEqual(report["path_filter_skips"], [])

    def test_glob_star_matches_one_segment(self):
        self.assertTrue(esv.glob_match("src/*.py", "src/main.py"))
        self.assertFalse(esv.glob_match("src/*.py", "src/deep/main.py"))

    def test_glob_double_star_matches_any_depth(self):
        self.assertTrue(esv.glob_match("infra/phase2/**", "infra/phase2/a/b.tf"))
        self.assertTrue(esv.glob_match("infra/phase2/**", "infra/phase2/a.tf"))
        self.assertFalse(esv.glob_match("infra/phase2/**", "infra/phase3/a.tf"))

    def test_glob_leading_bang_negates(self):
        self.assertTrue(esv.glob_match("!docs/**", "src/main.py"))
        self.assertFalse(esv.glob_match("!docs/**", "docs/readme.md"))

    def test_exact_path_matches(self):
        self.assertTrue(esv.glob_match(".github/workflows/x.yml", ".github/workflows/x.yml"))
        self.assertFalse(esv.glob_match(".github/workflows/x.yml", ".github/workflows/y.yml"))

    def test_filter_matches_paths_and_ignore(self):
        filt = {"paths": ["src/**"], "paths_ignore": ["src/generated/**"]}
        self.assertTrue(esv.filter_matches(filt, ["src/main.py"]))
        self.assertFalse(esv.filter_matches(filt, ["src/generated/api.py"]))
        self.assertTrue(esv.filter_matches(filt, ["src/generated/api.py", "src/main.py"]))
        self.assertFalse(esv.filter_matches(filt, ["docs/readme.md"]))

    def test_paths_ignore_only_filter(self):
        filt = {"paths": [], "paths_ignore": ["docs/**"]}
        self.assertTrue(esv.filter_matches(filt, ["src/main.py"]))
        self.assertFalse(esv.filter_matches(filt, ["docs/readme.md"]))

    def test_negated_pattern_never_positively_includes(self):
        filt = {"paths": ["!docs/**"], "paths_ignore": []}
        self.assertFalse(esv.filter_matches(filt, ["src/main.py"]))
        self.assertFalse(esv.filter_matches(filt, ["docs/readme.md"]))

    def test_negation_excludes_matching_file_but_keeps_other_includes(self):
        filt = {"paths": ["src/**", "!src/generated/**"], "paths_ignore": []}
        self.assertFalse(esv.filter_matches(filt, ["src/generated/api.py"]))
        self.assertTrue(esv.filter_matches(filt, ["src/main.py"]))
        self.assertTrue(esv.filter_matches(filt, ["src/generated/api.py", "src/main.py"]))


class CliTests(unittest.TestCase):
    def test_text_report_on_pass_fixture(self):
        code, out, err = run_cli(str(REPLAY_DIR / "gville-110.json"))
        self.assertEqual(code, 0)
        self.assertIn("result: pass", out)
        self.assertIn("(a)", out)
        self.assertIn("(b)", out)
        self.assertIn("(c)", out)
        self.assertIn(SKIP_LINE, out)

    def test_json_report_on_pass_fixture(self):
        code, out, err = run_cli(str(REPLAY_DIR / "packet-96.json"), "--json")
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["result"], "pass")
        self.assertEqual(report["a"], "pass")
        self.assertEqual(report["b"], "pass")
        self.assertEqual(report["c"], "pass")

    def test_cli_exits_zero_on_fail(self):
        code, out, err = run_cli(str(PLANTED_DIR / "red-check.json"))
        self.assertEqual(code, 0)
        self.assertIn("result: fail", out)

    def test_cli_json_exits_zero_on_fail(self):
        code, out, err = run_cli(str(PLANTED_DIR / "stale-sha.json"), "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["result"], "fail")

    def test_cli_exits_zero_on_missing_file(self):
        code, out, err = run_cli(str(FIXTURES / "does-not-exist.json"))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::", out + err)

    def test_cli_exits_zero_on_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            code, out, err = run_cli(str(bad))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::", out + err)

    def test_cli_exits_zero_on_wrong_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "list.json"
            bad.write_text("[1, 2, 3]", encoding="utf-8")
            code, out, err = run_cli(str(bad))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::", out + err)

    def test_warning_format_for_unjoinable_check(self):
        code, out, err = run_cli(str(PLANTED_DIR / "unjoinable-check.json"))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::", out + err)

    def test_text_report_pending(self):
        code, out, err = run_cli(str(PLANTED_DIR / "pending-check.json"))
        self.assertEqual(code, 0)
        self.assertIn("result: pending", out)

    def test_fail_result_prints_warning_line(self):
        code, out, err = run_cli(str(PLANTED_DIR / "red-check.json"))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::result: fail", out + err)

    def test_fail_json_prints_warning_line(self):
        code, out, err = run_cli(str(PLANTED_DIR / "stale-sha.json"), "--json")
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::result: fail", out + err)

    def test_pass_and_pending_do_not_print_result_warning(self):
        code, out, err = run_cli(str(REPLAY_DIR / "gville-110.json"))
        self.assertEqual(code, 0)
        self.assertNotIn("::warning title=Exact-SHA verdict::result:", out + err)
        code, out, err = run_cli(str(PLANTED_DIR / "pending-check.json"))
        self.assertEqual(code, 0)
        self.assertNotIn("::warning title=Exact-SHA verdict::result:", out + err)

    def test_report_written_to_step_summary_when_env_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                code, out, err = run_cli(str(REPLAY_DIR / "gville-110.json"))
            self.assertEqual(code, 0)
            text = summary.read_text(encoding="utf-8")
            self.assertIn("exact-sha-verdict", text)
            self.assertIn("result: pass", text)
            self.assertIn(SKIP_LINE, text)

    def test_json_mode_writes_text_report_to_step_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                code, out, err = run_cli(str(REPLAY_DIR / "packet-96.json"), "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["result"], "pass")
            self.assertIn("result: pass", summary.read_text(encoding="utf-8"))

    def test_no_step_summary_write_without_env(self):
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
        with mock.patch.dict(os.environ, env, clear=True):
            code, out, err = run_cli(str(REPLAY_DIR / "gville-110.json"))
        self.assertEqual(code, 0)
        self.assertIn("result: pass", out)

    def test_cli_exits_zero_on_malformed_snapshot_attribute_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps(dict(base_snapshot(), comments="not-a-list")),
                           encoding="utf-8")
            code, out, err = run_cli(str(bad))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::", out + err)
        self.assertIn("result: fail", out)

    def test_cli_exits_zero_on_unhashable_check_suite_type_error(self):
        bad_check = dict(actions_check(), check_suite_id=[101])
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps(dict(base_snapshot(), check_runs=[bad_check])),
                           encoding="utf-8")
            code, out, err = run_cli(str(bad))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::", out + err)
        self.assertIn("result: fail", out)

    def test_cli_exits_zero_on_non_dict_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps(dict(base_snapshot(), comments=[None])),
                           encoding="utf-8")
            code, out, err = run_cli(str(bad))
        self.assertEqual(code, 0)
        self.assertIn("::warning title=Exact-SHA verdict::", out + err)
        self.assertIn("result: fail", out)


class WorkflowFileTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_report_only_no_branch_protection(self):
        self.assertNotIn("branch protection", self.text.lower())
        self.assertNotIn("branches/protection", self.text)
        self.assertNotIn("enforce_admins", self.text)
        self.assertNotIn("required_status_checks", self.text)
        job_block = self.text.split("exact-sha-verdict:", 1)[1].split("steps:", 1)[0]
        self.assertIn("continue-on-error: true", job_block)

    def test_trigger_permissions_and_job_name(self):
        self.assertIn("pull_request", self.text)
        self.assertIn("contents: read", self.text)
        self.assertIn("pull-requests: read", self.text)
        self.assertIn("checks: read", self.text)
        self.assertIn("actions: read", self.text)
        self.assertIn("exact-sha-verdict:", self.text)

    def test_uses_pr_head_sha_and_pinned_actions(self):
        self.assertIn("github.event.pull_request.head.sha", self.text)
        self.assertNotIn("GITHUB_SHA", self.text)
        self.assertIn("persist-credentials: false", self.text)
        self.assertIn("actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683", self.text)
        self.assertIn("actions/setup-python@42375524e23c412d93fb67b49958b491fce71c38", self.text)
        self.assertIn("${{ github.token }}", self.text)

    def test_collect_then_evaluate(self):
        collect_at = self.text.index("collect_exact_sha_snapshot.py")
        eval_at = self.text.index("exact_sha_verdict.py")
        self.assertLess(collect_at, eval_at)

    def test_issue_comment_trigger_created_and_edited(self):
        on_block = self.text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertIn("pull_request:", on_block)
        self.assertIn("issue_comment:", on_block)
        comment_block = on_block.split("issue_comment:", 1)[1]
        self.assertIn("types: [created, edited]", comment_block)

    def test_job_runs_only_for_verdict_comments_on_pull_requests(self):
        self.assertIn("github.event_name == 'pull_request'", self.text)
        self.assertIn("github.event.issue.pull_request", self.text)
        self.assertIn("contains(github.event.comment.body, 'Verdict:')", self.text)
        if_at = self.text.index("    if: ")
        job_body_at = self.text.index("    runs-on:")
        self.assertLess(if_at, job_body_at)

    def test_issue_comment_pr_number_from_issue(self):
        self.assertIn("github.event.issue.number", self.text)
        self.assertIn("github.event.pull_request.number", self.text)

    def test_issue_comment_checks_out_default_branch(self):
        self.assertIn("github.event_name == 'issue_comment' &&", self.text)
        self.assertIn("github.event.repository.default_branch", self.text)
        self.assertIn("github.event.pull_request.head.sha", self.text)
        self.assertNotIn("GITHUB_SHA", self.text)

    def test_step_summary_wired_to_evaluator(self):
        eval_block = self.text.split("Evaluate exact-SHA verdict", 1)[1]
        self.assertIn("GITHUB_STEP_SUMMARY", eval_block)


class CollectorSanitizeTests(unittest.TestCase):
    def test_sanitize_keeps_verdict_and_first_independence_lines(self):
        body = (
            "Verdict: APPROVE @" + HEAD + " (round 1/2, grok-4.7 high)\n"
            "Implementer-Model: qwen/qwen4-max\n"
            "Implementer-Session: impl-a, impl-b\n"
            "Review-Session: rev-a\n"
            "Implementer-Model: grok-4.7 high\n"
            "Implementer-Session: impl-late\n"
            "Review-Session: rev-late\n"
            "Some extra prose with author details."
        )
        comment = {"id": 5, "created_at": "2026-12-27T05:00:00Z", "body": body,
                   "author": {"login": "someone"}, "user": {"login": "someone"}}
        clean = collector.sanitize_comment(comment)
        self.assertEqual(clean["body"], "\n".join(body.splitlines()[:4]))
        self.assertEqual(clean["id"], 5)
        self.assertEqual(clean["created_at"], "2026-12-27T05:00:00Z")
        self.assertNotIn("author", clean)
        self.assertNotIn("user", clean)

    def test_sanitize_keeps_independence_semantics(self):
        body = verdict_body(HEAD, review="same-session", impl="same-session")
        comment = {"id": 1, "created_at": "2026-12-27T05:00:00Z", "body": body}
        clean = collector.sanitize_comment(comment)
        policy = rp.load_policy()
        self.assertEqual(rp.lint_independence(policy, body),
                         rp.lint_independence(policy, clean["body"]))
        self.assertTrue(rp.lint_independence(policy, clean["body"]))

    def test_sanitize_drops_non_verdict_text(self):
        comment = {"id": 2, "created_at": "2026-12-27T06:00:00Z",
                   "body": "Looks good to me.\nImplementer-Model: fake"}
        clean = collector.sanitize_comment(comment)
        self.assertEqual(clean["body"], "")

    def test_sanitize_keeps_malformed_verdict_first_line(self):
        comment = {"id": 3, "created_at": "2026-12-27T06:00:00Z",
                   "body": "Verdict: APPROVE @abc (round 9/2, grok-4.7 high)\ntrailing text"}
        clean = collector.sanitize_comment(comment)
        self.assertEqual(clean["body"], "Verdict: APPROVE @abc (round 9/2, grok-4.7 high)")

    def test_sanitize_accepts_verdict_after_leading_blank_lines(self):
        body = "\n \n\t\n" + verdict_body(HEAD)
        comment = {"id": 4, "created_at": "2026-12-27T05:00:00Z", "body": body}
        clean = collector.sanitize_comment(comment)
        self.assertIsNotNone(rp.parse_verdict(clean["body"]))
        self.assertTrue(clean["body"].splitlines()[0].startswith("Verdict:"))
        self.assertEqual(rp.lint_independence(rp.load_policy(), clean["body"]), [])

    def test_sanitize_matches_independence_labels_case_insensitively(self):
        body = (
            f"Verdict: APPROVE @{HEAD} (round 1/2, grok-4.7 high)\n"
            "implementer-model: qwen/qwen4-max\n"
            "IMPLEMENTER-SESSION: impl-1\n"
            "Review-Session: rev-1\n"
            "trailing prose"
        )
        comment = {"id": 6, "created_at": "2026-12-27T05:00:00Z", "body": body}
        clean = collector.sanitize_comment(comment)
        self.assertEqual(clean["body"], "\n".join(body.splitlines()[:4]))
        self.assertEqual(rp.lint_independence(rp.load_policy(), clean["body"]), [])

    def test_sanitize_keeps_first_matching_label_case_insensitive(self):
        body = (
            f"Verdict: APPROVE @{HEAD} (round 1/2, grok-4.7 high)\n"
            "implementer-model: first-model\n"
            "Implementer-Model: second-model\n"
            "Implementer-Session: impl-1\n"
            "Review-Session: rev-1"
        )
        comment = {"id": 7, "created_at": "2026-12-27T05:00:00Z", "body": body}
        clean = collector.sanitize_comment(comment)
        self.assertEqual(clean["body"],
                         "\n".join(body.splitlines()[i] for i in (0, 1, 3, 4)))


WORKFLOW_YAML = """name: Filtered
on:
  push:
  pull_request:
    paths:
      - 'infra/phase2/**'
      - ".github/workflows/filtered.yml"
    paths-ignore:
      - "docs/**"
jobs:
  render:
    runs-on: ubuntu-latest
    steps:
      - run: echo hi
"""

WORKFLOW_YAML_FLOW = """name: Flow
on:
  pull_request:
    paths: ['src/**', '!src/generated/**']
jobs:
  build:
    runs-on: ubuntu-latest
"""

WORKFLOW_YAML_NO_FILTER = """name: Plain
on:
  pull_request:
  push:
jobs:
  test:
    runs-on: ubuntu-latest
"""


class CollectorYamlParserTests(unittest.TestCase):
    def test_block_lists(self):
        filt = collector.parse_path_filters(WORKFLOW_YAML)
        self.assertEqual(filt["paths"], ["infra/phase2/**", ".github/workflows/filtered.yml"])
        self.assertEqual(filt["paths_ignore"], ["docs/**"])

    def test_flow_list(self):
        filt = collector.parse_path_filters(WORKFLOW_YAML_FLOW)
        self.assertEqual(filt["paths"], ["src/**", "!src/generated/**"])
        self.assertEqual(filt["paths_ignore"], [])

    def test_no_filters(self):
        filt = collector.parse_path_filters(WORKFLOW_YAML_NO_FILTER)
        self.assertEqual(filt, {"paths": [], "paths_ignore": []})

    def test_push_paths_are_ignored(self):
        text = "on:\n  push:\n    paths:\n      - 'push-only/**'\n  pull_request:\n    paths:\n      - 'pr-only/**'\n"
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["pr-only/**"])


class CollectorGhTests(unittest.TestCase):
    def test_gh_api_paginate_uses_get_and_page(self):
        calls = []

        def fake_runner(argv):
            calls.append(argv)
            if "page=2" in argv[-1]:
                return []
            return [{"id": i} for i in range(100)]

        rows = collector.gh_api_paginate("repos/o/r/issues/1/comments", runner=fake_runner)
        self.assertEqual(len(rows), 100)
        self.assertEqual(len(calls), 2)
        for argv in calls:
            self.assertEqual(argv[:3], ["gh", "api", "--method"])
            self.assertEqual(argv[3], "GET")
            self.assertIn("per_page=100", argv[-1])

    def test_gh_api_paginate_handles_wrapped_check_runs(self):
        def fake_runner(argv):
            if "page=2" in argv[-1]:
                return {"total_count": 1, "check_runs": []}
            return {"total_count": 1, "check_runs": [{"name": "unit"}]}

        rows = collector.gh_api_paginate(
            "repos/o/r/commits/" + HEAD + "/check-runs", key="check_runs", runner=fake_runner,
        )
        self.assertEqual(rows, [{"name": "unit"}])

    def test_sanitize_comment_no_body(self):
        clean = collector.sanitize_comment({"id": 9, "created_at": "2026-12-27T05:00:00Z"})
        self.assertEqual(clean["body"], "")


class EvaluateShapeTests(unittest.TestCase):
    def test_missing_optional_lists_default_to_empty(self):
        snap = {"repo": "x", "pr": 1, "head_sha": HEAD, "base_ref": "main",
                "comments": [{"id": 1, "created_at": "2026-12-27T05:00:00Z",
                              "body": verdict_body(HEAD)}]}
        report = esv.evaluate(snap)
        self.assertEqual(report["result"], "pass")

    def test_snapshot_input_is_not_mutated(self):
        snap = load_fixture(PLANTED_DIR, "latest-verdict-wins")
        before = copy.deepcopy(snap)
        esv.evaluate(snap)
        self.assertEqual(snap, before)


class CollectorIntegrationTests(unittest.TestCase):
    def test_collect_snapshot_joins_runs_and_lists_unrun_path_filters(self):
        head = HEAD
        workflow = (
            "on:\n"
            "  pull_request:\n"
            "    paths:\n"
            "      - \"infra/phase2/**\"\n"
            "      - \".github/workflows/phase2-template-render.yml\"\n"
        )

        def runner(argv):
            target = argv[4]
            if target == "repos/o/r/pulls/7":
                return {"head": {"sha": head}, "base": {"ref": "main"}}
            if target.startswith("repos/o/r/issues/7/comments"):
                return [{
                    "id": 1,
                    "created_at": "2026-12-27T05:00:00Z",
                    "body": (
                        "Verdict: APPROVE @" + head + " (round 1/2, grok-4.7 high)\n"
                        "Implementer-Model: qwen/qwen4-max\n"
                        "Implementer-Session: impl-1\n"
                        "Review-Session: review-1\n"
                        "extra prose"
                    ),
                    "user": {"login": "someone"},
                }]
            if "/check-runs" in target:
                self.assertIn("filter=all", target)
                return {"check_runs": [{
                    "name": "unit",
                    "head_sha": head,
                    "status": "completed",
                    "conclusion": "success",
                    "app": {"slug": "github-actions"},
                    "check_suite": {"id": 11},
                    "details_url": "https://github.com/o/r/actions/runs/5/job/1",
                }]}
            if "/actions/runs" in target:
                self.assertIn("head_sha=" + head, target)
                self.assertIn("&per_page=100", target)
                self.assertNotIn("?per_page=100", target.split("head_sha=", 1)[1])
                return {"workflow_runs": [{
                    "id": 5,
                    "check_suite_id": 11,
                    "path": ".github/workflows/ci.yml@main",
                    "event": "pull_request",
                    "head_sha": head,
                    "created_at": "2026-12-27T04:00:00Z",
                    "status": "completed",
                    "conclusion": "success",
                }]}
            if target.startswith("repos/o/r/pulls/7/files"):
                return [{"filename": "src/app.py"}]
            if target.startswith("repos/o/r/contents/.github/workflows?"):
                return [
                    {"path": ".github/workflows/ci.yml"},
                    {"path": ".github/workflows/phase2-template-render.yml"},
                    {"path": ".github/workflows/readme.txt"},
                ]
            if "phase2-template-render.yml" in target:
                self.assertTrue(any(collector.RAW_ACCEPT in str(arg) for arg in argv))
                return workflow
            if target.startswith("repos/o/r/contents/.github/workflows/ci.yml"):
                return "on:\n  pull_request:\n"
            raise AssertionError(target)

        snap = collector.collect_snapshot("o/r", 7, sanitize=True, runner=runner)
        self.assertEqual(snap["head_sha"], head)
        self.assertEqual(snap["workflow_runs"][0]["path"], ".github/workflows/ci.yml")
        self.assertEqual(snap["changed_files"], ["src/app.py"])
        self.assertEqual(snap["path_filters"], [{
            "workflow_path": ".github/workflows/phase2-template-render.yml",
            "paths": ["infra/phase2/**", ".github/workflows/phase2-template-render.yml"],
            "paths_ignore": [],
        }])
        self.assertNotIn("extra prose", snap["comments"][0]["body"])
        self.assertIn("Review-Session: review-1", snap["comments"][0]["body"])
        report = esv.evaluate(snap)
        self.assertEqual(report["result"], "pass")
        self.assertIn(
            "path-filter skip: .github/workflows/phase2-template-render.yml",
            report["path_filter_skips"],
        )

    def test_paginate_keeps_existing_query_and_stops_on_short_page(self):
        calls = []

        def runner(argv):
            calls.append(argv[-1])
            if "page=2" in argv[-1]:
                return [{"id": 2}]
            return [{"id": i} for i in range(100)]

        rows = collector.gh_api_paginate("repos/o/r/actions/runs?head_sha=abc", runner=runner)
        self.assertEqual(len(rows), 101)
        self.assertEqual(calls[0], "repos/o/r/actions/runs?head_sha=abc&per_page=100&page=1")
        self.assertEqual(calls[1], "repos/o/r/actions/runs?head_sha=abc&per_page=100&page=2")

    def test_strip_quotes_and_indent(self):
        self.assertEqual(collector._strip_quotes("'a/**'"), "a/**")
        self.assertEqual(collector._strip_quotes('"b/**"'), "b/**")
        self.assertEqual(collector._strip_quotes("c/**"), "c/**")
        self.assertEqual(collector._indent("    paths:"), 4)

    def test_yaml_comments_and_paths_ignore(self):
        text = (
            "on:\n"
            "  push:\n"
            "    paths:\n"
            "      - push/**\n"
            "  pull_request:\n"
            "    # comment\n"
            "    paths-ignore:\n"
            "      - docs/**\n"
            "\n"
            "      - '*.md'\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], [])
        self.assertEqual(filt["paths_ignore"], ["docs/**", "*.md"])

    def test_main_writes_snapshot(self):
        def fake_collect(repo, pr, sanitize=False, runner=None):
            return {"repo": repo, "pr": pr, "sanitize": sanitize}

        original = collector.collect_snapshot
        collector.collect_snapshot = fake_collect
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "snap.json"
                code = collector.main(["--repo", "o/r", "--pr", "3", "--out", str(out), "--sanitize"])
                self.assertEqual(code, 0)
                data = json.loads(out.read_text())
                self.assertEqual(data["pr"], 3)
                self.assertTrue(data["sanitize"])
        finally:
            collector.collect_snapshot = original


if __name__ == "__main__":
    unittest.main()
