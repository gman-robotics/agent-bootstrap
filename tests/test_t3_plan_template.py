"""Hub T3 plan template must expose required header lines and round-trip copy/check."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.hub_t3_plan_template import (
    check_canonical_doc,
    read_canonical_body,
    validate_header_lines,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class T3PlanTemplateTests(unittest.TestCase):
    def test_canonical_doc_has_required_header_lines_in_order(self) -> None:
        self.assertIsNone(check_canonical_doc(REPO_ROOT))

    def test_installed_body_starts_at_tldr(self) -> None:
        body = read_canonical_body()
        self.assertTrue(body.startswith("TLDR:\n"))
        self.assertIsNone(validate_header_lines(body))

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