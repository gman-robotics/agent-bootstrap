"""Tests for scripts/pr_body_fields.py (GMA-783 advisory PR body process fields)."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.pr_body_fields import (
    CAP_MISSING_RULE,
    LESSON_RULE,
    PLAN_DOC_RULE,
    FieldFlag,
    body_round,
    body_ticket,
    card_ids,
    check_fields,
    extract_url,
    field_lines,
    field_values,
    lesson_ok,
    linear_comment_key,
    linear_document_key,
    plan_doc_ok,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "pr_body_replay"

DOC_URL = "https://linear.app/example-org/document/example-plan-abc123"
LESSON_URL = "https://example.com/lessons/example-lesson"
NOTE_URL = "https://linear.app/example-org/issue/EX-1/example-slug#comment-abc123"
NOTE_OTHER = "https://linear.app/example-org/issue/EX-2/example-slug#comment-def456"


def flag_fields(findings: list[FieldFlag]) -> list[str]:
    """Distinct flagged fields in finding order: Plan-doc, Lesson, Cap+1, Tom-decision."""
    return list(dict.fromkeys(finding.field for finding in findings))


def check_text(*lines: str, fill: tuple[str, ...] = ("Plan-doc", "Lesson")) -> list[FieldFlag]:
    """Check lines as a body; add a valid line for each required field in fill
    that the lines do not already supply, so a test isolates its own field."""
    supplied = {label for label, _ in field_lines("\n".join(lines))}
    defaults = {"Plan-doc": f"Plan-doc: {DOC_URL}", "Lesson": f"Lesson: {LESSON_URL}"}
    filler = [defaults[field] for field in fill if field not in supplied]
    return check_fields("\n".join(list(lines) + filler) + "\n")


class PlanDocTests(unittest.TestCase):
    def test_valid_document_url_passes(self) -> None:
        self.assertEqual(check_text(f"Plan-doc: {DOC_URL}"), [])

    def test_trailing_slash_query_and_fragment_allowed(self) -> None:
        for suffix in ("/", "?focus=true", "#section"):
            self.assertTrue(plan_doc_ok(DOC_URL + suffix), suffix)

    def test_each_link_wrapper_counts(self) -> None:
        for value in (DOC_URL, f"<{DOC_URL}>", f"[plan]({DOC_URL})", f"`{DOC_URL}`"):
            self.assertEqual(check_text(f"Plan-doc: {value}"), [], value)

    def test_bullet_and_case_insensitive_label(self) -> None:
        for label in ("- Plan-doc:", "* plan-doc:", "PLAN-DOC:"):
            self.assertEqual(check_text(f"{label} {DOC_URL}"), [], label)

    def test_issue_url_is_not_a_document(self) -> None:
        self.assertFalse(plan_doc_ok("https://linear.app/example-org/issue/EX-1"))

    def test_non_linear_https_url_fails(self) -> None:
        self.assertFalse(plan_doc_ok("https://example.com/document/example-plan"))

    def test_empty_slug_and_non_https_fail(self) -> None:
        self.assertFalse(plan_doc_ok("https://linear.app/example-org/document/"))
        self.assertFalse(plan_doc_ok("http://linear.app/example-org/document/example-plan"))
        self.assertFalse(plan_doc_ok(""))

    def test_missing_and_invalid_lines_flag(self) -> None:
        self.assertEqual(flag_fields(check_text("Summary: x", fill=())), ["Plan-doc", "Lesson"])
        self.assertEqual(
            flag_fields(check_text("Plan-doc: https://example.com/not-linear", fill=())),
            ["Plan-doc", "Lesson"],
        )

    def test_invalid_url_with_trailing_text_fails(self) -> None:
        self.assertFalse(plan_doc_ok(f"{DOC_URL} (draft)"))

    def test_duplicate_line_flags(self) -> None:
        findings = check_text(f"Plan-doc: {DOC_URL}", f"Plan-doc: {DOC_URL}", fill=())
        self.assertEqual(flag_fields(findings), ["Plan-doc", "Lesson"])
        self.assertTrue(any("Duplicate" in finding.rule for finding in findings))

    def test_empty_body_flags_plan_doc_and_lesson(self) -> None:
        for body in ("", "  \n"):
            findings = check_fields(body)
            self.assertEqual(flag_fields(findings), ["Plan-doc", "Lesson"], body)
            self.assertEqual(
                [finding.rule for finding in findings],
                [
                    "Missing `Plan-doc:` line; " + PLAN_DOC_RULE,
                    "Missing `Lesson:` line; " + LESSON_RULE,
                ],
                body,
            )

    def test_empty_body_over_cap_flags_forward_fields_and_cap(self) -> None:
        for body in ("", "  \n"):
            findings = check_fields(body, round_no=3, cap=2)
            self.assertEqual(flag_fields(findings), ["Plan-doc", "Lesson", "Cap+1"], body)
            self.assertIn(CAP_MISSING_RULE, [finding.rule for finding in findings], body)

    def test_empty_body_without_forward_has_no_findings(self) -> None:
        for body in ("", "  \n"):
            self.assertEqual(check_fields(body, require_forward=False), [], body)
            self.assertEqual(check_fields(body, require_forward=False, round_no=1, cap=2), [], body)


class LessonTests(unittest.TestCase):
    def test_https_link_with_path_passes(self) -> None:
        self.assertEqual(check_text(f"Lesson: {LESSON_URL}"), [])

    def test_none_reason_passes_case_insensitive(self) -> None:
        for value in ("none: docs-only change", "NONE: no new lesson", "None: routine fix"):
            self.assertTrue(lesson_ok(value), value)

    def test_link_wrappers_count(self) -> None:
        for value in (LESSON_URL, f"<{LESSON_URL}>", f"[lesson]({LESSON_URL})", f"`{LESSON_URL}`"):
            self.assertTrue(lesson_ok(value), value)

    def test_empty_or_placeholder_reasons_fail(self) -> None:
        for value in ("none:", "none: todo", "none: TBD", "none: n/a", "none: <reason>", "none: 123"):
            self.assertFalse(lesson_ok(value), value)

    def test_bad_links_fail(self) -> None:
        for value in ("https://example.com", "https://example.com/", "http://example.com/x", "none"):
            self.assertFalse(lesson_ok(value), value)

    def test_principle_and_heading_do_not_satisfy_lesson(self) -> None:
        body = (
            "## pstack (Poteto) principles cited\n\n"
            "- encode-lessons-in-structure: fixtures\n\n"
            "## Lesson note (for Wren)\n\n"
            "A lesson was learned.\n"
        )
        self.assertEqual(flag_fields(check_fields(body)), ["Plan-doc", "Lesson"])

    def test_duplicate_line_flags(self) -> None:
        findings = check_text(f"Lesson: {LESSON_URL}", f"Lesson: {LESSON_URL}", fill=())
        self.assertEqual(flag_fields(findings), ["Lesson", "Plan-doc"])
        self.assertTrue(any("Duplicate" in finding.rule for finding in findings))


class VisibilityTests(unittest.TestCase):
    VALID = f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"

    def test_fields_in_fence_do_not_count(self) -> None:
        body = "```\n" + self.VALID + "```\n"
        self.assertEqual(flag_fields(check_fields(body)), ["Plan-doc", "Lesson"])

    def test_fields_in_indented_code_do_not_count(self) -> None:
        body = "".join(f"    {line}\n" for line in self.VALID.splitlines())
        self.assertEqual(flag_fields(check_fields(body)), ["Plan-doc", "Lesson"])

    def test_fields_in_html_comment_do_not_count(self) -> None:
        body = "<!--\n" + self.VALID + "-->\n"
        self.assertEqual(flag_fields(check_fields(body)), ["Plan-doc", "Lesson"])

    def test_inline_comment_masks_field(self) -> None:
        body = f"<!-- Plan-doc: {DOC_URL} -->\nLesson: {LESSON_URL}\n"
        self.assertEqual(flag_fields(check_fields(body)), ["Plan-doc"])

    def test_quoted_field_lines_do_not_supply_fields(self) -> None:
        body = f"> Plan-doc: {DOC_URL}\n> Lesson: {LESSON_URL}\n"
        self.assertEqual(flag_fields(check_fields(body)), ["Plan-doc", "Lesson"])

    def test_field_lines_helper_skips_quoted_lines(self) -> None:
        body = f"> Plan-doc: {DOC_URL}\nPlan-doc: {DOC_URL}\n"
        self.assertEqual(field_values(body, "Plan-doc"), [DOC_URL])


class ReviewRoundTests(unittest.TestCase):
    def test_review_round_line(self) -> None:
        self.assertEqual(body_round("Review-round: 3/2\n"), (3, 2, "body"))

    def test_review_round_bullet_and_case(self) -> None:
        self.assertEqual(body_round("- review-round: 5/4\n"), (5, 4, "body"))

    def test_copied_verdict_line(self) -> None:
        body = "Verdict: APPROVE @abcdef1 (round 3/2, grok-4.7 high)\n"
        self.assertEqual(body_round(body), (3, 2, "body"))

    def test_no_round_is_unknown(self) -> None:
        self.assertEqual(body_round("Summary: x\n"), (None, None, "unknown"))

    def test_quoted_round_does_not_count(self) -> None:
        self.assertEqual(body_round("> Review-round: 3/2\n"), (None, None, "unknown"))

    def test_later_over_cap_verdict_wins(self) -> None:
        body = (
            "Verdict: REVISE @abcdef1 (round 1/2, example-model high)\n"
            "Verdict: REVISE @bcdef02 (round 3/2, example-model high)\n"
        )
        self.assertEqual(body_round(body), (3, 2, "body"))

    def test_later_over_cap_review_round_wins(self) -> None:
        self.assertEqual(body_round("Review-round: 1/2\nReview-round: 3/2\n"), (3, 2, "body"))

    def test_over_cap_verdict_wins_over_later_under_cap_review_round(self) -> None:
        body = (
            "Verdict: REVISE @abcdef1 (round 3/2, example-model high)\n"
            "Review-round: 1/2\n"
        )
        self.assertEqual(body_round(body), (3, 2, "body"))

    def test_first_round_wins_when_none_over_cap(self) -> None:
        self.assertEqual(body_round("Review-round: 1/2\nReview-round: 2/2\n"), (1, 2, "body"))

    def test_quoted_over_cap_verdict_does_not_count(self) -> None:
        body = (
            "Verdict: REVISE @abcdef1 (round 1/2, example-model high)\n"
            "> Verdict: REVISE @bcdef02 (round 3/2, example-model high)\n"
        )
        self.assertEqual(body_round(body), (1, 2, "body"))

    def test_unparsable_verdict_line_does_not_mask_later_round(self) -> None:
        body = "Verdict: maybe\nVerdict: REVISE @abcdef1 (round 3/2, example-model high)\n"
        self.assertEqual(body_round(body), (3, 2, "body"))

    def test_overlong_digit_review_round_is_ignored(self) -> None:
        body = f"Review-round: {'9' * 5000}/2\nReview-round: 3/2\n"
        self.assertEqual(body_round(body), (3, 2, "body"))

    def test_overlong_digit_verdict_is_ignored(self) -> None:
        body = (
            f"Verdict: APPROVE @abcdef1 (round {'9' * 5000}/2, example-model high)\n"
            "Review-round: 3/2\n"
        )
        self.assertEqual(body_round(body), (3, 2, "body"))

    def test_only_overlong_rounds_stay_unknown(self) -> None:
        self.assertEqual(body_round(f"Review-round: {'9' * 5000}/{'9' * 5000}\n"), (None, None, "unknown"))


class CapPlusOneTests(unittest.TestCase):
    ROUND_OVER = "Review-round: 3/2"

    def test_over_cap_with_valid_note_passes(self) -> None:
        self.assertEqual(check_text(self.ROUND_OVER, f"Cap+1: {NOTE_URL}"), [])

    def test_over_cap_missing_note_flags(self) -> None:
        self.assertEqual(flag_fields(check_text(self.ROUND_OVER)), ["Cap+1"])

    def test_at_cap_does_not_require_note(self) -> None:
        self.assertNotIn("Cap+1", flag_fields(check_text("Review-round: 2/2")))

    def test_under_cap_does_not_require_note(self) -> None:
        self.assertNotIn("Cap+1", flag_fields(check_text("Review-round: 1/2")))

    def test_no_round_does_not_require_note(self) -> None:
        self.assertNotIn("Cap+1", flag_fields(check_text("Summary: x")))

    def test_copied_verdict_over_cap_requires_note(self) -> None:
        body = "Verdict: REVISE @abcdef1 (round 3/2, grok-4.7 high)\n"
        self.assertIn("Cap+1", flag_fields(check_fields(body)))

    def test_later_over_cap_verdict_requires_note(self) -> None:
        body = (
            f"Plan-doc: {DOC_URL}\n"
            f"Lesson: {LESSON_URL}\n"
            "Verdict: REVISE @abcdef1 (round 1/2, example-model high)\n"
            "Verdict: REVISE @bcdef02 (round 3/2, example-model high)\n"
        )
        self.assertEqual(flag_fields(check_fields(body)), ["Cap+1"])

    def test_plain_issue_url_fails(self) -> None:
        findings = check_text(
            self.ROUND_OVER, "Cap+1: https://linear.app/example-org/issue/EX-1"
        )
        self.assertIn("Cap+1", flag_fields(findings))

    def test_other_ticket_note_fails_when_linear_line_has_ticket(self) -> None:
        findings = check_text(
            "Linear: https://linear.app/example-org/issue/EX-1",
            self.ROUND_OVER,
            f"Cap+1: {NOTE_OTHER}",
        )
        self.assertIn("Cap+1", flag_fields(findings))

    def test_same_ticket_note_with_slug_passes(self) -> None:
        findings = check_text(
            "Linear: https://linear.app/example-org/issue/EX-1/other-slug",
            self.ROUND_OVER,
            f"Cap+1: {NOTE_URL}",
        )
        self.assertNotIn("Cap+1", flag_fields(findings))

    def test_github_and_chat_links_fail(self) -> None:
        for url in (
            "https://github.com/example-org/example-repo/pull/1#issuecomment-123",
            "https://example.slack.com/archives/C123/p456",
        ):
            findings = check_text(self.ROUND_OVER, f"Cap+1: {url}")
            self.assertIn("Cap+1", flag_fields(findings), url)

    def test_text_and_quoted_note_fail(self) -> None:
        self.assertIn("Cap+1", flag_fields(check_text(self.ROUND_OVER, "Cap+1: approved in chat")))
        self.assertIn("Cap+1", flag_fields(check_text(self.ROUND_OVER, f"> Cap+1: {NOTE_URL}")))

    def test_present_but_invalid_note_flags_even_under_cap(self) -> None:
        findings = check_text("Review-round: 1/2", "Cap+1: approved in chat")
        self.assertIn("Cap+1", flag_fields(findings))

    def test_valid_note_under_cap_passes(self) -> None:
        self.assertNotIn("Cap+1", flag_fields(check_text("Review-round: 1/2", f"Cap+1: {NOTE_URL}")))

    def test_duplicate_line_flags(self) -> None:
        findings = check_text(self.ROUND_OVER, f"Cap+1: {NOTE_URL}", f"Cap+1: {NOTE_URL}")
        self.assertTrue(any(f.field == "Cap+1" and "Duplicate" in f.rule for f in findings))


class CardIdTests(unittest.TestCase):
    def test_card_ids_match(self) -> None:
        body = "Cards t130u and t4421s20448 plus t123s1728.\n"
        self.assertEqual(card_ids(body), {"t130u", "t4421s20448", "t123s1728"})

    def test_test_ids_do_not_match(self) -> None:
        self.assertEqual(card_ids("Ran t31 t11 t30 t17 tests.\n"), set())

    def test_uppercase_and_word_boundaries(self) -> None:
        self.assertEqual(card_ids("T130U xt130u t130ux t130u_ y_t130u\n"), set())

    def test_ids_inside_urls_do_not_count(self) -> None:
        body = "See https://example.com/cards/t130u/notes for details.\n"
        self.assertEqual(card_ids(body), set())

    def test_inline_code_and_quoted_lines_count(self) -> None:
        body = "Card `t130u` fixed.\n> also t123s1728\n"
        self.assertEqual(card_ids(body), {"t130u", "t123s1728"})

    def test_fenced_indented_and_commented_ids_do_not_count(self) -> None:
        body = "```\nt130u\n```\n    t123s1728\n<!-- t4421s20448 -->\n"
        self.assertEqual(card_ids(body), set())

    def test_each_distinct_id_counted_once(self) -> None:
        self.assertEqual(card_ids("t130u t130u t130u\n"), {"t130u"})


class TomDecisionTests(unittest.TestCase):
    def test_one_link_per_distinct_card_passes(self) -> None:
        findings = check_text("Card t130u.", f"Tom-decision: {NOTE_URL}")
        self.assertNotIn("Tom-decision", flag_fields(findings))

    def test_repeated_link_for_two_cards_flags(self) -> None:
        findings = check_text(
            "Cards t130u t123s1728.",
            f"Tom-decision: {NOTE_URL}",
            f"Tom-decision: {NOTE_URL}",
        )
        self.assertIn("Tom-decision", flag_fields(findings))

    def test_two_distinct_links_pass(self) -> None:
        findings = check_text(
            "Cards t130u t123s1728.",
            f"Tom-decision: {NOTE_URL}",
            f"Tom-decision: {NOTE_OTHER}",
        )
        self.assertNotIn("Tom-decision", flag_fields(findings))

    def test_missing_link_flags(self) -> None:
        self.assertIn("Tom-decision", flag_fields(check_text("Card t130u.")))

    def test_invalid_link_flags(self) -> None:
        findings = check_text("Card t130u.", "Tom-decision: decided in chat")
        self.assertIn("Tom-decision", flag_fields(findings))

    def test_decision_on_another_ticket_counts(self) -> None:
        findings = check_text(
            "Linear: https://linear.app/example-org/issue/EX-1",
            "Card t130u.",
            f"Tom-decision: {NOTE_OTHER}",
        )
        self.assertNotIn("Tom-decision", flag_fields(findings))

    def test_invalid_line_flags_even_without_cards(self) -> None:
        findings = check_text("Tom-decision: decided in chat")
        self.assertIn("Tom-decision", flag_fields(findings))

    def test_quoted_decision_line_does_not_count(self) -> None:
        findings = check_text("Card t130u.", f"> Tom-decision: {NOTE_URL}")
        self.assertIn("Tom-decision", flag_fields(findings))

    def test_no_cards_no_decision_line_passes(self) -> None:
        self.assertNotIn("Tom-decision", flag_fields(check_text("Summary: x")))


class LinearKeyTests(unittest.TestCase):
    def test_document_key(self) -> None:
        self.assertEqual(
            linear_document_key(DOC_URL + "/"),
            ("example-org", "example-plan-abc123"),
        )

    def test_document_key_rejects_issue_url(self) -> None:
        self.assertIsNone(linear_document_key("https://linear.app/example-org/issue/EX-1"))

    def test_comment_key(self) -> None:
        self.assertEqual(linear_comment_key(NOTE_URL), ("EX-1", "abc123"))

    def test_comment_key_without_slug(self) -> None:
        url = "https://linear.app/example-org/issue/EX-1#comment-abc123"
        self.assertEqual(linear_comment_key(url), ("EX-1", "abc123"))

    def test_comment_key_rejects_plain_issue(self) -> None:
        self.assertIsNone(linear_comment_key("https://linear.app/example-org/issue/EX-1"))

    def test_comment_key_non_linear_and_non_https_reject(self) -> None:
        self.assertIsNone(linear_comment_key("http://linear.app/example-org/issue/EX-1#comment-abc"))
        self.assertIsNone(linear_comment_key("https://example.com/issue/EX-1#comment-abc"))

    def test_comment_key_requires_non_empty_comment_fragment(self) -> None:
        base = "https://linear.app/example-org/issue/EX-1"
        for fragment in ("", "comment-", "other-abc123"):
            url = f"{base}#{fragment}" if fragment else base
            self.assertIsNone(linear_comment_key(url), url)

    def test_comment_key_requires_issue_path_shape(self) -> None:
        for path in (
            "",
            "/example-org",
            "/example-org/document/example-plan",
            "/example-org/issue",
            "/example-org/issue/",
        ):
            url = f"https://linear.app{path}#comment-abc123"
            self.assertIsNone(linear_comment_key(url), url)

    def test_comment_key_rejects_malformed_issue_ids(self) -> None:
        for issue in ("1-2", "EX", "EX-", "EX-1x", "-1"):
            url = f"https://linear.app/example-org/issue/{issue}#comment-abc123"
            self.assertIsNone(linear_comment_key(url), url)

    def test_comment_key_uppercases_issue_id(self) -> None:
        url = "https://linear.app/example-org/issue/ex-1#comment-abc123"
        self.assertEqual(linear_comment_key(url), ("EX-1", "abc123"))


class ExtractUrlWrapperTests(unittest.TestCase):
    def test_single_sided_angle_wrapper_does_not_unwrap(self) -> None:
        for value in (f"<{DOC_URL}", f"{DOC_URL}>"):
            self.assertIsNone(extract_url(value), value)

    def test_single_sided_backtick_wrapper_does_not_unwrap(self) -> None:
        for value in (f"`{DOC_URL}", f"{DOC_URL}`"):
            self.assertIsNone(extract_url(value), value)

    def test_single_sided_wrappers_flag_the_field(self) -> None:
        for value in (f"<{DOC_URL}", f"{DOC_URL}>", f"`{DOC_URL}", f"{DOC_URL}`"):
            self.assertEqual(flag_fields(check_text(f"Plan-doc: {value}")), ["Plan-doc"], value)


class MalformedUrlTests(unittest.TestCase):
    """urlsplit rejects some bracketed hosts with ValueError (version-dependent).

    BAD_URL is invalid as a Linear link on every Python: the host is never
    linear.app. NO_PATH_URL also fails the Lesson path rule on every Python.
    """

    BAD_URL = "https://[x]/y"
    NO_PATH_URL = "https://[x]"

    def test_plan_doc_malformed_url_is_invalid_not_an_error(self) -> None:
        self.assertFalse(plan_doc_ok(self.BAD_URL))

    def test_lesson_malformed_url_is_invalid_not_an_error(self) -> None:
        self.assertFalse(lesson_ok(self.NO_PATH_URL))

    def test_linear_keys_reject_malformed_url(self) -> None:
        self.assertIsNone(linear_document_key(self.BAD_URL))
        self.assertIsNone(linear_comment_key(self.BAD_URL))

    def test_malformed_plan_doc_flags_the_field(self) -> None:
        self.assertEqual(flag_fields(check_text(f"Plan-doc: {self.BAD_URL}")), ["Plan-doc"])

    def test_malformed_cap_note_flags_the_field(self) -> None:
        findings = check_text("Review-round: 3/2", f"Cap+1: {self.BAD_URL}")
        self.assertIn("Cap+1", flag_fields(findings))

    def test_malformed_tom_decision_flags_the_field(self) -> None:
        findings = check_text("Card t130u.", f"Tom-decision: {self.BAD_URL}")
        self.assertIn("Tom-decision", flag_fields(findings))


class UrlsplitRaisesTests(unittest.TestCase):
    """The urlsplit ValueError path, pinned on every Python version."""

    def setUp(self) -> None:
        patcher = patch(
            "scripts.pr_body_fields.urlsplit", side_effect=ValueError("Invalid IPv6 URL")
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_valid_looking_urls_become_invalid_not_errors(self) -> None:
        self.assertFalse(plan_doc_ok(DOC_URL))
        self.assertFalse(lesson_ok(LESSON_URL))
        self.assertIsNone(linear_document_key(DOC_URL))
        self.assertIsNone(linear_comment_key(NOTE_URL))

    def test_check_fields_reports_findings_instead_of_raising(self) -> None:
        body = (
            f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
            "Review-round: 3/2\n"
            f"Cap+1: {NOTE_URL}\nCard t130u.\nTom-decision: {NOTE_URL}\n"
        )
        self.assertEqual(
            flag_fields(check_fields(body)), ["Plan-doc", "Lesson", "Cap+1", "Tom-decision"]
        )


class BodyTicketTests(unittest.TestCase):
    def test_quoted_linear_line_does_not_supply_ticket(self) -> None:
        body = "> Linear: https://linear.app/example-org/issue/EX-1\n"
        self.assertIsNone(body_ticket(body))

    def test_non_linear_label_does_not_supply_ticket(self) -> None:
        body = "Linked: https://linear.app/example-org/issue/EX-1\n"
        self.assertIsNone(body_ticket(body))

    def test_plain_linear_line_supplies_uppercased_ticket(self) -> None:
        body = "Linear: https://linear.app/example-org/issue/ex-1\n"
        self.assertEqual(body_ticket(body), "EX-1")

    def test_quoted_linear_line_does_not_bind_cap_note(self) -> None:
        findings = check_text(
            "> Linear: https://linear.app/example-org/issue/EX-1",
            "Review-round: 3/2",
            f"Cap+1: {NOTE_OTHER}",
        )
        self.assertEqual(findings, [])


class VerdictGroupTests(unittest.TestCase):
    def test_verdict_round_and_cap_use_their_own_groups(self) -> None:
        body = "Verdict: APPROVE @abcdef1 (round 3/7, example-model high)\n"
        self.assertEqual(body_round(body), (3, 7, "body"))

    def test_bullet_verdict_line_feeds_only_the_verdict_group(self) -> None:
        body = "- Verdict: APPROVE @abcdef1 (round 3/7, example-model high)\n"
        self.assertEqual(body_round(body), (3, 7, "body"))


class ExplicitRoundCapTests(unittest.TestCase):
    MISSING_BODY = "Summary: x\n"

    def test_body_without_round_uses_no_explicit_values(self) -> None:
        flags = check_fields(self.MISSING_BODY, round_no=None, cap=None)
        self.assertNotIn("Cap+1", flag_fields(flags))

    def test_explicit_over_cap_round_requires_note_without_body_round(self) -> None:
        flags = check_fields(self.MISSING_BODY, round_no=3, cap=2)
        self.assertIn(CAP_MISSING_RULE, [finding.rule for finding in flags])

    def test_explicit_under_cap_round_requires_no_note(self) -> None:
        flags = check_fields(self.MISSING_BODY, round_no=1, cap=2)
        self.assertNotIn("Cap+1", flag_fields(flags))

    def test_explicit_round_overrides_over_cap_body_round(self) -> None:
        flags = check_fields("Review-round: 3/2\n", round_no=1, cap=2)
        self.assertNotIn("Cap+1", flag_fields(flags))

    def test_explicit_round_without_cap_ignores_body_round(self) -> None:
        # Cap+1 needs round AND cap; cap stays None, so the body's 3/2 never
        # supplies it and no Cap+1 finding is raised.
        flags = check_fields("Review-round: 3/2\n", round_no=3)
        self.assertNotIn("Cap+1", flag_fields(flags))
        self.assertNotIn(CAP_MISSING_RULE, [finding.rule for finding in flags])

    def test_explicit_cap_without_round_ignores_body_round(self) -> None:
        flags = check_fields("Review-round: 3/2\n", cap=2)
        self.assertNotIn("Cap+1", flag_fields(flags))
        self.assertNotIn(CAP_MISSING_RULE, [finding.rule for finding in flags])


class CheckFieldsDefaultTests(unittest.TestCase):
    def test_require_forward_defaults_to_true(self) -> None:
        flags = check_fields("Summary: x\n")
        self.assertEqual(flag_fields(flags), ["Plan-doc", "Lesson"])
        self.assertEqual(
            [finding.rule for finding in flags],
            [
                "Missing `Plan-doc:` line; " + PLAN_DOC_RULE,
                "Missing `Lesson:` line; " + LESSON_RULE,
            ],
        )

    def test_require_forward_false_skips_plan_doc_and_lesson(self) -> None:
        flags = check_fields("Summary: x\n", require_forward=False)
        self.assertNotIn("Plan-doc", flag_fields(flags))
        self.assertNotIn("Lesson", flag_fields(flags))

    def test_require_forward_false_skips_plan_doc_and_lesson_duplicates(self) -> None:
        body = f"Plan-doc: {DOC_URL}\nPlan-doc: {DOC_URL}\nLesson: {LESSON_URL}\nLesson: {LESSON_URL}\n"
        flags = check_fields(body, require_forward=False)
        self.assertEqual(flags, [])

    def test_require_forward_false_keeps_cap_duplicate_warning(self) -> None:
        body = f"Cap+1: {NOTE_URL}\nCap+1: {NOTE_URL}\n"
        flags = check_fields(body, require_forward=False)
        self.assertEqual(flag_fields(flags), ["Cap+1"])
        self.assertTrue(all("Duplicate" in finding.rule for finding in flags))


class RuleMessageTests(unittest.TestCase):
    def test_warnings_never_quote_body_text(self) -> None:
        marker = "sentinel-body-text-42"
        body = (
            f"Plan-doc: {marker}\n"
            f"Lesson: {marker}\n"
            "Review-round: 3/2\n"
            f"Cap+1: {marker}\n"
            f"Tom-decision: {marker}\n"
            f"Card t130u {marker}\n"
        )
        for finding in check_fields(body):
            self.assertNotIn(marker, finding.rule)
            self.assertIn(finding.field, finding.rule)


class PlantedFixtureTests(unittest.TestCase):
    """Synthetic copies of the field-2 miss on packet #95 and gville #109."""

    def load_planted(self, name: str) -> dict:
        data = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["records"]), 1)
        return data["records"][0]

    def test_planted_packet_95_lesson_flags(self) -> None:
        record = self.load_planted("planted-packet-95-lesson")
        self.assertGreaterEqual(record["merged_at"], "2026-12-29T07:00:00Z")
        findings = check_fields(record["body"])
        self.assertIn("Lesson", flag_fields(findings))
        self.assertNotIn("Plan-doc", flag_fields(findings))

    def test_planted_gville_109_lesson_flags(self) -> None:
        record = self.load_planted("planted-gville-109-lesson")
        self.assertGreaterEqual(record["merged_at"], "2026-12-29T07:00:00Z")
        findings = check_fields(record["body"])
        self.assertIn("Lesson", flag_fields(findings))
        self.assertNotIn("Plan-doc", flag_fields(findings))


class TemplateExampleTests(unittest.TestCase):
    """Uncommenting an example line must leave a valid field line, value only."""

    TEMPLATES = (
        REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md",
        REPO_ROOT / "docs" / "shared" / "hub-pull-request-template.md",
    )
    EXAMPLES = (
        "Review-round: N/cap",
        "Cap+1: https://linear.app/<org>/issue/<KEY-N>#comment-<id>",
        "Tom-decision: https://linear.app/<org>/issue/<KEY-N>#comment-<id>",
    )

    def test_example_lines_carry_only_the_value(self) -> None:
        for path in self.TEMPLATES:
            lines = path.read_text(encoding="utf-8").splitlines()
            for example in self.EXAMPLES:
                self.assertIn(example, lines, f"{path.name}: {example}")

    def test_comment_tells_author_to_copy_lines_outside(self) -> None:
        for path in self.TEMPLATES:
            text = path.read_text(encoding="utf-8")
            self.assertIn("outside this comment", text, path.name)


class RestampFieldTests(unittest.TestCase):
    """C4: Re-stamp line plus copied re-stamp verdict block; flags use Cap+1."""

    SHA_A = "a" * 40
    SHA_B = "b" * 40
    SHA_C = "c" * 40
    PHRASE = "APPROVE — CoS may merge"

    def block(self, head: str, approved: str, decision: str = "APPROVE",
              phrase: bool = True) -> str:
        text = (
            f"Verdict: {decision} @{head} (round 2/2 re-stamp, example-model high)\n"
            f"Re-stamp-Range: {approved}..{head}\n"
            "Implementer-Model: other-model\n"
            "Implementer-Session: impl-stamp-1\n"
            "Review-Session: rev-stamp-1\n"
        )
        if decision == "APPROVE" and phrase:
            text += f"\n{self.PHRASE}\n"
        return text

    def body(self, head: str, approved: str, **kwargs) -> str:
        return (
            f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
            f"Re-stamp: {approved}..{head}\n"
            + self.block(head, approved, **kwargs)
        )

    def test_valid_restamp_has_no_flags(self) -> None:
        self.assertEqual(check_fields(self.body(self.SHA_B, self.SHA_A)), [])

    def test_restamp_does_not_exempt_three_of_two(self) -> None:
        body = self.body(self.SHA_B, self.SHA_A) + "Review-round: 3/2\n"
        findings = check_fields(body)
        self.assertIn(CAP_MISSING_RULE, [f.rule for f in findings])

    def test_restamp_without_block_flags(self) -> None:
        body = f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\nRe-stamp: {self.SHA_A}..{self.SHA_B}\n"
        findings = check_fields(body)
        self.assertEqual(flag_fields(findings), ["Cap+1"])

    def test_restamp_without_line_flags(self) -> None:
        body = (f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
                + self.block(self.SHA_B, self.SHA_A))
        findings = check_fields(body)
        self.assertEqual(flag_fields(findings), ["Cap+1"])
        self.assertTrue(any("Re-stamp:" in f.rule for f in findings))

    def test_duplicate_restamp_line_flags(self) -> None:
        body = (self.body(self.SHA_B, self.SHA_A)
                + f"Re-stamp: {self.SHA_A}..{self.SHA_B}\n")
        findings = check_fields(body)
        self.assertIn("Cap+1", flag_fields(findings))
        self.assertTrue(any("only one Re-stamp:" in f.rule for f in findings))

    def test_restamp_range_mismatch_flags(self) -> None:
        body = (f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
                f"Re-stamp: {self.SHA_C}..{self.SHA_B}\n"
                + self.block(self.SHA_B, self.SHA_A))
        findings = check_fields(body)
        self.assertIn("Cap+1", flag_fields(findings))
        self.assertTrue(any("range" in f.rule for f in findings))

    def test_restamp_missing_close_out_flags(self) -> None:
        body = self.body(self.SHA_B, self.SHA_A, phrase=False)
        findings = check_fields(body)
        self.assertIn("Cap+1", flag_fields(findings))

    def test_restamp_revise_flags_escalation(self) -> None:
        body = self.body(self.SHA_B, self.SHA_A, decision="REVISE")
        findings = check_fields(body)
        self.assertIn("Cap+1", flag_fields(findings))
        self.assertTrue(any("REVISE" in f.rule for f in findings))

    def test_second_restamp_flags_escalation(self) -> None:
        body = (self.body(self.SHA_B, self.SHA_A)
                + self.block(self.SHA_C, self.SHA_B))
        findings = check_fields(body)
        self.assertIn("Cap+1", flag_fields(findings))
        self.assertTrue(any("second re-stamp" in f.rule for f in findings))

    def test_quoted_invalid_restamp_is_ignored(self) -> None:
        invalid = self.body(self.SHA_B, self.SHA_A, phrase=False)
        body = (f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
                + "".join(f"> {line}\n" for line in invalid.splitlines()[2:]))
        self.assertEqual(check_fields(body), [])

    def test_restamp_rule_never_quotes_body(self) -> None:
        marker = "sentinel-body-text-42"
        body = (f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
                f"Re-stamp: {marker}\n"
                f"Verdict: APPROVE @{self.SHA_B} (round 2/2 re-stamp, example-model high)\n"
                f"Re-stamp-Range: {self.SHA_A}..{self.SHA_B} {marker}\n")
        findings = check_fields(body)
        self.assertTrue(findings)
        for finding in findings:
            self.assertNotIn(marker, finding.rule)
            self.assertIn("Cap+1", finding.rule)

    def test_overlong_restamp_round_flags_without_crash(self) -> None:
        huge = "9" * 5000
        body = (f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
                f"Re-stamp: {self.SHA_A}..{self.SHA_B}\n"
                f"Verdict: APPROVE @{self.SHA_B} (round {huge}/2 re-stamp, example-model high)\n"
                f"Re-stamp-Range: {self.SHA_A}..{self.SHA_B}\n")
        findings = check_fields(body)
        self.assertTrue(findings)
        self.assertEqual(flag_fields(findings), ["Cap+1"])


class FixturePiiScanTests(unittest.TestCase):
    EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    PHONE = re.compile(r"\+?\d{1,3}[ .-]?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}")
    STREET = re.compile(
        r"\b\d{1,6}\s+[A-Za-z]+\s+(Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Boulevard|Blvd)\b",
        re.I,
    )
    NAMES = ("tom", "ginter", "morgan", "wren", "bo ", "rook", "dex")

    def _name_scan_text(self, text: str) -> str:
        """The `Tom-decision:` field label is not a person's name."""
        return text.lower().replace("tom-decision:", "")

    def test_replay_fixtures_have_no_pii(self) -> None:
        files = sorted(FIXTURES.glob("*.json"))
        self.assertTrue(files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(self.EMAIL.search(text), path.name)
            self.assertIsNone(self.PHONE.search(text), path.name)
            self.assertIsNone(self.STREET.search(text), path.name)
            lowered = self._name_scan_text(text)
            for name in self.NAMES:
                self.assertNotIn(name, lowered, f"{path.name}: {name}")

    def test_scanner_catches_planted_pii(self) -> None:
        self.assertIsNotNone(self.EMAIL.search("contact person@example.com now"))
        self.assertIsNotNone(self.PHONE.search("call +1 555-123-4567 now"))
        self.assertIsNotNone(self.STREET.search("at 42 Example Street today"))

    def test_name_scan_allows_tom_decision_label(self) -> None:
        text = self._name_scan_text(
            f"Tom-decision: {NOTE_URL}\nTOM-DECISION: {NOTE_URL}\n")
        for name in self.NAMES:
            self.assertNotIn(name, text, name)

    def test_name_scan_still_catches_tom_beside_label(self) -> None:
        text = self._name_scan_text("Tom-decision: tom")
        self.assertIn("tom", text)


if __name__ == "__main__":
    unittest.main()
