"""Hub T3 plan template must expose required header lines and round-trip copy/check."""

from __future__ import annotations

import argparse
import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from scripts import hub_t3_plan_template as mod
from scripts.hub_t3_plan_template import (
    CANONICAL_DOC,
    HEADER_LABELS,
    body_from_canonical_markdown,
    check_canonical_doc,
    check_t3_plan_template_file,
    cmd_check,
    cmd_copy,
    hub_root_from_args,
    main,
    parse_args,
    read_canonical_body,
    validate_installed_body_header,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

TLDR_MAX_LINES_CAP = "At most 5 lines"
FRESHNESS_NA_FALLBACK = "Freshness: n/a (no new dependency or API)"

VALID_MINIMAL_BODY = (
    "TLDR:\n"
    "<!-- note -->\n"
    "Freshness check:\n"
    "Real user problem? y/n\n"
)


class BodyFromCanonicalMarkdownTests(unittest.TestCase):
    def test_extracts_from_first_tldr_line(self) -> None:
        text = "preamble\n---\nTLDR:\nx\n"
        self.assertEqual(body_from_canonical_markdown(text), "TLDR:\nx\n")

    def test_raises_when_no_tldr_line(self) -> None:
        with self.assertRaises(ValueError):
            body_from_canonical_markdown("no marker here\n")


class ValidateInstalledBodyHeaderTests(unittest.TestCase):
    def test_accepts_canonical_installed_body(self) -> None:
        self.assertIsNone(validate_installed_body_header(read_canonical_body()))

    def test_empty_body_fails(self) -> None:
        self.assertEqual(validate_installed_body_header(""), "empty installable body")
        self.assertEqual(validate_installed_body_header("   \n  \n"), "empty installable body")

    def test_first_non_blank_must_be_tldr(self) -> None:
        err = validate_installed_body_header(
            "Preamble mentions TLDR: in prose.\n\nFreshness check:\nReal user problem? y/n\n"
        )
        self.assertEqual(
            err,
            "installed body must lead with 'TLDR:', got 'Preamble mentions TLDR: in prose.'",
        )

    def test_missing_freshness_label_fails(self) -> None:
        err = validate_installed_body_header("TLDR:\n<!-- only tldr -->\n")
        self.assertEqual(err, f"missing label {HEADER_LABELS[1]!r}")

    def test_missing_real_user_label_fails(self) -> None:
        err = validate_installed_body_header("TLDR:\nFreshness check:\n")
        self.assertEqual(err, f"missing label {HEADER_LABELS[2]!r}")

    def test_label_order_violation_fails(self) -> None:
        err = validate_installed_body_header(
            "TLDR:\nReal user problem? y/n\nFreshness check:\n"
        )
        self.assertIsNotNone(err)
        self.assertIn("must appear before", err or "")

    def test_minimal_valid_body_passes(self) -> None:
        self.assertIsNone(validate_installed_body_header(VALID_MINIMAL_BODY))


class CheckT3PlanTemplateFileTests(unittest.TestCase):
    def test_missing_file_returns_error(self) -> None:
        err = check_t3_plan_template_file(REPO_ROOT, REPO_ROOT / "missing-plan.md")
        self.assertIsNotNone(err)
        assert err is not None
        self.assertIn("missing", err)

    def test_mismatch_returns_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "plan.md"
            plan.write_text("TLDR:\nwrong\n", encoding="utf-8")
            err = check_t3_plan_template_file(REPO_ROOT, plan)
        self.assertIsNotNone(err)
        assert err is not None
        self.assertIn("does not match hub", err)

    def test_round_trip_copy_matches_hub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "docs" / "shared" / "t3-plan-template.md"
            self.assertEqual(cmd_copy(REPO_ROOT, out), 0)
            self.assertIsNone(check_t3_plan_template_file(REPO_ROOT, out))

    def test_body_match_still_fails_when_header_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "plan.md"
            plan.write_text(VALID_MINIMAL_BODY, encoding="utf-8")
            with patch.object(mod, "read_canonical_body", return_value=VALID_MINIMAL_BODY):
                with patch.object(
                    mod, "validate_installed_body_header", return_value="header rule"
                ):
                    err = check_t3_plan_template_file(REPO_ROOT, plan)
        self.assertEqual(err, "header rule")


class CheckCanonicalDocTests(unittest.TestCase):
    def test_repo_canonical_passes(self) -> None:
        self.assertIsNone(check_canonical_doc(REPO_ROOT))

    def test_canonical_file_locks_tldr_cap_and_freshness_fallback_text(self) -> None:
        text = CANONICAL_DOC.read_text(encoding="utf-8")
        self.assertIn(TLDR_MAX_LINES_CAP, text)
        self.assertIn(FRESHNESS_NA_FALLBACK, text)

    def test_missing_canonical_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            err = check_canonical_doc(Path(tmp))
        self.assertIsNotNone(err)
        assert err is not None
        self.assertIn("missing", err)

    def test_canonical_without_tldr_marker_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp)
            doc = hub / "docs" / "shared" / "t3-plan-template.md"
            doc.parent.mkdir(parents=True)
            doc.write_text("# no TLDR anchor\n", encoding="utf-8")
            err = check_canonical_doc(hub)
        self.assertIsNotNone(err)
        assert err is not None
        self.assertIn("TLDR", err)

    def test_canonical_with_incomplete_header_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp)
            doc = hub / "docs" / "shared" / "t3-plan-template.md"
            doc.parent.mkdir(parents=True)
            doc.write_text("intro\n---\nTLDR:\nonly\n", encoding="utf-8")
            err = check_canonical_doc(hub)
        self.assertIsNotNone(err)
        assert err is not None
        self.assertIn("missing label", err)


class CommandAndCliTests(unittest.TestCase):
    def test_hub_root_from_args_defaults_to_repo_root(self) -> None:
        self.assertEqual(hub_root_from_args(None), mod.REPO_ROOT.resolve())

    def test_parse_args_copy_and_check(self) -> None:
        copy_args = parse_args(["copy", "--out", "/tmp/out.md"])
        self.assertEqual(copy_args.command, "copy")
        self.assertEqual(copy_args.out, Path("/tmp/out.md"))
        check_args = parse_args(["check", "--file", "/tmp/out.md"])
        self.assertEqual(check_args.command, "check")
        self.assertEqual(check_args.file, Path("/tmp/out.md"))

    def test_parse_args_requires_subcommand(self) -> None:
        with self.assertRaises(SystemExit):
            parse_args([])

    def test_parse_args_copy_requires_out(self) -> None:
        with self.assertRaises(SystemExit):
            parse_args(["copy"])

    def test_parse_args_check_requires_file(self) -> None:
        with self.assertRaises(SystemExit):
            parse_args(["check"])

    def test_cmd_check_success_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "plan.md"
            cmd_copy(REPO_ROOT, out)
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = cmd_check(REPO_ROOT, out)
            self.assertEqual(rc, 0)
            self.assertEqual(err_buf.getvalue(), "")

    def test_cmd_check_failure_prints_stderr(self) -> None:
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            rc = cmd_check(REPO_ROOT, REPO_ROOT / "no-such-plan.md")
        self.assertEqual(rc, 1)
        self.assertIn("missing", err_buf.getvalue())

    def test_main_copy_then_check_exit_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "plan.md"
            self.assertEqual(main(["copy", "--out", str(out)]), 0)
            self.assertTrue(out.is_file())
            self.assertEqual(main(["check", "--file", str(out)]), 0)

    def test_main_check_missing_file_exit_one(self) -> None:
        self.assertEqual(main(["check", "--file", str(REPO_ROOT / "nope.md")]), 1)

    def test_main_unknown_command_returns_two(self) -> None:
        with patch.object(
            mod,
            "parse_args",
            return_value=argparse.Namespace(command="nope", hub_root=None),
        ):
            self.assertEqual(main(), 2)


if __name__ == "__main__":
    unittest.main()
