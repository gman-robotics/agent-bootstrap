"""Tests for scripts/export_codex_skills.py --check (GMA-771).

Each fixture test builds a tiny repository (skills/ with two known-config skills
plus a committed .grok/skills copy) in a temp directory, runs the exporter CLI
in --check mode via subprocess, and pins the exact exit code (0 pass, 1 drift,
2 usage/input error) and the finding labels (missing, changed, extra).

Red-first: every fixture test fails with exit 2 (argparse rejects the unknown
--check flag) until the exporter implements check mode.

The in-process classes call export_codex_skills.main(argv) directly so
coverage.py and the mutator symlink overlay trace the executed code; a
subprocess child is invisible to both. .resolve() on the script path would
bypass the mutated copy. Same pattern as tests/test_check_allowlist_exceptions.py.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# Put this checkout first so `scripts` (a namespace package) resolves here, not
# to another checkout on PYTHONPATH. The mutator relies on this.
REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import export_codex_skills as ecs  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "export_codex_skills.py"
FIX_COMMAND = "python3 scripts/export_codex_skills.py --output-dir .grok/skills --force"

# Real SKILL_CONFIGS entries reused by the fixtures; the wrappers they generate
# must match the committed copies byte for byte on a clean fixture.
SKILL_A = "write-tests"
SKILL_B = "debug-investigation"

SOURCE_A = (
    "---\nname: write-tests\ndescription: fixture source\n---\n\n"
    "# write-tests\n\nFixture body A.\n\nLast updated: 2026-01-01\n"
)
SOURCE_B = (
    "---\nname: debug-investigation\ndescription: fixture source\n---\n\n"
    "# debug-investigation\n\nFixture body B.\n"
)


def run_check(root: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--check", "--source-dir", str(root / "skills"), *extra],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=120,
    )


def tree_digest(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def make_fixture_repo(root: Path) -> None:
    """skills/ source with two configured skills + a fresh export as the copy."""
    source = root / "skills"
    for name, text in ((SKILL_A, SOURCE_A), (SKILL_B, SOURCE_B)):
        skill_dir = source / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(text, encoding="utf-8")
    refs = source / SKILL_A / "references"
    refs.mkdir()
    (refs / "guide.md").write_text("guide body\n", encoding="utf-8")
    subprocess.run(
        [sys.executable, str(SCRIPT), "--source-dir", str(source),
         "--output-dir", str(root / ".grok" / "skills")],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )


class SkillExportDriftFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        make_fixture_repo(self.root)
        self.copy = self.root / ".grok" / "skills"

    def test_clean_tree_passes(self) -> None:
        result = run_check(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            "packages/grok: not present, skipped\nskill export check: OK (1 copies)",
        )

    def test_edited_source_without_reexport_fails(self) -> None:
        source_md = self.root / "skills" / SKILL_A / "SKILL.md"
        source_md.write_text(SOURCE_A + "\nNew source line.\n", encoding="utf-8")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: .grok/skills/{SKILL_A}/references/source.md", result.stdout)
        self.assertIn(FIX_COMMAND, result.stdout)

    def test_stale_wrapper_skill_md_fails(self) -> None:
        wrapper = self.copy / SKILL_A / "SKILL.md"
        wrapper.write_text(wrapper.read_text(encoding="utf-8") + "stale edit\n", encoding="utf-8")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: .grok/skills/{SKILL_A}/SKILL.md", result.stdout)

    def test_changed_reference_file_fails(self) -> None:
        reference = self.copy / SKILL_A / "references" / "guide.md"
        reference.write_text("edited guide body\n", encoding="utf-8")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: .grok/skills/{SKILL_A}/references/guide.md", result.stdout)

    def test_extra_file_in_copy_fails(self) -> None:
        (self.copy / SKILL_A / "references" / "hand-added.md").write_text(
            "hand added\n", encoding="utf-8"
        )
        result = run_check(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"extra: .grok/skills/{SKILL_A}/references/hand-added.md", result.stdout)

    def test_extra_skill_folder_in_copy_fails(self) -> None:
        stale = self.copy / "removed-skill"
        stale.mkdir()
        (stale / "SKILL.md").write_text("stale wrapper\n", encoding="utf-8")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("extra: .grok/skills/removed-skill/SKILL.md", result.stdout)

    def test_missing_skill_folder_in_copy_fails(self) -> None:
        shutil.rmtree(self.copy / SKILL_B)
        result = run_check(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"missing: .grok/skills/{SKILL_B}/SKILL.md", result.stdout)
        self.assertIn(f"missing: .grok/skills/{SKILL_B}/references/source.md", result.stdout)

    def test_packages_grok_absent_is_skipped(self) -> None:
        result = run_check(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("packages/grok: not present, skipped", result.stdout)
        self.assertFalse((self.root / "packages").exists())

    def test_packages_grok_drift_fails(self) -> None:
        packages = self.root / "packages" / "grok"
        shutil.copytree(self.copy, packages)
        (packages / SKILL_A / "SKILL.md").write_text("stale wrapper\n", encoding="utf-8")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: packages/grok/{SKILL_A}/SKILL.md", result.stdout)
        self.assertNotIn("not present, skipped", result.stdout)

    def test_clean_packages_grok_copy_passes(self) -> None:
        shutil.copytree(self.copy, self.root / "packages" / "grok")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "skill export check: OK (2 copies)")

    def test_check_does_not_write(self) -> None:
        before = tree_digest(self.root)
        result = run_check(self.root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(tree_digest(self.root), before)

    def test_check_with_force_is_usage_error(self) -> None:
        result = run_check(self.root, "--output-dir", str(self.copy), "--force")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--check cannot be combined with --force", result.stderr)

    def test_missing_grok_skills_dir_is_input_error(self) -> None:
        shutil.rmtree(self.copy)
        result = run_check(self.root)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(".grok/skills", result.stderr)

    def test_explicit_output_dir_is_required_to_exist(self) -> None:
        result = run_check(self.root, "--output-dir", str(self.root / "no-such-copy"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_missing_source_dir_is_input_error(self) -> None:
        shutil.rmtree(self.root / "skills")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_source_skill_without_config_is_input_error(self) -> None:
        unconfigured = self.root / "skills" / "unconfigured-skill"
        unconfigured.mkdir()
        (unconfigured / "SKILL.md").write_text("# unconfigured\n", encoding="utf-8")
        result = run_check(self.root)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("Missing exporter configs", result.stderr)


class SkillExportDriftRepoTests(unittest.TestCase):
    def test_committed_repo_has_no_drift(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skill export check: OK", result.stdout)

    def test_export_still_requires_output_dir(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--output-dir", result.stderr)


def run_main(*args: str) -> subprocess.CompletedProcess:
    """Run the CLI in-process so coverage and the mutator see the execution."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ecs.main(list(args))
    except SystemExit as exc:
        code = int(exc.code)
    return subprocess.CompletedProcess(list(args), code, out.getvalue(), err.getvalue())


class SkillExportDriftInProcessFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        make_fixture_repo(self.root)
        self.source = self.root / "skills"
        self.copy = self.root / ".grok" / "skills"
        # The default check copies (.grok/skills, packages/grok) are relative
        # paths resolved against cwd, so run from the fixture root like the
        # subprocess tests do. Cleanup is LIFO: restore cwd before tmp removal.
        old_cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old_cwd)

    def check(self, *extra: str) -> subprocess.CompletedProcess:
        return run_main("--check", "--source-dir", str(self.source), *extra)

    def test_clean_tree_passes_with_exact_output(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout,
            "packages/grok: not present, skipped\nskill export check: OK (1 copies)\n",
        )
        self.assertEqual(result.stderr, "")

    def test_changed_source_reports_changed_label_and_fix(self) -> None:
        source_md = self.source / SKILL_A / "SKILL.md"
        source_md.write_text(SOURCE_A + "\nNew source line.\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                "packages/grok: not present, skipped",
                f"changed: .grok/skills/{SKILL_A}/references/source.md",
                f"fix: {FIX_COMMAND}",
            ],
        )
        self.assertEqual(result.stderr, "")

    def test_stale_wrapper_skill_md_reports_changed(self) -> None:
        wrapper = self.copy / SKILL_A / "SKILL.md"
        wrapper.write_text(wrapper.read_text(encoding="utf-8") + "stale edit\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: .grok/skills/{SKILL_A}/SKILL.md", result.stdout)

    def test_changed_reference_file_reports_changed(self) -> None:
        reference = self.copy / SKILL_A / "references" / "guide.md"
        reference.write_text("edited guide body\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: .grok/skills/{SKILL_A}/references/guide.md", result.stdout)

    def test_extra_file_reports_extra(self) -> None:
        (self.copy / SKILL_A / "references" / "hand-added.md").write_text(
            "hand added\n", encoding="utf-8"
        )
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"extra: .grok/skills/{SKILL_A}/references/hand-added.md", result.stdout)

    def test_missing_skill_folder_reports_every_missing_file(self) -> None:
        shutil.rmtree(self.copy / SKILL_B)
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"missing: .grok/skills/{SKILL_B}/SKILL.md", result.stdout)
        self.assertIn(
            f"missing: .grok/skills/{SKILL_B}/references/source.md", result.stdout
        )

    def test_clean_second_copy_counts_two(self) -> None:
        shutil.copytree(self.copy, self.root / "packages" / "grok")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill export check: OK (2 copies)\n")

    def test_drift_in_second_copy_fails(self) -> None:
        packages = self.root / "packages" / "grok"
        shutil.copytree(self.copy, packages)
        (packages / SKILL_A / "SKILL.md").write_text("stale wrapper\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: packages/grok/{SKILL_A}/SKILL.md", result.stdout)
        self.assertNotIn("not present, skipped", result.stdout)

    def test_drift_in_both_copies_reports_every_finding(self) -> None:
        packages = self.root / "packages" / "grok"
        shutil.copytree(self.copy, packages)
        shutil.rmtree(self.copy / SKILL_B)
        (packages / SKILL_A / "SKILL.md").write_text("stale wrapper\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [
                f"missing: .grok/skills/{SKILL_B}/SKILL.md",
                f"missing: .grok/skills/{SKILL_B}/references/source.md",
                f"changed: packages/grok/{SKILL_A}/SKILL.md",
                f"fix: {FIX_COMMAND}",
            ],
        )

    def test_explicit_output_dir_checks_only_that_copy(self) -> None:
        result = self.check("--output-dir", str(self.copy))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill export check: OK (1 copies)\n")

    def test_explicit_output_dir_reports_drift(self) -> None:
        (self.copy / SKILL_A / "SKILL.md").write_text("stale wrapper\n", encoding="utf-8")
        result = self.check("--output-dir", str(self.copy))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"changed: {self.copy / SKILL_A / 'SKILL.md'}", result.stdout)

    def test_missing_default_copy_dir_is_input_error(self) -> None:
        shutil.rmtree(self.copy)
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "copy directory not found: .grok/skills\n")
        self.assertEqual(result.stdout, "")

    def test_missing_explicit_copy_dir_is_input_error(self) -> None:
        missing = self.root / "no-such-copy"
        result = self.check("--output-dir", str(missing))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr, f"copy directory not found: {missing}\n")

    def test_missing_source_dir_is_input_error(self) -> None:
        shutil.rmtree(self.source)
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stderr, f"source directory not found: {self.source}\n")
        self.assertEqual(result.stdout, "")

    def test_unconfigured_skill_is_input_error(self) -> None:
        unconfigured = self.source / "unconfigured-skill"
        unconfigured.mkdir()
        (unconfigured / "SKILL.md").write_text("# unconfigured\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(
            result.stderr, "Missing exporter configs for skills: unconfigured-skill\n"
        )
        self.assertEqual(result.stdout, "")

    def test_check_with_force_is_usage_error(self) -> None:
        result = self.check("--output-dir", str(self.copy), "--force")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--check cannot be combined with --force", result.stderr)

    def test_check_does_not_write(self) -> None:
        before = tree_digest(self.root)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(tree_digest(self.root), before)


class SkillExportMainExportModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.source = self.root / "skills"
        for name, text in ((SKILL_A, SOURCE_A), (SKILL_B, SOURCE_B)):
            skill_dir = self.source / name
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(text, encoding="utf-8")
        self.output = self.root / "out" / "skills"

    def test_export_prints_each_skill_folder_and_returns_zero(self) -> None:
        result = run_main("--source-dir", str(self.source), "--output-dir", str(self.output))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout.strip().splitlines(),
            [str(self.output / SKILL_B), str(self.output / SKILL_A)],
        )
        self.assertEqual(result.stderr, "")
        self.assertTrue((self.output / SKILL_A / "SKILL.md").is_file())
        self.assertTrue((self.output / SKILL_B / "references" / "source.md").is_file())

    def test_reexport_without_force_raises_file_exists(self) -> None:
        args = ("--source-dir", str(self.source), "--output-dir", str(self.output))
        first = run_main(*args)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        with self.assertRaises(FileExistsError):
            run_main(*args)

    def test_force_reexport_preserves_hand_added_reference(self) -> None:
        args = ("--source-dir", str(self.source), "--output-dir", str(self.output))
        first = run_main(*args)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        hand_added = self.output / SKILL_A / "references" / "hand-added.md"
        hand_added.write_bytes(b"hand added bytes\n")
        second = run_main(*args, "--force")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(hand_added.read_bytes(), b"hand added bytes\n")

    def test_export_without_output_dir_is_usage_error(self) -> None:
        result = run_main("--source-dir", str(self.source))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(
            "the following arguments are required: --output-dir", result.stderr
        )


class TreeFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_missing_or_empty_root_has_no_files(self) -> None:
        self.assertEqual(ecs.tree_files(self.root / "absent"), {})
        self.assertEqual(ecs.tree_files(self.root), {})

    def test_directories_are_excluded_and_bytes_are_verbatim(self) -> None:
        nested = self.root / "references" / "deep"
        nested.mkdir(parents=True)
        (nested / "blob.bin").write_bytes(b"\x00\xff\n")
        (self.root / "SKILL.md").write_bytes(b"wrapper\n")
        self.assertEqual(
            ecs.tree_files(self.root),
            {
                Path("SKILL.md"): b"wrapper\n",
                Path("references") / "deep" / "blob.bin": b"\x00\xff\n",
            },
        )


class CopyDriftFindingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.copy = Path(self._tmp.name) / "copy"
        self.copy.mkdir()

    def test_identical_trees_have_no_findings(self) -> None:
        (self.copy / "SKILL.md").write_bytes(b"same\n")
        expected = {Path("SKILL.md"): b"same\n"}
        self.assertEqual(ecs.copy_drift_findings(expected, self.copy), [])

    def test_labels_use_copy_dir_joined_paths_in_sorted_order(self) -> None:
        (self.copy / "SKILL.md").write_bytes(b"new wrapper\n")
        (self.copy / "z-extra.md").write_bytes(b"extra\n")
        expected = {Path("SKILL.md"): b"old wrapper\n", Path("a-missing.md"): b"gone\n"}
        # POSIX Path ordering is case-sensitive: "SKILL.md" sorts before "a-missing.md".
        self.assertEqual(
            ecs.copy_drift_findings(expected, self.copy),
            [
                f"changed: {self.copy / 'SKILL.md'}",
                f"missing: {self.copy / 'a-missing.md'}",
                f"extra: {self.copy / 'z-extra.md'}",
            ],
        )


class CheckCopiesTests(unittest.TestCase):
    def test_empty_copy_list_passes_with_zero_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "skills"
            source.mkdir()
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = ecs.check_copies(source, [])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "skill export check: OK (0 copies)\n")
        self.assertEqual(err.getvalue(), "")

    def test_required_copy_not_in_optional_set_is_input_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "skills"
            source.mkdir()
            missing = Path(tmp) / "copy"
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = ecs.check_copies(source, [missing])
        self.assertEqual(code, 2)
        self.assertEqual(err.getvalue(), f"copy directory not found: {missing}\n")
        self.assertEqual(out.getvalue(), "")


class ParseArgsTests(unittest.TestCase):
    def test_check_defaults_point_at_this_checkout(self) -> None:
        args = ecs.parse_args(["--check"])
        self.assertTrue(args.check)
        self.assertFalse(args.force)
        self.assertIsNone(args.output_dir)
        self.assertEqual(args.source_dir, SCRIPT.parent.parent / "skills")

    def test_default_source_dir_matches_module_location(self) -> None:
        args = ecs.parse_args(["--output-dir", "somewhere"])
        module_root = Path(ecs.__file__).parent.parent
        self.assertEqual(args.source_dir, module_root / "skills")

    def test_check_with_explicit_source_and_output_dirs(self) -> None:
        args = ecs.parse_args(
            ["--check", "--source-dir", "src", "--output-dir", "dst"]
        )
        self.assertEqual(args.source_dir, Path("src"))
        self.assertEqual(args.output_dir, Path("dst"))
        self.assertFalse(args.force)

    def test_force_flag_is_parsed(self) -> None:
        args = ecs.parse_args(["--output-dir", "dst", "--force"])
        self.assertTrue(args.force)
        self.assertFalse(args.check)

    def test_check_with_force_exits_two(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                ecs.parse_args(["--check", "--force"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("--check cannot be combined with --force", err.getvalue())

    def test_export_without_output_dir_exits_two(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as caught:
                ecs.parse_args([])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("the following arguments are required: --output-dir", err.getvalue())


class SkillExportDriftInProcessRepoTests(unittest.TestCase):
    def test_committed_repo_has_no_drift(self) -> None:
        old_cwd = Path.cwd()
        os.chdir(REPO_ROOT)
        self.addCleanup(os.chdir, old_cwd)
        result = run_main("--check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skill export check: OK", result.stdout)


class SyncedSkillExportCoverageTests(unittest.TestCase):
    def test_every_synced_skill_has_config_and_committed_copy_covered_by_check(self) -> None:
        from scripts.check_skill_sanitization import SYNCED_SKILLS

        expected = sorted(set(SYNCED_SKILLS) - {"agent-bootstrap"})
        self.assertEqual(len(expected), 30)
        missing_configs = sorted(set(expected) - set(ecs.SKILL_CONFIGS))
        self.assertEqual(missing_configs, [], f"missing SkillConfig entries: {missing_configs}")
        missing_copies = []
        for name in expected:
            for rel in ("SKILL.md", "references/source.md"):
                if not (REPO_ROOT / ".grok" / "skills" / name / rel).is_file():
                    missing_copies.append(f".grok/skills/{name}/{rel}")
        self.assertEqual(missing_copies, [], f"missing committed copies: {missing_copies}")
        old_cwd = Path.cwd()
        os.chdir(REPO_ROOT)
        self.addCleanup(os.chdir, old_cwd)
        result = run_main("--check", "--output-dir", str(REPO_ROOT / ".grok" / "skills"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill export check: OK (1 copies)\n")


if __name__ == "__main__":
    unittest.main()
