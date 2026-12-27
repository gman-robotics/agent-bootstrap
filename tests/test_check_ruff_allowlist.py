"""Tests for scripts/check_ruff_allowlist.py (GMA-773 PR A).

Covers the section 7 matrix of the approved GMA-773 plan (Revision 3), the
ported re-crm-poc helper/main expectations, and the packet registration rule
behind REQUIRE_REGISTERED_ROW. Every fixture run passes a fixed --today so
fixtures never expire as real time moves. Exit codes and exact finding
messages are pinned so mutator survivors die.

The main helper calls main(argv) in-process so coverage.py and the mutator
symlink overlay see the executed code; .resolve() on the script path would
bypass the mutated copy. Same pattern as tests/test_check_allowlist_exceptions.py.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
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
# as tests/test_check_allowlist_exceptions.py.
REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import check_ruff_allowlist as cra  # noqa: E402

SCRIPT = Path("scripts/check_ruff_allowlist.py")
TODAY = "2026-12-26"
DAY = date(2026, 12, 26)
FUTURE = "2027-06-30"
PAST = "2026-01-01"


def run_checker(*args: str) -> subprocess.CompletedProcess:
    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cra.main(list(args))
    except SystemExit as exc:
        code = int(exc.code)
    return subprocess.CompletedProcess(list(args), code, out.getvalue(), err.getvalue())


def entry(**overrides: object) -> dict:
    base = {
        "id": "ruff-e501",
        "tool": "ruff",
        "kind": "lint",
        "path": "pyproject.toml",
        "reason": "long template copy",
        "approved-by": "morgan",
        "until": FUTURE,
    }
    base.update(overrides)
    return base


def row(**overrides: object) -> dict:
    base = {"id": "ruff-e501", "path": "pyproject.toml", "symbol": "E501"}
    base.update(overrides)
    return base


def no_exception_message(code: str, pattern: str) -> str:
    return (
        f'ruff ignore "{code}" for "{pattern}" has no unexpired allowlist exception '
        f'(kind=lint, tool=ruff, path="{pattern}" or "pyproject.toml", approved-by morgan or tom)'
    )


def no_row_message(code: str, pattern: str) -> str:
    return (
        f'ruff ignore "{code}" for "{pattern}" has no registered_allowlists row '
        f'(same id as the exception, path="pyproject.toml", symbol="{code}")'
    )


def unmanaged_message(path: object) -> str:
    return (
        f'unmanaged ruff config "{path}": move the settings into the root pyproject.toml '
        f"[tool.ruff.lint], or record an approved exception"
    )


def extend_message(path: object) -> str:
    return (
        f'ruff extend in "{path}": [tool.ruff] extend is not allowed; move the settings '
        f"into the root pyproject.toml [tool.ruff.lint], or record an approved exception"
    )


class GateTestCase(unittest.TestCase):
    """Fixture root in a temp directory; never writes inside the worktree."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write_pyproject(self, text: str, name: str = "pyproject.toml") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_registry(self, exceptions: list[dict] | None = None, rows: list[dict] | None = None) -> None:
        data = {"version": 1, "exceptions": exceptions or [], "registered_allowlists": rows or []}
        (self.root / "allowlist-exceptions.json").write_text(json.dumps(data), encoding="utf-8")

    def run_gate(self, *args: str) -> subprocess.CompletedProcess:
        return run_checker("--root", str(self.root), "--today", TODAY, *args)


# --- _ruff_lint (re-crm-poc helper contract, unchanged) -------------------------


class RuffLintHelperTests(GateTestCase):
    def test_missing_pyproject_returns_none(self) -> None:
        self.assertIsNone(cra._ruff_lint(self.root / "pyproject.toml"))

    def test_missing_pyproject_message(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            cra._ruff_lint(self.root / "pyproject.toml")
        self.assertIn("pyproject not found", err.getvalue())

    def test_bad_toml_returns_none_with_message(self) -> None:
        path = self.write_pyproject("[tool.ruff\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(cra._ruff_lint(path))
        self.assertIn("not valid TOML", err.getvalue())

    def test_bad_encoding_returns_none_with_message(self) -> None:
        path = self.root / "pyproject.toml"
        path.write_bytes(b"\xff\xfe")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(cra._ruff_lint(path))
        self.assertIn("not valid TOML", err.getvalue())

    def test_non_table_lint_returns_none_with_message(self) -> None:
        path = self.write_pyproject('[tool.ruff]\nlint = "x"\n')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(cra._ruff_lint(path))
        self.assertIn("tool.ruff.lint must be a table", err.getvalue())

    def test_defaults_to_empty_table(self) -> None:
        path = self.write_pyproject("[project]\nname = 'x'\n")
        self.assertEqual(cra._ruff_lint(path), {})

    def test_returns_only_the_lint_table(self) -> None:
        path = self.write_pyproject('[tool.ruff]\nignore = ["E501"]\n[tool.ruff.lint]\nselect = ["E"]\n')
        self.assertEqual(cra._ruff_lint(path), {"select": ["E"]})


# --- _rule_codes (re-crm-poc helper contract, unchanged) ------------------------


class RuleCodesTests(unittest.TestCase):
    def test_value_shapes(self) -> None:
        cases = [
            ("E501", ["E501"], []),
            (["E501", " F401 "], ["E501", "F401"], []),
            ([], [], []),
            (None, [], ["tool.ruff.lint.ignore must be a rule code or a list of rule codes"]),
            (["E501", 3], [], ["tool.ruff.lint.ignore must be a rule code or a list of rule codes"]),
            ([" "], [], ["tool.ruff.lint.ignore must be a rule code or a list of rule codes"]),
        ]
        for value, codes, errors in cases:
            with self.subTest(value=value):
                self.assertEqual(cra._rule_codes(value, "tool.ruff.lint.ignore"), (codes, errors))


# --- _lint_ignores (re-crm-poc helper contract, unchanged) ----------------------


class LintIgnoresTests(unittest.TestCase):
    def test_shapes_merge_by_exception_path(self) -> None:
        lint = {"ignore": ["E501"], "per-file-ignores": {"scripts/x.py": "F401", "web/*.py": ["B008"]}}
        ignored, findings = cra._lint_ignores(lint)
        self.assertEqual(findings, [])
        self.assertEqual(ignored, {"pyproject.toml": ["E501"], "scripts/x.py": ["F401"], "web/*.py": ["B008"]})

    def test_per_file_not_a_table(self) -> None:
        ignored, findings = cra._lint_ignores({"per-file-ignores": ["x"]})
        self.assertEqual(ignored, {})
        self.assertEqual(findings, ["tool.ruff.lint.per-file-ignores must be a table"])

    def test_bad_values_reported_with_lint_prefix(self) -> None:
        ignored, findings = cra._lint_ignores({"ignore": 5, "per-file-ignores": {"a.py": [1]}})
        self.assertEqual(ignored, {})
        self.assertEqual(
            findings,
            [
                "tool.ruff.lint.ignore must be a rule code or a list of rule codes",
                'tool.ruff.lint.per-file-ignores["a.py"] must be a rule code or a list of rule codes',
            ],
        )

    def test_empty_values_skipped(self) -> None:
        self.assertEqual(cra._lint_ignores({"ignore": [], "per-file-ignores": {"a.py": []}}), ({}, []))

    def test_global_and_per_file_pyproject_merge(self) -> None:
        lint = {"ignore": ["E501"], "per-file-ignores": {"pyproject.toml": ["F401"]}}
        ignored, findings = cra._lint_ignores(lint)
        self.assertEqual(findings, [])
        self.assertEqual(ignored, {"pyproject.toml": ["E501", "F401"]})

    def test_global_key_shapes(self) -> None:
        for key in ("ignore", "extend-ignore"):
            with self.subTest(key=key):
                self.assertEqual(cra._lint_ignores({key: " E501 "}), ({"pyproject.toml": ["E501"]}, []))
                self.assertEqual(
                    cra._lint_ignores({key: 5}),
                    ({}, [f"tool.ruff.lint.{key} must be a rule code or a list of rule codes"]),
                )

    def test_extend_global_merges(self) -> None:
        lint = {"ignore": ["E501"], "extend-ignore": ["F401"]}
        ignored, findings = cra._lint_ignores(lint)
        self.assertEqual(findings, [])
        self.assertEqual(ignored, {"pyproject.toml": ["E501", "F401"]})

    def test_per_file_key_shapes(self) -> None:
        for key in ("per-file-ignores", "extend-per-file-ignores"):
            with self.subTest(key=key):
                self.assertEqual(cra._lint_ignores({key: {"scripts/x.py": ["F401"]}}), ({"scripts/x.py": ["F401"]}, []))
                self.assertEqual(cra._lint_ignores({key: ["x"]}), ({}, [f"tool.ruff.lint.{key} must be a table"]))
                ignored, findings = cra._lint_ignores({key: {"a.py": [1], "b.py": []}})
                self.assertEqual(ignored, {})
                self.assertEqual(findings, [f'tool.ruff.lint.{key}["a.py"] must be a rule code or a list of rule codes'])

    def test_extend_per_file_merges(self) -> None:
        lint = {
            "per-file-ignores": {"scripts/*.py": ["E501"], "pyproject.toml": ["F401"]},
            "extend-per-file-ignores": {"scripts/*.py": ["B008"], "web/*.py": "BLE001"},
        }
        ignored, findings = cra._lint_ignores(lint)
        self.assertEqual(findings, [])
        self.assertEqual(
            ignored,
            {"pyproject.toml": ["F401"], "scripts/*.py": ["E501", "B008"], "web/*.py": ["BLE001"]},
        )


# --- _covers (re-crm-poc helper contract, unchanged) ----------------------------


class CoversTests(unittest.TestCase):
    def test_happy(self) -> None:
        self.assertTrue(cra._covers(entry(), "pyproject.toml", DAY))
        self.assertTrue(cra._covers(entry(**{"approved-by": "TOM"}), "pyproject.toml", DAY))

    def test_per_file_exact_or_pyproject(self) -> None:
        self.assertTrue(cra._covers(entry(path="scripts/*.py"), "scripts/*.py", DAY))
        self.assertTrue(cra._covers(entry(), "scripts/*.py", DAY))
        self.assertFalse(cra._covers(entry(path="scripts/*.py"), "web/*.py", DAY))
        self.assertFalse(cra._covers(entry(path="scripts/*.py"), "pyproject.toml", DAY))

    def test_rejects(self) -> None:
        bad_entries = [
            "not-a-dict",
            entry(tool="mypy"),
            entry(kind="test"),
            entry(path="elsewhere.toml"),
            entry(**{"approved-by": "someone"}),
            entry(**{"approved-by": None}),
            entry(until=PAST),
            entry(until="junk"),
            entry(until=None),
        ]
        for bad in bad_entries:
            with self.subTest(bad=bad):
                self.assertFalse(cra._covers(bad, "pyproject.toml", DAY))

    def test_extra_code_field_does_not_change_coverage(self) -> None:
        self.assertTrue(cra._covers(entry(code="F401"), "pyproject.toml", DAY))


# --- check_ruff_ignores, 3-argument lint-shaped form (re-crm-poc contract) ------


class CheckRuffIgnoresTests(unittest.TestCase):
    def test_no_ignores_no_findings(self) -> None:
        self.assertEqual(cra.check_ruff_ignores({}, [], DAY), [])

    def test_global_ignore_covered(self) -> None:
        self.assertEqual(cra.check_ruff_ignores({"ignore": ["E501"]}, [entry()], DAY), [])

    def test_global_ignore_uncovered_exact_message(self) -> None:
        findings = cra.check_ruff_ignores({"ignore": ["E501"]}, [], DAY)
        self.assertEqual(findings, [no_exception_message("E501", "pyproject.toml")])

    def test_expired_entry_does_not_cover(self) -> None:
        findings = cra.check_ruff_ignores({"ignore": ["E501"]}, [entry(until=PAST)], DAY)
        self.assertEqual(findings, [no_exception_message("E501", "pyproject.toml")])

    def test_wrong_tool_kind_path_do_not_cover(self) -> None:
        entries = [entry(tool="mypy"), entry(kind="ci"), entry(path="src/x.py")]
        self.assertEqual(len(cra.check_ruff_ignores({"ignore": ["E501"]}, entries, DAY)), 1)

    def test_per_file_covered_exact_and_pyproject(self) -> None:
        lint = {"per-file-ignores": {"scripts/*.py": ["E501", "F401"], "web/*.py": "B008"}}
        entries = [entry(path="scripts/*.py"), entry()]
        self.assertEqual(cra.check_ruff_ignores(lint, entries, DAY), [])

    def test_per_file_uncovered_and_expired(self) -> None:
        lint = {"per-file-ignores": {"scripts/*.py": ["E501"], "web/*.py": "B008"}}
        findings = cra.check_ruff_ignores(lint, [entry(path="scripts/*.py", until=PAST)], DAY)
        self.assertEqual(len(findings), 2)
        self.assertIn(no_exception_message("E501", "scripts/*.py"), findings)
        self.assertIn(no_exception_message("B008", "web/*.py"), findings)

    def test_global_key_coverage(self) -> None:
        for key in ("ignore", "extend-ignore"):
            with self.subTest(key=key):
                self.assertEqual(cra.check_ruff_ignores({key: ["E501"]}, [entry()], DAY), [])
                self.assertEqual(
                    cra.check_ruff_ignores({key: ["E501"]}, [entry(until=PAST)], DAY),
                    [no_exception_message("E501", "pyproject.toml")],
                )

    def test_per_file_key_coverage(self) -> None:
        for key in ("per-file-ignores", "extend-per-file-ignores"):
            with self.subTest(key=key):
                lint = {key: {"scripts/*.py": ["E501", "F401"]}}
                self.assertEqual(cra.check_ruff_ignores(lint, [entry(path="scripts/*.py")], DAY), [])
                self.assertEqual(cra.check_ruff_ignores(lint, [entry()], DAY), [])
                findings = cra.check_ruff_ignores(lint, [entry(path="scripts/*.py", until=PAST)], DAY)
                self.assertEqual(len(findings), 2)
                findings = cra.check_ruff_ignores(lint, [entry(tool="mypy"), entry(kind="ci")], DAY)
                self.assertEqual(len(findings), 2)

    def test_extend_invalid_shapes_reported(self) -> None:
        cases = [
            ({"extend-ignore": 5}, ["tool.ruff.lint.extend-ignore must be a rule code or a list of rule codes"]),
            ({"extend-per-file-ignores": ["x"]}, ["tool.ruff.lint.extend-per-file-ignores must be a table"]),
            (
                {"extend-per-file-ignores": {"a.py": [1]}},
                ['tool.ruff.lint.extend-per-file-ignores["a.py"] must be a rule code or a list of rule codes'],
            ),
        ]
        for lint, expected in cases:
            with self.subTest(lint=lint):
                self.assertEqual(cra.check_ruff_ignores(lint, [], DAY), expected)

    def test_rows_unused_when_registration_not_required(self) -> None:
        self.assertFalse(cra.REQUIRE_REGISTERED_ROW)
        self.assertEqual(cra.check_ruff_ignores({"ignore": ["E501"]}, [entry()], DAY, None), [])
        self.assertEqual(cra.check_ruff_ignores({"ignore": ["E501"]}, [entry()], DAY, []), [])


# --- main: coverage matrix rows 1-11, 21, 27, 33 (both table levels) ------------


class CoverageMatrixTests(GateTestCase):
    def test_row_01_no_ruff_keys_empty_registry_passes(self) -> None:
        self.write_pyproject("[project]\nname = 'x'\n")
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "ruff-allowlist: OK (no unapproved ruff ignores)")

    def test_rows_02_to_05_lint_keys_uncovered_exit_1(self) -> None:
        sections = [
            ('[tool.ruff.lint]\nignore = ["E501"]\n', "E501", "pyproject.toml"),
            ('[tool.ruff.lint]\nextend-ignore = ["E501"]\n', "E501", "pyproject.toml"),
            ('[tool.ruff.lint.per-file-ignores]\n"scripts/*.py" = ["E501"]\n', "E501", "scripts/*.py"),
            ('[tool.ruff.lint.extend-per-file-ignores]\n"scripts/*.py" = ["E501"]\n', "E501", "scripts/*.py"),
        ]
        for text, code, pattern in sections:
            with self.subTest(section=text):
                self.write_pyproject(text)
                self.write_registry()
                result = self.run_gate()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(no_exception_message(code, pattern), result.stdout.strip().splitlines())

    def test_rows_06_to_09_top_level_keys_uncovered_exit_1(self) -> None:
        sections = [
            ('[tool.ruff]\nignore = ["E501"]\n', "E501", "pyproject.toml"),
            ('[tool.ruff]\nextend-ignore = ["E501"]\n', "E501", "pyproject.toml"),
            ('[tool.ruff.per-file-ignores]\n"scripts/*.py" = ["E501"]\n', "E501", "scripts/*.py"),
            ('[tool.ruff.extend-per-file-ignores]\n"scripts/*.py" = ["E501"]\n', "E501", "scripts/*.py"),
        ]
        for text, code, pattern in sections:
            with self.subTest(section=text):
                self.write_pyproject(text)
                self.write_registry()
                result = self.run_gate()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(no_exception_message(code, pattern), result.stdout.strip().splitlines())

    def test_row_10_top_level_keys_covered_passes(self) -> None:
        self.write_pyproject(
            '[tool.ruff]\nignore = ["E501"]\nextend-ignore = ["F401"]\n'
            '[tool.ruff.per-file-ignores]\n"scripts/*.py" = ["B008"]\n'
            '[tool.ruff.extend-per-file-ignores]\n"web/*.py" = ["BLE001"]\n'
        )
        self.write_registry([entry()])
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_row_11_same_code_both_levels_covered_once_passes(self) -> None:
        self.write_pyproject('[tool.ruff]\nignore = ["E501"]\n[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry()])
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_same_code_both_levels_uncovered_reports_one_finding(self) -> None:
        self.write_pyproject('[tool.ruff]\nignore = ["E501"]\n[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip().splitlines(), [no_exception_message("E501", "pyproject.toml")])

    def test_row_21_top_level_bad_shape_names_the_top_table(self) -> None:
        self.write_pyproject("[tool.ruff]\nignore = 5\n")
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tool.ruff.ignore must be a rule code or a list of rule codes", result.stdout.strip().splitlines())

    def test_top_level_per_file_bad_shape_names_the_top_table(self) -> None:
        self.write_pyproject('[tool.ruff]\nper-file-ignores = ["x"]\n')
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tool.ruff.per-file-ignores must be a table", result.stdout.strip().splitlines())

    def test_top_level_extend_per_file_bad_value_names_the_top_table(self) -> None:
        self.write_pyproject('[tool.ruff.extend-per-file-ignores]\n"a.py" = [1]\n')
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            'tool.ruff.extend-per-file-ignores["a.py"] must be a rule code or a list of rule codes',
            result.stdout.strip().splitlines(),
        )

    def test_row_27_expired_exception_for_top_level_ignore_exit_1(self) -> None:
        self.write_pyproject('[tool.ruff]\nignore = ["E501"]\n')
        self.write_registry([entry(until=PAST)])
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(no_exception_message("E501", "pyproject.toml"), result.stdout.strip().splitlines())

    def test_row_33_top_level_ignore_plus_empty_lint_ignore_exit_1(self) -> None:
        self.write_pyproject('[tool.ruff]\nignore = ["E501"]\n[tool.ruff.lint]\nignore = []\n')
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(no_exception_message("E501", "pyproject.toml"), result.stdout.strip().splitlines())

    def test_lint_level_covered_ignore_passes(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry()])
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_until_equals_today_is_still_covered(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry(until=TODAY)])
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


# --- main: unmanaged config walk, matrix rows 12-18, 26, 29, 32, 39 -------------


class UnmanagedConfigTests(GateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_pyproject("[tool.ruff.lint]\n")
        self.write_registry()

    def assert_unmanaged(self, path: Path, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(unmanaged_message(path), result.stdout.strip().splitlines())

    def test_row_12_root_ruff_toml(self) -> None:
        path = self.root / "ruff.toml"
        path.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        self.assert_unmanaged(path, self.run_gate())

    def test_row_13_root_dot_ruff_toml(self) -> None:
        path = self.root / ".ruff.toml"
        path.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        self.assert_unmanaged(path, self.run_gate())

    def test_row_14_nested_ruff_toml(self) -> None:
        pkg = self.root / "pkg"
        pkg.mkdir()
        path = pkg / "ruff.toml"
        path.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        self.assert_unmanaged(path, self.run_gate())

    def test_row_15_nested_dot_ruff_toml(self) -> None:
        pkg = self.root / "pkg"
        pkg.mkdir()
        path = pkg / ".ruff.toml"
        path.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        self.assert_unmanaged(path, self.run_gate())

    def test_row_16_nested_pyproject_with_tool_ruff(self) -> None:
        path = self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n', name="pkg/pyproject.toml")
        self.assert_unmanaged(path, self.run_gate())

    def test_row_17_nested_pyproject_without_tool_ruff_passes(self) -> None:
        self.write_pyproject("[project]\nname = 'x'\n", name="pkg/pyproject.toml")
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_row_18_ruff_toml_inside_skipped_dirs_passes(self) -> None:
        for skip in (".git", ".venv", "venv", "node_modules", ".ruff_cache", ".mypy_cache", ".pytest_cache", "__pycache__"):
            with self.subTest(skip=skip):
                directory = self.root / skip
                directory.mkdir(exist_ok=True)
                (directory / "ruff.toml").write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
                result = self.run_gate()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                (directory / "ruff.toml").unlink()
                directory.rmdir()

    def test_row_26_nested_invalid_pyproject_fails_closed(self) -> None:
        path = self.write_pyproject("[tool.ruff\n", name="pkg/pyproject.toml")
        self.assert_unmanaged(path, self.run_gate())

    def test_row_29_symlink_named_ruff_toml(self) -> None:
        target = self.root / "base.toml"
        target.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        for name in ("ruff.toml", ".ruff.toml"):
            with self.subTest(name=name):
                link = self.root / name
                os.symlink(target, link)
                self.assert_unmanaged(link, self.run_gate())
                link.unlink()

    def test_row_32_ruff_toml_in_venv2_is_not_skipped(self) -> None:
        directory = self.root / "venv2"
        directory.mkdir()
        path = directory / "ruff.toml"
        path.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        self.assert_unmanaged(path, self.run_gate())

    def test_row_39_broken_symlink_named_ruff_toml(self) -> None:
        link = self.root / "ruff.toml"
        os.symlink(self.root / "does-not-exist.toml", link)
        self.assert_unmanaged(link, self.run_gate())

    def test_directory_symlinks_are_not_followed(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "ruff.toml").write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        walk_root = self.root / "repo"
        walk_root.mkdir()
        (walk_root / "pyproject.toml").write_text("[tool.ruff.lint]\n", encoding="utf-8")
        (walk_root / "allowlist-exceptions.json").write_text(
            json.dumps({"exceptions": [], "registered_allowlists": []}), encoding="utf-8"
        )
        os.symlink(outside, walk_root / "linked")
        result = run_checker("--root", str(walk_root), "--today", TODAY)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_root_pyproject_itself_is_not_unmanaged(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry()])
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


# --- main: extend findings, matrix rows 19, 20, 38, 40 --------------------------


class ExtendTests(GateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_registry()

    def test_row_19_extend_string_is_a_finding(self) -> None:
        path = self.write_pyproject('[tool.ruff]\nextend = "base.toml"\n')
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(extend_message(path), result.stdout.strip().splitlines())

    def test_row_20_extend_empty_string_is_a_finding(self) -> None:
        path = self.write_pyproject('[tool.ruff]\nextend = ""\n')
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(extend_message(path), result.stdout.strip().splitlines())

    def test_row_38_extend_non_string_is_a_finding(self) -> None:
        for value in ("5", '["base.toml"]', "true"):
            with self.subTest(value=value):
                path = self.write_pyproject(f"[tool.ruff]\nextend = {value}\n")
                result = self.run_gate()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(extend_message(path), result.stdout.strip().splitlines())

    def test_row_40_pyproject_option_file_with_extend_is_a_finding(self) -> None:
        path = self.write_pyproject('[tool.ruff]\nextend = "base.toml"\n', name="custom.toml")
        result = run_checker("--pyproject", str(path), "--root", str(self.root), "--today", TODAY)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(extend_message(path), result.stdout.strip().splitlines())

    def test_lint_level_extend_key_is_not_the_extend_finding(self) -> None:
        # ruff itself rejects [tool.ruff.lint] extend; the gate only rejects
        # [tool.ruff] extend. A lint table key named extend is not read.
        self.write_pyproject('[tool.ruff.lint]\nextend = "base.toml"\n')
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


# --- main: usage errors, matrix rows 22-25, 30, 31, 37 --------------------------


class UsageErrorTests(GateTestCase):
    def test_row_22_tool_ruff_not_a_table_exits_2(self) -> None:
        self.write_pyproject('[tool]\nruff = "x"\n')
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("tool.ruff must be a table", result.stderr)

    def test_row_23_missing_root_pyproject_exits_2(self) -> None:
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("pyproject not found", result.stderr)

    def test_row_24_invalid_root_toml_exits_2_with_pinned_text(self) -> None:
        self.write_pyproject("[tool.ruff\n")
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("not valid TOML", result.stderr)

    def test_row_25_missing_registry_exits_2(self) -> None:
        self.write_pyproject("[tool.ruff.lint]\n")
        result = self.run_gate()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("registry not found", result.stderr)

    def test_row_30_bad_today_exits_2_via_parser_error(self) -> None:
        self.write_pyproject("[tool.ruff.lint]\n")
        self.write_registry()
        for bad in ("2026-02-30", "nope", ""):
            with self.subTest(bad=bad):
                result = run_checker("--root", str(self.root), "--today", bad)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_row_31_pyproject_option_without_root_passes(self) -> None:
        pyproject = self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n', name="custom.toml")
        registry = self.root / "custom.json"
        registry.write_text(json.dumps({"exceptions": [entry()], "registered_allowlists": []}), encoding="utf-8")
        result = run_checker("--pyproject", str(pyproject), "--registry", str(registry), "--today", TODAY)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("ruff-allowlist: OK", result.stdout)

    def test_row_37_lint_not_a_table_exits_2(self) -> None:
        self.write_pyproject('[tool.ruff]\nlint = "x"\n')
        self.write_registry()
        result = self.run_gate()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("tool.ruff.lint must be a table", result.stderr)

    def test_pyproject_option_walk_root_is_its_directory(self) -> None:
        directory = self.root / "cfg"
        directory.mkdir()
        pyproject = directory / "custom.toml"
        pyproject.write_text("[tool.ruff.lint]\n", encoding="utf-8")
        (directory / "allowlist-exceptions.json").write_text(
            json.dumps({"exceptions": [], "registered_allowlists": []}), encoding="utf-8"
        )
        stray = directory / "ruff.toml"
        stray.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        result = run_checker("--pyproject", str(pyproject), "--today", TODAY)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(unmanaged_message(stray), result.stdout.strip().splitlines())

    def test_explicit_root_overrides_the_pyproject_directory_for_the_walk(self) -> None:
        walk_root = self.root / "repo"
        walk_root.mkdir()
        (walk_root / "allowlist-exceptions.json").write_text(
            json.dumps({"exceptions": [], "registered_allowlists": []}), encoding="utf-8"
        )
        pyproject = self.write_pyproject("[tool.ruff.lint]\n", name="elsewhere/custom.toml")
        stray = self.root / "ruff.toml"
        stray.write_text('[lint]\nignore = ["E501"]\n', encoding="utf-8")
        result = run_checker("--root", str(walk_root), "--pyproject", str(pyproject), "--today", TODAY)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_default_today_expired_exception_fails(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry(until="2000-01-01")])
        result = run_checker("--root", str(self.root))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no unexpired allowlist exception", result.stdout)

    def test_default_today_covered_exception_passes(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry(until="2999-12-31")])
        result = run_checker("--root", str(self.root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


# --- REQUIRE_REGISTERED_ROW = True: packet rule, matrix rows 34-36, 41, 42 ------


class RegisteredRowTests(GateTestCase):
    def test_row_35_exception_without_row_fails(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry()])
        with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
            result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(no_row_message("E501", "pyproject.toml"), result.stdout.strip().splitlines())

    def test_row_36_exception_and_row_pass(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry()], [row()])
        with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
            result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_row_34_top_level_ignore_with_exception_but_no_row_fails(self) -> None:
        self.write_pyproject('[tool.ruff]\nignore = ["E501"]\n')
        self.write_registry([entry()])
        with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
            result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(no_row_message("E501", "pyproject.toml"), result.stdout.strip().splitlines())

    def test_row_41_wrong_id_path_or_symbol_fails(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        for bad_row in (row(id="other-id"), row(path="src/x.py"), row(symbol="E502")):
            with self.subTest(row=bad_row):
                self.write_registry([entry()], [bad_row])
                with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
                    result = self.run_gate()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(no_row_message("E501", "pyproject.toml"), result.stdout.strip().splitlines())

    def test_row_42_rows_none_fails_closed(self) -> None:
        with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
            findings = cra.check_ruff_ignores({"ignore": ["E501"]}, [entry()], DAY)
        self.assertEqual(findings, [no_row_message("E501", "pyproject.toml")])

    def test_rows_none_without_exception_reports_the_exception_finding(self) -> None:
        with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
            findings = cra.check_ruff_ignores({"ignore": ["E501"]}, [], DAY)
        self.assertEqual(findings, [no_exception_message("E501", "pyproject.toml")])

    def test_missing_registered_allowlists_key_fails_closed(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        (self.root / "allowlist-exceptions.json").write_text(
            json.dumps({"exceptions": [entry()]}), encoding="utf-8"
        )
        with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
            result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(no_row_message("E501", "pyproject.toml"), result.stdout.strip().splitlines())


class PacketRulePortTests(unittest.TestCase):
    """Packet direct-call expectations, ported to the (lint, entries, today, rows) order."""

    def check(self, lint: dict, entries: list[dict], rows: list[dict] | None) -> list[str]:
        with mock.patch.object(cra, "REQUIRE_REGISTERED_ROW", True):
            return cra.check_ruff_ignores(lint, entries, DAY, rows)

    def test_empty_ignores_with_empty_registry_pass(self) -> None:
        lint = {"select": ["E", "F"], "ignore": [], "per-file-ignores": {}}
        self.assertEqual(self.check(lint, [], []), [])

    def test_no_lint_keys_at_all_pass(self) -> None:
        self.assertEqual(self.check({}, [], []), [])

    def test_global_ignore_without_exception_fails(self) -> None:
        findings = self.check({"ignore": ["E501"]}, [], [])
        self.assertEqual(findings, [no_exception_message("E501", "pyproject.toml")])

    def test_global_ignore_with_exception_but_no_row_fails(self) -> None:
        findings = self.check({"ignore": ["E501"]}, [entry()], [])
        self.assertEqual(findings, [no_row_message("E501", "pyproject.toml")])

    def test_global_ignore_with_exception_and_row_passes(self) -> None:
        self.assertEqual(self.check({"ignore": ["E501"]}, [entry()], [row()]), [])

    def test_expired_exception_fails_even_with_row(self) -> None:
        findings = self.check({"ignore": ["E501"]}, [entry(until=PAST)], [row()])
        self.assertEqual(findings, [no_exception_message("E501", "pyproject.toml")])

    def test_bad_approver_fails(self) -> None:
        findings = self.check({"ignore": ["E501"]}, [entry(**{"approved-by": "someone"})], [row()])
        self.assertEqual(findings, [no_exception_message("E501", "pyproject.toml")])

    def test_wrong_tool_or_kind_fails(self) -> None:
        for overrides in ({"tool": "mypy"}, {"kind": "test"}):
            with self.subTest(overrides=overrides):
                findings = self.check({"ignore": ["E501"]}, [entry(**overrides)], [row()])
                self.assertEqual(findings, [no_exception_message("E501", "pyproject.toml")])

    def test_extend_ignore_counts_like_ignore(self) -> None:
        findings = self.check({"extend-ignore": ["B008"]}, [], [])
        self.assertEqual(findings, [no_exception_message("B008", "pyproject.toml")])

    def test_extend_ignore_passes_with_exception_and_row(self) -> None:
        self.assertEqual(self.check({"extend-ignore": ["B008"]}, [entry()], [row(symbol="B008")]), [])

    def test_per_file_pattern_matches_exact_path_exception(self) -> None:
        lint = {"per-file-ignores": {"tests/*.py": ["E501"]}}
        self.assertEqual(self.check(lint, [entry(path="tests/*.py")], [row()]), [])

    def test_pyproject_exception_covers_per_file_patterns(self) -> None:
        lint = {"per-file-ignores": {"tests/*.py": ["E501"]}}
        self.assertEqual(self.check(lint, [entry()], [row()]), [])

    def test_unrelated_path_exception_does_not_cover_per_file_pattern(self) -> None:
        lint = {"per-file-ignores": {"tests/*.py": ["E501"]}}
        findings = self.check(lint, [entry(path="src/*.py")], [row()])
        self.assertEqual(findings, [no_exception_message("E501", "tests/*.py")])

    def test_extend_per_file_ignores_counts_like_per_file_ignores(self) -> None:
        lint = {"extend-per-file-ignores": {"tests/*.py": ["E501"]}}
        findings = self.check(lint, [], [])
        self.assertEqual(findings, [no_exception_message("E501", "tests/*.py")])

    def test_single_code_string_is_accepted(self) -> None:
        self.assertEqual(self.check({"ignore": "E501"}, [entry()], [row()]), [])

    def test_bad_ignore_value_reports_shape_finding(self) -> None:
        findings = self.check({"ignore": [123]}, [], [])
        self.assertEqual(findings, ["tool.ruff.lint.ignore must be a rule code or a list of rule codes"])

    def test_bad_per_file_table_reports_shape_finding(self) -> None:
        findings = self.check({"per-file-ignores": ["E501"]}, [], [])
        self.assertEqual(findings, ["tool.ruff.lint.per-file-ignores must be a table"])

    def test_non_dict_row_does_not_cover(self) -> None:
        findings = self.check({"ignore": ["E501"]}, [entry()], ["not-a-dict"])
        self.assertEqual(findings, [no_row_message("E501", "pyproject.toml")])


# --- entry point ----------------------------------------------------------------


class EntryPointTests(GateTestCase):
    def test_main_guard_exits_with_main_return_code(self) -> None:
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry()
        out, err = io.StringIO(), io.StringIO()
        argv = [str(SCRIPT), "--root", str(self.root), "--today", TODAY]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                runpy.run_path(str(REPO_ROOT / SCRIPT), run_name="__main__")
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn(no_exception_message("E501", "pyproject.toml"), out.getvalue())

    def test_cli_subprocess_smoke(self) -> None:
        # Relative script path from the repo root keeps the mutator symlink
        # overlay in play; the fixture root stays in a temp directory.
        self.write_pyproject('[tool.ruff.lint]\nignore = ["E501"]\n')
        self.write_registry([entry()])
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root), "--today", TODAY],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "ruff-allowlist: OK (no unapproved ruff ignores)")
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
