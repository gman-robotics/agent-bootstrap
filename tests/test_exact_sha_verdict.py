"""Tests for scripts/exact_sha_verdict.py + collector (GMA-784).

Report-only exact-SHA verdict check: replay fixtures, planted failures,
run-level helpers, CLI exit behavior, collector gh/YAML/sanitization branches,
workflow_run PR resolution, and the report-only workflow file.
Every test runs in-process with GITHUB_STEP_SUMMARY pointed at a temp file.
Stdlib only; no network.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import subprocess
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


class IsolatedSummaryTestCase(unittest.TestCase):
    def setUp(self):
        isolate_step_summary(self)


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


def comment(comment_id: int, body: str, created_at: str = "2026-12-27T05:00:00Z",
            author: str = "ThomasGinter") -> dict:
    return {"id": comment_id, "created_at": created_at, "body": body,
            "author": {"login": author}}


def base_snapshot(**overrides) -> dict:
    snap = {
        "repo": "agent-bootstrap",
        "pr": 1,
        "head_sha": HEAD,
        "base_ref": "main",
        "comments": [comment(1, verdict_body(HEAD))],
        "check_runs": [actions_check()],
        "workflow_runs": [workflow_run()],
        "changed_files": ["scripts/example.py"],
        "path_filters": [],
    }
    snap.update(overrides)
    return snap


@contextlib.contextmanager
def captured_output():
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        yield out, err


def isolate_step_summary(test: unittest.TestCase) -> None:
    """No test in this module may write into a real GITHUB_STEP_SUMMARY.
    Every test gets a fresh temp file; the environment is restored afterward.
    Summary-writing tests override it with their own temp file."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    patcher = mock.patch.dict(
        os.environ, {"GITHUB_STEP_SUMMARY": str(Path(tmp.name) / "summary.md")})
    patcher.start()
    test.addCleanup(patcher.stop)


def run_cli(*argv: str) -> tuple[int, str, str]:
    with captured_output() as (out, err):
        code = esv.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def run_collector_cli(*argv: str) -> tuple[int, str, str]:
    with captured_output() as (out, err):
        code = collector.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def planted_report(name: str) -> dict:
    return esv.evaluate(load_fixture(PLANTED_DIR, name))


def workflow_run(run_id: int = 1001, suite: int = 101,
                 path: str = ".github/workflows/ci.yml", event: str = "pull_request",
                 status: str = "completed", conclusion: str = "success",
                 run_attempt: int = 1) -> dict:
    return {"id": run_id, "check_suite_id": suite, "path": path, "event": event,
            "head_sha": HEAD, "created_at": "2026-12-27T04:59:00Z",
            "status": status, "conclusion": conclusion, "run_attempt": run_attempt}


def actions_check(name: str = "unit", suite: int = 101, status: str = "completed",
                  conclusion: str = "success", check_id: int | None = 10,
                  started_at: str | None = "2026-12-27T04:59:30Z",
                  run_id: int = 1001, run_attempt: int | None = None) -> dict:
    return {"name": name, "head_sha": HEAD, "status": status, "conclusion": conclusion,
            "app_slug": "github-actions", "check_suite_id": suite,
            "details_url": f"https://github.com/o/r/actions/runs/{run_id}/job/1",
            "id": check_id, "started_at": started_at, "run_attempt": run_attempt}


def raw_check(check_id: int = 10, name: str = "unit", conclusion: str = "success",
              run_id: int = 1001, suite: int = 101, status: str = "completed") -> dict:
    return {"id": check_id, "name": name, "head_sha": HEAD, "status": status,
            "conclusion": conclusion, "app": {"slug": "github-actions"},
            "check_suite": {"id": suite},
            "details_url": f"https://github.com/o/r/actions/runs/{run_id}/job/{check_id}"}


def raw_run(run_id: int = 1001, suite: int = 101, event: str = "pull_request",
            status: str = "completed", conclusion: str = "success",
            run_attempt: int = 1) -> dict:
    return {"id": run_id, "check_suite_id": suite, "path": ".github/workflows/ci.yml",
            "event": event, "head_sha": HEAD, "created_at": "2026-12-27T04:59:00Z",
            "status": status, "conclusion": conclusion, "run_attempt": run_attempt}


def job_row(job_id: int, run_attempt: int, name: str = "unit",
            run_id: int = 1001) -> dict:
    return {"id": job_id, "name": name, "run_attempt": run_attempt,
            "check_run_url": f"https://api.github.com/repos/o/r/check-runs/{job_id}"}


class ReplayTests(IsolatedSummaryTestCase):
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

    def test_replay_fixtures_record_verdict_author(self):
        for name in REPLAY_NAMES:
            with self.subTest(fixture=name):
                snap = load_fixture(REPLAY_DIR, name)
                self.assertTrue(snap["comments"])
                for row in snap["comments"]:
                    self.assertEqual(row.get("author"), {"login": "ThomasGinter"})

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


class PlantedVerdictTests(IsolatedSummaryTestCase):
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
            comment(2, verdict_body(HEAD, round_no=2), "2026-12-27T06:00:00Z"),
            comment(1, verdict_body(OTHER), "2026-12-27T06:00:00Z"),
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["verdict"]["sha"], HEAD)
        self.assertEqual(report["result"], "pass")

    def test_newer_unparseable_verdict_fails_a(self):
        snap = base_snapshot(comments=[
            comment(1, verdict_body(HEAD)),
            comment(2, f"Verdict: REVISE @{OTHER[:3]}", "2026-12-27T06:00:00Z"),
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertIsNone(report["verdict"])
        self.assertTrue(any("malformed" in e for e in report["a_errors"]),
                        report["a_errors"])
        self.assertTrue(any("2" in e for e in report["a_errors"]), report["a_errors"])

    def test_older_unparseable_verdict_is_superseded(self):
        snap = base_snapshot(comments=[
            comment(1, f"Verdict: REVISE @{OTHER[:3]}"),
            comment(2, verdict_body(HEAD), "2026-12-27T06:00:00Z"),
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["result"], "pass")
        self.assertEqual(report["verdict"]["sha"], HEAD)

    def test_unparseable_verdict_after_blank_lines_fails_a(self):
        snap = base_snapshot(comments=[
            comment(1, verdict_body(HEAD)),
            comment(2, "\n  Verdict:REVISE", "2026-12-27T06:00:00Z"),
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertIsNone(report["verdict"])

    def test_unparseable_verdict_also_fails_b(self):
        snap = base_snapshot(comments=[
            comment(1, verdict_body(HEAD)),
            comment(2, f"Verdict: REVISE @{OTHER[:3]}", "2026-12-27T06:00:00Z"),
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["b"], "fail")
        self.assertIn("latest verdict comment is not parseable", report["b_errors"])

    def test_newer_unparseable_verdict_planted_fixture(self):
        report = planted_report("newer-unparseable-verdict")
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertIsNone(report["verdict"])
        self.assertTrue(any("malformed" in e for e in report["a_errors"]))

    def test_newer_lowercase_verdict_planted_fixture(self):
        report = planted_report("newer-lowercase-verdict")
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["b"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertIsNone(report["verdict"])
        self.assertTrue(any("malformed" in e for e in report["a_errors"]),
                        report["a_errors"])

    def test_case_variant_prefix_is_a_verdict_candidate(self):
        for prefix in ("Verdict:", "verdict:", "VERDICT:", "vErDiCt:"):
            with self.subTest(prefix=prefix):
                snap = base_snapshot(comments=[
                    comment(1, verdict_body(HEAD)),
                    comment(2, f"{prefix} REVISE @{OTHER[:3]}",
                            "2026-12-27T06:00:00Z"),
                ])
                report = esv.evaluate(snap)
                self.assertEqual(report["a"], "fail")
                self.assertEqual(report["b"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertIsNone(report["verdict"])
                self.assertTrue(any("malformed" in e for e in report["a_errors"]),
                                report["a_errors"])

    def test_lowercase_prefix_without_whitespace_is_a_candidate(self):
        snap = base_snapshot(comments=[
            comment(1, verdict_body(HEAD)),
            comment(2, "verdict:REVISE", "2026-12-27T06:00:00Z"),
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertIsNone(report["verdict"])
        self.assertTrue(any("malformed" in e for e in report["a_errors"]))

    def test_collector_to_evaluator_lowercase_verdict_fails(self):
        raw = [{"id": 1, "created_at": "2026-12-27T05:00:00Z",
                "body": verdict_body(HEAD), "user": {"login": "ThomasGinter"}},
               {"id": 2, "created_at": "2026-12-27T06:00:00Z",
                "body": f"verdict: REVISE @{HEAD[:3]}\nextra prose",
                "user": {"login": "ThomasGinter"}}]
        snap = base_snapshot(comments=collector._comment_rows(raw, sanitize=True))
        self.assertTrue(snap["comments"][1]["body"].startswith("verdict:"))
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["b"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertIsNone(report["verdict"])

    def test_custom_policy_verdict_authors_allowlist(self):
        policy = rp.load_policy()
        policy["review"]["verdict_authors"] = ["ReviewBot"]
        snap = base_snapshot(comments=[comment(1, verdict_body(HEAD),
                                               author="reviewbot")])
        report = esv.evaluate(snap, policy=policy)
        self.assertEqual(report["a"], "pass")
        self.assertEqual(report["result"], "pass")
        snap = base_snapshot(comments=[comment(1, verdict_body(HEAD))])
        report = esv.evaluate(snap, policy=policy)
        self.assertEqual(report["a"], "fail")
        self.assertTrue(any("ThomasGinter" in e and "review.verdict_authors" in e
                            for e in report["a_errors"]), report["a_errors"])

    def test_unlisted_verdict_author_fails_a(self):
        snap = base_snapshot(comments=[
            comment(1, verdict_body(HEAD)),
            comment(2, verdict_body(HEAD, round_no=2), "2026-12-27T06:00:00Z",
                    author="mallory"),
        ])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertTrue(any("mallory" in e and "review.verdict_authors" in e
                            for e in report["a_errors"]), report["a_errors"])

    def test_missing_verdict_author_fails_a(self):
        for drop in (True, False):
            with self.subTest(author_absent=drop):
                latest = comment(2, verdict_body(HEAD, round_no=2),
                                 "2026-12-27T06:00:00Z")
                if drop:
                    del latest["author"]
                else:
                    latest["author"] = None
                snap = base_snapshot(comments=[comment(1, verdict_body(HEAD)), latest])
                report = esv.evaluate(snap)
                self.assertEqual(report["a"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any("has no author" in e for e in report["a_errors"]),
                                report["a_errors"])
        latest = comment(2, verdict_body(HEAD, round_no=2), "2026-12-27T06:00:00Z",
                         author="")
        report = esv.evaluate(base_snapshot(
            comments=[comment(1, verdict_body(HEAD)), latest]))
        self.assertEqual(report["a"], "fail")
        self.assertTrue(any("has no author" in e for e in report["a_errors"]))

    def test_verdict_author_match_is_case_insensitive(self):
        snap = base_snapshot(comments=[
            comment(1, verdict_body(HEAD), author="thomasginter")])
        self.assertEqual(esv.evaluate(snap)["result"], "pass")

    def test_snapshot_without_authors_fails(self):
        snap = base_snapshot()
        del snap["comments"][0]["author"]
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_unlisted_author_planted_fixture(self):
        report = planted_report("unlisted-author")
        self.assertEqual(report["a"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertTrue(any("not in review.verdict_authors" in e
                            for e in report["a_errors"]))

    def test_short_head_sha_fails_a(self):
        report = planted_report("short-head-sha")
        self.assertEqual(report["a"], "fail")
        self.assertTrue(any("40" in e for e in report["a_errors"]))

    def test_uppercase_head_sha_fails_a(self):
        snap = base_snapshot(head_sha=HEAD.upper(),
                             comments=[comment(1, verdict_body(HEAD))])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "fail")

    def test_revise_at_head_passes_a(self):
        snap = base_snapshot(comments=[comment(1, verdict_body(HEAD, decision="REVISE"))])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "pass")
        self.assertEqual(report["result"], "pass")

    def test_seven_char_verdict_sha_prefix_matches_full_head(self):
        snap = base_snapshot(comments=[comment(1, verdict_body(HEAD[:7]))])
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "pass")


class PlantedCheckTests(IsolatedSummaryTestCase):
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
            check_runs=[actions_check(),
                        {"name": "unit-other-sha", "head_sha": OTHER, "status": "completed",
                         "conclusion": "failure", "app_slug": "github-actions",
                         "check_suite_id": 102, "id": 99, "run_attempt": 1,
                         "details_url": "https://github.com/o/r/actions/runs/1002/job/99"}],
            workflow_runs=[workflow_run(),
                           {"id": 1002, "check_suite_id": 102, "path": ".github/workflows/ci.yml",
                            "event": "pull_request", "head_sha": OTHER,
                            "created_at": "2026-12-27T04:59:00Z",
                            "status": "completed", "conclusion": "failure"}],
        )
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        kept = report["checks"]["kept"]
        self.assertEqual([c["name"] for c in kept], ["unit"])
        self.assertEqual([c["head_sha"] for c in kept], [HEAD])

    def test_non_actions_check_is_not_kept(self):
        snap = base_snapshot(
            check_runs=[actions_check(),
                        {"name": "external-lint", "head_sha": HEAD, "status": "completed",
                         "conclusion": "failure", "app_slug": "some-app",
                         "check_suite_id": 101, "details_url": ""}],
        )
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        kept_names = {c["name"] for c in report["checks"]["kept"]}
        self.assertEqual(kept_names, {"unit"})

    def test_failed_or_cancelled_run_with_green_checks_fails_c(self):
        for conclusion in ("failure", "cancelled"):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(check_runs=[actions_check()],
                                     workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any(f"concluded {conclusion}" in w and "failing (c)" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_skipped_run_with_green_checks_lets_checks_decide(self):
        snap = base_snapshot(check_runs=[actions_check()],
                             workflow_runs=[workflow_run(conclusion="skipped")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertTrue(any("its kept checks decide (c)" in w
                            for w in report["warnings"]), report["warnings"])

    def test_failed_run_with_green_checks_planted_fixture(self):
        report = planted_report("failed-run-green-checks")
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")
        self.assertTrue(any("failing (c)" in w for w in report["warnings"]))

    def test_non_success_check_conclusion_fails_c(self):
        for conclusion in ("neutral", "stale", None, "unknown"):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(
                    check_runs=[actions_check(conclusion=conclusion)],
                    workflow_runs=[workflow_run()])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any(f"concluded {conclusion}" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_no_pull_request_ci_is_pending(self):
        snap = base_snapshot(check_runs=[], workflow_runs=[])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pending")
        self.assertEqual(report["result"], "pending")
        self.assertIn("no pull_request run or check on head; (c) pending",
                      report["warnings"])

    def test_only_reporter_run_is_pending(self):
        snap = base_snapshot(
            check_runs=[],
            workflow_runs=[workflow_run(path=".github/workflows/exact-sha-verdict.yml")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pending")
        self.assertIn("no pull_request run or check on head; (c) pending",
                      report["warnings"])

    def test_bare_successful_run_passes_c(self):
        snap = base_snapshot(check_runs=[], workflow_runs=[workflow_run()])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["result"], "pass")

    def test_bare_neutral_run_fails_c(self):
        for conclusion in ("neutral", "stale", None, "unknown"):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(check_runs=[],
                                     workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertTrue(any(f"concluded {conclusion}" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_no_pull_request_checks_or_runs_planted_fixture(self):
        report = planted_report("no-pull-request-ci")
        self.assertEqual(report["a"], "pass")
        self.assertEqual(report["c"], "pending")
        self.assertEqual(report["result"], "pending")


class LatestAttemptTests(IsolatedSummaryTestCase):
    def test_rerun_attempt_replaces_earlier_failure(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=10, run_attempt=1),
                        actions_check(check_id=20, run_attempt=2)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["id"], 20)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["result"], "pass")

    def test_later_attempt_listed_first_wins(self):
        snap = base_snapshot(
            check_runs=[actions_check(check_id=20, run_attempt=2),
                        actions_check(conclusion="failure", check_id=10, run_attempt=1)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["id"], 20)
        self.assertEqual(report["c"], "pass")

    def test_later_failure_replaces_earlier_success_and_fails_c(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=20, run_attempt=2),
                        actions_check(check_id=10, run_attempt=1)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["id"], 20)
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_queued_rerun_with_null_started_at_wins(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=10, run_attempt=1),
                        actions_check(status="queued", conclusion=None, check_id=20,
                                      started_at=None, run_attempt=2)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["id"], 20)
        self.assertEqual(report["c"], "pending")

    def test_id_less_queued_check_with_null_started_at_is_kept(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=10, run_attempt=1),
                        actions_check(status="queued", conclusion=None, check_id=None,
                                      started_at=None)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "fail")

    def test_started_at_alone_keeps_both_checks(self):
        snap = base_snapshot(
            check_runs=[
                actions_check(conclusion="failure", check_id=None,
                              started_at="2026-12-27T04:59:30Z"),
                actions_check(check_id=None, started_at="2026-12-27T05:10:00Z"),
            ],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "fail")

    def test_missing_run_attempt_keeps_whole_group(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=10, run_attempt=1),
                        actions_check(check_id=20)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "fail")

    def test_invalid_run_attempt_values_keep_whole_group(self):
        for attempt in (0, -1, "2", None):
            with self.subTest(run_attempt=attempt):
                snap = base_snapshot(
                    check_runs=[actions_check(conclusion="failure", check_id=10,
                                              run_attempt=1),
                                actions_check(check_id=20, run_attempt=attempt)],
                    workflow_runs=[workflow_run(run_attempt=2)])
                report = esv.evaluate(snap)
                self.assertEqual(len(report["checks"]["kept"]), 2)
                self.assertEqual(report["c"], "fail")

    def test_two_jobs_same_name_in_attempt_one_are_both_kept(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=10, run_attempt=1),
                        actions_check(check_id=20, run_attempt=1)],
            workflow_runs=[workflow_run()])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "fail")

    def test_two_jobs_same_name_in_rerun_attempt_are_both_kept(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=30, run_attempt=2),
                        actions_check(check_id=40, run_attempt=2)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "fail")

    def test_highest_attempt_without_highest_id_keeps_whole_group(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=10, run_attempt=2),
                        actions_check(check_id=20, run_attempt=1)],
            workflow_runs=[workflow_run(run_attempt=2)])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "fail")

    def test_unordered_duplicate_checks_are_all_kept(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure", check_id=None, started_at=None),
                        actions_check(check_id=None, started_at=None)],
            workflow_runs=[workflow_run()])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "fail")

    def test_same_check_name_in_other_run_is_kept(self):
        snap = base_snapshot(
            check_runs=[actions_check(check_id=10, run_attempt=1, conclusion="failure"),
                        actions_check(suite=102, run_id=1002, check_id=20, run_attempt=2)],
            workflow_runs=[workflow_run(),
                           workflow_run(run_id=1002, suite=102)])
        report = esv.evaluate(snap)
        kept = report["checks"]["kept"]
        self.assertEqual(len(kept), 2)
        self.assertEqual({c["run_id"] for c in kept}, {1001, 1002})
        by_id = {c["id"]: c for c in kept}
        self.assertEqual((by_id[10]["run_attempt"], by_id[10]["conclusion"]), (1, "failure"))
        self.assertEqual(by_id[20]["run_attempt"], 2)
        self.assertEqual(report["c"], "fail")

    def test_rerun_planted_fixture_reports_latest_attempt(self):
        report = planted_report("rerun-later-attempt-pass")
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["conclusion"], "success")
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["result"], "pass")


class RunLevelCheckTests(IsolatedSummaryTestCase):
    def test_bad_run_without_check_runs_fails_c_and_warns(self):
        for conclusion in sorted(esv.BAD_CONCLUSIONS):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(check_runs=[],
                                     workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any(conclusion in w and "no check runs" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_unfinished_run_without_check_runs_is_pending(self):
        for status in ("queued", "in_progress"):
            with self.subTest(status=status):
                snap = base_snapshot(check_runs=[], workflow_runs=[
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

    def test_abnormal_conclusions_fail_c_with_kept_checks(self):
        for conclusion in sorted(esv.FAIL_CONCLUSIONS - esv.BAD_CONCLUSIONS):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(
                    check_runs=[actions_check(conclusion=conclusion)],
                    workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any(conclusion in w for w in report["warnings"]),
                                report["warnings"])

    def test_abnormal_run_conclusion_fails_even_with_green_kept_checks(self):
        for conclusion in sorted(esv.ABNORMAL_CONCLUSIONS):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(
                    check_runs=[actions_check()],
                    workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any(conclusion in w and "failing (c)" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_skipped_run_lets_checks_decide_and_failed_run_fails_c(self):
        snap = base_snapshot(check_runs=[actions_check()],
                             workflow_runs=[workflow_run(conclusion="skipped")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertTrue(any("kept checks decide" in w
                            for w in report["warnings"]), report["warnings"])
        for conclusion in ("failure", "cancelled"):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(
                    check_runs=[actions_check()],
                    workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertTrue(any(f"concluded {conclusion}" in w and "failing (c)" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_abnormal_run_conclusion_without_check_runs_fails(self):
        for conclusion in sorted(esv.FAIL_CONCLUSIONS - esv.BAD_CONCLUSIONS):
            with self.subTest(conclusion=conclusion):
                snap = base_snapshot(check_runs=[],
                                     workflow_runs=[workflow_run(conclusion=conclusion)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "fail")
                self.assertEqual(report["result"], "fail")
                self.assertTrue(any(conclusion in w and "no check runs" in w
                                    for w in report["warnings"]), report["warnings"])

    def test_unfinished_pr_run_is_pending_even_with_green_checks(self):
        for status in ("queued", "in_progress"):
            with self.subTest(status=status):
                snap = base_snapshot(check_runs=[actions_check()],
                                     workflow_runs=[workflow_run(status=status,
                                                                 conclusion=None)])
                report = esv.evaluate(snap)
                self.assertEqual(report["c"], "pending")
                self.assertEqual(report["result"], "pending")

    def test_failure_wins_over_pending_pr_run(self):
        snap = base_snapshot(
            check_runs=[actions_check(conclusion="failure")],
            workflow_runs=[workflow_run(conclusion="failure"),
                           workflow_run(run_id=1002, suite=102,
                                        status="in_progress", conclusion=None)])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_excluded_pending_runs_do_not_make_report_pending(self):
        excluded = [
            workflow_run(run_id=1002, suite=102, status="queued", conclusion=None,
                         event="push"),
            dict(workflow_run(run_id=1003, suite=103, status="queued",
                              conclusion=None), head_sha=OTHER),
            workflow_run(run_id=1004, suite=104, status="queued", conclusion=None,
                         path=".github/workflows/exact-sha-verdict.yml"),
        ]
        for run in excluded:
            with self.subTest(run=run):
                report = esv.evaluate(base_snapshot(
                    workflow_runs=[workflow_run(), run]))
                self.assertEqual(report["c"], "pass")
                self.assertEqual(report["result"], "pass")
                self.assertEqual(report["warnings"], [])

    def test_bad_push_run_without_check_runs_is_ignored(self):
        snap = base_snapshot(workflow_runs=[
            workflow_run(), workflow_run(run_id=1002, suite=102, event="push",
                                         conclusion="failure")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_excluded_reporter_run_does_not_fail(self):
        snap = base_snapshot(workflow_runs=[
            workflow_run(),
            workflow_run(run_id=1002, suite=102,
                         path=".github/workflows/exact-sha-verdict.yml",
                         conclusion="failure")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_bad_run_on_other_sha_is_ignored(self):
        run = workflow_run(run_id=1002, suite=102, conclusion="failure")
        run["head_sha"] = OTHER
        report = esv.evaluate(base_snapshot(workflow_runs=[workflow_run(), run]))
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_bad_run_wins_over_pending_run(self):
        snap = base_snapshot(check_runs=[], workflow_runs=[
            workflow_run(conclusion="failure"),
            workflow_run(run_id=1002, suite=102, status="queued", conclusion=None)])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "fail")
        self.assertEqual(report["result"], "fail")

    def test_failed_run_fails_c_and_skipped_run_lets_checks_decide(self):
        snap = base_snapshot(check_runs=[actions_check()],
                             workflow_runs=[workflow_run(conclusion="failure")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "fail")
        self.assertTrue(any("failure" in w and "failing (c)" in w
                            for w in report["warnings"]), report["warnings"])
        snap = base_snapshot(check_runs=[actions_check()],
                             workflow_runs=[workflow_run(conclusion="skipped")])
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertTrue(any("its kept checks decide (c)" in w
                            for w in report["warnings"]), report["warnings"])


class RunLevelHelperTests(IsolatedSummaryTestCase):
    def test_gating_pr_runs_filters_event_sha_and_reporter(self):
        runs = [
            workflow_run(),
            workflow_run(run_id=1002, event="push"),
            dict(workflow_run(run_id=1003), head_sha=OTHER),
            workflow_run(run_id=1004, path=".github/workflows/exact-sha-verdict.yml"),
            workflow_run(run_id=1005, path=".github/workflows/exact-sha-verdict.yaml"),
        ]
        kept = esv._gating_pr_runs({"workflow_runs": runs}, HEAD)
        self.assertEqual([r["id"] for r in kept], [1001])
        self.assertEqual(esv._gating_pr_runs({}, HEAD), [])

    def test_gating_pr_runs_tolerates_missing_path(self):
        run = workflow_run()
        del run["path"]
        self.assertEqual(esv._gating_pr_runs({"workflow_runs": [run]}, HEAD), [run])

    def test_covered_run_keys_use_pull_request_checks_only(self):
        kept = [dict(actions_check(), event="pull_request", run_id=1001),
                dict(actions_check(name="push-job", suite=102), event=None, run_id=1002)]
        suites, runs = esv._covered_run_keys(kept)
        self.assertEqual(suites, {101})
        self.assertEqual(runs, {1001})

    def test_run_has_checks_matches_suite_or_id(self):
        self.assertTrue(esv._run_has_checks(workflow_run(), {101}, set()))
        self.assertTrue(esv._run_has_checks(workflow_run(suite=999), set(), {1001}))
        self.assertFalse(esv._run_has_checks(workflow_run(), {102}, {1002}))

    def test_bare_run_status_fail_and_green(self):
        bad = sorted(esv.FAIL_CONCLUSIONS) + ["neutral", "stale", "unknown", None]
        for conclusion in bad:
            with self.subTest(conclusion=conclusion):
                status, warning = esv._bare_run_status(workflow_run(conclusion=conclusion))
                self.assertEqual(status, "fail")
                self.assertIn("no check runs", warning)
        self.assertEqual(esv._bare_run_status(workflow_run()), (None, None))

    def test_bad_run_warning_none_for_green(self):
        self.assertIsNone(esv._bad_run_warning(workflow_run()))
        self.assertIn("failing (c)", esv._bad_run_warning(workflow_run(conclusion="failure")))
        self.assertIn("failing (c)", esv._bad_run_warning(workflow_run(conclusion="neutral")))
        self.assertIn("failing (c)", esv._bad_run_warning(workflow_run(conclusion=None)))

    def test_covered_run_status_only_skipped_lets_checks_decide(self):
        self.assertEqual(esv._covered_run_status(workflow_run()), (None, None))
        status, warning = esv._covered_run_status(workflow_run(conclusion="skipped"))
        self.assertIsNone(status)
        self.assertIn("its kept checks decide (c)", warning)
        for conclusion in ("failure", "cancelled"):
            with self.subTest(conclusion=conclusion):
                status, warning = esv._covered_run_status(workflow_run(conclusion=conclusion))
                self.assertEqual(status, "fail")
                self.assertIn("failing (c)", warning)
        for conclusion in ("neutral", "stale", None, "unknown"):
            with self.subTest(conclusion=conclusion):
                status, warning = esv._covered_run_status(workflow_run(conclusion=conclusion))
                self.assertEqual(status, "fail")
                self.assertIn("failing (c)", warning)

    def test_covered_run_status_abnormal_conclusions_fail(self):
        for conclusion in sorted(esv.ABNORMAL_CONCLUSIONS):
            with self.subTest(conclusion=conclusion):
                status, warning = esv._covered_run_status(workflow_run(conclusion=conclusion))
                self.assertEqual(status, "fail")
                self.assertIn("failing (c)", warning)

    def test_run_level_status_combines_bare_and_covered_runs(self):
        snap = base_snapshot(workflow_runs=[
            workflow_run(conclusion="failure"),
            workflow_run(run_id=1002, suite=102, status="queued", conclusion=None),
            workflow_run(run_id=1003, suite=103, conclusion="timed_out"),
        ])
        kept = [dict(actions_check(suite=103), event="pull_request", run_id=1003)]
        statuses, warnings = esv._run_level_status(snap, HEAD, kept)
        self.assertEqual(statuses, ["fail", "pending", "fail"])
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("no check runs" in w for w in warnings))
        self.assertTrue(any("timed_out" in w and "failing (c)" in w for w in warnings))

    def test_run_level_status_pending_for_unfinished_covered_run(self):
        snap = base_snapshot(workflow_runs=[
            workflow_run(status="in_progress", conclusion=None)])
        kept = [dict(actions_check(), event="pull_request", run_id=1001)]
        statuses, warnings = esv._run_level_status(snap, HEAD, kept)
        self.assertEqual(statuses, ["pending"])
        self.assertEqual(warnings, [])

    def test_check_status_abnormal_conclusions_fail(self):
        for conclusion in sorted(esv.FAIL_CONCLUSIONS):
            with self.subTest(conclusion=conclusion):
                status, warning = esv._check_status(actions_check(conclusion=conclusion))
                self.assertEqual(status, "fail")
                self.assertIn(conclusion, warning)
        self.assertEqual(esv._check_status(actions_check()), ("pass", None))
        self.assertEqual(esv._check_status(actions_check(status="queued", conclusion=None)),
                         ("pending", None))

    def test_check_status_non_success_conclusions_fail(self):
        for conclusion in ("neutral", "stale", None, "unknown"):
            with self.subTest(conclusion=conclusion):
                status, warning = esv._check_status(actions_check(conclusion=conclusion))
                self.assertEqual(status, "fail")
                self.assertEqual(warning, f"check 'unit' concluded {conclusion}")


class PathFilterTests(IsolatedSummaryTestCase):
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

    def test_glob_double_star_slash_matches_zero_directories(self):
        self.assertTrue(esv.glob_match("**/*.py", "a.py"))
        self.assertTrue(esv.glob_match("**/*.py", "x/y/a.py"))
        self.assertTrue(esv.glob_match("src/**/a.py", "src/a.py"))
        self.assertTrue(esv.glob_match("src/**/a.py", "src/x/a.py"))
        self.assertFalse(esv.glob_match("src/**/a.py", "other/a.py"))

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


class CliTests(IsolatedSummaryTestCase):
    def test_step_summary_isolation_redirects_and_restores(self):
        with tempfile.TemporaryDirectory() as tmp:
            sentinel = Path(tmp) / "real-summary.md"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(sentinel)}):
                probe = unittest.TestCase()
                isolate_step_summary(probe)
                try:
                    isolated = Path(os.environ["GITHUB_STEP_SUMMARY"])
                    self.assertNotEqual(isolated, sentinel)
                    code, out, err = run_cli(str(REPLAY_DIR / "gville-110.json"))
                    self.assertEqual(code, 0)
                    self.assertIn("result: pass", isolated.read_text(encoding="utf-8"))
                finally:
                    probe.doCleanups()
                self.assertEqual(os.environ["GITHUB_STEP_SUMMARY"], str(sentinel))
                self.assertFalse(sentinel.exists())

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


class WorkflowFileTests(IsolatedSummaryTestCase):
    def setUp(self):
        super().setUp()
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_workflow_file_tests_isolate_step_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            sentinel = Path(tmp) / "sentinel-summary.md"
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(sentinel)}):
                probe = WorkflowFileTests("test_report_only_no_branch_protection")
                probe.setUp()
                try:
                    self.assertNotEqual(Path(os.environ["GITHUB_STEP_SUMMARY"]), sentinel)
                finally:
                    probe.doCleanups()
                self.assertEqual(os.environ["GITHUB_STEP_SUMMARY"], str(sentinel))
                self.assertFalse(sentinel.exists())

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

    def test_non_pull_request_events_check_out_default_branch(self):
        self.assertIn("github.event_name == 'pull_request' && "
                      "github.event.pull_request.head.sha || "
                      "github.event.repository.default_branch", self.text)
        self.assertIn("github.event.pull_request.head.sha", self.text)
        self.assertNotIn("GITHUB_SHA", self.text)

    def test_step_summary_wired_to_evaluator(self):
        eval_block = self.text.split("Evaluate exact-SHA verdict", 1)[1]
        self.assertIn("GITHUB_STEP_SUMMARY", eval_block)

    def test_workflow_run_trigger_watches_test_completed_only(self):
        on_block = self.text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        wr_block = on_block.split("workflow_run:", 1)[1]
        self.assertIn('workflows: ["Test"]', wr_block)
        self.assertIn("types: [completed]", wr_block)
        test_workflow = (REPO_ROOT / ".github" / "workflows" / "test.yml").read_text(
            encoding="utf-8")
        self.assertTrue(test_workflow.startswith("name: Test\n"))
        self.assertNotIn('workflows: ["Exact-SHA verdict"]', self.text)

    def test_workflow_run_job_gated_to_pull_request_events(self):
        self.assertIn("github.event_name == 'workflow_run'", self.text)
        self.assertIn("github.event.workflow_run.event == 'pull_request'", self.text)

    def test_pull_request_report_is_provisional(self):
        eval_block = self.text.split("Evaluate exact-SHA verdict", 1)[1]
        self.assertIn("provisional report (pull_request", eval_block)

    def test_issue_comment_and_workflow_run_reports_are_authoritative(self):
        eval_block = self.text.split("Evaluate exact-SHA verdict", 1)[1]
        self.assertIn("authoritative later report (issue_comment", eval_block)
        self.assertIn("authoritative later report (post-CI workflow_run refresh", eval_block)
        self.assertIn("re-reads latest verdict and PR head", eval_block)

    def test_snapshot_written_under_runner_temp_in_both_steps(self):
        collect_block = self.text.split("Collect snapshot", 1)[1].split(
            "Evaluate exact-SHA verdict", 1)[0]
        eval_block = self.text.split("Evaluate exact-SHA verdict", 1)[1]
        for block in (collect_block, eval_block):
            self.assertIn("SNAPSHOT_DIR: ${{ runner.temp }}", block)
            self.assertIn("$SNAPSHOT_DIR", block)

    def test_event_data_flows_through_environment_not_shell_text(self):
        collect_block = self.text.split("Collect snapshot", 1)[1].split(
            "Evaluate exact-SHA verdict", 1)[0]
        self.assertIn('REPO: ${{ github.repository }}', collect_block)
        self.assertIn('PR_NUMBER: ${{ github.event.issue.number || '
                      'github.event.pull_request.number }}', collect_block)
        run_block = collect_block.split("run: |", 1)[1]
        self.assertNotIn("${{", run_block)
        eval_run = self.text.split("Evaluate exact-SHA verdict", 1)[1].split("run: |", 1)[1]
        self.assertNotIn("${{", eval_run)
        self.assertIn("GITHUB_EVENT_PATH", collect_block)


SELF_PATCH_PATHS = [
    "scripts/exact_sha_verdict.py",
    "scripts/collect_exact_sha_snapshot.py",
    "scripts/review_policy.py",
    "docs/shared/policy/review-autonomy.json",
    ".github/workflows/exact-sha-verdict.yml",
]


class SelfPatchTests(IsolatedSummaryTestCase):
    def test_self_patch_file_list_is_pinned(self):
        self.assertEqual(list(esv.SELF_PATCH_FILES), SELF_PATCH_PATHS)

    def test_self_patch_fails_report(self):
        for path in SELF_PATCH_PATHS:
            for source in ("pr_head", None):
                with self.subTest(path=path, checker_source=source):
                    snap = base_snapshot(changed_files=[path])
                    if source is not None:
                        snap["checker_source"] = source
                    report = esv.evaluate(snap)
                    self.assertEqual(report["result"], "fail")
                    self.assertEqual(report["a"], "pass")
                    self.assertEqual(report["b"], "pass")
                    self.assertEqual(report["c"], "pass")
                    self.assertTrue(any(path in w and "PR changes the checker itself" in w
                                        for w in report["warnings"]), report["warnings"])

    def test_self_patch_on_default_branch_report_can_pass(self):
        snap = base_snapshot(changed_files=["scripts/review_policy.py"],
                             checker_source="default_branch")
        report = esv.evaluate(snap)
        self.assertEqual(report["result"], "pass")
        self.assertEqual(report["warnings"], [])

    def test_agent_bootstrap_77_self_patch_fails_on_pr_head(self):
        snap = load_fixture(REPLAY_DIR, "agent-bootstrap-77")
        self.assertEqual(snap["checker_source"], "default_branch")
        snap["checker_source"] = "pr_head"
        report = esv.evaluate(snap)
        self.assertEqual(report["result"], "fail")
        self.assertTrue(any("scripts/review_policy.py" in w
                            for w in report["warnings"]), report["warnings"])

    def test_self_patch_planted_fixture_fails(self):
        report = planted_report("self-patch-checker")
        self.assertEqual(report["result"], "fail")
        self.assertTrue(any("scripts/exact_sha_verdict.py" in w
                            for w in report["warnings"]), report["warnings"])


class CollectorSanitizeTests(IsolatedSummaryTestCase):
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
                   "user": {"login": "someone"}}
        clean = collector.sanitize_comment(comment)
        self.assertEqual(clean["body"], "\n".join(body.splitlines()[:4]))
        self.assertEqual(clean["id"], 5)
        self.assertEqual(clean["created_at"], "2026-12-27T05:00:00Z")
        self.assertEqual(clean["author"], {"login": "someone"})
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

    def test_sanitize_keeps_lowercase_verdict_line(self):
        body = verdict_body(HEAD).replace("Verdict:", "verdict:", 1) + "\ntrailing prose"
        row = {"id": 8, "created_at": "2026-12-27T05:00:00Z", "body": body,
               "user": {"login": "ThomasGinter"}}
        clean = collector.sanitize_comment(row)
        self.assertEqual(clean["body"], "\n".join(body.splitlines()[:4]))
        self.assertTrue(clean["body"].startswith("verdict:"))

    def test_sanitize_keeps_mixed_case_prefix_without_whitespace(self):
        row = {"id": 9, "created_at": "2026-12-27T05:00:00Z",
               "body": "vErDiCt:REVISE\ntrailing prose"}
        clean = collector.sanitize_comment(row)
        self.assertEqual(clean["body"], "vErDiCt:REVISE")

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


class CollectorYamlParserTests(IsolatedSummaryTestCase):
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

    def test_on_inline_list_has_no_filters(self):
        filt = collector.parse_path_filters(
            "on: [push, pull_request]\njobs:\n  build:\n    runs-on: ubuntu-latest\n")
        self.assertEqual(filt, {"paths": [], "paths_ignore": []})

    def test_comments_and_blank_lines_inside_on_section(self):
        text = (
            "on:\n"
            "  # trigger list\n"
            "\n"
            "  pull_request:\n"
            "    # only infra\n"
            "\n"
            "    paths:\n"
            "      # keep\n"
            "\n"
            "      - 'infra/**'\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["infra/**"])

    def test_other_triggers_before_pull_request_are_skipped(self):
        text = (
            "on:\n"
            "  workflow_dispatch:\n"
            "    inputs:\n"
            "      paths:\n"
            "        - not-a-filter\n"
            "  schedule:\n"
            "    - cron: '0 0 * * *'\n"
            "  pull_request:\n"
            "    paths:\n"
            "      - 'src/**'\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["src/**"])

    def test_nested_pull_request_under_another_trigger_is_ignored(self):
        text = (
            "on:\n"
            "  workflow_call:\n"
            "    outputs:\n"
            "      pull_request:\n"
            "        paths:\n"
            "          - 'nested/**'\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt, {"paths": [], "paths_ignore": []})

    def test_stops_before_later_top_level_sections(self):
        text = (
            "on:\n"
            "  push:\n"
            "jobs:\n"
            "  pull_request:\n"
            "    paths:\n"
            "      - 'not-on/**'\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt, {"paths": [], "paths_ignore": []})

    def test_on_section_at_end_of_input(self):
        self.assertEqual(collector.parse_path_filters("name: X\non:\n"),
                         {"paths": [], "paths_ignore": []})

    def test_pull_request_section_at_end_of_input(self):
        self.assertEqual(collector.parse_path_filters("on:\n  pull_request:\n"),
                         {"paths": [], "paths_ignore": []})

    def test_quoted_on_key_variants(self):
        for key in ("'on':", '"on":'):
            with self.subTest(key=key):
                text = f"{key}\n  pull_request:\n    paths:\n      - 'src/**'\n"
                self.assertEqual(collector.parse_path_filters(text)["paths"], ["src/**"])

    def test_indented_on_key_is_not_the_trigger_section(self):
        text = "jobs:\n  build:\n    on:\n      pull_request:\n        paths:\n          - x\n"
        self.assertEqual(collector.parse_path_filters(text),
                         {"paths": [], "paths_ignore": []})

    def test_unrelated_keys_inside_pull_request_are_skipped(self):
        text = (
            "on:\n"
            "  pull_request:\n"
            "    types: [opened, synchronize]\n"
            "    branches:\n"
            "      - main\n"
            "    paths-ignore:\n"
            "      - 'docs/**'\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt, {"paths": [], "paths_ignore": ["docs/**"]})

    def test_inline_comments_are_stripped_outside_quotes(self):
        text = (
            "on:\n"
            "  pull_request:\n"
            "    paths:\n"
            "      - 'src/**' # note\n"
            "      - docs/** # note\n"
            "      - 'a #b/**' # note\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["src/**", "docs/**", "a #b/**"])

    def test_flow_list_with_inline_comment(self):
        text = ("on:\n"
                "  pull_request:\n"
                "    paths: ['src/**'] # note\n")
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["src/**"])
        self.assertEqual(filt["paths_ignore"], [])

    def test_four_space_on_indent_finds_pull_request(self):
        text = (
            "on:\n"
            "    pull_request:\n"
            "        paths:\n"
            "            - 'src/**'\n"
        )
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["src/**"])

    def test_hash_inside_double_quotes_is_not_a_comment(self):
        text = ("on:\n"
                "  pull_request:\n"
                "    paths:\n"
                '      - "a #b/**" # note\n')
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["a #b/**"])

    def test_hash_without_leading_whitespace_is_not_a_comment(self):
        text = ("on:\n"
                "  pull_request:\n"
                "    paths:\n"
                "      - docs/**#frag\n")
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["docs/**#frag"])

    def test_apostrophe_inside_plain_scalar_does_not_start_a_quote(self):
        text = ("on:\n"
                "  pull_request:\n"
                "    paths:\n"
                "      - docs/it's/** # note\n")
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["docs/it's/**"])

    def test_inline_comment_after_on_key(self):
        text = ("on: # note\n"
                "  pull_request:\n"
                "    paths:\n"
                "      - 'src/**'\n")
        filt = collector.parse_path_filters(text)
        self.assertEqual(filt["paths"], ["src/**"])


class CollectorHelperTests(IsolatedSummaryTestCase):
    def test_paginate_non_list_payload_raises(self):
        with self.assertRaises(collector.CollectError):
            collector.gh_api_paginate("repos/o/r/x", runner=lambda argv: {"bad": 1})

    def test_paginate_non_list_wrapped_chunk_raises(self):
        with self.assertRaises(collector.CollectError):
            collector.gh_api_paginate("repos/o/r/x", key="rows",
                                      runner=lambda argv: {"rows": "nope"})

    def test_flow_items_ignores_empty_entries(self):
        self.assertEqual(collector._flow_items("['a', , 'b' ]"), ["a", "b"])
        self.assertEqual(collector._flow_items("not-a-list"), [])

    def test_strip_quotes_leaves_mismatched_quotes(self):
        self.assertEqual(collector._strip_quotes("'a/**\""), "'a/**\"")
        self.assertEqual(collector._strip_quotes("'"), "'")

    def test_list_after_key_stops_at_non_item_line(self):
        lines = ["    paths:", "      - 'a/**'", "    paths-ignore:", "      - 'docs/**'"]
        items, stop = collector._list_after_key(lines, 0, 4)
        self.assertEqual(items, ["a/**"])
        self.assertEqual(stop, 2)

    def test_workflow_run_rows_defaults(self):
        rows = collector._workflow_run_rows([{"id": 5}])
        self.assertEqual(rows[0]["path"], "")
        self.assertIsNone(rows[0]["event"])

    def test_comment_rows_without_sanitize_keep_full_body(self):
        raw = [{"id": 1, "created_at": "t", "body": "Verdict: x\nextra prose"}]
        rows = collector._comment_rows(raw, sanitize=False)
        self.assertEqual(rows[0]["body"], "Verdict: x\nextra prose")
        self.assertEqual(collector._comment_rows([{"id": 2}], sanitize=False)[0]["body"], "")

    def test_check_run_rows_without_app_or_suite(self):
        rows = collector._check_run_rows([{"name": "unit"}])
        self.assertIsNone(rows[0]["app_slug"])
        self.assertIsNone(rows[0]["check_suite_id"])

    def test_workflow_paths_listing_failure_returns_empty(self):
        def fail(argv):
            raise collector.CollectError("down")

        self.assertEqual(collector._workflow_paths("o/r", HEAD, fail), [])

    def test_workflow_paths_non_list_or_odd_items(self):
        self.assertEqual(collector._workflow_paths("o/r", HEAD, lambda argv: {"x": 1}), [])
        listing = ["not-a-dict", {"path": 5}, {"path": ".github/workflows/readme.txt"},
                   {"path": ".github/workflows/b.yaml"}, {"path": ".github/workflows/a.yml"}]
        paths = collector._workflow_paths("o/r", HEAD, lambda argv: listing)
        self.assertEqual(paths, [".github/workflows/a.yml", ".github/workflows/b.yaml"])

    def test_workflow_file_non_string_payload_is_none(self):
        self.assertIsNone(collector._workflow_file("o/r", "p", HEAD, lambda argv: {"x": 1}))

    def test_path_filter_rows_skips_failed_fetch_and_unfiltered_yaml(self):
        listing = [{"path": ".github/workflows/a.yml"}, {"path": ".github/workflows/b.yml"},
                   {"path": ".github/workflows/c.yml"}]

        def runner(argv):
            target = argv[4]
            if "contents/.github/workflows?" in target:
                return listing
            if "a.yml" in target:
                raise collector.CollectError("gone")
            if "b.yml" in target:
                return "on:\n  pull_request:\n"
            return "on:\n  pull_request:\n    paths:\n      - 'src/**'\n"

        rows = collector._path_filter_rows("o/r", [], HEAD, runner)
        self.assertEqual(rows, [{"workflow_path": ".github/workflows/c.yml",
                                 "paths": ["src/**"], "paths_ignore": []}])

    def test_collect_snapshot_rejects_non_object_pr_payload(self):
        with self.assertRaises(collector.CollectError):
            collector.collect_snapshot("o/r", 1, runner=lambda argv: [])

    def test_main_collection_failure_returns_1(self):
        with mock.patch.object(collector, "collect_snapshot",
                               side_effect=collector.CollectError("api down")):
            with tempfile.TemporaryDirectory() as tmp:
                code, out, err = run_collector_cli(
                    "--repo", "o/r", "--pr", "3", "--out", str(Path(tmp) / "s.json"))
        self.assertEqual(code, 1)
        self.assertIn("collection failed", err)

    def test_main_write_failure_returns_2(self):
        with mock.patch.object(collector, "collect_snapshot", return_value={"pr": 3}):
            with tempfile.TemporaryDirectory() as tmp:
                blocker = Path(tmp) / "file"
                blocker.write_text("x", encoding="utf-8")
                code, out, err = run_collector_cli(
                    "--repo", "o/r", "--pr", "3", "--out", str(blocker / "s.json"))
        self.assertEqual(code, 2)
        self.assertIn("failed", err)


class CollectorRowFieldTests(IsolatedSummaryTestCase):
    def fake_runner(self, calls: list, runs: list | None = None,
                    checks: list | None = None, jobs: list | None = None,
                    later_runs: list | None = None) -> object:
        runs = [] if runs is None else runs
        checks = [] if checks is None else checks
        state = {"checks_read": False}

        def runner(argv):
            target = argv[4]
            calls.append(target)
            if target == "repos/o/r/pulls/7":
                return {"head": {"sha": HEAD}, "base": {"ref": "main"}}
            if target.startswith("repos/o/r/issues/7/comments"):
                return [{"id": 1, "created_at": "t", "body": "Verdict: x",
                         "user": {"login": "ThomasGinter"}}]
            if "/jobs" in target:
                return {"jobs": [] if jobs is None else jobs}
            if "/actions/runs" in target:
                if state["checks_read"] and later_runs is not None:
                    return {"workflow_runs": later_runs}
                return {"workflow_runs": runs}
            if "/check-runs" in target:
                state["checks_read"] = True
                return {"check_runs": checks}
            if target.startswith("repos/o/r/pulls/7/files"):
                return []
            if target.startswith("repos/o/r/contents/"):
                return []
            raise AssertionError(target)
        return runner

    def test_collector_keeps_author_login(self):
        for sanitize in (True, False):
            with self.subTest(sanitize=sanitize):
                raw = [{"id": 1, "created_at": "t", "body": verdict_body(HEAD),
                        "user": {"login": "ThomasGinter"}}]
                rows = collector._comment_rows(raw, sanitize=sanitize)
                self.assertEqual(rows[0]["author"], {"login": "ThomasGinter"})
        rows = collector._comment_rows([{"id": 2, "body": "hi"}], sanitize=False)
        self.assertIsNone(rows[0]["author"])

    def test_check_run_rows_store_id_and_started_at(self):
        raw = [{"name": "unit", "id": 20, "started_at": "2026-12-27T05:00:00Z"}]
        rows = collector._check_run_rows(raw)
        self.assertEqual(rows[0]["id"], 20)
        self.assertEqual(rows[0]["started_at"], "2026-12-27T05:00:00Z")
        rows = collector._check_run_rows([{"name": "unit"}])
        self.assertIsNone(rows[0]["id"])
        self.assertIsNone(rows[0]["started_at"])
        self.assertIsNone(rows[0]["run_attempt"])
        rows = collector._check_run_rows([{"name": "unit", "run_attempt": 2}])
        self.assertEqual(rows[0]["run_attempt"], 2)

    def test_workflow_run_rows_store_run_attempt(self):
        rows = collector._workflow_run_rows([{"id": 5, "run_attempt": 2}])
        self.assertEqual(rows[0]["run_attempt"], 2)
        rows = collector._workflow_run_rows([{"id": 5}])
        self.assertIsNone(rows[0]["run_attempt"])

    def test_collect_snapshot_reads_workflow_runs_before_check_runs(self):
        calls = []
        collector.collect_snapshot("o/r", 7, runner=self.fake_runner(calls))
        runs_at = next(i for i, t in enumerate(calls) if "/actions/runs" in t)
        checks_at = next(i for i, t in enumerate(calls) if "/check-runs" in t)
        self.assertLess(runs_at, checks_at)

    def test_collector_records_checker_source(self):
        for event, expected in (("pull_request", "pr_head"),
                                ("issue_comment", "default_branch"),
                                ("workflow_run", "default_branch")):
            with self.subTest(event=event):
                with mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": event}):
                    snap = collector.collect_snapshot("o/r", 7,
                                                      runner=self.fake_runner([]))
                self.assertEqual(snap["checker_source"], expected)
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_EVENT_NAME"}
        with mock.patch.dict(os.environ, env, clear=True):
            snap = collector.collect_snapshot("o/r", 7, runner=self.fake_runner([]))
        self.assertEqual(snap["checker_source"], "pr_head")

    def test_collector_records_previous_filename(self):
        def runner(argv):
            target = argv[4]
            if target.startswith("repos/o/r/pulls/7/files"):
                return [{"filename": "scripts/exact_sha_verdict.py",
                         "previous_filename": "scripts/old_checker.py"},
                        {"filename": "src/app.py"}]
            return self.fake_runner([])(argv)

        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertIn("scripts/exact_sha_verdict.py", snap["changed_files"])
        self.assertIn("scripts/old_checker.py", snap["changed_files"])
        self.assertIn("src/app.py", snap["changed_files"])

    def test_collector_rename_away_from_checker_path_fails_report(self):
        comments = [{"id": 1, "created_at": "2026-12-27T05:00:00Z",
                     "body": verdict_body(HEAD), "user": {"login": "ThomasGinter"}}]

        def runner(argv):
            target = argv[4]
            if target.startswith("repos/o/r/pulls/7/files"):
                return [{"filename": "docs/renamed-verdict-check.py",
                         "previous_filename": "scripts/exact_sha_verdict.py"}]
            if target.startswith("repos/o/r/issues/7/comments"):
                return comments
            if "/actions/runs" in target:
                return {"workflow_runs": [raw_run()]}
            if "/check-runs" in target:
                return {"check_runs": [raw_check()]}
            return self.fake_runner([])(argv)

        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertIn("docs/renamed-verdict-check.py", snap["changed_files"])
        self.assertIn("scripts/exact_sha_verdict.py", snap["changed_files"])
        report = esv.evaluate(snap)
        self.assertEqual(report["result"], "fail")
        self.assertTrue(any("scripts/exact_sha_verdict.py" in w
                            and "PR changes the checker itself" in w
                            for w in report["warnings"]), report["warnings"])

    def test_collector_help_shows_single_percent_d(self):
        with self.assertRaises(SystemExit):
            with captured_output() as (out, err):
                collector.main(["--help"])
        text = " ".join(out.getvalue().split())
        self.assertIn("%d is replaced", text)
        self.assertNotIn("%%d", text)
        self.assertNotIn("%", collector.__doc__)

    def test_out_placeholder_is_replaced_by_pr_number(self):
        with mock.patch.object(collector, "collect_snapshot",
                               return_value={"pr": 12}) as collect:
            with tempfile.TemporaryDirectory() as tmp:
                code, out, err = run_collector_cli(
                    "--repo", "o/r", "--pr", "12",
                    "--out", str(Path(tmp) / "snap-%d.json"))
                self.assertEqual(code, 0)
                collect.assert_called_once()
                self.assertTrue((Path(tmp) / "snap-12.json").exists())


class WorkflowRunPrResolutionTests(IsolatedSummaryTestCase):
    def test_payload_pull_requests_win_without_api_call(self):
        calls = []

        def runner(argv):
            calls.append(argv)
            return []

        payload = {"pull_requests": [{"number": 7}, {"number": 8}, {"number": 7}],
                   "head_branch": "feature"}
        self.assertEqual(collector.resolve_workflow_run_prs(payload, "o/r", runner), [7, 8])
        self.assertEqual(calls, [])

    def test_payload_odd_entries_are_skipped(self):
        payload = {"pull_requests": [None, {"number": "7"}, {"number": 8}]}
        self.assertEqual(collector.resolve_workflow_run_prs(
            payload, "o/r", lambda argv: []), [8])

    def test_empty_payload_falls_back_to_owner_head_lookup(self):
        calls = []

        def runner(argv):
            calls.append(argv)
            return [{"number": 9}, None, {"number": "x"}, {"number": 9}]

        payload = {"pull_requests": [], "head_branch": "feature",
                   "head_repository": {"owner": {"login": "o"}}}
        self.assertEqual(collector.resolve_workflow_run_prs(payload, "o/r", runner), [9])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:4], ["gh", "api", "--method", "GET"])
        self.assertIn("repos/o/r/pulls?state=open&head=o:feature", calls[0][4])

    def test_missing_or_non_string_head_branch_returns_empty(self):
        head_repo = {"head_repository": {"owner": {"login": "o"}}}
        for payload in (dict(head_repo), dict(head_repo, head_branch=None),
                        dict(head_repo, head_branch=5), dict(head_repo, head_branch=""),
                        None, "not-a-dict"):
            with self.subTest(payload=payload):
                calls = []
                self.assertEqual(collector.resolve_workflow_run_prs(
                    payload, "o/r", lambda argv: calls.append(argv) or []), [])
                self.assertEqual(calls, [])

    def test_non_list_lookup_payload_returns_empty(self):
        payload = {"head_branch": "feature",
                   "head_repository": {"owner": {"login": "o"}}}
        self.assertEqual(collector.resolve_workflow_run_prs(
            payload, "o/r", lambda argv: {"message": "no"}), [])

    def test_fork_head_repository_owner_used_in_lookup(self):
        calls = []

        def runner(argv):
            calls.append(argv)
            return [{"number": 11}]

        payload = {"pull_requests": [], "head_branch": "feature",
                   "head_repository": {"owner": {"login": "fork-owner"}}}
        self.assertEqual(collector.resolve_workflow_run_prs(payload, "o/r", runner), [11])
        self.assertIn("head=fork-owner:feature", calls[0][4])

    def test_head_branch_is_url_encoded(self):
        calls = []

        def runner(argv):
            calls.append(argv)
            return []

        payload = {"pull_requests": [], "head_branch": "feat/a b&c=d",
                   "head_repository": {"owner": {"login": "o"}}}
        collector.resolve_workflow_run_prs(payload, "o/r", runner)
        self.assertIn("head=o:feat%2Fa%20b%26c%3Dd", calls[0][4])

    def test_missing_head_repository_owner_returns_no_pr(self):
        absent = object()
        shapes = [absent, None, "not-a-dict", {}, {"owner": None},
                  {"owner": "not-a-dict"}, {"owner": {}}, {"owner": {"login": 5}},
                  {"owner": {"login": ""}}]
        for head_repo in shapes:
            with self.subTest(head_repository=head_repo):
                calls = []

                def runner(argv):
                    calls.append(argv)
                    return []

                payload = {"pull_requests": [], "head_branch": "feature"}
                if head_repo is not absent:
                    payload["head_repository"] = head_repo
                self.assertEqual(collector.resolve_workflow_run_prs(
                    payload, "o/r", runner), [])
                self.assertEqual(calls, [])


class CollectorWorkflowRunCliTests(IsolatedSummaryTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.event_path = Path(self.tmp.name) / "event.json"
        patcher = mock.patch.dict(os.environ, {"GITHUB_EVENT_PATH": str(self.event_path)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_event(self, workflow_run: dict) -> None:
        self.event_path.write_text(json.dumps({"workflow_run": workflow_run}),
                                   encoding="utf-8")

    def collect_args(self) -> list[str]:
        return ["--repo", "o/r", "--out", str(Path(self.tmp.name) / "snap-%d.json")]

    def test_explicit_pr_ignores_event_payload(self):
        self.write_event({"event": "push"})
        with mock.patch.object(collector, "collect_snapshot",
                               return_value={"pr": 3}) as collect:
            code, out, err = run_collector_cli(*self.collect_args(), "--pr", "3")
        self.assertEqual(code, 0)
        collect.assert_called_once()
        self.assertTrue((Path(self.tmp.name) / "snap-3.json").exists())

    def test_workflow_run_collects_each_associated_pr(self):
        self.write_event({"event": "pull_request",
                          "pull_requests": [{"number": 3}, {"number": 4}]})
        with mock.patch.object(collector, "collect_snapshot",
                               side_effect=lambda repo, pr, sanitize=False: {"pr": pr}):
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        for pr in (3, 4):
            data = json.loads((Path(self.tmp.name) / f"snap-{pr}.json").read_text())
            self.assertEqual(data["pr"], pr)

    def test_one_pr_failure_keeps_other_prs_and_returns_worst_code(self):
        self.write_event({"event": "pull_request",
                          "pull_requests": [{"number": 3}, {"number": 4}]})

        def collect(repo, pr, sanitize=False):
            if pr == 3:
                raise collector.CollectError("api down")
            return {"pr": pr}

        with mock.patch.object(collector, "collect_snapshot", side_effect=collect):
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 1)
        self.assertIn("collection failed", err)
        self.assertTrue((Path(self.tmp.name) / "snap-4.json").exists())

    def test_non_pull_request_workflow_run_is_skipped(self):
        self.write_event({"event": "push", "pull_requests": [{"number": 3}]})
        with mock.patch.object(collector, "collect_snapshot") as collect:
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        collect.assert_not_called()

    def test_no_associated_pr_warns_and_exits_zero(self):
        self.write_event({"event": "pull_request", "pull_requests": [],
                          "head_branch": "feature"})
        with mock.patch.object(collector, "resolve_workflow_run_prs", return_value=[]):
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        self.assertIn("no associated open PR", err)

    def test_lookup_failure_warns_and_exits_zero(self):
        self.write_event({"event": "pull_request", "pull_requests": [],
                          "head_branch": "feature"})
        with mock.patch.object(collector, "resolve_workflow_run_prs",
                               side_effect=collector.CollectError("api down")):
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        self.assertIn("PR lookup failed", err)

    def test_non_dict_workflow_run_payload_is_skipped(self):
        self.event_path.write_text(json.dumps({"workflow_run": "not-a-dict"}),
                                   encoding="utf-8")
        with mock.patch.object(collector, "collect_snapshot") as collect:
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        collect.assert_not_called()

    def test_missing_event_file_is_skipped(self):
        with mock.patch.object(collector, "collect_snapshot") as collect:
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        collect.assert_not_called()

    def test_invalid_event_json_is_skipped(self):
        self.event_path.write_text("{not json", encoding="utf-8")
        with mock.patch.object(collector, "collect_snapshot") as collect:
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        collect.assert_not_called()

    def test_non_object_event_json_is_skipped(self):
        self.event_path.write_text("[1, 2]", encoding="utf-8")
        with mock.patch.object(collector, "collect_snapshot") as collect:
            code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        collect.assert_not_called()

    def test_no_event_path_env_is_skipped(self):
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_EVENT_PATH"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(collector, "collect_snapshot") as collect:
                code, out, err = run_collector_cli(*self.collect_args())
        self.assertEqual(code, 0)
        collect.assert_not_called()


class CollectorGhTests(IsolatedSummaryTestCase):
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


def completed_proc(stdout: str) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=["gh"], returncode=0, stdout=stdout, stderr="")


class RunGhTests(IsolatedSummaryTestCase):
    def test_json_success(self):
        with mock.patch.object(collector.subprocess, "run",
                               return_value=completed_proc('{"a": 1}')) as run:
            self.assertEqual(collector._run_gh(["gh", "api", "repos/o/r"]), {"a": 1})
        run.assert_called_once_with(["gh", "api", "repos/o/r"], check=True,
                                    capture_output=True, text=True)

    def test_raw_accept_returns_stdout_untouched(self):
        raw = "on:\n  pull_request:\n"
        argv = ["gh", "api", "repos/o/r/contents/x", "-H",
                f"Accept: {collector.RAW_ACCEPT}"]
        with mock.patch.object(collector.subprocess, "run",
                               return_value=completed_proc(raw)):
            self.assertEqual(collector._run_gh(argv), raw)

    def test_file_not_found_raises_collect_error(self):
        with mock.patch.object(collector.subprocess, "run",
                               side_effect=FileNotFoundError("no gh")):
            with self.assertRaises(collector.CollectError) as ctx:
                collector._run_gh(["gh", "api", "x"])
        self.assertIn("gh binary not found", str(ctx.exception))

    def test_called_process_error_uses_stderr(self):
        err = subprocess.CalledProcessError(1, ["gh"], stderr="  HTTP 404: Not Found \n")
        with mock.patch.object(collector.subprocess, "run", side_effect=err):
            with self.assertRaises(collector.CollectError) as ctx:
                collector._run_gh(["gh", "api", "x"])
        self.assertIn("gh api failed: HTTP 404: Not Found", str(ctx.exception))

    def test_called_process_error_without_stderr_falls_back_to_str(self):
        err = subprocess.CalledProcessError(1, ["gh", "api", "x"], stderr="")
        with mock.patch.object(collector.subprocess, "run", side_effect=err):
            with self.assertRaises(collector.CollectError) as ctx:
                collector._run_gh(["gh", "api", "x"])
        self.assertIn("returned non-zero exit status 1", str(ctx.exception))

    def test_invalid_json_raises_collect_error(self):
        with mock.patch.object(collector.subprocess, "run",
                               return_value=completed_proc("{not json")):
            with self.assertRaises(collector.CollectError) as ctx:
                collector._run_gh(["gh", "api", "x"])
        self.assertIn("invalid json", str(ctx.exception))


class EvaluateShapeTests(IsolatedSummaryTestCase):
    def test_missing_optional_lists_default_to_empty(self):
        snap = {"repo": "x", "pr": 1, "head_sha": HEAD, "base_ref": "main",
                "comments": [comment(1, verdict_body(HEAD))]}
        report = esv.evaluate(snap)
        self.assertEqual(report["a"], "pass")
        self.assertEqual(report["b"], "pass")
        self.assertEqual(report["c"], "pending")
        self.assertEqual(report["result"], "pending")

    def test_snapshot_input_is_not_mutated(self):
        snap = load_fixture(PLANTED_DIR, "latest-verdict-wins")
        before = copy.deepcopy(snap)
        esv.evaluate(snap)
        self.assertEqual(snap, before)


class CollectorReadOrderTests(IsolatedSummaryTestCase):
    fake_runner = CollectorRowFieldTests.fake_runner

    def run_calls(self, calls: list) -> list[str]:
        return [t for t in calls if "/actions/runs" in t and "/jobs" not in t]

    def test_run_created_between_reads_is_refreshed_and_c_passes(self):
        calls = []
        runner = self.fake_runner(calls, checks=[raw_check()],
                                  later_runs=[raw_run()])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 2)
        self.assertEqual([r["id"] for r in snap["workflow_runs"]], [1001])
        # fake_runner's verdict body is malformed; gate a needs a valid one.
        snap["comments"] = [comment(1, verdict_body(HEAD))]
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "pass")
        self.assertEqual(report["result"], "pass")

    def test_no_refresh_when_all_checks_join(self):
        calls = []
        runner = self.fake_runner(calls, runs=[raw_run()], checks=[raw_check()],
                                  later_runs=[raw_run()])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 1)
        self.assertEqual(esv.evaluate(snap)["c"], "pass")

    def test_still_unjoinable_after_one_refresh_fails_c(self):
        calls = []
        runner = self.fake_runner(calls, checks=[raw_check()], later_runs=[])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 2)
        report = esv.evaluate(snap)
        self.assertEqual(report["c"], "fail")
        self.assertTrue(any("cannot be joined" in w for w in report["warnings"]),
                        report["warnings"])

    def test_empty_first_run_list_refreshes_once(self):
        calls = []
        runner = self.fake_runner(calls, checks=[raw_check()],
                                  later_runs=[raw_run()])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 2)
        self.assertEqual(esv.evaluate(snap)["c"], "pass")

    def test_refresh_prefers_refreshed_rows_and_keeps_missing_earlier_runs(self):
        calls = []
        runner = self.fake_runner(
            calls,
            runs=[raw_run(run_id=1002, suite=102),
                  raw_run(run_id=1003, suite=103, status="in_progress", conclusion=None)],
            checks=[raw_check()],
            later_runs=[raw_run(), raw_run(run_id=1003, suite=103)])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 2)
        rows = {r["id"]: r for r in snap["workflow_runs"]}
        self.assertEqual(set(rows), {1001, 1002, 1003})
        self.assertEqual(len(snap["workflow_runs"]), 3)
        self.assertEqual(rows[1003]["status"], "completed")
        self.assertEqual(rows[1003]["conclusion"], "success")
        self.assertEqual(rows[1002]["status"], "completed")

    def test_excluded_non_actions_and_other_sha_checks_do_not_refresh(self):
        reporter = dict(raw_check(check_id=11, name="exact-sha-verdict", suite=999,
                                  run_id=9999), conclusion="failure")
        cursor = dict(raw_check(check_id=12, name="Cursor Approval Agent: Approver",
                                suite=998, run_id=9998),
                      app={"slug": "cursor"}, conclusion="failure")
        external = dict(raw_check(check_id=13, name="external-lint", suite=997,
                                  run_id=9997),
                        app={"slug": "some-app"}, conclusion="failure")
        other_sha = dict(raw_check(check_id=14, name="unit", suite=996, run_id=9996),
                         head_sha=OTHER, conclusion="failure")
        calls = []
        runner = self.fake_runner(calls, runs=[raw_run()],
                                  checks=[raw_check(), reporter, cursor, external,
                                          other_sha],
                                  later_runs=[raw_run()])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 1)
        self.assertEqual(esv.evaluate(snap)["c"], "pass")

    def test_refresh_api_failure_propagates(self):
        base = self.fake_runner([], checks=[raw_check()])
        state = {"runs_read": 0}

        def runner(argv):
            if "/actions/runs" in argv[4]:
                state["runs_read"] += 1
                if state["runs_read"] > 1:
                    raise collector.CollectError("api down")
            return base(argv)

        with self.assertRaises(collector.CollectError):
            collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(state["runs_read"], 2)


class CollectorRunAttemptTests(IsolatedSummaryTestCase):
    fake_runner = CollectorRowFieldTests.fake_runner

    def jobs_calls(self, calls: list) -> list[str]:
        return [t for t in calls if "/jobs" in t]

    def test_jobs_run_attempt_attached_by_check_id(self):
        calls = []
        runner = self.fake_runner(
            calls, runs=[raw_run(run_attempt=2)],
            checks=[raw_check(10, conclusion="failure"), raw_check(20)],
            jobs=[job_row(10, 1), job_row(20, 2)])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(self.jobs_calls(calls),
                         ["repos/o/r/actions/runs/1001/jobs?filter=all"
                          "&per_page=100&page=1"])
        self.assertEqual([c["run_attempt"] for c in snap["check_runs"]], [1, 2])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["id"], 20)
        self.assertEqual(report["c"], "pass")

    def test_jobs_run_attempt_attached_by_check_run_url(self):
        calls = []
        runner = self.fake_runner(
            calls, runs=[raw_run(run_attempt=2)],
            checks=[raw_check(10, conclusion="failure"), raw_check(20)],
            jobs=[{"name": "unit", "run_attempt": 1,
                   "check_run_url": "https://api.github.com/repos/o/r/check-runs/10"},
                  {"name": "unit", "run_attempt": 2,
                   "check_run_url": "https://api.github.com/repos/o/r/check-runs/20"}])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual([c["run_attempt"] for c in snap["check_runs"]], [1, 2])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["c"], "pass")

    def test_jobs_api_not_called_without_duplicate_names(self):
        calls = []
        runner = self.fake_runner(
            calls, runs=[raw_run()],
            checks=[raw_check(10), raw_check(20, name="lint")],
            jobs=[job_row(10, 1)])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(self.jobs_calls(calls), [])
        self.assertTrue(all(c["run_attempt"] is None for c in snap["check_runs"]))
        self.assertEqual(esv.evaluate(snap)["c"], "pass")

    def test_jobs_api_not_called_for_push_run_duplicates(self):
        calls = []
        runner = self.fake_runner(
            calls, runs=[raw_run(event="push")],
            checks=[raw_check(10), raw_check(20)],
            jobs=[job_row(10, 1), job_row(20, 2)])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(self.jobs_calls(calls), [])
        self.assertTrue(all(c["run_attempt"] is None for c in snap["check_runs"]))

    def test_jobs_api_scoped_to_run_with_duplicate_names(self):
        calls = []
        runner = self.fake_runner(
            calls, runs=[raw_run(run_attempt=2), raw_run(run_id=1002, suite=102)],
            checks=[raw_check(10, conclusion="failure"), raw_check(20),
                    raw_check(30, name="lint", run_id=1002, suite=102)],
            jobs=[job_row(10, 1), job_row(20, 2)])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.jobs_calls(calls)), 1)
        self.assertIn("/actions/runs/1001/jobs", self.jobs_calls(calls)[0])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 2)
        self.assertEqual(report["c"], "pass")


class CollectorIntegrationTests(IsolatedSummaryTestCase):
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
                    "user": {"login": "ThomasGinter"},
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


class CollectorSuiteJoinTests(IsolatedSummaryTestCase):
    """B1: a check with only a nested check_suite id joins the run without
    a refresh, and duplicates on it get run_attempt from the jobs."""

    fake_runner = CollectorRowFieldTests.fake_runner

    def suite_only_check(self, check_id: int = 10, conclusion: str = "success") -> dict:
        check = raw_check(check_id, conclusion=conclusion)
        check["details_url"] = "https://example.com/check"
        return check

    def run_calls(self, calls: list) -> list[str]:
        return [t for t in calls if "/actions/runs" in t and "/jobs" not in t]

    def jobs_calls(self, calls: list) -> list[str]:
        return [t for t in calls if "/jobs" in t]

    def test_suite_only_join_needs_no_refresh(self):
        calls = []
        runner = self.fake_runner(calls, runs=[raw_run()],
                                  checks=[self.suite_only_check()],
                                  later_runs=[raw_run()])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 1)
        self.assertEqual(esv.evaluate(snap)["c"], "pass")

    def test_suite_only_duplicates_get_run_attempt(self):
        calls = []
        runner = self.fake_runner(
            calls, runs=[raw_run(run_attempt=2)],
            checks=[self.suite_only_check(10, conclusion="failure"),
                    self.suite_only_check(20)],
            jobs=[job_row(10, 1), job_row(20, 2)])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.jobs_calls(calls)), 1)
        self.assertIn("/actions/runs/1001/jobs", self.jobs_calls(calls)[0])
        self.assertEqual([c["run_attempt"] for c in snap["check_runs"]], [1, 2])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["id"], 20)
        self.assertEqual(report["c"], "pass")

    def test_mixed_suite_and_url_duplicates_group_together(self):
        calls = []
        url_only = raw_check(20)
        del url_only["check_suite"]
        runner = self.fake_runner(
            calls, runs=[raw_run(run_attempt=2)],
            checks=[self.suite_only_check(10, conclusion="failure"), url_only],
            jobs=[job_row(10, 1), job_row(20, 2)])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.jobs_calls(calls)), 1)
        self.assertIn("/actions/runs/1001/jobs", self.jobs_calls(calls)[0])
        self.assertEqual([c["run_attempt"] for c in snap["check_runs"]], [1, 2])
        report = esv.evaluate(snap)
        self.assertEqual(len(report["checks"]["kept"]), 1)
        self.assertEqual(report["checks"]["kept"][0]["id"], 20)
        self.assertEqual(report["c"], "pass")

    def test_missing_check_suite_falls_back_to_url(self):
        calls = []
        check = raw_check()
        del check["check_suite"]
        runner = self.fake_runner(calls, runs=[raw_run()], checks=[check],
                                  later_runs=[raw_run()])
        snap = collector.collect_snapshot("o/r", 7, runner=runner)
        self.assertEqual(len(self.run_calls(calls)), 1)
        self.assertIsNone(snap["check_runs"][0]["check_suite_id"])
        self.assertEqual(esv.evaluate(snap)["c"], "pass")


class CollectorPaginateKeyTests(IsolatedSummaryTestCase):
    """B2: a missing wrapped key fails closed; an empty list stays valid."""

    fake_runner = CollectorRowFieldTests.fake_runner

    def test_paginate_missing_wrapped_key_raises(self):
        for key in ("check_runs", "workflow_runs", "jobs"):
            with self.subTest(key=key):
                with self.assertRaises(collector.CollectError):
                    collector.gh_api_paginate("repos/o/r/x", key=key,
                                              runner=lambda argv: {"total_count": 0})

    def test_paginate_empty_wrapped_list_is_valid(self):
        for key in ("check_runs", "workflow_runs", "jobs"):
            with self.subTest(key=key):
                payload = {"total_count": 0, key: []}
                rows = collector.gh_api_paginate(
                    "repos/o/r/x", key=key, runner=lambda argv: payload)
                self.assertEqual(rows, [])

    def test_missing_check_runs_key_does_not_produce_snapshot(self):
        base = self.fake_runner([], runs=[raw_run()], checks=[raw_check()])

        def fake_runner(argv):
            if "/check-runs" in argv[4]:
                return {"total_count": 0}
            return base(argv)

        real_collect = collector.collect_snapshot

        def collect_with_fake_runner(repo, pr, sanitize=False, runner=None):
            return real_collect(repo, pr, sanitize=sanitize, runner=fake_runner)

        env = {k: v for k, v in os.environ.items() if k != "GITHUB_EVENT_PATH"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(collector, "collect_snapshot", collect_with_fake_runner):
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp) / "snap.json"
                    code, stdout, err = run_collector_cli(
                        "--repo", "o/r", "--pr", "7", "--out", str(out))
                    self.assertEqual(code, 1)
                    self.assertIn("collection failed", err)
                    self.assertIn("unexpected payload", err)
                    self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
