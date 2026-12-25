"""Lock the `## Verification evidence` PR heading (GMA-772, PR A, T0).

The heading text is a contract shared by both PR templates, the runtime
checker default, and the repo-standards practice doc. These tests fail if
any of the four surfaces renames or drops the heading.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from scripts.check_pr_body_runtime import check_body

REPO_ROOT = Path(__file__).resolve().parent.parent
HUB_TEMPLATE = REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"
CANONICAL_DOC = REPO_ROOT / "docs" / "shared" / "hub-pull-request-template.md"
PRACTICE_DOC = REPO_ROOT / "docs" / "shared" / "repo-standards-practice.md"

HEADING = "## Verification evidence"
TEST_MISSING = "Missing `Local test runtime:` line in ## Verification evidence (GMA-760)"
BUILD_MISSING = "Missing `Local build runtime:` line in ## Verification evidence (GMA-760)"

RUNTIME_LINES = (
    "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
    "- Local build runtime: N/A (no build step)\n"
)


class VerificationHeadingLockTests(unittest.TestCase):
    def test_github_template_has_exactly_one_verification_evidence_heading(self) -> None:
        lines = HUB_TEMPLATE.read_text(encoding="utf-8").splitlines()
        matches = [line for line in lines if line.strip() == HEADING]
        self.assertEqual(len(matches), 1)

    def test_canonical_template_has_exactly_one_verification_evidence_heading(self) -> None:
        lines = CANONICAL_DOC.read_text(encoding="utf-8").splitlines()
        matches = [line for line in lines if line.strip() == HEADING]
        self.assertEqual(len(matches), 1)

    def test_checker_default_heading_accepts_verification_evidence_body(self) -> None:
        body = HEADING + "\n\n" + RUNTIME_LINES
        self.assertEqual(check_body(body), [])

    def test_checker_default_heading_rejects_shortened_verification_heading(self) -> None:
        body = "## Verification\n\n" + RUNTIME_LINES
        self.assertEqual(check_body(body), [TEST_MISSING, BUILD_MISSING])

    def test_practice_doc_names_verification_evidence_heading(self) -> None:
        text = PRACTICE_DOC.read_text(encoding="utf-8")
        self.assertIn(HEADING, text)


if __name__ == "__main__":
    unittest.main()
