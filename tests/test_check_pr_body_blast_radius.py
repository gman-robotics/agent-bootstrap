"""Tests for scripts/check_pr_body_blast_radius.py."""

from __future__ import annotations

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

import scripts.check_pr_body_blast_radius as module
from scripts.check_pr_body_blast_radius import EMPTY, MISSING, check_body, main

REPO_ROOT = Path(__file__).resolve().parent.parent
HUB_TEMPLATE = REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"

_COMMENT_AND_BOX = """## Blast radius

<!-- What could this change break, and who depends on it? See skills/blast-radius/SKILL.md. Docs-only PRs: write `N/A (docs-only)`. Required: ub-gates fails if this section is missing or empty. -->

- [ ] Blast radius considered (`skills/blast-radius/SKILL.md`) for non-docs diffs
"""


class CheckPrBodyBlastRadiusTests(unittest.TestCase):
    def test_missing_heading_fails(self) -> None:
        self.assertEqual(check_body("## Checklist\n\n- [x] done\n"), [MISSING])
        self.assertEqual(check_body(""), [MISSING])

    def test_comment_and_unchecked_box_fails(self) -> None:
        self.assertEqual(check_body(_COMMENT_AND_BOX), [EMPTY])

    def test_empty_heading_at_eof_fails(self) -> None:
        self.assertEqual(check_body("## Blast radius"), [EMPTY])
        self.assertEqual(check_body("## Blast radius\n"), [EMPTY])

    def test_heading_followed_by_next_heading_fails(self) -> None:
        self.assertEqual(check_body("## Blast radius\n## Checklist\n"), [EMPTY])

    def test_ticked_box_passes(self) -> None:
        body = (
            "## Blast radius\n\n"
            "- [x] Blast radius considered (`skills/blast-radius/SKILL.md`) for non-docs diffs\n"
        )
        self.assertEqual(check_body(body), [])

    def test_free_text_passes(self) -> None:
        body = "## Blast radius\n\nCallers in other repos copy this template.\n"
        self.assertEqual(check_body(body), [])

    def test_docs_only_marker_passes(self) -> None:
        self.assertEqual(check_body("## Blast radius\n\nN/A (docs-only)\n"), [])

    def test_heading_is_case_insensitive(self) -> None:
        self.assertEqual(check_body("## bLaSt RaDiUs\n\nN/A (docs-only)\n"), [])

    def test_fence_opener_comment_info_does_not_hide_heading(self) -> None:
        body = (
            "``` <!--\n-->\n```\n## Blast radius\n\n"
            "Callers in other repos copy this checker.\n"
        )
        self.assertEqual(check_body(body), [])

    def test_fence_opener_comment_info_closed_after_fence(self) -> None:
        body = (
            "``` <!--\n```\n-->\n## Blast radius\n\n"
            "Callers in other repos copy this checker.\n"
        )
        self.assertEqual(check_body(body), [])

    def test_tilde_opener_comment_info_does_not_hide_heading(self) -> None:
        body = (
            "~~~ <!--\n~~~\n## Blast radius\n\n"
            "Callers in other repos copy this checker.\n"
        )
        self.assertEqual(check_body(body), [])

    def test_unedited_hub_template_is_empty(self) -> None:
        body = HUB_TEMPLATE.read_text(encoding="utf-8")
        self.assertEqual(check_body(body), [EMPTY])

    def test_main_pr_body_error_returns_1(self) -> None:
        buf = StringIO()
        with patch.dict(os.environ, {"PR_BODY": "no section here\n"}), redirect_stdout(buf):
            code = main()
        self.assertEqual(code, 1)
        self.assertIn(f"::error title=PR body blast radius::{MISSING}", buf.getvalue())

    def test_main_pr_body_ok_returns_0(self) -> None:
        buf = StringIO()
        with (
            patch.dict(os.environ, {"PR_BODY": "## Blast radius\n\nN/A (docs-only)\n"}),
            redirect_stdout(buf),
        ):
            code = main()
        self.assertEqual(code, 0)
        self.assertNotIn("::error", buf.getvalue())

    def test_main_unset_pr_body_tty_does_not_read_stdin(self) -> None:
        stdin = Mock()
        stdin.isatty.return_value = True
        stdin.read.return_value = "## Blast radius\n\nN/A (docs-only)\n"
        buf = StringIO()
        with patch.dict(os.environ):
            os.environ.pop("PR_BODY", None)
            with patch.object(module.sys, "stdin", stdin), redirect_stdout(buf):
                code = main()
        self.assertEqual(code, 1)
        stdin.read.assert_not_called()

    def test_main_unset_pr_body_pipe_reads_stdin(self) -> None:
        stdin = Mock()
        stdin.isatty.return_value = False
        stdin.read.return_value = "## Blast radius\n\nN/A (docs-only)\n"
        buf = StringIO()
        with patch.dict(os.environ):
            os.environ.pop("PR_BODY", None)
            with patch.object(module.sys, "stdin", stdin), redirect_stdout(buf):
                code = main()
        self.assertEqual(code, 0)


class CliSubprocessTests(unittest.TestCase):
    """Plan section 6: the helper import must work in CLI and copied layouts."""

    def run_checker(self, script: Path, cwd: Path, body: str) -> subprocess.CompletedProcess:
        env = dict(os.environ)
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
        shutil.copyfile(
            REPO_ROOT / "docs" / "shared" / "policy" / "runtime-budget.json",
            policy / "runtime-budget.json",
        )

    def test_cli_from_repo_root_valid_body_exits_0(self) -> None:
        proc = self.run_checker(
            REPO_ROOT / "scripts" / "check_pr_body_blast_radius.py",
            REPO_ROOT,
            "## Blast radius\n\nN/A (docs-only)\n",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_cli_from_repo_root_missing_section_exits_1(self) -> None:
        proc = self.run_checker(
            REPO_ROOT / "scripts" / "check_pr_body_blast_radius.py", REPO_ROOT, "no section here\n"
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stdout, f"::error title=PR body blast radius::{MISSING}\n")

    def test_cli_from_other_cwd_with_absolute_path(self) -> None:
        script = REPO_ROOT / "scripts" / "check_pr_body_blast_radius.py"
        with tempfile.TemporaryDirectory() as tmp:
            valid = self.run_checker(script, Path(tmp), "## Blast radius\n\nN/A (docs-only)\n")
            missing = self.run_checker(script, Path(tmp), "no section here\n")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(valid.stdout, "")
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertEqual(missing.stdout, f"::error title=PR body blast radius::{MISSING}\n")

    def test_cli_in_copied_sibling_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.copy_checker_tree(root)
            script = root / "scripts" / "check_pr_body_blast_radius.py"
            valid = self.run_checker(script, root, "## Blast radius\n\nN/A (docs-only)\n")
            missing = self.run_checker(script, root, "no section here\n")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(valid.stdout, "")
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertIn(MISSING, missing.stdout)

    def test_helper_import_error_propagates_not_sibling_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.copy_checker_tree(root)
            (root / "scripts" / "markdown_sections.py").write_text(
                'raise RuntimeError("helper import boom")\n', encoding="utf-8"
            )
            proc = self.run_checker(
                root / "scripts" / "check_pr_body_blast_radius.py", root, "## Blast radius\n"
            )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('RuntimeError("helper import boom")', proc.stderr)
        self.assertTrue(proc.stderr.rstrip().endswith("RuntimeError: helper import boom"))
        self.assertNotIn("No module named 'markdown_sections'", proc.stderr)

    def test_missing_helper_file_fails_with_modulenotfounderror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.copy_checker_tree(root)
            (root / "scripts" / "markdown_sections.py").unlink()
            proc = self.run_checker(
                root / "scripts" / "check_pr_body_blast_radius.py", root, "## Blast radius\n"
            )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ModuleNotFoundError", proc.stderr)
        self.assertIn("markdown_sections", proc.stderr)


if __name__ == "__main__":
    unittest.main()
