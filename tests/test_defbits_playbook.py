"""GMA-766 Defbits greenfield bootstrap playbook: sections, cited paths, zero-PII scan."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLAYBOOK = REPO_ROOT / "docs" / "shared" / "defbits-greenfield-bootstrap-playbook.md"

REQUIRED_PHRASES = (
    "one-module calibration loop",
    "one-file-per-gap-item",
    "schema-only",
    "150-line cap",
    "insertions + deletions",
    "starter kit",
    "phase 1",
    "--use-existing-coverage",
    "crapper",
    "gman-robotics/re-crm-poc@e2583c72:scripts/check_doc_code_drift.py",
    "phase a",
    "phase b",
    "phase c",
    "phase d",
    "phase e",
    "tmg-wiki",
    "persist-credentials: false",
    "docs/gaps/",
    "docs/deviations/",
    "fetch-depth: 0",
    "git diff --numstat origin/main...head",
    "--strict",
    "auto-tier",
    "approved-by",
    "010",
    "019",
    "020",
    "029",
    "wren",
    "format-verdict",
    "--reviewer-model",
    "git rm",
    "gma-759",
)

EXTERNAL_CITATION_RE = re.compile(r"[\w.-]+/[\w.-]+@[0-9a-f]{7,40}:\S+")
LOCAL_PATH_RE = re.compile(r"(?:docs/shared|scripts|\.github)/[\w./-]+")

REQUIRED_GAP_FIELDS = (
    "# GAP-NNN",
    "Status:",
    "Priority:",
    "Owner:",
    "Scope:",
    "Acceptance criteria:",
    "Linear:",
)
LOCKFILE_NAMES = (
    "Cargo.lock",
    "bun.lock",
    "uv.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "poetry.lock",
)

SECRET_RES = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[A-Z0-9]{16}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}={0,2}"),
)
STREET_RE = re.compile(
    r"(?i)\b\d{1,6}\s+(?:[A-Za-z0-9.'-]+\s+){0,3}"
    r"(?:street|st|avenue|ave|boulevard|blvd|road|rd|drive|dr|lane|ln|court|ct|"
    r"way|place|pl|terrace|trail|parkway|highway)\b\.?"
)
COORD_RE = re.compile(
    r"(?<![\d.])-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}(?![\d.])"
)
PHONE_RE = re.compile(
    r"(?<![\w.])\+?\d{1,2}[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?![\w.-])"
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.test")


def find_secret_values(text: str) -> list[str]:
    return [m.group(0) for rx in SECRET_RES for m in rx.finditer(text)]


def find_pii_values(text: str) -> list[str]:
    hits: list[str] = []
    for rx in (STREET_RE, COORD_RE, PHONE_RE):
        hits.extend(m.group(0) for m in rx.finditer(text))
    for m in EMAIL_RE.finditer(text):
        domain = m.group(0).rsplit("@", 1)[1].lower()
        if domain not in ALLOWED_EMAIL_DOMAINS:
            hits.append(m.group(0))
    return hits


def local_cited_paths(text: str) -> list[str]:
    without_external = EXTERNAL_CITATION_RE.sub(" ", text)
    paths: list[str] = []
    for m in LOCAL_PATH_RE.finditer(without_external):
        path = m.group(0).split("#", 1)[0].rstrip(".,;:)]}")
        paths.append(path)
    return paths


def copy_table_sources(text: str) -> list[str]:
    section = text.split("### Phase 1-3 starter kit copy list", 1)[1]
    sources: list[str] = []
    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("###"):
            break
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) == 2 and cells[0].startswith("`") and cells[0].endswith("`"):
            sources.append(cells[0][1:-1])
    return sources


class DefbitsPlaybookContentTests(unittest.TestCase):
    def test_playbook_exists(self) -> None:
        self.assertTrue(PLAYBOOK.is_file(), f"missing {PLAYBOOK}")

    def test_required_sections_and_phrases_present(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8").lower()
        missing = [p for p in REQUIRED_PHRASES if p not in text]
        self.assertEqual(missing, [], f"playbook is missing required phrases: {missing}")

    def test_all_local_cited_paths_exist(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        paths = local_cited_paths(text)
        self.assertGreater(len(paths), 0, "expected at least one local path citation")
        missing = sorted({p for p in paths if not (REPO_ROOT / p).exists()})
        self.assertEqual(missing, [], f"cited local paths do not exist: {missing}")

    def test_external_citation_uses_org_repo_at_sha_format(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        citations = EXTERNAL_CITATION_RE.findall(text)
        self.assertIn(
            "gman-robotics/re-crm-poc@e2583c72:scripts/check_doc_code_drift.py",
            citations,
        )

    def test_external_citation_path_is_not_treated_as_local(self) -> None:
        sample = (
            "Copy " + "gman-robotics/re-crm-poc@e2583c72:scripts/check_doc_code_drift.py"
            " plus local scripts/check_pr_body_runtime.py."
        )
        self.assertEqual(local_cited_paths(sample), ["scripts/check_pr_body_runtime.py"])

    def test_local_path_extraction_strips_punctuation_and_anchors(self) -> None:
        sample = "See (scripts/check_pr_body_runtime.py), docs/shared/review-autonomy-policy.md#review-cap."
        self.assertEqual(
            local_cited_paths(sample),
            [
                "scripts/check_pr_body_runtime.py",
                "docs/shared/review-autonomy-policy.md",
            ],
        )

    def test_local_path_extraction_covers_github_paths(self) -> None:
        sample = "The action `.github/actions/ub-gates/action.yml` runs the gates."
        self.assertEqual(
            local_cited_paths(sample), [".github/actions/ub-gates/action.yml"]
        )

    def test_copy_table_source_paths_exist(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        sources = copy_table_sources(text)
        self.assertGreater(len(sources), 0, "no starter-kit copy table found")
        missing = sorted({p for p in sources if not (REPO_ROOT / p).exists()})
        self.assertEqual(missing, [], f"copy-table source paths do not exist: {missing}")

    def test_copy_table_includes_ub_gates_runtime_dependencies(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        sources = copy_table_sources(text)
        required = (
            ".github/actions/ub-gates/action.yml",
            "scripts/run_ub_gates_ci.sh",
            "scripts/ub-tools.lock",
            "scripts/ub_changed_scope.py",
            "scripts/ub_go_coverage.py",
        )
        missing = [p for p in required if p not in sources]
        self.assertEqual(missing, [], f"copy table is missing: {missing}")

    def test_required_gap_fields_present(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        missing = [f for f in REQUIRED_GAP_FIELDS if f not in text]
        self.assertEqual(missing, [], f"playbook is missing gap fields: {missing}")

    def test_schema_only_no_item_list_rule_present(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        self.assertIn("no item list", text)

    def test_all_six_lockfile_names_present(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        missing = [name for name in LOCKFILE_NAMES if name not in text]
        self.assertEqual(missing, [], f"playbook is missing lockfile names: {missing}")

    def test_non_overlapping_number_ranges_rule_present(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8").lower()
        self.assertIn("non-overlapping", text)

    def test_advisory_default_mode_present(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8").lower()
        self.assertIn("advisory by default", text)

    def test_throwaway_module_never_on_main_invariant_present(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8").lower()
        self.assertIn("never merges to `main`", text)
        self.assertIn("absent from every commit on `main`", text)

    def test_runtime_budget_keeps_default_script_path(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        self.assertIn("`docs/shared/policy/runtime-budget.json`", text)
        self.assertNotIn("docs/policy/runtime-budget.json", text)
        self.assertIn("--budget-file", text)
        sources = copy_table_sources(text)
        self.assertIn("docs/shared/policy/runtime-budget.json", sources)
        day0 = text.split("## Phase A", 1)[1].split("###", 1)[0]
        self.assertIn("`docs/shared/policy/runtime-budget.json`", day0)

    def test_phase_d_snippet_has_no_git_fetch(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        self.assertNotIn("git fetch", text)

    def test_playbook_uses_simplified_english_wording(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8").lower()
        self.assertNotRegex(text, r"\bnit\b")
        self.assertNotIn("land on", text)
        self.assertNotRegex(text, r"\bwire\b")
        self.assertNotRegex(text, r"\bgives\b")


class DefbitsPlaybookPiiTests(unittest.TestCase):
    def test_playbook_has_no_secret_values(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        self.assertEqual(find_secret_values(text), [])

    def test_playbook_has_no_pii_values(self) -> None:
        text = PLAYBOOK.read_text(encoding="utf-8")
        self.assertEqual(find_pii_values(text), [])

    def test_scanner_catches_sk_secret(self) -> None:
        sample = "key sk-" + "abcDEF1234567890abcDEF1234"
        self.assertTrue(find_secret_values(sample))

    def test_scanner_catches_github_classic_token(self) -> None:
        sample = "token ghp_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9v"
        self.assertTrue(find_secret_values(sample))

    def test_scanner_catches_github_fine_grained_pat(self) -> None:
        sample = "token github_pat_" + "11ABCDEFG0aBcDeFgHiJkLmNoPqRsTuVwXyZ"
        self.assertTrue(find_secret_values(sample))

    def test_scanner_catches_aws_access_key_id(self) -> None:
        sample = "key AKIA" + "IOSFODNN7EXAMPLE"
        self.assertTrue(find_secret_values(sample))

    def test_scanner_catches_bearer_token(self) -> None:
        sample = "Authorization: Bearer " + "abcDEF1234567890.abcDEF1234567890"
        self.assertTrue(find_secret_values(sample))

    def test_scanner_catches_street_address(self) -> None:
        sample = "office at 482 Birchwood Avenue, building 2"
        self.assertTrue(find_pii_values(sample))

    def test_scanner_catches_coordinate_pair(self) -> None:
        sample = "site at 47.60621, -122.33207 today"
        self.assertTrue(find_pii_values(sample))

    def test_scanner_catches_phone_number(self) -> None:
        sample = "call +1 (206) 555-0142 now"
        self.assertTrue(find_pii_values(sample))

    def test_scanner_catches_non_example_email(self) -> None:
        sample = "mail jane.doe@realcompany.org for access"
        self.assertTrue(find_pii_values(sample))

    def test_scanner_allows_example_domains(self) -> None:
        sample = "mail bot@example.com or bot@example.test only"
        self.assertEqual(find_pii_values(sample), [])

    def test_scanner_allows_prose_category_names(self) -> None:
        sample = (
            "Zero PII: no street address, no coordinates, no phone number, "
            "no email address, no secret token in any file."
        )
        self.assertEqual(find_pii_values(sample), [])
        self.assertEqual(find_secret_values(sample), [])

    def test_scanner_allows_versions_shas_tickets_dates_ranges(self) -> None:
        sample = (
            "python:3.12-slim, cargo-llvm-cov 0.6.21, base 0c414d07, "
            "ticket GMA-766, date 2026-12-23, ranges 010-019 and 020-029, "
            "cap insertions + deletions <= 150"
        )
        self.assertEqual(find_pii_values(sample), [])
        self.assertEqual(find_secret_values(sample), [])


class _GitRepoMixin:
    """Temp git repo helpers shared by the snippet and YAML-block tests."""

    @staticmethod
    def _git(cwd: Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)

    @staticmethod
    def _write_lines(path: Path, count: int, prefix: str = "line") -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{prefix} {i}\n" for i in range(count)), encoding="utf-8")

    def _init_repo(self, root: Path) -> None:
        self._git(root, "init", "-q", "-b", "main")
        self._git(root, "config", "user.email", "bot@example.com")
        self._git(root, "config", "user.name", "bot")
        (root / "seed.txt").write_text("seed\n", encoding="utf-8")
        self._git(root, "add", ".")
        self._git(root, "commit", "-q", "-m", "base")
        self._git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
        self._git(root, "checkout", "-q", "-b", "feature")

    def _commit_change(self, root: Path) -> None:
        self._git(root, "add", "-A")
        self._git(root, "commit", "-q", "-m", "change")

    def _make_repo(self, root: Path, line_count: int) -> None:
        self._init_repo(root)
        self._write_lines(root / "module.py", line_count)
        self._commit_change(root)


class DefbitsPlaybookCapSnippetTests(_GitRepoMixin, unittest.TestCase):
    """Extract the Phase D Python snippet from the playbook and run it in a temp git repo."""

    @staticmethod
    def _snippet() -> str:
        text = PLAYBOOK.read_text(encoding="utf-8")
        start = text.index("python3 - \"$STRICT\" <<'PY'\n") + len("python3 - \"$STRICT\" <<'PY'\n")
        end = text.index("\n    PY\n", start)
        block = text[start:end]
        return textwrap.dedent(block)

    def _run_snippet(self, root: Path, strict: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-", strict],
            input=self._snippet(),
            cwd=root,
            capture_output=True,
            text=True,
        )

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_snippet_advisory_warns_above_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_repo(root, 151)
            proc = self._run_snippet(root, "0")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("151", proc.stdout)
            self.assertIn("WARNING", proc.stdout)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_snippet_strict_exits_one_above_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_repo(root, 151)
            proc = self._run_snippet(root, "1")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_snippet_passes_at_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_repo(root, 150)
            proc = self._run_snippet(root, "1")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertNotIn("WARNING", proc.stdout)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_snippet_excludes_changed_lockfile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._init_repo(root)
            self._write_lines(root / "module.py", 60)
            self._write_lines(root / "package-lock.json", 300)
            self._commit_change(root)
            proc = self._run_snippet(root, "1")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn(": 60\n", proc.stdout)
            self.assertNotIn("WARNING", proc.stdout)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_snippet_excludes_files_under_excluded_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._init_repo(root)
            self._write_lines(root / "module.py", 60)
            self._write_lines(root / "vendor" / "dep.py", 300)
            self._write_lines(root / "fixtures" / "data.txt", 300)
            self._commit_change(root)
            proc = self._run_snippet(root, "1")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn(": 60\n", proc.stdout)
            self.assertNotIn("WARNING", proc.stdout)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_snippet_skips_binary_change_without_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._init_repo(root)
            self._write_lines(root / "module.py", 60)
            (root / "asset.bin").write_bytes(b"\x00\x01\x02" * 500)
            self._commit_change(root)
            numstat = subprocess.run(
                ["git", "diff", "--numstat", "origin/main...HEAD"],
                cwd=root, check=True, capture_output=True, text=True,
            ).stdout
            self.assertTrue(
                any(line.startswith("-\t-\t") for line in numstat.splitlines()),
                f"expected a binary numstat row, got: {numstat}",
            )
            proc = self._run_snippet(root, "1")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn(": 60\n", proc.stdout)
            self.assertNotIn("WARNING", proc.stdout)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_snippet_counts_deletions_in_sum(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._init_repo(root)
            # Distinct content keeps git rename detection out of the count.
            self._write_lines(root / "old_module.py", 100, prefix="removed")
            self._commit_change(root)
            self._git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
            (root / "old_module.py").unlink()
            self._write_lines(root / "module.py", 60)
            self._commit_change(root)
            proc = self._run_snippet(root, "1")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn(": 160\n", proc.stdout)


class DefbitsPlaybookYamlBlockTests(_GitRepoMixin, unittest.TestCase):
    """Run the Phase D run-step exactly the way GitHub Actions runs a 'run: |' block."""

    @staticmethod
    def _run_block() -> str:
        text = PLAYBOOK.read_text(encoding="utf-8")
        start = text.index("  run: |\n") + len("  run: |\n")
        lines: list[str] = []
        for line in text[start:].splitlines():
            if line.strip() and not line.startswith("    "):
                break
            lines.append(line)
        return textwrap.dedent("\n".join(lines)) + "\n"

    def _run_bash(self, root: Path, strict: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "-e", "-c", self._run_block()],
            cwd=root,
            env={"STRICT": strict, "PATH": os.environ.get("PATH", "")},
            capture_output=True,
            text=True,
        )

    @unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "git or bash not available")
    def test_run_block_advisory_warns_above_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_repo(root, 151)
            proc = self._run_bash(root, "0")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("WARNING", proc.stdout)

    @unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "git or bash not available")
    def test_run_block_strict_exits_one_above_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_repo(root, 151)
            proc = self._run_bash(root, "1")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
