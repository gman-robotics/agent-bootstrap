"""Fixture-driven tests for scripts/markdown_sections.py (GMA-774).

Each fixture locks one row of the plan section 8 matrix. expected.json gives
the exact section() / section_range() lines (index + masked text), the
countable() text where the indent rule matters, and the exact checker
findings. A "!masked" entry asserts the raw line is non-blank and every
character is masked to a space; partial masks are written out in full.
"""

from __future__ import annotations

import json
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

from scripts import markdown_sections as md
from scripts.check_pr_body_blast_radius import check_body as blast_check_body
from scripts.check_pr_body_runtime import check_body as runtime_check_body

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "markdown_sections"
HUB_TEMPLATE = REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md"


def load_expected() -> list[dict]:
    return json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))


def fixture_body(entry: dict) -> str:
    if entry.get("source") == "hub_template":
        return HUB_TEMPLATE.read_text(encoding="utf-8")
    source_id = entry.get("same_as", entry["id"])
    source = next(item for item in load_expected() if item["id"] == source_id)
    text = (FIXTURES / source["file"]).read_bytes().decode("utf-8")
    ending = entry.get("line_ending")
    if ending is not None:
        text = ending.join(text.split("\n"))
    return text


def expected_lines(rows: list | None, body: str) -> list[tuple[int, str]] | None:
    if rows is None:
        return None
    raw_lines = body.splitlines()
    result: list[tuple[int, str]] = []
    for index, text in rows:
        if text == "!masked":
            raw = raw_lines[index]
            assert raw.strip(), f"line {index} is already blank"
            text = " " * len(raw)
        result.append((index, text))
    return result


def pairs(lines: list[md.MdLine] | None) -> list[tuple[int, str]] | None:
    if lines is None:
        return None
    return [(line.index, line.text) for line in lines]


class FixtureSuiteTests(unittest.TestCase):
    def test_every_fixture_file_has_an_entry(self) -> None:
        entries = load_expected()
        files = {entry["file"] for entry in entries if "file" in entry}
        on_disk = {path.name for path in FIXTURES.glob("*.md")}
        self.assertEqual(files, on_disk)

    def test_fixture_sections_ranges_countable_and_findings(self) -> None:
        for entry in load_expected():
            with self.subTest(fixture=entry["id"]):
                self.assert_fixture(entry)

    def assert_fixture(self, entry: dict) -> None:
        source_id = entry.get("same_as", entry["id"])
        source = next(item for item in load_expected() if item["id"] == source_id)
        body = fixture_body(entry)
        heading = source["heading"]
        lines = md.scan(body)
        if "section" in source or "section_present" in source:
            section = md.section(lines, heading)
            if "section" in source:
                self.assertEqual(pairs(section), expected_lines(source["section"], body))
            else:
                self.assertEqual(section is not None, source["section_present"])
            if "countable" in source:
                section_lines = md.section(lines, heading)
                self.assertEqual(section_lines is not None, True)
                self.assertEqual(
                    [line.text for line in md.countable(section_lines)],
                    source["countable"],
                )
            self.assertEqual(runtime_check_body(body), source["runtime_findings"])
        if "range" in source or "range_present" in source:
            section_range = md.section_range(lines, heading)
            if "range" in source:
                self.assertEqual(pairs(section_range), expected_lines(source["range"], body))
            else:
                self.assertEqual(section_range is not None, source["range_present"])
            self.assertEqual(blast_check_body(body), source["blast_findings"])


class ScanFlagTests(unittest.TestCase):
    def test_scan_line_identity_and_masking(self) -> None:
        body = "alpha <!-- hidden\r\nbeta --> gamma\r\ndelta <!-- tail\r\nepsilon"
        lines = md.scan(body)
        self.assertEqual([line.index for line in lines], [0, 1, 2, 3])
        self.assertEqual([line.raw for line in lines], ["alpha <!-- hidden", "beta --> gamma", "delta <!-- tail", "epsilon"])
        self.assertEqual(
            [line.text for line in lines],
            ["alpha " + " " * 11, " " * 8 + " gamma", "delta " + " " * 9, " " * 7],
        )
        self.assertEqual([line.in_fence for line in lines], [False, False, False, False])
        self.assertEqual([line.quoted for line in lines], [False, False, False, False])
        self.assertEqual([line.indented_code for line in lines], [False, True, False, False])

    def test_scan_fence_flags_and_fence_character_slice(self) -> None:
        body = "`````python\ninner <!-- text\n```\n`````\nafter\n~~~\ninside tilde\n~~~\nafter tilde"
        lines = md.scan(body)
        self.assertEqual(
            [line.in_fence for line in lines],
            [True, True, True, True, False, True, True, True, False],
        )
        self.assertEqual(lines[1].text, "inner <!-- text")
        self.assertEqual(pairs(md.visible(lines)), [(4, "after"), (8, "after tilde")])

    def test_scan_quote_and_indent_flags(self) -> None:
        body = "> quoted\n   > indented quote\n    code\n   three\n>\n>    four after marker\n>     five after marker\n>>    double marker"
        lines = md.scan(body)
        self.assertEqual(
            [line.quoted for line in lines],
            [True, True, False, False, True, True, True, True],
        )
        self.assertEqual(
            [line.indented_code for line in lines],
            [False, False, True, False, False, False, True, False],
        )

    def test_scan_fence_inside_blockquote_is_not_tracked(self) -> None:
        lines = md.scan("> ```\n> # inside\n> ```\nafter")
        self.assertEqual([line.in_fence for line in lines], [False, False, False, False])

    def test_scan_tab_indented_opener_and_closer(self) -> None:
        lines = md.scan("\t```\nhidden\n\t```\nafter")
        self.assertEqual([line.in_fence for line in lines], [True, True, True, False])
        self.assertEqual(lines[1].indented_code, False)

    def test_mdline_is_frozen(self) -> None:
        line = md.scan("text")[0]
        with self.assertRaises(FrozenInstanceError):
            line.text = "changed"


class MaskingRuleTests(unittest.TestCase):
    def test_mask_line_comment_variants(self) -> None:
        cases = [
            ("plain text", "plain text"),
            ("a <!-- b --> c", "a " + " " * 10 + " c"),
            ("<!-- a <!-- b --> c -->", " " * 17 + " c -->"),
            ("start <!-- unclosed", "start " + " " * 13),
            ("`<!--`", "`<!--`"),
            ("``<!--`` tail", "``<!--`` tail"),
            ("`<!--` <!-- real -->", "`<!--` " + " " * 13),
            ("` <!--", "` " + " " * 4),
            ("<!-- -->tail", " " * 8 + "tail"),
            ("a <!--\tb --> c", "a " + " " * 10 + " c"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(md.scan(raw)[0].text, expected)

    def test_multiline_comment_keeps_line_identity(self) -> None:
        body = "## Verification evidence <!--\n- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n-->\n- Local build runtime: N/A (no build step)"
        lines = md.scan(body)
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0].text, "## Verification evidence " + " " * 4)
        self.assertEqual(lines[1].text, " " * len("- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)"))
        self.assertEqual(lines[2].text, " " * 3)
        self.assertEqual(lines[3].text, "- Local build runtime: N/A (no build step)")
        section = md.section(lines, "## Verification evidence")
        self.assertEqual(pairs(section), [(1, lines[1].text), (2, "   "), (3, "- Local build runtime: N/A (no build step)")])


class MaskLoopBoundTests(unittest.TestCase):
    """Every scan step consumes at least one character, so a bound of
    len(line) + 1 iterations always finishes the scan on valid input.
    These cases pin the iteration counts that kill bound mutations."""

    def test_many_alternating_spans_and_comments_on_one_line(self) -> None:
        line = "`x` <!--y--> " * 20 + "tail"
        expected = ("`x` " + " " * 8 + " ") * 20 + "tail"
        self.assertEqual(md._mask_line_comments(line, False), (expected, False))
        self.assertEqual(md.scan(line)[0].text, expected)

    def test_many_back_to_back_comments_on_one_line(self) -> None:
        line = "<!--a-->" * 40
        self.assertEqual(md._mask_line_comments(line, False), (" " * len(line), False))

    def test_close_at_end_of_line_then_final_scan_step(self) -> None:
        line = "`s` " + "<!--c-->" * 15
        expected = "`s` " + " " * (len(line) - 4)
        self.assertEqual(md._mask_line_comments(line, False), (expected, False))

    def test_comment_open_at_end_of_line_uses_last_allowed_step(self) -> None:
        line = "`s` " * 10 + "<!--"
        expected = "`s` " * 10 + " " * 4
        self.assertEqual(md._mask_line_comments(line, False), (expected, True))

    def test_single_unmatched_backtick_exhausts_step_bound(self) -> None:
        self.assertEqual(md._mask_line_comments("`", False), ("`", False))
        self.assertEqual(md._mask_line_comments("", False), ("", False))
        self.assertEqual(md._mask_line_comments("", True), ("", True))
        self.assertEqual(md.scan("`")[0].text, "`")

    def test_bare_backticks_need_one_step_per_character(self) -> None:
        for length in (2, 5, 40):
            with self.subTest(length=length):
                line = "`" * length
                self.assertEqual(md._mask_line_comments(line, False), (line, False))
                self.assertEqual(md.scan(line)[0].text, line)


class SectionRuleTests(unittest.TestCase):
    def test_section_and_range_empty_when_heading_at_eof(self) -> None:
        lines = md.scan("## Verification evidence")
        self.assertEqual(md.section(lines, "## Verification evidence"), [])
        self.assertEqual(md.section_range(lines, "## Verification evidence"), [])

    def test_section_and_range_none_without_heading(self) -> None:
        lines = md.scan("no heading here\n")
        self.assertIsNone(md.section(lines, "## Verification evidence"))
        self.assertIsNone(md.section_range(lines, "## Verification evidence"))

    def test_heading_match_is_stripped_and_case_insensitive(self) -> None:
        lines = md.scan("  ## VERIFICATION EVIDENCE  \nbody line")
        self.assertEqual(pairs(md.section(lines, "## Verification evidence")), [(1, "body line")])

    def test_heading_with_four_spaces_is_indented_code(self) -> None:
        lines = md.scan("    ## Verification evidence\nbody line")
        self.assertIsNone(md.section(lines, "## Verification evidence"))
        self.assertIsNone(md.section_range(lines, "## Verification evidence"))

    def test_quoted_heading_does_not_match(self) -> None:
        lines = md.scan("> ## Verification evidence\nbody line")
        self.assertIsNone(md.section(lines, "## Verification evidence"))

    def test_section_end_headings(self) -> None:
        body = "## Verification evidence\nfirst\n# level one ends\nsecond"
        self.assertEqual(pairs(md.section(md.scan(body), "## Verification evidence")), [(1, "first")])
        body = "## Verification evidence\nfirst\n## level two ends\nsecond"
        self.assertEqual(pairs(md.section(md.scan(body), "## Verification evidence")), [(1, "first")])
        body = "## Verification evidence\nfirst\n### level three does not end\nsecond"
        self.assertEqual(
            pairs(md.section(md.scan(body), "## Verification evidence")),
            [(1, "first"), (2, "### level three does not end"), (3, "second")],
        )

    def test_indented_heading_line_does_not_end_section(self) -> None:
        body = "## Verification evidence\nfirst\n    ## indented heading\nsecond"
        self.assertEqual(
            pairs(md.section(md.scan(body), "## Verification evidence")),
            [(1, "first"), (2, "    ## indented heading"), (3, "second")],
        )

    def test_range_keeps_fences_and_indent_section_drops_fences(self) -> None:
        body = "## Blast radius\n```\nfile list\n```\n    indented line"
        lines = md.scan(body)
        self.assertEqual(
            pairs(md.section_range(lines, "## Blast radius")),
            [(1, "```"), (2, "file list"), (3, "```"), (4, "    indented line")],
        )
        self.assertEqual(
            pairs(md.section(lines, "## Blast radius")),
            [(4, "    indented line")],
        )

    def test_countable_drops_indented_code_only(self) -> None:
        body = "    indented\n   three\n> quoted\n>     quoted indented\nplain"
        lines = md.scan(body)
        self.assertEqual(
            [line.text for line in md.countable(lines)],
            ["   three", "> quoted", "plain"],
        )

    def test_visible_drops_fence_lines_and_fenced_lines(self) -> None:
        body = "before\n```\ninside\n```\nafter"
        self.assertEqual(
            pairs(md.visible(md.scan(body))),
            [(0, "before"), (4, "after")],
        )


class FenceRuleTests(unittest.TestCase):
    def test_closing_fence_must_match_character_and_length(self) -> None:
        self.assertEqual([line.in_fence for line in md.scan("````\n```\nstill inside\n````\nafter")], [True, True, True, True, False])
        self.assertEqual([line.in_fence for line in md.scan("~~~\n```\nstill inside\n~~~\nafter")], [True, True, True, True, False])
        self.assertEqual([line.in_fence for line in md.scan("```\n~~~\n```\nafter")], [True, True, True, False])

    def test_closing_fence_with_info_string_does_not_close(self) -> None:
        self.assertEqual([line.in_fence for line in md.scan("```\n```python\nstill inside")], [True, True, True])
        self.assertEqual([line.in_fence for line in md.scan("```\n``` \t\nafter")], [True, True, False])

    def test_opener_indent_zero_to_three_spaces_or_one_tab(self) -> None:
        for indent in ("", " ", "  ", "   ", "\t"):
            with self.subTest(indent=indent):
                lines = md.scan(indent + "```\nhidden\n" + indent + "```\nafter")
                self.assertEqual([line.in_fence for line in lines], [True, True, True, False])
        lines = md.scan("    ```\n    text\nafter")
        self.assertEqual([line.in_fence for line in lines], [False, False, False])
        self.assertEqual([line.indented_code for line in lines], [True, True, False])

    def test_backtick_in_info_string_still_opens(self) -> None:
        lines = md.scan("```python `code`\nhidden\n```\nafter")
        self.assertEqual([line.in_fence for line in lines], [True, True, True, False])

    def test_unclosed_fence_hides_to_end(self) -> None:
        lines = md.scan("```\nhidden\nmore hidden")
        self.assertEqual([line.in_fence for line in lines], [True, True, True])
        self.assertEqual(md.visible(lines), [])

    def test_comment_opener_inside_fence_is_literal(self) -> None:
        lines = md.scan("```\n<!--\n```\nvisible <!--\nhidden")
        self.assertEqual(lines[1].text, "<!--")
        self.assertEqual([line.in_fence for line in lines], [True, True, True, False, False])
        self.assertEqual(lines[3].text, "visible " + " " * 4)
        self.assertEqual(lines[4].text, " " * 6)

    def test_fence_character_and_length_three_characters(self) -> None:
        lines = md.scan("```\n``\n```\nafter\n~~~\n~~\n~~~\nafter tilde")
        self.assertEqual(
            [line.in_fence for line in lines],
            [True, True, True, False, True, True, True, False],
        )
        self.assertEqual(lines[1].text, "``")
        self.assertEqual(lines[5].text, "~~")

    def test_fence_character_and_length_five_characters(self) -> None:
        lines = md.scan("`````\n````\n`````\nafter\n~~~~~\n~~~~\n~~~~~\nafter tilde")
        self.assertEqual(
            [line.in_fence for line in lines],
            [True, True, True, False, True, True, True, False],
        )
        self.assertEqual(lines[1].text, "````")
        self.assertEqual(lines[5].text, "~~~~")

    def test_comment_in_fence_info_string_does_not_leak(self) -> None:
        for marker in ("```", "~~~", "`````", "~~~~~"):
            with self.subTest(marker=marker):
                lines = md.scan(marker + " <!--\ninner <!--\n" + marker + "\nafter <!--\nhidden")
                self.assertEqual(
                    [line.in_fence for line in lines], [True, True, True, False, False]
                )
                self.assertEqual(lines[0].text, marker + " <!--")
                self.assertEqual(lines[1].text, "inner <!--")
                self.assertEqual(lines[3].text, "after " + " " * 4)
                self.assertEqual(lines[4].text, " " * 6)

    def test_comment_close_in_fence_info_string_does_not_leak(self) -> None:
        lines = md.scan("``` -->\ninner\n```\nafter")
        self.assertEqual([line.in_fence for line in lines], [True, True, True, False])
        self.assertEqual(lines[0].text, "``` -->")
        self.assertEqual(lines[3].text, "after")


class IsIndentedCodeTests(unittest.TestCase):
    def test_is_indented_code_rule(self) -> None:
        cases = [
            ("    code", True),
            ("   three", False),
            ("plain", False),
            ("    ", False),
            (">     quoted indented", True),
            (">    four after marker", False),
            (" >     quoted indented", True),
        ]
        for line, expected in cases:
            with self.subTest(line=line):
                self.assertEqual(md.is_indented_code(line), expected)

    def test_many_blockquote_markers_before_indented_text(self) -> None:
        self.assertEqual(md.is_indented_code(">" * 60 + "     code"), True)
        self.assertEqual(md.is_indented_code(">" * 60 + "    four"), False)
        self.assertEqual(md.is_indented_code(">" * 60), False)
        self.assertEqual(md.is_indented_code("> > >     code"), True)

    def test_marker_strip_bound_matches_line_length(self) -> None:
        self.assertEqual(md.is_indented_code(">" * 60 + " "), False)
        self.assertEqual(md.is_indented_code(">" * 200 + "     code"), True)
        self.assertEqual(md.is_indented_code("> " * 60 + "    code"), True)
        self.assertEqual(md.is_indented_code("> " * 60 + "   code"), False)


class CodeSpanAfterTextTests(unittest.TestCase):
    def test_span_after_text_keeps_comment_opener_literal(self) -> None:
        body = (
            "## Verification evidence\n\nsee `<!--` here\n"
            "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
            "- Local build runtime: N/A (no build step)\n"
        )
        lines = md.scan(body)
        self.assertEqual(lines[2].text, "see `<!--` here")
        self.assertEqual(lines[3].text, "- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)")
        self.assertEqual(lines[4].text, "- Local build runtime: N/A (no build step)")
        self.assertEqual(runtime_check_body(body), [])

    def test_blast_span_after_text_keeps_content_visible(self) -> None:
        body = (
            "## Blast radius\n\nCallers see `<!--` as literal text here.\n"
            "Callers in other repos copy this checker.\n"
        )
        lines = md.scan(body)
        self.assertEqual(lines[2].text, "Callers see `<!--` as literal text here.")
        self.assertEqual(lines[3].text, "Callers in other repos copy this checker.")
        self.assertEqual(blast_check_body(body), [])

    def test_unmatched_run_after_text_starts_comment(self) -> None:
        body = "see ` unmatched <!--\n- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)\n"
        lines = md.scan(body)
        self.assertEqual(lines[0].text, "see ` unmatched     ")
        self.assertEqual(lines[1].text, " " * len("- Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)"))
        self.assertEqual(md.scan("see `` unmatched <!--")[0].text, "see `` unmatched     ")

    def test_real_comment_after_span_after_text_is_masked(self) -> None:
        body = "see `<!--` here <!-- hidden\ntail --> visible\n"
        lines = md.scan(body)
        self.assertEqual(lines[0].text, "see `<!--` here " + " " * 11)
        self.assertEqual(lines[1].text, " " * 8 + " visible")


if __name__ == "__main__":
    unittest.main()
