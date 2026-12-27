"""Tests for scripts/check_pr_body_runtime.py (GMA-760)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import scripts.check_pr_body_runtime as module
from scripts.check_pr_body_runtime import (
    DEFAULT_BUDGET_FILE,
    DEFAULT_POLICY,
    check_body,
    countable_lines,
    main,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
HUB_TEMPLATE = REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"
CANONICAL_DOC = REPO_ROOT / "docs" / "shared" / "hub-pull-request-template.md"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "test.yml"

PASS_BODY = (
    "## Verification evidence\n\n"
    "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
    "- Local build runtime: 5s (baseline 4.8s on main 46d23a0)\n"
)
DOCS_ONLY_BODY = (
    "## Verification evidence\n\n"
    "- Local test runtime: N/A (docs-only)\n"
    "- Local build runtime: N/A (docs-only)\n"
)
NO_BUILD_BODY = (
    "## Verification evidence\n\n"
    "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
    "- Local build runtime: N/A (no build step)\n"
)

TEST_MISSING = "Missing `Local test runtime:` line in ## Verification evidence (GMA-760)"
BUILD_MISSING = "Missing `Local build runtime:` line in ## Verification evidence (GMA-760)"
TEST_FORMAT = (
    "Local test runtime must be seconds with a baseline, "
    "for example `12.4s (baseline 11.6s on main 46d23a0)`"
)


def evidence(*lines: str) -> str:
    return "## Verification evidence\n\n" + "\n".join(lines) + "\n"


def run_main(body: str, argv: list[str] | None = None) -> tuple[int, str]:
    buf = StringIO()
    with patch.dict(os.environ, {"PR_BODY": body}), redirect_stdout(buf):
        code = main(argv)
    return code, buf.getvalue()


class CheckPrBodyRuntimeTests(unittest.TestCase):
    def test_both_lines_within_limit_pass(self) -> None:
        self.assertEqual(check_body(PASS_BODY), [])

    def test_exactly_25_percent_over_passes(self) -> None:
        body = evidence(
            "- Local test runtime: 12.5s (baseline 10s on main 46d23a0)",
            "- Local build runtime: 6.25s (baseline 5s on main 46d23a0)",
        )
        self.assertEqual(check_body(body), [])

    def test_just_over_25_percent_fails(self) -> None:
        body = evidence(
            "- Local test runtime: 12.51s (baseline 10s on main 46d23a0)",
            "- Local build runtime: N/A (no build step)",
        )
        self.assertEqual(
            check_body(body),
            ["Local test runtime regression: 12.51s is 25.1% over baseline 10s (limit 25%)"],
        )

    def test_millisecond_rounding_boundary_passes(self) -> None:
        # 10.0004s rounds to 10000 ms, so the limit is 12500 ms. 12.5004s rounds to
        # exactly 12500 ms (at the limit). 12.5005s would give 12500.5 ms, which
        # banker's rounding keeps at 12500 ms, so the over-limit case uses 12.5015s.
        at_limit = evidence(
            "Local test runtime: 12.5004s (baseline 10.0004s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(at_limit), [])
        over_limit = evidence(
            "Local test runtime: 12.5015s (baseline 10.0004s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(len(check_body(over_limit)), 1)
        self.assertIn("regression", check_body(over_limit)[0])

    def test_missing_test_line_fails(self) -> None:
        body = evidence("- Local build runtime: 5s (baseline 4.8s on main 46d23a0)")
        self.assertEqual(check_body(body), [TEST_MISSING])

    def test_missing_build_line_fails(self) -> None:
        body = evidence("- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)")
        self.assertEqual(check_body(body), [BUILD_MISSING])

    def test_missing_section_fails_with_both_findings(self) -> None:
        self.assertEqual(check_body("## Checklist\n\n- [x] done\n"), [TEST_MISSING, BUILD_MISSING])
        self.assertEqual(check_body(""), [TEST_MISSING, BUILD_MISSING])

    def test_lines_outside_verification_evidence_do_not_count(self) -> None:
        body = (
            "Summary:\n"
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
            "Local build runtime: 5s (baseline 4.8s on main 46d23a0)\n\n"
            "## Verification evidence\n\n- `python3 -m unittest discover -s tests` — exit 0\n"
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_lines_after_next_heading_do_not_count(self) -> None:
        body = (
            "## Verification evidence\n\n- commands\n\n"
            "## Blast radius\n\n"
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
            "Local build runtime: N/A (no build step)\n"
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_missing_baseline_fails(self) -> None:
        body = evidence(
            "Local test runtime: 12.4s",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_FORMAT])

    def test_non_numeric_fails(self) -> None:
        body = evidence(
            "Local test runtime: fast (baseline quick on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_FORMAT])

    def test_negative_fails(self) -> None:
        body = evidence(
            "Local test runtime: -1s (baseline 11.6s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_FORMAT])

    def test_baseline_zero_fails(self) -> None:
        body = evidence(
            "Local test runtime: 12.4s (baseline 0s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(
            check_body(body), ["Local test runtime baseline must be greater than 0"]
        )

    def test_short_sha_fails(self) -> None:
        body = evidence(
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_FORMAT])

    def test_long_sha_fails(self) -> None:
        body = evidence(
            "Local test runtime: 12.4s (baseline 11.6s on main " + "a" * 41 + ")",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_FORMAT])

    def test_full_sha_passes(self) -> None:
        body = evidence(
            "Local test runtime: 12.4s (baseline 11.6s on main " + "46d23a0e" * 5 + ")",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [])

    def test_duplicate_line_fails(self) -> None:
        body = evidence(
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "Local test runtime: 13s (baseline 11.6s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), ["Duplicate `Local test runtime:` line"])

    def test_no_build_step_na_on_build_passes(self) -> None:
        self.assertEqual(check_body(NO_BUILD_BODY), [])

    def test_docs_only_na_on_both_passes(self) -> None:
        self.assertEqual(check_body(DOCS_ONLY_BODY), [])

    def test_no_build_step_na_on_test_fails(self) -> None:
        body = evidence(
            "Local test runtime: N/A (no build step)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_FORMAT])

    def test_na_skips_regression_and_budget_checks(self) -> None:
        policy = {"default": {"regression_pct": 25, "test_budget_s": 1, "build_budget_s": 1}}
        self.assertEqual(check_body(DOCS_ONLY_BODY, policy=policy, repo="agent-bootstrap"), [])

    def test_fenced_lines_do_not_count(self) -> None:
        body = evidence(
            "```",
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
            "```",
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_tilde_fenced_lines_do_not_count(self) -> None:
        body = evidence(
            "~~~",
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
            "~~~",
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_indented_lines_do_not_count(self) -> None:
        body = evidence(
            "    Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "    Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_html_comment_lines_do_not_count(self) -> None:
        body = evidence(
            "<!-- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0) -->",
            "<!--\nLocal build runtime: N/A (no build step)\n-->",
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_heading_inside_fence_does_not_end_section(self) -> None:
        body = evidence(
            "```bash",
            "# local",
            "python3 -m unittest discover -s tests",
            "```",
            "",
            "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "- Local build runtime: 5s (baseline 4.8s on main 46d23a0)",
        )
        code, out = run_main(body)
        self.assertEqual(code, 0)
        self.assertNotIn("::error", out)

    def test_heading_inside_html_comment_does_not_end_section(self) -> None:
        body = evidence(
            "<!--",
            "## Draft heading",
            "-->",
            "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "- Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [])

    def test_fence_opener_comment_info_does_not_hide_later_lines(self) -> None:
        body = (
            "``` <!--\n-->\n```\n" + NO_BUILD_BODY
        )
        self.assertEqual(check_body(body), [])

    def test_fence_opener_comment_info_closed_after_fence(self) -> None:
        body = (
            "``` <!--\n```\n-->\n" + NO_BUILD_BODY
        )
        self.assertEqual(check_body(body), [])

    def test_tilde_opener_comment_info_does_not_hide_later_lines(self) -> None:
        body = (
            "~~~ <!--\n~~~\n" + NO_BUILD_BODY
        )
        self.assertEqual(check_body(body), [])

    def test_countable_lines_filters_without_rescanning(self) -> None:
        visible = [
            (1, ""),
            (2, "    indented code"),
            (3, "   three spaces"),
            (4, "```"),
            (5, "plain ``` text"),
            (6, "text <!-- literal"),
            (7, ">     quoted indented"),
            (8, ">    quoted four"),
        ]
        with patch.object(module.md, "scan", side_effect=AssertionError("scan must not run")):
            self.assertEqual(
                countable_lines(visible),
                ["", "   three spaces", "```", "plain ``` text", "text <!-- literal", ">    quoted four"],
            )

    def test_blockquote_indented_lines_do_not_count(self) -> None:
        body = evidence(
            ">     Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            ">     Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_unclosed_html_comment_hides_rest(self) -> None:
        body = evidence(
            "<!--",
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])
        inline = evidence(
            "commands ran <!--",
            "Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(inline), [TEST_MISSING, BUILD_MISSING])

    def test_comment_open_on_heading_line_hides_runtime_lines(self) -> None:
        body = (
            "## Verification evidence <!--\n"
            "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
            "- Local build runtime: N/A (no build step)\n"
            "-->\n"
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])
        code, out = run_main(body)
        self.assertEqual(code, 1)
        self.assertIn(TEST_MISSING, out)
        self.assertIn(BUILD_MISSING, out)

    def test_unclosed_comment_on_heading_line_hides_runtime_lines(self) -> None:
        body = (
            "## Verification evidence <!--\n"
            "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
            "- Local build runtime: N/A (no build step)\n"
        )
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])
        code, out = run_main(body)
        self.assertEqual(code, 1)
        self.assertIn(TEST_MISSING, out)
        self.assertIn(BUILD_MISSING, out)

    def test_normal_heading_with_valid_runtime_lines_passes(self) -> None:
        code, out = run_main(PASS_BODY)
        self.assertEqual(code, 0)
        self.assertNotIn("::error", out)

    def test_bullet_star_and_backticks_are_accepted(self) -> None:
        body = evidence(
            "* Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "- `Local build runtime: 5s (baseline 4.8s on main 46d23a0)`",
        )
        self.assertEqual(check_body(body), [])

    def test_label_is_case_insensitive(self) -> None:
        body = evidence(
            "local TEST runtime: 12.4s (baseline 11.6s on main 46d23a0)",
            "LOCAL BUILD RUNTIME: N/A (no build step)",
        )
        self.assertEqual(check_body(body), [])

    def test_over_repo_budget_while_within_limit_fails(self) -> None:
        policy = {
            "default": {"regression_pct": 25, "test_budget_s": 60, "build_budget_s": None},
        }
        body = evidence(
            "Local test runtime: 70s (baseline 65s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(
            check_body(body, policy=policy, repo="agent-bootstrap"),
            ["Local test runtime 70s is over the agent-bootstrap budget 60s"],
        )

    def test_repo_budget_overrides_default_budget(self) -> None:
        policy = {
            "default": {"regression_pct": 25, "test_budget_s": 60, "build_budget_s": None},
            "repos": {"agent-bootstrap": {"test_budget_s": 90}},
        }
        body = evidence(
            "Local test runtime: 70s (baseline 65s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body, policy=policy, repo="agent-bootstrap"), [])

    def test_repo_regression_pct_overrides_default(self) -> None:
        policy = {
            "default": {"regression_pct": 25},
            "repos": {"agent-bootstrap": {"regression_pct": 50}},
        }
        body = evidence(
            "Local test runtime: 14s (baseline 10s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body, policy=policy, repo="agent-bootstrap"), [])
        strict = evidence(
            "Local test runtime: 11s (baseline 10s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        strict_policy = {
            "default": {"regression_pct": 25},
            "repos": {"agent-bootstrap": {"regression_pct": 5}},
        }
        findings = check_body(strict, policy=strict_policy, repo="agent-bootstrap")
        self.assertEqual(
            findings,
            ["Local test runtime regression: 11s is 10% over baseline 10s (limit 5%)"],
        )

    def test_null_budget_means_regression_rule_only(self) -> None:
        policy = {
            "default": {"regression_pct": 25, "test_budget_s": None, "build_budget_s": None},
        }
        body = evidence(
            "Local test runtime: 1000s (baseline 1000s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(check_body(body, policy=policy, repo="agent-bootstrap"), [])

    def test_build_regression_and_budget_messages(self) -> None:
        body = evidence(
            "Local test runtime: N/A (docs-only)",
            "Local build runtime: 15.2s (baseline 11.6s on main 46d23a0)",
        )
        self.assertEqual(
            check_body(body),
            ["Local build runtime regression: 15.2s is 31% over baseline 11.6s (limit 25%)"],
        )
        policy = {"default": {"regression_pct": 25, "build_budget_s": 10}}
        within = evidence(
            "Local test runtime: N/A (docs-only)",
            "Local build runtime: 12s (baseline 11.6s on main 46d23a0)",
        )
        self.assertEqual(
            check_body(within, policy=policy, repo="agent-bootstrap"),
            ["Local build runtime 12s is over the agent-bootstrap budget 10s"],
        )

    def test_regression_and_budget_findings_print_together(self) -> None:
        policy = {"default": {"regression_pct": 25, "test_budget_s": 60}}
        body = evidence(
            "Local test runtime: 70s (baseline 50s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        self.assertEqual(
            check_body(body, policy=policy, repo="agent-bootstrap"),
            [
                "Local test runtime regression: 70s is 40% over baseline 50s (limit 25%)",
                "Local test runtime 70s is over the agent-bootstrap budget 60s",
            ],
        )

    def test_several_findings_print_together(self) -> None:
        code, out = run_main("## Checklist\n\n- [x] done\n")
        self.assertEqual(code, 1)
        self.assertIn(f"::error title=PR body runtime::{TEST_MISSING}", out)
        self.assertIn(f"::error title=PR body runtime::{BUILD_MISSING}", out)
        self.assertEqual(out.count("::error title=PR body runtime::"), 2)


class MainCliTests(unittest.TestCase):
    def test_main_pass_returns_0(self) -> None:
        code, out = run_main(PASS_BODY)
        self.assertEqual(code, 0)
        self.assertNotIn("::error", out)

    def test_main_findings_return_1_with_error_lines(self) -> None:
        body = evidence(
            "Local test runtime: 15.2s (baseline 11.6s on main 46d23a0)",
            "Local build runtime: N/A (no build step)",
        )
        code, out = run_main(body)
        self.assertEqual(code, 1)
        self.assertIn(
            "::error title=PR body runtime::Local test runtime regression: "
            "15.2s is 31% over baseline 11.6s (limit 25%)",
            out,
        )

    def test_unreadable_budget_file_returns_2(self) -> None:
        missing = Path(tempfile.gettempdir()) / "gma760-no-such-budget.json"
        code, out = run_main(PASS_BODY, ["--budget-file", str(missing)])
        self.assertEqual(code, 2)
        self.assertIn("::error title=PR body runtime::", out)

    def test_invalid_budget_json_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            code, out = run_main(PASS_BODY, ["--budget-file", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("::error title=PR body runtime::", out)

    def test_custom_budget_file_is_used(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "budget.json"
            path.write_text(
                json.dumps({"default": {"regression_pct": 25, "test_budget_s": 5}}),
                encoding="utf-8",
            )
            body = evidence(
                "Local test runtime: 10s (baseline 9s on main 46d23a0)",
                "Local build runtime: N/A (no build step)",
            )
            code, out = run_main(body, ["--budget-file", str(path), "--repo", "agent-bootstrap"])
        self.assertEqual(code, 1)
        self.assertIn("is over the agent-bootstrap budget 5s", out)

    def test_exempt_repo_returns_0_with_one_note(self) -> None:
        code, out = run_main("", ["--repo", "tmg-wiki"])
        self.assertEqual(code, 0)
        self.assertNotIn("::error", out)
        self.assertEqual(len([line for line in out.splitlines() if line.strip()]), 1)
        self.assertIn("tmg-wiki", out)

    def test_default_budget_file_exempts_tmg_wiki(self) -> None:
        policy = json.loads(DEFAULT_BUDGET_FILE.read_text(encoding="utf-8"))
        self.assertIn("tmg-wiki", policy["exempt_repos"])

    def test_main_unset_pr_body_pipe_reads_stdin(self) -> None:
        stdin = Mock()
        stdin.isatty.return_value = False
        stdin.read.return_value = PASS_BODY
        buf = StringIO()
        with patch.dict(os.environ):
            os.environ.pop("PR_BODY", None)
            with patch.object(module.sys, "stdin", stdin), redirect_stdout(buf):
                code = main([])
        self.assertEqual(code, 0)
        stdin.read.assert_called_once()

    def test_main_unset_pr_body_tty_does_not_read_stdin(self) -> None:
        stdin = Mock()
        stdin.isatty.return_value = True
        stdin.read.return_value = PASS_BODY
        buf = StringIO()
        with patch.dict(os.environ):
            os.environ.pop("PR_BODY", None)
            with patch.object(module.sys, "stdin", stdin), redirect_stdout(buf):
                code = main([])
        self.assertEqual(code, 1)
        stdin.read.assert_not_called()
        self.assertIn(TEST_MISSING, buf.getvalue())

    def test_repo_defaults_to_github_repository_basename(self) -> None:
        with patch.dict(os.environ, {"PR_BODY": "", "GITHUB_REPOSITORY": "gman-robotics/tmg-wiki"}):
            self.assertEqual(module.default_repo(), "tmg-wiki")
        buf = StringIO()
        with (
            patch.dict(os.environ, {"PR_BODY": "", "GITHUB_REPOSITORY": "gman-robotics/tmg-wiki"}),
            redirect_stdout(buf),
        ):
            code = main([])
        self.assertEqual(code, 0)

    def test_repo_falls_back_to_git_toplevel_name(self) -> None:
        with patch.dict(os.environ):
            os.environ.pop("GITHUB_REPOSITORY", None)
            self.assertEqual(module.default_repo(), REPO_ROOT.name)


class RepoArtifactTests(unittest.TestCase):
    def test_unedited_github_template_fails(self) -> None:
        body = HUB_TEMPLATE.read_text(encoding="utf-8")
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_canonical_template_has_runtime_bullets_and_comment_format(self) -> None:
        text = CANONICAL_DOC.read_text(encoding="utf-8")
        self.assertIn("- Local test runtime:\n", text)
        self.assertIn("- Local build runtime:\n", text)
        self.assertIn("<seconds>s (baseline <seconds>s on main <short-sha>)", text)
        self.assertIn("N/A (no build step)", text)
        self.assertIn("N/A (docs-only)", text)

    def test_github_template_matches_canonical_body(self) -> None:
        from scripts.hub_pull_request_template import (
            read_canonical_github_body,
            read_committed_github_body,
        )

        self.assertEqual(read_committed_github_body(), read_canonical_github_body())

    def test_default_policy_matches_plan_budget_file(self) -> None:
        policy = json.loads(DEFAULT_BUDGET_FILE.read_text(encoding="utf-8"))
        self.assertEqual(policy["version"], 1)
        self.assertEqual(
            policy["default"],
            {"regression_pct": 25, "test_budget_s": None, "build_budget_s": None},
        )
        self.assertEqual(
            policy["repos"]["agent-bootstrap"],
            {"test_budget_s": None, "build_budget_s": None},
        )
        self.assertEqual(policy["exempt_repos"], ["tmg-wiki"])
        self.assertEqual(DEFAULT_POLICY["default"]["regression_pct"], 25)

    def test_workflow_has_blocking_runtime_step_after_blast_radius(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        blast = "- name: PR body blast radius (blocking, GMA-509)"
        runtime = "- name: PR body runtime (GMA-760)"
        self.assertIn(blast, text)
        self.assertIn(runtime, text)
        self.assertLess(text.index(blast), text.index(runtime))
        block = text[text.index(runtime) : text.index(runtime) + 300]
        self.assertIn("if: github.event_name == 'pull_request'", block)
        self.assertIn("PR_BODY: ${{ github.event.pull_request.body }}", block)
        self.assertIn("python3 scripts/check_pr_body_runtime.py", block)
        ub_gates = text[text.index("  ub-gates:") : text.index("  box-tools-shellcheck:")]
        self.assertIn(runtime, ub_gates)


class CliSubprocessTests(unittest.TestCase):
    """Plan section 6: the helper import must work in CLI and copied layouts."""

    def run_checker(self, script: Path, cwd: Path, body: str) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env.pop("GITHUB_REPOSITORY", None)
        env["PR_BODY"] = body
        return subprocess.run(
            [sys.executable, str(script)],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
        )

    def copy_checker_tree(self, root: Path) -> None:
        scripts = root / "scripts"
        scripts.mkdir()
        for name in (
            "check_pr_body_runtime.py",
            "check_pr_body_blast_radius.py",
            "markdown_sections.py",
        ):
            shutil.copyfile(REPO_ROOT / "scripts" / name, scripts / name)
        policy = root / "docs" / "shared" / "policy"
        policy.mkdir(parents=True)
        shutil.copyfile(DEFAULT_BUDGET_FILE, policy / "runtime-budget.json")

    def test_cli_from_repo_root_valid_body_exits_0(self) -> None:
        proc = self.run_checker(REPO_ROOT / "scripts" / "check_pr_body_runtime.py", REPO_ROOT, PASS_BODY)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_cli_from_repo_root_missing_section_exits_1(self) -> None:
        proc = self.run_checker(
            REPO_ROOT / "scripts" / "check_pr_body_runtime.py", REPO_ROOT, "## Checklist\n"
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(
            proc.stdout,
            f"::error title=PR body runtime::{TEST_MISSING}\n"
            f"::error title=PR body runtime::{BUILD_MISSING}\n",
        )

    def test_cli_from_other_cwd_with_absolute_path(self) -> None:
        script = REPO_ROOT / "scripts" / "check_pr_body_runtime.py"
        with tempfile.TemporaryDirectory() as tmp:
            valid = self.run_checker(script, Path(tmp), PASS_BODY)
            missing = self.run_checker(script, Path(tmp), "## Checklist\n")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(valid.stdout, "")
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn(TEST_MISSING, missing.stdout)

    def test_cli_in_copied_sibling_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.copy_checker_tree(root)
            script = root / "scripts" / "check_pr_body_runtime.py"
            valid = self.run_checker(script, root, PASS_BODY)
            missing = self.run_checker(script, root, "## Checklist\n")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(valid.stdout, "")
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn(TEST_MISSING, missing.stdout)

    def test_helper_import_error_propagates_not_sibling_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.copy_checker_tree(root)
            (root / "scripts" / "markdown_sections.py").write_text(
                'raise RuntimeError("helper import boom")\n', encoding="utf-8"
            )
            proc = self.run_checker(root / "scripts" / "check_pr_body_runtime.py", root, PASS_BODY)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('RuntimeError("helper import boom")', proc.stderr)
        self.assertTrue(proc.stderr.rstrip().endswith("RuntimeError: helper import boom"))
        self.assertNotIn("No module named 'markdown_sections'", proc.stderr)

    def test_missing_helper_file_fails_with_modulenotfounderror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.copy_checker_tree(root)
            (root / "scripts" / "markdown_sections.py").unlink()
            proc = self.run_checker(root / "scripts" / "check_pr_body_runtime.py", root, PASS_BODY)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ModuleNotFoundError", proc.stderr)
        self.assertIn("markdown_sections", proc.stderr)


if __name__ == "__main__":
    unittest.main()
