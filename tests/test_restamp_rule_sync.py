"""R4/M1/M2: the re-stamp rule copies stay in sync, the auditor skill carries
the monitoring duty, and the wiki/docs-only self-merge exception is documented.

All synthetic text uses role placeholders and fake SHAs only.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import review_policy as rp  # noqa: E402

POLICY_DOC = REPO_ROOT / "docs" / "shared" / "review-autonomy-policy.md"
ADVERSARIAL_SKILL = REPO_ROOT / "skills" / "adversarial-review" / "SKILL.md"
PCRW_SKILL = REPO_ROOT / "skills" / "plan-code-review-workflow" / "SKILL.md"
AUDITOR_SKILL = REPO_ROOT / "skills" / "ops-trace-audit" / "SKILL.md"

_HEADING = re.compile(r"^#{1,6}\s+Post-APPROVE re-stamp\s*$", re.M)
_NEXT_HEADING = re.compile(r"^#{1,6}\s+", re.M)
_CLAUSE = re.compile(r"^(\d+)\.\s+", re.M)


def restamp_clauses(text: str) -> list[str]:
    """The numbered clauses of the 'Post-APPROVE re-stamp' section at any
    heading level. The section ends at the next heading of any level.
    Every clause runs to the next numbered clause; the last clause stops
    at the first blank line so a trailing code-support paragraph is
    excluded. Whitespace is collapsed."""
    match = _HEADING.search(text)
    if match is None:
        return []
    rest = text[match.end():]
    stop = _NEXT_HEADING.search(rest)
    section = rest[:stop.start()] if stop else rest
    clauses: list[str] = []
    starts = list(_CLAUSE.finditer(section))
    for index, start in enumerate(starts):
        if index + 1 < len(starts):
            end = starts[index + 1].start()
        else:
            tail = re.search(r"^\s*$", section[start.end():], re.M)
            end = start.end() + tail.start() if tail else len(section)
        chunk = section[start.end():end]
        clauses.append(" ".join(chunk.split()))
    return clauses


class RestampClauseHelperTests(unittest.TestCase):
    def test_clauses_ignore_wrapping(self) -> None:
        one_line = (
            "## Post-APPROVE re-stamp\n\n"
            "1. First clause stays whole.\n"
            "2. Second clause stays whole.\n\n"
            "## Next\n"
        )
        wrapped = (
            "## Post-APPROVE re-stamp\n\n"
            "1. First clause\n   stays whole.\n"
            "2. Second clause\n   stays whole.\n\n"
            "## Next\n"
        )
        self.assertEqual(restamp_clauses(one_line), restamp_clauses(wrapped))
        self.assertEqual(len(restamp_clauses(wrapped)), 2)

    def test_drifted_clause_differs(self) -> None:
        base = "## Post-APPROVE re-stamp\n\n1. The rule text.\n\n## Next\n"
        drifted = "## Post-APPROVE re-stamp\n\n1. The rule text changed.\n\n## Next\n"
        self.assertNotEqual(restamp_clauses(base), restamp_clauses(drifted))

    def test_any_heading_level_and_missing_section(self) -> None:
        text = "#### Post-APPROVE re-stamp\n\n1. Clause.\n\n##### Deeper\n"
        self.assertEqual(restamp_clauses(text), ["Clause."])
        self.assertEqual(restamp_clauses("## Other\n\n1. Not a clause here.\n"), [])

    def test_added_fifth_clause_after_blank_line_is_seen(self) -> None:
        base = ("## Post-APPROVE re-stamp\n\n"
                "1. One.\n2. Two.\n3. Three.\n4. Four.\n\n"
                "Code support paragraph.\n")
        extended = base.replace("Code support paragraph.\n",
                                "5. Five.\n\nCode support paragraph.\n")
        self.assertEqual(len(restamp_clauses(base)), 4)
        clauses = restamp_clauses(extended)
        self.assertEqual(len(clauses), 5)
        self.assertEqual(clauses[4], "Five.")
        self.assertNotEqual(restamp_clauses(base), clauses)


class RestampCopySyncTests(unittest.TestCase):
    def test_three_restamp_copies_match(self) -> None:
        canonical = restamp_clauses(POLICY_DOC.read_text(encoding="utf-8"))
        self.assertEqual(len(canonical), 4)
        for path in (ADVERSARIAL_SKILL, PCRW_SKILL):
            self.assertEqual(restamp_clauses(path.read_text(encoding="utf-8")),
                             canonical, path.name)

    def test_skill_copies_link_canonical_section(self) -> None:
        reference = re.compile(
            r"docs/shared/review-autonomy-policy\.md"
            r"(?:#post-approve-re-stamp|\S*\s*\([^)]*Post-APPROVE re-stamp)")
        for path in (ADVERSARIAL_SKILL, PCRW_SKILL):
            text = path.read_text(encoding="utf-8")
            self.assertIsNotNone(reference.search(text), path.name)

    def test_no_pending_support_note(self) -> None:
        for path in (POLICY_DOC, ADVERSARIAL_SKILL, PCRW_SKILL):
            self.assertNotIn("Pending code support",
                             path.read_text(encoding="utf-8"), path.name)


class AuditorRestampDutyTests(unittest.TestCase):
    def test_auditor_skill_has_restamp_duty(self) -> None:
        text = AUDITOR_SKILL.read_text(encoding="utf-8")
        self.assertIn("## Post-APPROVE re-stamp monitoring", text)
        self.assertIn("docs/shared/review-autonomy-policy.md#post-approve-re-stamp", text)
        self.assertIn("the diff size of the reviewed range", text)
        self.assertIn("the files touched", text)
        self.assertIn("any revert within 7 days of merge", text)
        self.assertIn("`<coordinator>`", text)
        self.assertIn("Set no numeric limit.", text)
        self.assertLess(text.index("## Post-APPROVE re-stamp monitoring"),
                        text.index("## Black-box QA boundary"))


class WikiSelfMergeExceptionTests(unittest.TestCase):
    def test_wiki_self_merge_exception_is_documented(self) -> None:
        # The doc wraps its lines; compare with whitespace collapsed.
        text = " ".join(POLICY_DOC.read_text(encoding="utf-8").split())
        self.assertIn("Exception for wiki and docs-only repositories", text)
        self.assertIn("owner decision, Tom, 2026-12-01", text)
        self.assertIn("only wiki or documentation content", text)
        self.assertIn("has its own lint", text)
        self.assertIn("one writer works on the change at a time", text)
        self.assertIn("the change lands through a PR", text)
        self.assertIn("lint passes", text)
        self.assertIn("No review stamp is required", text)
        self.assertIn("An owner hold still applies", text)
        self.assertIn("does not cover a docs-only PR in a code repository", text)
        for skill in (
            "skills/karpathy-wiki-ingest/SKILL.md",
            "skills/karpathy-wiki-lint-and-sync/SKILL.md",
            "skills/research-wiki-ingest/SKILL.md",
        ):
            self.assertIn(skill, text)
        merges_at = text.index("Merges: `merge_approver`")
        exception_at = text.index("Exception for wiki and docs-only repositories")
        self.assertLess(merges_at, exception_at)

    def test_merge_approver_unchanged(self) -> None:
        policy = rp.load_policy()
        self.assertEqual(
            rp.merge_approver(policy, "APPROVE", 0, False, False, False), "morgan")


if __name__ == "__main__":
    unittest.main()
