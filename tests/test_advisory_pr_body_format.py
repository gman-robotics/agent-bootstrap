"""Tests for scripts/advisory_pr_body_format.py."""

from __future__ import annotations

import os
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.advisory_pr_body_format import check_body, main

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "pr_body_replay"


class FakeStdin(StringIO):
    def isatty(self) -> bool:
        return False


class AdvisoryPrBodyFormatTests(unittest.TestCase):
    def test_valid_hub_body_has_no_warnings(self) -> None:
        body = """Tier: T0
Models: qwen4-max implementer (OpenRouter), grok-4.7 planner, grok-reviewer (grok-4.7 high) review
Linear: https://linear.app/gman-personal-projects/issue/GMA-410
Summary: test
Gates: N/A (hub Markdown)
Plan-doc: https://linear.app/example-org/document/example-plan-abc123
Lesson: https://example.com/lessons/example-lesson

## pstack (Poteto) principles cited

- prove-it-works: unittest
"""
        self.assertEqual(check_body(body), [])

    def test_missing_linear_warns(self) -> None:
        body = "Tier: T0\nModels: x\nLinear: sketch://bad\nSummary: s\nGates: g\n"
        warnings = check_body(body)
        self.assertTrue(any("Linear" in w for w in warnings))

    def test_empty_body_keeps_single_warning(self) -> None:
        self.assertEqual(check_body(""), ["PR body is empty"])
        self.assertEqual(check_body("  \n"), ["PR body is empty"])

    def test_missing_process_fields_warn(self) -> None:
        body = (
            "Tier: T0\nModels: x\nLinear: N/A\nSummary: s\nGates: g\n"
            "Poteto\n"
        )
        warnings = check_body(body)
        self.assertTrue(any(w.startswith("Missing `Plan-doc:`") for w in warnings))
        self.assertTrue(any(w.startswith("Missing `Lesson:`") for w in warnings))

    def test_main_replay_selects_replay_mode(self) -> None:
        buf = StringIO()
        with redirect_stdout(buf):
            code = main(["--replay", str(FIXTURES / "synthetic.json")])
        self.assertEqual(code, 0)
        self.assertIn("SUMMARY records=5", buf.getvalue())

    def test_main_replay_bad_flag_exits_zero(self) -> None:
        buf = StringIO()
        with redirect_stdout(buf):
            code = main(["--replay", str(FIXTURES / "synthetic.json"), "--bogus"])
        self.assertEqual(code, 0)
        self.assertIn("error:", buf.getvalue())

    def test_main_malformed_plan_doc_url_warns_and_exits_zero(self) -> None:
        body = (
            "Tier: T0\nModels: x\nLinear: N/A\nSummary: s\nGates: g\nPoteto\n"
            "Plan-doc: https://[x]/y\nLesson: none: routine fix\n"
        )
        buf = StringIO()
        with patch.dict(os.environ, {"PR_BODY": body}), redirect_stdout(buf):
            code = main([])
        self.assertEqual(code, 0)
        self.assertIn("::warning title=PR body format::Plan-doc:", buf.getvalue())

    def test_main_live_mode_reads_pr_body_env(self) -> None:
        buf = StringIO()
        with patch.dict(os.environ, {"PR_BODY": ""}), \
                patch.object(sys, "stdin", FakeStdin()), redirect_stdout(buf):
            code = main([])
        self.assertEqual(code, 0)
        self.assertEqual(buf.getvalue().strip(), "::warning title=PR body format::PR body is empty")

    def test_main_replay_equals_form_selects_replay_mode(self) -> None:
        buf = StringIO()
        with redirect_stdout(buf):
            code = main([f"--replay={FIXTURES / 'synthetic.json'}"])
        self.assertEqual(code, 0)
        self.assertIn("SUMMARY records=5", buf.getvalue())

    def test_main_bogus_flag_prints_error_and_exits_zero(self) -> None:
        buf = StringIO()
        with redirect_stdout(buf):
            code = main(["--bogus"])
        self.assertEqual(code, 0)
        self.assertIn("error:", buf.getvalue())
        self.assertNotIn("::warning", buf.getvalue())

    def test_main_expect_without_replay_prints_error_and_exits_zero(self) -> None:
        buf = StringIO()
        with redirect_stdout(buf):
            code = main(["--expect", str(FIXTURES / "synthetic.json")])
        self.assertEqual(code, 0)
        self.assertIn("error:", buf.getvalue())
        self.assertNotIn("::warning", buf.getvalue())

    def test_main_none_argv_reads_sys_argv_after_program_name(self) -> None:
        buf = StringIO()
        argv = ["advisory_pr_body_format.py", "--replay", str(FIXTURES / "synthetic.json")]
        with patch.object(sys, "argv", argv), redirect_stdout(buf):
            code = main()
        self.assertEqual(code, 0)
        self.assertIn("SUMMARY records=5", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
