"""Hub T3 plan template must expose required header lines and round-trip copy/check."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.hub_t3_plan_template import (
    CANONICAL_DOC,
    check_canonical_doc,
    read_canonical_body,
    validate_installed_body_header,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

TLDR_MAX_LINES_CAP = "At most 5 lines"
FRESHNESS_NA_FALLBACK = "Freshness: n/a (no new dependency or API)"


class T3PlanTemplateTests(unittest.TestCase):
    def test_canonical_doc_leading_labels_on_installed_body_only(self) -> None:
        self.assertIsNone(check_canonical_doc(REPO_ROOT))

    def test_canonical_file_locks_tldr_cap_and_freshness_fallback_text(self) -> None:
        text = CANONICAL_DOC.read_text(encoding="utf-8")
        self.assertIn(TLDR_MAX_LINES_CAP, text)
        self.assertIn(FRESHNESS_NA_FALLBACK, text)

    def test_preamble_tldr_mention_does_not_satisfy_header_order(self) -> None:
        bad = (
            "Preamble mentions TLDR: in prose but not as the first label line.\n"
            "\n"
            "Freshness check:\n"
            "Real user problem? y/n\n"
        )
        self.assertIsNotNone(validate_installed_body_header(bad))

    def test_installed_body_starts_with_three_labels_in_order(self) -> None:
        body = read_canonical_body()
        self.assertIsNone(validate_installed_body_header(body))
        self.assertTrue(body.startswith("TLDR:\n"))

    def test_check_cli_passes_on_round_trip_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "docs" / "shared" / "t3-plan-template.md"
            copy = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts" / "hub_t3_plan_template.py"),
                    "copy",
                    "--out",
                    str(out),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(copy.returncode, 0, copy.stderr or copy.stdout)
            check = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts" / "hub_t3_plan_template.py"),
                    "check",
                    "--file",
                    str(out),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 0, check.stderr or check.stdout)


if __name__ == "__main__":
    unittest.main()