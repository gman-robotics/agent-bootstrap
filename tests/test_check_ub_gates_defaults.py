"""Tests for scripts/check_ub_gates_defaults.py (GMA-770).

Exit codes and exact finding messages are pinned so mutator survivors die.
Case fixtures live in tests/fixtures/ub_gates_defaults/<case>/; the
origin_main case is the frozen pre-fix baseline (origin/main e7b29872) and
must report exactly M1, M2, and I1-I4.

The main helper calls main(argv) in-process so coverage.py and the mutator
symlink overlay see the executed code; .resolve() on the script path would
bypass the mutated copy. Subprocess smokes keep the CLI entry point honest,
using relative script paths for the same overlay reason. Same pattern as
tests/test_check_allowlist_exceptions.py.
"""
from __future__ import annotations

import contextlib
import io
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Put this checkout first so `scripts` (a namespace package) resolves here, not
# to another checkout on PYTHONPATH. The mutator relies on this. Same pattern
# as tests/test_check_allowlist_exceptions.py.
REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import check_ub_gates_defaults as cug  # noqa: E402

SCRIPT = Path("scripts/check_ub_gates_defaults.py")
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "ub_gates_defaults"
NO_FAILFAST = "mutator command uses unittest discover without -f/--failfast"
OK_PREFIX = "ub-gates defaults: OK"


def run_checker(*args: str) -> subprocess.CompletedProcess:
    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cug.main(list(args))
    except SystemExit as exc:
        code = int(exc.code)
    return subprocess.CompletedProcess(list(args), code, out.getvalue(), err.getvalue())


def run_fixture(name: str) -> subprocess.CompletedProcess:
    return run_checker("--root", str(FIXTURES / name))


def write_case(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


GOOD_LOCK = {"scripts/ub-tools.lock": "rust_image=rust:1.90\ngo_image=golang:1.26\n"}


def run_case(files: dict[str, str]) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        write_case(root, {**GOOD_LOCK, **files})
        return run_checker("--root", str(root))


def workflow_case(value_line: str) -> subprocess.CompletedProcess:
    workflow = (
        "name: Test\n"
        "on: [push]\n"
        "jobs:\n"
        "  ub-gates:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - uses: ./.github/actions/ub-gates\n"
        "        with:\n"
        f"          {value_line}\n"
    )
    return run_case({".github/workflows/test.yml": workflow})


class MutatorWorkflowTests(unittest.TestCase):
    def test_discover_without_failfast_is_a_finding_with_exact_line(self) -> None:
        result = run_fixture("workflow_no_failfast")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:10: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_discover_with_dash_f_passes(self) -> None:
        result = run_fixture("workflow_failfast")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")
        self.assertEqual(result.stderr, "")

    def test_discover_with_failfast_long_flag_passes(self) -> None:
        result = workflow_case("mutator-test-command: python -m unittest discover --failfast -s tests")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_discover_with_short_option_group_fv_passes(self) -> None:
        result = workflow_case("mutator-test-command: python -m unittest discover -fv -s tests")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_cargo_test_command_passes(self) -> None:
        result = run_fixture("workflow_cargo")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_go_test_command_passes(self) -> None:
        result = workflow_case("mutator-test-command: go test ./...")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_empty_mutator_command_passes_with_zero_count(self) -> None:
        result = run_fixture("workflow_empty")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_block_scalar_stops_at_a_same_indent_key(self) -> None:
        workflow = (
            "jobs:\n"
            "  x:\n"
            "    steps:\n"
            "      - uses: ./.github/actions/ub-gates\n"
            "        with:\n"
            "          mutator-test-command: >\n"
            "            python -m unittest discover -f\n"
            "          UB_GATES_MUTATOR_TEST_CMD: python -m unittest discover -s tests\n"
        )
        result = run_case({".github/workflows/test.yml": workflow})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:8: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_single_quote_value_keeps_its_content(self) -> None:
        result = workflow_case(
            "mutator-test-command: 'python -m unittest discover -s tests'"
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:9: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_folded_block_scalar_without_failfast_is_a_finding(self) -> None:
        result = run_fixture("workflow_folded")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:10: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_literal_block_scalar_with_failfast_passes(self) -> None:
        result = run_fixture("workflow_literal_block")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_plain_unit_test_run_step_is_not_a_mutator_command(self) -> None:
        result = run_fixture("workflow_plain_run")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_coverage_command_is_not_a_mutator_command(self) -> None:
        result = run_fixture("workflow_coverage")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_yaml_expression_env_value_is_not_a_command(self) -> None:
        result = run_fixture("workflow_env_expression")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_yaml_env_literal_without_failfast_is_a_finding(self) -> None:
        result = run_fixture("yaml_env_bad")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:10: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_commented_yaml_command_is_skipped(self) -> None:
        result = run_fixture("comment_lines")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_inline_yaml_comment_after_value_is_stripped(self) -> None:
        result = workflow_case(
            "mutator-test-command: python -m unittest discover -f -s tests  # failfast keeps the budget"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_empty_quoted_yaml_value_is_not_a_command(self) -> None:
        result = workflow_case('mutator-test-command: ""')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_mismatched_quote_characters_keep_the_value(self) -> None:
        result = workflow_case('mutator-test-command: ""python -m unittest discover -s tests')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:9: "
                f'{NO_FAILFAST}: ""python -m unittest discover -s tests'
            ],
        )

    def test_single_quote_character_value_is_kept(self) -> None:
        result = workflow_case("mutator-test-command: '")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_block_scalar_stops_only_at_the_key_indent(self) -> None:
        workflow = (
            "jobs:\n"
            "  x:\n"
            "    steps:\n"
            "      - uses: ./.github/actions/ub-gates\n"
            "        with:\n"
            "          mutator-test-command: >\n"
            "            python -m unittest\n"
            "                discover -s tests\n"
            "          next-key: kept-out\n"
        )
        result = run_case({".github/workflows/test.yml": workflow})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:6: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_block_scalar_child_at_the_key_indent_ends_the_block(self) -> None:
        workflow = (
            "jobs:\n"
            "  x:\n"
            "    steps:\n"
            "      - uses: ./.github/actions/ub-gates\n"
            "        with:\n"
            "          mutator-test-command: |\n"
            "          python -m unittest discover -s tests\n"
        )
        result = run_case({".github/workflows/test.yml": workflow})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_yaml_file_outside_github_workflows_and_actions_is_not_scanned(self) -> None:
        result = run_case(
            {"config/settings.yml": "mutator-test-command: python -m unittest discover -s tests\n"}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_action_input_default_value_is_a_mutator_command(self) -> None:
        result = run_case(
            {
                ".github/actions/ub-gates/action.yml": (
                    "inputs:\n"
                    "  mutator-test-command:\n"
                    "    description: Optional mutator command.\n"
                    "    required: false\n"
                    '    default: "python -m unittest discover -s tests"\n'
                )
            }
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/actions/ub-gates/action.yml:2: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )


class MutatorPythonTests(unittest.TestCase):
    def test_mutator_name_assignment_without_failfast_is_a_finding(self) -> None:
        result = run_fixture("python_bad")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [f"tests/check_defaults.py:1: {NO_FAILFAST}: python -m unittest discover -s tests"],
        )

    def test_dict_entry_with_failfast_passes(self) -> None:
        result = run_fixture("python_dict_good")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_unittest_without_discover_passes_known_limit(self) -> None:
        result = run_fixture("python_no_discover")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_dash_f_inside_pattern_does_not_count(self) -> None:
        result = run_fixture("python_f_in_pattern")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "tests/check_defaults.py:1: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests -p 'test_-f*.py'"
            ],
        )

    def test_python3_coverage_run_discover_is_checked(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "python3 -m coverage run -m unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/check_defaults.py:1: " + NO_FAILFAST, result.stdout)

    def test_python_comment_line_is_skipped(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": '# MUTATOR_CMD = "python -m unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_discover_before_unittest_is_not_a_discover_command(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "python -m discover unittest -s tests"\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_unbalanced_quotes_segment_is_skipped(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": "MUTATOR_CMD = \"python -m unittest discover -s 'tests\"\n"}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_double_dash_token_with_f_is_not_failfast(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "python -m unittest discover --xf -s tests"\n'}
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/check_defaults.py:1: " + NO_FAILFAST, result.stdout)

    def test_short_option_group_vf_counts_as_failfast(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "python -m unittest discover -vf -s tests"\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_whitespace_only_command_is_not_a_python_command(self) -> None:
        result = run_case({"tests/check_defaults.py": 'MUTATOR_CMD = " "\n'})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_echo_then_unittest_tokens_is_not_a_python_command(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "echo unittest discover"\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_single_token_coverage_start_is_a_python_command(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "coverage unittest discover"\n'}
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/check_defaults.py:1: " + NO_FAILFAST, result.stdout)

    def test_python_start_with_non_python_second_token_is_checked(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "python echo unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/check_defaults.py:1: " + NO_FAILFAST, result.stdout)

    def test_non_python_start_with_python_second_token_is_not_checked(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "echo python -m unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_duplicate_unittest_tokens_with_later_discover_are_checked(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'MUTATOR_CMD = "python -m unittest unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/check_defaults.py:1: " + NO_FAILFAST, result.stdout)

    def test_first_unittest_without_discover_and_later_pair_is_checked(self) -> None:
        result = run_case(
            {
                "tests/check_defaults.py": (
                    'MUTATOR_CMD = "python -m unittest tests.test_x unittest discover -s tests"\n'
                )
            }
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/check_defaults.py:1: " + NO_FAILFAST, result.stdout)


class MutatorShellTests(unittest.TestCase):
    def test_shell_export_without_failfast_is_a_finding(self) -> None:
        result = run_fixture("shell_export_bad")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [f"scripts/run_gates.sh:2: {NO_FAILFAST}: python -m unittest discover -s tests"],
        )

    def test_shell_passthrough_default_expansion_passes(self) -> None:
        result = run_fixture("shell_passthrough")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_second_shell_segment_without_failfast_is_a_finding(self) -> None:
        result = run_fixture("shell_segments")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "scripts/run_gates.sh:2: "
                f"{NO_FAILFAST}: echo start && python -m unittest discover -s tests"
            ],
        )

    def test_quoted_test_command_flag_without_failfast_is_a_finding(self) -> None:
        result = run_fixture("test_command_flag")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [f"scripts/run_gates.sh:2: {NO_FAILFAST}: python -m unittest discover -s tests"],
        )

    def test_shell_comment_line_is_skipped(self) -> None:
        result = run_fixture("comment_lines")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_quoted_test_command_flag_with_failfast_passes(self) -> None:
        result = run_case(
            {"scripts/run_gates.sh": 'mutator --test-command "python -m unittest discover -f -s tests" lib/x.py\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (1 mutator commands, 1 image defaults)")

    def test_variable_test_command_flag_is_ignored(self) -> None:
        result = run_case(
            {"scripts/run_gates.sh": 'mutator --test-command "${UB_GATES_MUTATOR_TEST_CMD}" lib/x.py\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")


class MutatorMarkdownTests(unittest.TestCase):
    def test_playbook_prose_outside_fence_passes(self) -> None:
        result = run_fixture("markdown_prose")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_playbook_fenced_command_without_failfast_is_a_finding(self) -> None:
        result = run_fixture("markdown_fenced")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "docs/shared/defbits-greenfield-bootstrap-playbook.md:8: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_tilde_fence_command_without_failfast_is_a_finding(self) -> None:
        playbook = (
            "# Starter kit\n"
            "\n"
            "~~~yaml\n"
            "- uses: ./.github/actions/ub-gates\n"
            "  with:\n"
            "    mutator-test-command: python -m unittest discover -s tests\n"
            "~~~\n"
        )
        result = run_case({"docs/shared/defbits-greenfield-bootstrap-playbook.md": playbook})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "docs/shared/defbits-greenfield-bootstrap-playbook.md:6: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_mismatched_fence_marker_does_not_close_the_fence(self) -> None:
        playbook = (
            "```yaml\n"
            "~~~\n"
            "mutator-test-command: python -m unittest discover -s tests\n"
            "```\n"
        )
        result = run_case({"docs/shared/defbits-greenfield-bootstrap-playbook.md": playbook})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "docs/shared/defbits-greenfield-bootstrap-playbook.md:3: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )


class FenceLineTests(unittest.TestCase):
    """Direct checks of fenced_lines: exact triple markers, char matching."""

    BAD = "mutator-test-command: python -m unittest discover -s tests"

    def test_backtick_fence_keeps_inside_lines_only(self) -> None:
        lines = ["prose", "```yaml", self.BAD, "```", "more prose"]
        self.assertEqual(cug.fenced_lines(lines), ["", "", self.BAD, "", ""])

    def test_tilde_fence_keeps_inside_lines_only(self) -> None:
        lines = ["~~~yaml", self.BAD, "~~~"]
        self.assertEqual(cug.fenced_lines(lines), ["", self.BAD, ""])

    def test_four_backtick_marker_is_not_a_fence(self) -> None:
        lines = ["````", self.BAD, "````"]
        self.assertEqual(cug.fenced_lines(lines), ["", "", ""])

    def test_four_tilde_marker_is_not_a_fence(self) -> None:
        lines = ["~~~~", self.BAD, "~~~~"]
        self.assertEqual(cug.fenced_lines(lines), ["", "", ""])

    def test_indented_fence_ignores_leading_spaces(self) -> None:
        lines = ["  ```yaml", self.BAD, "```", "prose"]
        self.assertEqual(cug.fenced_lines(lines), ["", self.BAD, "", ""])

    def test_mismatched_marker_stays_inside_the_fence(self) -> None:
        lines = ["```yaml", "~~~", self.BAD, "```"]
        self.assertEqual(cug.fenced_lines(lines), ["", "~~~", self.BAD, ""])


class ImageRuleTests(unittest.TestCase):
    def test_lock_rust_1_90_passes(self) -> None:
        result = run_fixture("lock_good")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_lock_rust_1_83_is_a_finding_with_exact_line(self) -> None:
        result = run_fixture("lock_bad")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            ["scripts/ub-tools.lock:1: rust image default is rust:1.83; expected rust:1.90"],
        )

    def test_lock_without_rust_image_key_exits_2(self) -> None:
        result = run_fixture("lock_missing_key")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr.strip(), "scripts/ub-tools.lock: missing rust_image")
        self.assertEqual(result.stdout, "")

    def test_missing_lock_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_checker("--root", tmp)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr.strip(), "scripts/ub-tools.lock: missing rust_image")
        self.assertEqual(result.stdout, "")

    def test_every_lock_file_is_checked(self) -> None:
        result = run_fixture("lock_nested")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            ["vendor/ub-tools.lock:1: rust image default is rust:1.83; expected rust:1.90"],
        )

    def test_launcher_default_text_is_a_finding(self) -> None:
        result = run_fixture("launcher_bad")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            ["scripts/ub_gates_container.sh:2: rust image default is rust:1.83; expected rust:1.90"],
        )

    def test_doc_default_text_is_a_finding_and_golang_is_not(self) -> None:
        result = run_fixture("doc_default_bad")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(
            lines,
            ["docs/shared/ub-mode-practice.md:3: rust image default is rust:1.83; expected rust:1.90"],
        )
        self.assertNotIn("golang", result.stdout)

    def test_workflow_image_assignment_is_a_finding(self) -> None:
        result = run_fixture("workflow_image_override")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [".github/workflows/test.yml:10: rust image default is rust:1.88; expected rust:1.90"],
        )

    def test_shell_image_assignment_is_a_finding(self) -> None:
        result = run_fixture("image_assignment_bad")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            ["scripts/run_gates.sh:2: rust image default is rust:1.88; expected rust:1.90"],
        )

    def test_variable_image_reference_passes(self) -> None:
        result = run_fixture("image_variable")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_rustc_version_comment_passes(self) -> None:
        result = run_fixture("workflow_rustc_comment")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_playbook_rustc_prose_passes(self) -> None:
        result = run_fixture("playbook_rustc")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_playbook_image_pin_line_is_checked(self) -> None:
        result = run_fixture("playbook_image")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "docs/shared/defbits-greenfield-bootstrap-playbook.md:3: "
                "rust image default is rust:1.83; expected rust:1.90"
            ],
        )

    def test_playbook_correct_image_pin_passes(self) -> None:
        result = run_case(
            {
                "docs/shared/defbits-greenfield-bootstrap-playbook.md": (
                    "The copied `scripts/ub-tools.lock` pins `rust_image=rust:1.90`.\n"
                )
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_empty_lock_image_value_exits_2(self) -> None:
        result = run_case({"scripts/ub-tools.lock": "rust_image=\ngo_image=golang:1.26\n"})
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr.strip(), "scripts/ub-tools.lock: missing rust_image")

    def test_non_rust_lock_image_value_is_a_finding(self) -> None:
        result = run_case({"scripts/ub-tools.lock": "rust_image=ubuntu:24.04\ngo_image=golang:1.26\n"})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            "scripts/ub-tools.lock:1: rust image default is ubuntu:24.04; expected rust:1.90",
        )

    def test_launcher_rust_token_without_context_word_passes(self) -> None:
        result = run_case(
            {"scripts/ub_gates_container.sh": "#!/usr/bin/env bash\necho rust:1.83\n"}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_comment_continuation_inherits_previous_comment_context(self) -> None:
        result = run_case(
            {
                "scripts/ub_gates_container.sh": (
                    "#!/usr/bin/env bash\n"
                    "# The image comes from scripts/ub-tools.lock: rust_image\n"
                    "# (rust:1.83) or go_image (golang:1.26).\n"
                )
            }
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            ["scripts/ub_gates_container.sh:3: rust image default is rust:1.83; expected rust:1.90"],
        )

    def test_comment_after_blank_line_does_not_inherit_context(self) -> None:
        result = run_case(
            {
                "scripts/ub_gates_container.sh": (
                    "# The default is rust_image from the lock.\n"
                    "\n"
                    "# Historical note: rust:1.83 was tried once.\n"
                )
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_code_line_after_context_comment_does_not_inherit(self) -> None:
        result = run_case(
            {
                "scripts/ub_gates_container.sh": (
                    "# The default is rust_image from the lock.\n"
                    "echo rust:1.83\n"
                )
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_doc_rust_token_without_context_word_passes(self) -> None:
        result = run_case(
            {"docs/shared/ub-mode-practice.md": "Historical note: the team once tried rust:1.83 locally.\n"}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_test_file_image_assignment_is_not_scanned(self) -> None:
        result = run_case(
            {"tests/check_defaults.py": 'ENV = {"UB_GATES_IMAGE": "rust:1.88"}\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")


class ScopeTests(unittest.TestCase):
    def test_excluded_directories_are_not_scanned(self) -> None:
        result = run_fixture("excluded_dirs")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_cursor_directory_is_not_scanned(self) -> None:
        result = run_case(
            {
                ".cursor/skills/verify-hub/bin/verify-hub-ci": (
                    "#!/usr/bin/env bash\npython3 -m unittest discover -s tests\n"
                )
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_check_script_itself_is_not_scanned(self) -> None:
        result = run_case(
            {
                "scripts/check_ub_gates_defaults.py": (
                    'MUTATOR_CMD = "python -m unittest discover -s tests"\n'
                )
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_tests_subdirectory_python_is_scanned(self) -> None:
        result = run_case(
            {"tests/unit/check_defaults.py": 'MUTATOR_CMD = "python -m unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("tests/unit/check_defaults.py:1: " + NO_FAILFAST, result.stdout)

    def test_python_file_outside_tests_and_scripts_is_not_mutator_scope(self) -> None:
        result = run_case(
            {"lib/check_defaults.py": 'MUTATOR_CMD = "python -m unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_tests_text_file_is_not_mutator_scope(self) -> None:
        result = run_case(
            {"tests/notes.txt": 'UB_GATES_MUTATOR_TEST_CMD="python -m unittest discover -s tests"\n'}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_launcher_copy_at_another_path_is_assignment_only(self) -> None:
        result = run_case(
            {
                "scripts/nested/ub_gates_container.sh": (
                    "#!/usr/bin/env bash\n"
                    "# The default rust_image is rust:1.83.\n"
                    'UB_GATES_MUTATOR_TEST_CMD="python -m unittest discover -s tests"\n'
                )
            }
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_practice_doc_copy_at_another_path_is_assignment_only(self) -> None:
        result = run_case(
            {"docs/other/ub-mode-practice.md": "The default rust_image is rust:1.83.\n"}
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_unreadable_scanned_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            lock = root / "scripts" / "ub-tools.lock"
            lock.unlink()
            lock.mkdir()
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("cannot read scripts/ub-tools.lock:", result.stderr)

    def test_non_utf8_scanned_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            (root / "scripts" / "ub-tools.lock").write_bytes(b"\xff\xfe\x00")
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("cannot read scripts/ub-tools.lock:", result.stderr)

    def test_unreadable_assignment_scanned_file_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            notes = root / "notes.txt"
            notes.write_text("x\n", encoding="utf-8")
            notes.unlink()
            notes.mkdir()
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("cannot read notes.txt:", result.stderr)

    def test_non_utf8_assignment_scanned_file_still_reports_assignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            (root / "notes.txt").write_bytes(b"\xffUB_GATES_IMAGE=rust:1.88\n")
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            "notes.txt:1: rust image default is rust:1.88; expected rust:1.90",
        )

    def test_binary_asset_is_scanned_leniently_and_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            asset = root / "assets" / "logo.png"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(b"\x89PNG\xff\xfe\x00")
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_git_worktree_listing_is_used(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("git not available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            workflow = (
                "jobs:\n  x:\n    steps:\n      - uses: ./.github/actions/ub-gates\n"
                "        with:\n          mutator-test-command: python -m unittest discover -s tests\n"
            )
            write_case(root, {".github/workflows/test.yml": workflow})
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "scripts/ub-tools.lock"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "base"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            (root / ".github" / "workflows" / "test.yml").unlink()
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_git_failure_falls_back_to_directory_walk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            write_case(
                root,
                {".github/workflows/test.yml": "jobs:\n  x:\n    steps:\n      - run: echo hi\n"},
            )
            (root / ".git").mkdir()
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_git_success_listing_beats_the_directory_walk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            workflow = (
                "jobs:\n  x:\n    steps:\n      - uses: ./.github/actions/ub-gates\n"
                "        with:\n          mutator-test-command: python -m unittest discover -s tests\n"
            )
            write_case(root, {".github/workflows/test.yml": workflow})
            (root / ".git").mkdir()
            success = subprocess.CompletedProcess(["git"], 0, "scripts/ub-tools.lock\n", "")
            with mock.patch.object(cug.subprocess, "run", return_value=success):
                result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_git_nonzero_returncode_falls_back_to_directory_walk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            workflow = (
                "jobs:\n  x:\n    steps:\n      - uses: ./.github/actions/ub-gates\n"
                "        with:\n          mutator-test-command: python -m unittest discover -s tests\n"
            )
            write_case(root, {".github/workflows/test.yml": workflow})
            (root / ".git").mkdir()
            failed = subprocess.CompletedProcess(["git"], 128, "", "fatal: not a git repository\n")
            with mock.patch.object(cug.subprocess, "run", return_value=failed):
                result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                ".github/workflows/test.yml:6: "
                f"{NO_FAILFAST}: python -m unittest discover -s tests"
            ],
        )

    def test_git_binary_missing_falls_back_to_directory_walk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            (root / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n", encoding="utf-8")
            with mock.patch.object(cug.subprocess, "run", side_effect=FileNotFoundError("git")):
                result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")


class WalkableDirTests(unittest.TestCase):
    """Direct unit checks for the directory-walk filter (line 89-90 logic)."""

    def test_github_directory_is_walkable(self) -> None:
        self.assertTrue(cug._walkable_dir(".github"))

    def test_hidden_directory_is_not_walkable(self) -> None:
        self.assertFalse(cug._walkable_dir(".cache"))
        self.assertFalse(cug._walkable_dir("vendor/.cache"))

    def test_excluded_directory_is_not_walkable(self) -> None:
        self.assertFalse(cug._walkable_dir("skills"))
        self.assertFalse(cug._walkable_dir("memory-bank"))

    def test_github_name_under_an_excluded_prefix_is_not_walkable(self) -> None:
        self.assertFalse(cug._walkable_dir("skills/.github"))
        self.assertFalse(cug._walkable_dir(".grok/.github"))

    def test_hidden_directory_under_github_is_not_walkable(self) -> None:
        self.assertFalse(cug._walkable_dir(".github/.hidden"))

    def test_plain_directory_is_walkable(self) -> None:
        self.assertTrue(cug._walkable_dir("scripts"))
        self.assertTrue(cug._walkable_dir("tests/unit"))

    def test_hidden_directory_with_a_suffix_is_not_a_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_case(root, dict(GOOD_LOCK))
            (root / ".cache.d").mkdir()
            result = run_checker("--root", str(root))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), f"{OK_PREFIX} (0 mutator commands, 1 image defaults)")

    def test_github_directory_is_walked(self) -> None:
        workflow = (
            "jobs:\n  x:\n    steps:\n      - uses: ./.github/actions/ub-gates\n"
            "        with:\n          mutator-test-command: python -m unittest discover -s tests\n"
        )
        result = run_case({".github/workflows/test.yml": workflow})
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(".github/workflows/test.yml:6: " + NO_FAILFAST, result.stdout)


class YamlScopeTests(unittest.TestCase):
    """Direct checks of is_yaml_file: only workflow files and action files."""

    def test_workflow_yaml_files_are_in_scope(self) -> None:
        self.assertTrue(cug.is_yaml_file(".github/workflows/test.yml"))
        self.assertTrue(cug.is_yaml_file(".github/workflows/test.yaml"))

    def test_nested_workflow_yaml_is_not_in_scope(self) -> None:
        self.assertFalse(cug.is_yaml_file(".github/workflows/nested/test.yml"))

    def test_action_yaml_files_are_in_scope(self) -> None:
        self.assertTrue(cug.is_yaml_file(".github/actions/ub-gates/action.yml"))
        self.assertTrue(cug.is_yaml_file(".github/actions/ub-gates/action.yaml"))

    def test_non_action_yaml_under_actions_is_not_in_scope(self) -> None:
        self.assertFalse(cug.is_yaml_file(".github/actions/ub-gates/config.yml"))

    def test_yaml_outside_github_is_not_in_scope(self) -> None:
        self.assertFalse(cug.is_yaml_file("config/settings.yml"))
        self.assertFalse(cug.is_yaml_file("settings.yaml"))
        self.assertFalse(cug.is_yaml_file(".github/other/test.yml"))

    def test_non_yaml_file_is_not_in_scope(self) -> None:
        self.assertFalse(cug.is_yaml_file(".github/workflows/test.py"))


class UsageTests(unittest.TestCase):
    def test_missing_root_directory_exits_2(self) -> None:
        missing = FIXTURES / "no_such_root"
        result = run_checker("--root", str(missing))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr.strip(), f"root is not a directory: {missing}")
        self.assertEqual(result.stdout, "")

    def test_default_root_is_the_script_parent(self) -> None:
        result = run_checker()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith(OK_PREFIX), result.stdout)


class OriginMainBaselineTests(unittest.TestCase):
    """Case 31: the frozen origin/main e7b29872 files fail before the fix."""

    def test_origin_main_fixture_reports_exactly_m1_m2_i1_i4(self) -> None:
        result = run_fixture("origin_main")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        expected = [
            ".github/workflows/test.yml:85: "
            f"{NO_FAILFAST}: python -m unittest discover -s tests",
            "docs/shared/ub-mode-practice.md:80: "
            "rust image default is rust:1.83; expected rust:1.90",
            "scripts/ub-tools.lock:9: rust image default is rust:1.83; expected rust:1.90",
            "scripts/ub_gates_container.sh:7: rust image default is rust:1.83; expected rust:1.90",
            "scripts/ub_gates_container.sh:24: rust image default is rust:1.83; expected rust:1.90",
            "tests/test_ub_gate_pairs.py:27: "
            f"{NO_FAILFAST}: python -m unittest discover -s tests -p 'check_*.py'",
        ]
        self.assertEqual(result.stdout.strip().splitlines(), expected)


class CommittedRepoTests(unittest.TestCase):
    def test_repo_at_head_passes_in_process(self) -> None:
        result = run_checker("--root", str(REPO_ROOT))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith(OK_PREFIX), result.stdout)
        self.assertEqual(result.stderr, "")


class EntryPointTests(unittest.TestCase):
    def test_main_guard_exits_with_main_return_code(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        argv = [str(SCRIPT), "--root", str(FIXTURES / "lock_bad")]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                runpy.run_path(str(REPO_ROOT / SCRIPT), run_name="__main__")
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("rust image default is rust:1.83; expected rust:1.90", out.getvalue())


class SubprocessSmokeTests(unittest.TestCase):
    """Real CLI runs pin the entry point; relative script paths keep the
    mutator symlink overlay in play (an absolute .resolve() path bypasses it)."""

    def test_cli_passes_on_the_repo(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(REPO_ROOT)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith(OK_PREFIX), result.stdout)
        self.assertEqual(result.stderr, "")

    def test_cli_reports_the_origin_main_fixture(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(FIXTURES / "origin_main")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            ".github/workflows/test.yml:85: " + NO_FAILFAST,
            result.stdout,
        )
        self.assertIn(
            "scripts/ub-tools.lock:9: rust image default is rust:1.83; expected rust:1.90",
            result.stdout,
        )

    def test_cli_missing_root_exits_2(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(FIXTURES / "no_such_root")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("root is not a directory:", result.stderr)


if __name__ == "__main__":
    unittest.main()
