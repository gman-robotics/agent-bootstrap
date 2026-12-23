"""Tests for scripts/check_allowlist_exceptions.py (GMA-761).

Every fixture run passes --today so fixtures never expire as real time moves.
Exit codes and exact finding messages are pinned so mutator survivors die.

The main helper calls main(argv) in-process so coverage.py and the mutator
symlink overlay see the executed code; .resolve() on the script path would
bypass the mutated copy. Subprocess smokes keep the CLI entry point honest,
using relative script paths for the same overlay reason. Same pattern as
tests/test_review_policy.py.
"""
from __future__ import annotations

import contextlib
import io
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

# Put this checkout first so `scripts` (a namespace package) resolves here, not
# to another checkout on PYTHONPATH. The mutator relies on this. Same pattern
# as tests/test_review_policy.py.
REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import check_allowlist_exceptions as cae  # noqa: E402

SCRIPT = Path("scripts/check_allowlist_exceptions.py")
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "allowlist_exceptions"
FIXTURE_ROOT = FIXTURES / "root"
TODAY = "2026-12-22"
TODAY_DATE = date(2026, 12, 22)
PREFIX = "allowlist-exceptions.json:"


def run_checker(*args: str) -> subprocess.CompletedProcess:
    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cae.main(list(args))
    except SystemExit as exc:
        code = int(exc.code)
    return subprocess.CompletedProcess(list(args), code, out.getvalue(), err.getvalue())


def run_fixture(name: str, today: str = TODAY, root: Path = FIXTURE_ROOT) -> subprocess.CompletedProcess:
    return run_checker("--root", str(root), "--registry", str(FIXTURES / name), "--today", today)


def run_payload(payload: dict, today: str = TODAY, root: Path = FIXTURE_ROOT) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as tmp:
        registry = Path(tmp) / "allowlist-exceptions.json"
        registry.write_text(json.dumps(payload), encoding="utf-8")
        return run_checker("--root", str(root), "--registry", str(registry), "--today", today)


def valid_entry(**overrides: object) -> dict:
    entry = {
        "id": "sample-lint-exception",
        "tool": "flake8",
        "kind": "lint",
        "path": "scripts/sample_tool.py",
        "reason": "Sample exception fixture",
        "approved-by": "morgan",
        "until": "2027-03-31",
    }
    entry.update(overrides)
    return entry


def registry_payload(entries: list[dict], rows: list[dict] | None = None) -> dict:
    return {"version": 1, "exceptions": entries, "registered_allowlists": rows or []}


class ExpiryWindowTests(unittest.TestCase):
    def test_valid_entry_with_future_until_passes(self) -> None:
        result = run_fixture("valid_future.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (1 exceptions)")
        self.assertEqual(result.stderr, "")

    def test_until_equal_to_today_is_still_valid(self) -> None:
        result = run_fixture("until_today.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("allowlist-exceptions: OK (1 exceptions)", result.stdout)

    def test_until_yesterday_reports_expired_only(self) -> None:
        result = run_fixture("until_yesterday.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        self.assertEqual(
            lines[0],
            f"{PREFIX}sample-lint-exception: expired: until 2026-12-21 passed "
            f"(today {TODAY}); remove or renew the exception",
        )


class RequiredMetadataTests(unittest.TestCase):
    def test_missing_approved_by_is_a_finding(self) -> None:
        result = run_fixture("missing_approved_by.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: missing approved-by", result.stdout)

    def test_missing_until_is_a_finding(self) -> None:
        result = run_fixture("missing_until.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: missing until", result.stdout)

    def test_missing_reason_is_a_finding(self) -> None:
        result = run_fixture("missing_reason.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: missing reason", result.stdout)


class ApproverTests(unittest.TestCase):
    def test_approved_by_self_is_rejected(self) -> None:
        result = run_fixture("approved_by_self.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-lint-exception: approved-by must be morgan or tom, got "self"',
            result.stdout,
        )

    def test_unknown_approver_is_rejected(self) -> None:
        result = run_fixture("approved_by_unknown.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-lint-exception: approved-by must be morgan or tom, got "someone-else"',
            result.stdout,
        )

    def test_approver_comparison_is_case_insensitive(self) -> None:
        result = run_fixture("approved_by_case.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("allowlist-exceptions: OK (1 exceptions)", result.stdout)

    def test_tom_is_an_accepted_approver(self) -> None:
        result = run_fixture("approved_by_tom.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("allowlist-exceptions: OK (1 exceptions)", result.stdout)

    def test_allowed_approvers_constant_is_pinned(self) -> None:
        from scripts.check_allowlist_exceptions import ALLOWED_APPROVERS

        self.assertEqual(ALLOWED_APPROVERS, frozenset({"morgan", "tom"}))


class UntilFormatTests(unittest.TestCase):
    def test_impossible_calendar_date_is_rejected(self) -> None:
        result = run_fixture("until_invalid_date.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-lint-exception: until must be YYYY-MM-DD, got "2027-02-30"',
            result.stdout,
        )

    def test_unpadded_date_is_rejected(self) -> None:
        result = run_fixture("until_bad_format.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-lint-exception: until must be YYYY-MM-DD, got "2027-3-1"',
            result.stdout,
        )

    def test_us_style_date_is_rejected(self) -> None:
        result = run_fixture("until_us_format.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-lint-exception: until must be YYYY-MM-DD, got "03/31/2027"',
            result.stdout,
        )


class FieldShapeTests(unittest.TestCase):
    def test_duplicate_id_is_a_finding(self) -> None:
        result = run_fixture("duplicate_id.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f'{PREFIX}dup-exception: duplicate id "dup-exception"', result.stdout)

    def test_bad_id_is_rejected(self) -> None:
        result = run_fixture("bad_id.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f"{PREFIX}Bad_ID: id must match ^[a-z0-9]+(-[a-z0-9]+)*$",
            result.stdout,
        )

    def test_empty_tool_is_rejected(self) -> None:
        result = run_fixture("empty_tool.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: tool must be non-empty", result.stdout)

    def test_empty_path_is_rejected(self) -> None:
        result = run_fixture("empty_path.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: path must be non-empty", result.stdout)

    def test_bad_kind_is_rejected(self) -> None:
        result = run_fixture("bad_kind.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"{PREFIX}sample-lint-exception: kind must be lint, test, or ci", result.stdout)

    def test_allowed_kinds_constant_is_pinned(self) -> None:
        from scripts.check_allowlist_exceptions import ALLOWED_KINDS

        self.assertEqual(ALLOWED_KINDS, frozenset({"lint", "test", "ci"}))


class RegisteredAllowlistTests(unittest.TestCase):
    def test_registered_row_without_exception_entry_is_a_finding(self) -> None:
        result = run_fixture("registered_no_exception.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}ghost-allowlist: registered allowlist "ghost-allowlist" '
            "has no exception entry with approved-by and until",
            result.stdout,
        )

    def test_registered_path_missing_is_a_finding(self) -> None:
        result = run_fixture("registered_missing_path.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-registered: registered allowlist "sample-registered" path or symbol not found',
            result.stdout,
        )

    def test_registered_symbol_missing_is_a_finding(self) -> None:
        result = run_fixture("registered_no_symbol.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-registered: registered allowlist "sample-registered" path or symbol not found',
            result.stdout,
        )

    def test_registered_path_mismatching_exception_is_a_finding(self) -> None:
        result = run_fixture("registered_path_mismatch.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            f'{PREFIX}sample-registered: registered allowlist "sample-registered" path or symbol not found',
            result.stdout,
        )

    def test_registered_row_with_matching_file_and_symbol_passes(self) -> None:
        result = run_fixture("registered_valid.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("allowlist-exceptions: OK (1 exceptions)", result.stdout)

    def test_registered_row_without_id_is_a_usage_error(self) -> None:
        payload = registry_payload([], [{"path": "scripts/sample_tool.py", "symbol": "SAMPLE_ALLOWLIST"}])
        result = run_payload(payload)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registered_allowlists rows must have non-empty id", result.stderr)

    def test_registered_row_without_symbol_is_a_usage_error(self) -> None:
        payload = registry_payload([], [{"id": "sample-registered", "path": "scripts/sample_tool.py"}])
        result = run_payload(payload)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registered_allowlists rows must have non-empty symbol", result.stderr)


class UsageErrorTests(unittest.TestCase):
    def test_invalid_json_exits_2(self) -> None:
        result = run_fixture("invalid_json.json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registry is not valid JSON:", result.stderr)

    def test_top_level_list_exits_2(self) -> None:
        result = run_fixture("top_level_list.json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotEqual(result.stderr, "")

    def test_exceptions_not_a_list_exits_2(self) -> None:
        result = run_fixture("exceptions_not_list.json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_exceptions_not_dicts_exits_2(self) -> None:
        result = run_fixture("exceptions_not_dicts.json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_registered_allowlists_not_a_list_exits_2(self) -> None:
        result = run_fixture("registered_not_list.json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_missing_registry_exits_2_with_exact_message(self) -> None:
        missing = FIXTURES / "no_such_registry.json"
        result = run_checker("--root", str(FIXTURE_ROOT), "--registry", str(missing), "--today", TODAY)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"registry not found: {missing}", result.stderr)

    def test_invalid_today_exits_2(self) -> None:
        for bad_today in ("2026-02-30", "12/22/2026", "2026-13-01", "not-a-date"):
            with self.subTest(today=bad_today):
                result = run_fixture("valid_future.json", today=bad_today)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


class EmptyRegistryTests(unittest.TestCase):
    def test_empty_lists_pass_with_zero_count(self) -> None:
        result = run_fixture("empty.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (0 exceptions)")


class MultiFindingTests(unittest.TestCase):
    def test_all_findings_print_in_one_run(self) -> None:
        result = run_fixture("multiple_findings.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        expected = [
            f'{PREFIX}sample-lint-exception: approved-by must be morgan or tom, got "self"',
            f'{PREFIX}sample-lint-exception: until must be YYYY-MM-DD, got "2027-3-1"',
            f"{PREFIX}second-exception: missing reason",
            f"{PREFIX}second-exception: missing until",
            f'{PREFIX}ghost-allowlist: registered allowlist "ghost-allowlist" '
            "has no exception entry with approved-by and until",
        ]
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), len(expected), result.stdout)
        for message in expected:
            self.assertIn(message, lines)

    def test_expired_entry_reports_expired_only(self) -> None:
        result = run_fixture("expired_only.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, result.stdout)
        self.assertEqual(
            lines[0],
            f"{PREFIX}expired-registered: expired: until 2026-12-21 passed "
            f"(today {TODAY}); remove or renew the exception",
        )
        self.assertNotIn("path or symbol not found", result.stdout)


class DefaultsTests(unittest.TestCase):
    def test_default_registry_is_root_allowlist_exceptions_json(self) -> None:
        payload = json.loads((FIXTURES / "valid_future.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "allowlist-exceptions.json").write_text(json.dumps(payload), encoding="utf-8")
            result = run_checker("--root", str(root), "--today", TODAY)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("allowlist-exceptions: OK (1 exceptions)", result.stdout)

    def test_default_today_is_current_utc_date(self) -> None:
        from datetime import datetime, timezone

        entry = {
            "id": "utc-default-check",
            "tool": "flake8",
            "kind": "lint",
            "path": "scripts/sample_tool.py",
            "reason": "Default today probe",
            "approved-by": "morgan",
            "until": datetime.now(timezone.utc).date().isoformat(),
        }
        payload = {"version": 1, "exceptions": [entry], "registered_allowlists": []}
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "allowlist-exceptions.json"
            registry.write_text(json.dumps(payload), encoding="utf-8")
            result = run_checker("--root", str(FIXTURE_ROOT), "--registry", str(registry))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("allowlist-exceptions: OK (1 exceptions)", result.stdout)


class CommittedRegistryTests(unittest.TestCase):
    def test_committed_registry_passes_with_pinned_today(self) -> None:
        result = run_checker("--root", str(REPO_ROOT), "--today", TODAY)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (1 exceptions)")


class ParseIsoDateTests(unittest.TestCase):
    def test_exact_iso_string_returns_the_date(self) -> None:
        self.assertEqual(cae.parse_iso_date("2027-03-31"), date(2027, 3, 31))

    def test_non_string_values_return_none(self) -> None:
        for value in (None, 20270331, 2027.03, True, ["2027-03-31"], {"until": "2027-03-31"}):
            with self.subTest(value=value):
                self.assertIsNone(cae.parse_iso_date(value))

    def test_empty_and_whitespace_strings_return_none(self) -> None:
        for value in ("", " ", "\t", "2027-03-31 ", " 2027-03-31", "2027-03-31\n"):
            with self.subTest(value=value):
                self.assertIsNone(cae.parse_iso_date(value))

    def test_wrong_format_strings_return_none(self) -> None:
        for value in ("2027-3-1", "03/31/2027", "20270331", "2027-03-31T00:00:00", "not-a-date"):
            with self.subTest(value=value):
                self.assertIsNone(cae.parse_iso_date(value))

    def test_impossible_calendar_date_returns_none(self) -> None:
        for value in ("2027-02-30", "2026-13-01", "2026-00-10", "2026-01-00"):
            with self.subTest(value=value):
                self.assertIsNone(cae.parse_iso_date(value))


class IsExpiredBoundaryTests(unittest.TestCase):
    def test_until_yesterday_is_expired(self) -> None:
        self.assertTrue(cae.is_expired({"until": "2026-12-21"}, TODAY_DATE))

    def test_until_today_is_not_expired(self) -> None:
        self.assertFalse(cae.is_expired({"until": TODAY}, TODAY_DATE))

    def test_until_tomorrow_is_not_expired(self) -> None:
        self.assertFalse(cae.is_expired({"until": "2026-12-23"}, TODAY_DATE))

    def test_invalid_until_is_not_expired(self) -> None:
        for value in (None, "2027-3-1", "2027-02-30", 20270331, ""):
            with self.subTest(value=value):
                self.assertFalse(cae.is_expired({"until": value}, TODAY_DATE))

    def test_missing_until_is_not_expired(self) -> None:
        self.assertFalse(cae.is_expired({}, TODAY_DATE))


class NonStringFieldTests(unittest.TestCase):
    def assert_single_finding(self, entry: dict, expected: str) -> None:
        result = run_payload(registry_payload([entry]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip().splitlines(), [f"{PREFIX}sample-lint-exception: {expected}"])

    def test_non_string_approved_by_is_rejected(self) -> None:
        for value in (None, 42, True, ["morgan"]):
            with self.subTest(value=value):
                self.assert_single_finding(
                    valid_entry(**{"approved-by": value}),
                    f'approved-by must be morgan or tom, got "{value}"',
                )

    def test_non_string_until_is_rejected(self) -> None:
        for value in (None, 20270331, True, ["2027-03-31"]):
            with self.subTest(value=value):
                self.assert_single_finding(
                    valid_entry(until=value),
                    f'until must be YYYY-MM-DD, got "{value}"',
                )

    def test_non_string_id_is_rejected(self) -> None:
        result = run_payload(registry_payload([valid_entry(id=42)]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            f"{PREFIX}unknown: id must match ^[a-z0-9]+(-[a-z0-9]+)*$",
        )

    def test_non_string_tool_is_rejected(self) -> None:
        for value in (None, 42, ["flake8"]):
            with self.subTest(value=value):
                self.assert_single_finding(valid_entry(tool=value), "tool must be non-empty")

    def test_non_string_path_is_rejected(self) -> None:
        for value in (None, 42, ["scripts/sample_tool.py"]):
            with self.subTest(value=value):
                self.assert_single_finding(valid_entry(path=value), "path must be non-empty")

    def test_non_string_reason_is_rejected(self) -> None:
        for value in (None, 42, ["reason"]):
            with self.subTest(value=value):
                self.assert_single_finding(valid_entry(reason=value), "reason must be non-empty")

    def test_non_string_kind_is_rejected(self) -> None:
        # Hashable non-strings only: kind uses set membership, so an unhashable
        # value would raise TypeError instead of producing a finding.
        for value in (None, 42, True):
            with self.subTest(value=value):
                self.assert_single_finding(valid_entry(kind=value), "kind must be lint, test, or ci")

    def test_whitespace_only_text_fields_are_rejected(self) -> None:
        for field in ("tool", "path", "reason"):
            for blank in ("", " ", "\t"):
                with self.subTest(field=field, blank=blank):
                    self.assert_single_finding(valid_entry(**{field: blank}), f"{field} must be non-empty")

    def test_empty_string_id_gets_empty_label(self) -> None:
        result = run_payload(registry_payload([valid_entry(id="")]))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            f"{PREFIX}unknown: id must match ^[a-z0-9]+(-[a-z0-9]+)*$",
        )

    def test_empty_string_approved_by_is_rejected(self) -> None:
        self.assert_single_finding(
            valid_entry(**{"approved-by": ""}),
            'approved-by must be morgan or tom, got ""',
        )


class RegisteredRowFieldTests(unittest.TestCase):
    def test_non_string_row_fields_are_usage_errors(self) -> None:
        for field in ("id", "path", "symbol"):
            for value in (None, 42, True, ["x"]):
                with self.subTest(field=field, value=value):
                    row = {"id": "sample-registered", "path": "scripts/sample_tool.py", "symbol": "SAMPLE_ALLOWLIST"}
                    row[field] = value
                    result = run_payload(registry_payload([], [row]))
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn(
                        f"registered_allowlists rows must have non-empty {field}",
                        result.stderr,
                    )

    def test_empty_and_whitespace_row_fields_are_usage_errors(self) -> None:
        for field in ("id", "path", "symbol"):
            for value in ("", " ", "\t"):
                with self.subTest(field=field, value=value):
                    row = {"id": "sample-registered", "path": "scripts/sample_tool.py", "symbol": "SAMPLE_ALLOWLIST"}
                    row[field] = value
                    result = run_payload(registry_payload([], [row]))
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn(
                        f"registered_allowlists rows must have non-empty {field}",
                        result.stderr,
                    )

    def test_registered_allowlists_rows_must_be_objects(self) -> None:
        result = run_payload(registry_payload([], ["not-an-object"]))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registry registered_allowlists must be a list of objects", result.stderr)


class ExpiredSuppressionTests(unittest.TestCase):
    def test_one_expired_match_still_runs_registered_checks(self) -> None:
        payload = registry_payload(
            [
                valid_entry(id="sample-registered", kind="ci", until="2026-12-21"),
                valid_entry(id="sample-registered", kind="ci"),
            ],
            [{"id": "sample-registered", "path": "scripts/missing_file.py", "symbol": "SAMPLE_ALLOWLIST"}],
        )
        result = run_payload(payload)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(len(lines), 3, result.stdout)
        self.assertIn(
            f"{PREFIX}sample-registered: expired: until 2026-12-21 passed "
            f"(today {TODAY}); remove or renew the exception",
            lines,
        )
        self.assertIn(f'{PREFIX}sample-registered: duplicate id "sample-registered"', lines)
        self.assertIn(
            f'{PREFIX}sample-registered: registered allowlist "sample-registered" path or symbol not found',
            lines,
        )


class RegistryLoadTests(unittest.TestCase):
    def test_directory_registry_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_checker("--root", str(FIXTURE_ROOT), "--registry", tmp, "--today", TODAY)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"registry not found: {tmp}", result.stderr)

    def test_non_utf8_registry_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "allowlist-exceptions.json"
            registry.write_bytes(b"\xff\xfe\x00")
            result = run_checker("--root", str(FIXTURE_ROOT), "--registry", str(registry), "--today", TODAY)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registry is not valid JSON:", result.stderr)

    def test_top_level_object_message_is_exact(self) -> None:
        result = run_fixture("top_level_list.json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr.strip(), "registry top-level JSON must be an object")

    def test_rows_shape_messages_are_exact(self) -> None:
        for name, key in (
            ("exceptions_not_list.json", "exceptions"),
            ("exceptions_not_dicts.json", "exceptions"),
            ("registered_not_list.json", "registered_allowlists"),
        ):
            with self.subTest(name=name):
                result = run_fixture(name)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stderr.strip(), f"registry {key} must be a list of objects")

    def test_missing_row_lists_default_to_empty(self) -> None:
        result = run_payload({"version": 1})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (0 exceptions)")


class EntryPointTests(unittest.TestCase):
    def test_main_guard_exits_with_main_return_code(self) -> None:
        # run_path executes the module as __main__ so the SystemExit guard runs
        # in-process; a subprocess would hide this line from coverage.py.
        out, err = io.StringIO(), io.StringIO()
        argv = [
            str(SCRIPT),
            "--root",
            str(FIXTURE_ROOT),
            "--registry",
            str(FIXTURES / "until_yesterday.json"),
            "--today",
            TODAY,
        ]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                runpy.run_path(str(REPO_ROOT / SCRIPT), run_name="__main__")
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("expired: until 2026-12-21 passed", out.getvalue())


class SubprocessSmokeTests(unittest.TestCase):
    """Three real CLI runs pin the entry point and the cwd default; the
    relative path keeps the mutator symlink overlay in play (an absolute
    .resolve() path bypasses it)."""

    def test_cli_passes_on_valid_fixture(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--root",
                str(FIXTURE_ROOT),
                "--registry",
                str(FIXTURES / "valid_future.json"),
                "--today",
                TODAY,
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "allowlist-exceptions: OK (1 exceptions)")
        self.assertEqual(result.stderr, "")

    def test_cli_reports_expired_fixture(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--root",
                str(FIXTURE_ROOT),
                "--registry",
                str(FIXTURES / "until_yesterday.json"),
                "--today",
                TODAY,
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            f"{PREFIX}sample-lint-exception: expired: until 2026-12-21 passed "
            f"(today {TODAY}); remove or renew the exception",
        )

    def test_cli_default_root_is_process_cwd(self) -> None:
        # cwd is the fixture root, so the relative script path is spelled from
        # there; no .resolve(), the mutator symlink overlay must stay in play.
        result = subprocess.run(
            [
                sys.executable,
                "../../../../scripts/check_allowlist_exceptions.py",
                "--registry",
                str(FIXTURES / "valid_future.json"),
                "--today",
                TODAY,
            ],
            capture_output=True,
            text=True,
            cwd=FIXTURE_ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("allowlist-exceptions: OK (1 exceptions)", result.stdout)


if __name__ == "__main__":
    unittest.main()
