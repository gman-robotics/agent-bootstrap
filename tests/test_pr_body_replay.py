"""Tests for scripts/pr_body_replay.py (GMA-783 saved-record replay)."""

from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.pr_body_replay import (
    ROLLOUT_AT,
    RecordResult,
    _fmt_round,
    _missing_expect_keys,
    _restamp_entries,
    _restamp_record_ok,
    _verdict_unknowns,
    evaluate_all,
    evaluate_record,
    format_json,
    format_text,
    load_expect,
    load_linear_items,
    load_records,
    main,
    parse_args,
    parse_utc,
    parse_verdict,
    pick_verdict,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "pr_body_replay"
SYNTHETIC = FIXTURES / "synthetic.json"
LINEAR = FIXTURES / "linear.json"

DOC_URL = "https://linear.app/example-org/document/example-plan-abc123"
LESSON_URL = "https://example.com/lessons/example-lesson"
NOTE_URL = "https://linear.app/example-org/issue/EX-1/example-slug#comment-abc123"

GOOD_BODY = (
    "Tier: T1\n"
    "Models: example-model implementer, example-model reviewer\n"
    "Linear: https://linear.app/example-org/issue/EX-1\n"
    "Summary: synthetic change\n"
    "Gates: N/A (synthetic)\n"
    f"Plan-doc: {DOC_URL}\n"
    f"Lesson: {LESSON_URL}\n"
    "Review-round: 2/2\n"
)


def verdict_line(round_no: int, cap: int, sha: str = "abcdef1") -> str:
    return f"Verdict: APPROVE @{sha} (round {round_no}/{cap}, example-model high)"


def record(**overrides) -> dict:
    base = {
        "repo": "example-org/example-repo",
        "number": 1,
        "merged_at": "2026-12-29T08:00:00Z",
        "body": GOOD_BODY,
    }
    base.update(overrides)
    return base


def run_main(argv: list[str]) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exit_err:  # argparse must be caught inside main
            code = exit_err.code if isinstance(exit_err.code, int) else 2
    return code, out.getvalue() + err.getvalue()


def write_json(payload: object) -> Path:
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".json", delete=False, encoding="utf-8"
    )
    with handle:
        json.dump(payload, handle)
    return Path(handle.name)


class LoadRecordsTests(unittest.TestCase):
    def test_valid_file_loads(self) -> None:
        records = load_records(SYNTHETIC)
        self.assertGreaterEqual(len(records), 5)

    def test_fixture_verdict_lines_parse(self) -> None:
        """A non-hex sha makes parse_verdict drop the verdict silently."""
        for path in sorted(FIXTURES.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for rec in data.get("records", []):
                for entry in rec.get("verdicts", []):
                    self.assertIsNotNone(parse_verdict(entry["line"]), (path.name, entry["line"]))

    def test_missing_file_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            load_records(FIXTURES / "does-not-exist.json")

    def test_bad_json_raises_value_error(self) -> None:
        path = write_json([])
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_records(path)

    def test_wrong_version_raises(self) -> None:
        with self.assertRaises(ValueError):
            load_records(write_json({"version": 2, "records": []}))

    def test_records_must_be_list(self) -> None:
        with self.assertRaises(ValueError):
            load_records(write_json({"version": 1, "records": {}}))

    def test_required_keys_and_types(self) -> None:
        for bad in (
            {"repo": 5, "number": 1, "merged_at": None, "body": "x"},
            {"repo": "a/b", "number": "1", "merged_at": None, "body": "x"},
            {"repo": "a/b", "number": True, "merged_at": None, "body": "x"},
            {"repo": "a/b", "number": 1, "merged_at": 5, "body": "x"},
            {"repo": "a/b", "number": 1, "merged_at": "not-a-time", "body": "x"},
            {"repo": "a/b", "number": 1, "merged_at": None, "body": None},
            {"number": 1, "merged_at": None, "body": "x"},
            {"repo": "a/b", "number": 1, "body": "x"},
        ):
            with self.assertRaises(ValueError, msg=str(bad)):
                load_records(write_json({"version": 1, "records": [bad]}))

    def test_optional_verdicts_shape(self) -> None:
        good = record(verdicts=[{"line": verdict_line(1, 2), "created_at": "2026-12-28T10:00:00Z"}])
        self.assertEqual(len(load_records(write_json({"version": 1, "records": [good]}))), 1)
        for bad_verdicts in ([5], [{"line": 5}], [{}], "x"):
            with self.assertRaises(ValueError, msg=str(bad_verdicts)):
                load_records(
                    write_json({"version": 1, "records": [record(verdicts=bad_verdicts)]})
                )

    def test_first_commit_at_type(self) -> None:
        with self.assertRaises(ValueError):
            load_records(
                write_json({"version": 1, "records": [record(first_commit_at=5)]})
            )

    def test_record_itself_must_be_object(self) -> None:
        with self.assertRaises(ValueError):
            load_records(write_json({"version": 1, "records": [5]}))

    def test_valid_first_commit_at_loads(self) -> None:
        rec = record(first_commit_at="2026-12-28T09:00:00Z")
        records = load_records(write_json({"version": 1, "records": [rec]}))
        self.assertEqual(len(records), 1)

    def test_naive_timestamp_strings_raise(self) -> None:
        for overrides in (
            {"merged_at": "2026-12-29T08:00:00"},
            {"first_commit_at": "2026-12-28T09:00:00"},
        ):
            with self.assertRaises(ValueError, msg=str(overrides)):
                load_records(write_json({"version": 1, "records": [record(**overrides)]}))


class PickVerdictTests(unittest.TestCase):
    def test_earliest_over_cap_wins(self) -> None:
        entries = [
            {"line": verdict_line(3, 2), "created_at": "2026-12-28T12:00:00Z"},
            {"line": verdict_line(1, 2), "created_at": "2026-12-28T10:00:00Z"},
            {"line": verdict_line(3, 2, "bcdef02"), "created_at": "2026-12-28T11:00:00Z"},
        ]
        round_no, cap, created = pick_verdict(entries)
        self.assertEqual((round_no, cap), (3, 2))
        self.assertEqual(created.isoformat(), "2026-12-28T11:00:00+00:00")

    def test_highest_round_when_none_over_cap(self) -> None:
        entries = [
            {"line": verdict_line(1, 2), "created_at": "2026-12-28T10:00:00Z"},
            {"line": verdict_line(2, 2), "created_at": "2026-12-28T11:00:00Z"},
        ]
        round_no, cap, _ = pick_verdict(entries)
        self.assertEqual((round_no, cap), (2, 2))

    def test_unparsable_lines_ignored(self) -> None:
        entries = [
            {"line": "Verdict: maybe", "created_at": "2026-12-28T10:00:00Z"},
            {"line": verdict_line(2, 2), "created_at": "2026-12-28T11:00:00Z"},
        ]
        round_no, cap, _ = pick_verdict(entries)
        self.assertEqual((round_no, cap), (2, 2))

    def test_no_usable_verdicts_is_unknown(self) -> None:
        self.assertEqual(pick_verdict([]), (None, None, None))
        self.assertEqual(
            pick_verdict([{"line": "not a verdict", "created_at": "2026-12-28T10:00:00Z"}]),
            (None, None, None),
        )


class EvaluateRecordTests(unittest.TestCase):
    def test_record_verdicts_override_body_round(self) -> None:
        body = GOOD_BODY.replace("Review-round: 2/2", "Review-round: 1/2")
        rec = record(
            body=body,
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T11:00:00Z"}],
        )
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual((result.round, result.cap, result.source), (3, 2, "record"))
        self.assertEqual(result.flags, ["Cap+1"])

    def test_record_verdicts_satisfy_cap_plus_one(self) -> None:
        rec = record(
            body=GOOD_BODY + f"Cap+1: {NOTE_URL}\n",
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T11:00:00Z"}],
        )
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, [])

    def test_no_verdicts_uses_body(self) -> None:
        rec = record(body=GOOD_BODY.replace("Review-round: 2/2", "Review-round: 3/2"))
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual((result.round, result.cap, result.source), (3, 2, "body"))
        self.assertEqual(result.flags, ["Cap+1"])

    def test_no_round_anywhere_is_unknown(self) -> None:
        rec = record(body=GOOD_BODY.replace("Review-round: 2/2\n", ""))
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.round)
        self.assertNotIn("Cap+1", result.flags)

    def test_unparsable_verdicts_fall_back_to_body(self) -> None:
        rec = record(verdicts=[{"line": "garbage", "created_at": "2026-12-28T11:00:00Z"}])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.source, "body")

    def test_empty_body_with_over_cap_verdict_flags_cap(self) -> None:
        rec = record(
            body="",
            merged_at="2026-12-24T08:00:00Z",
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-23T11:00:00Z"}],
        )
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual((result.round, result.cap, result.source), (3, 2, "record"))
        self.assertEqual(result.flags, ["Cap+1"])

    def test_empty_body_with_under_cap_verdict_has_no_cap_flag(self) -> None:
        rec = record(
            body="  \n",
            merged_at="2026-12-24T08:00:00Z",
            verdicts=[{"line": verdict_line(2, 2), "created_at": "2026-12-23T11:00:00Z"}],
        )
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.source, "record")

    def test_empty_body_without_verdicts_has_no_findings(self) -> None:
        rec = record(body="", merged_at="2026-12-24T08:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.source, "unknown")

    def test_empty_body_after_rollout_flags_plan_doc_and_lesson(self) -> None:
        rec = record(body="", merged_at="2026-12-30T07:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, ["Lesson", "Plan-doc"])


class RolloutTests(unittest.TestCase):
    NO_FIELDS_BODY = GOOD_BODY.replace(f"Plan-doc: {DOC_URL}\n", "").replace(
        f"Lesson: {LESSON_URL}\n", ""
    )

    def test_before_rollout_skips_plan_doc_and_lesson(self) -> None:
        rec = record(body=self.NO_FIELDS_BODY, merged_at="2026-12-29T06:59:59Z")
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, [])

    def test_before_rollout_skips_duplicate_plan_doc_and_lesson_warnings(self) -> None:
        body = GOOD_BODY + f"Plan-doc: {DOC_URL}\nLesson: {LESSON_URL}\n"
        rec = record(body=body, merged_at="2026-12-25T08:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.rules, [])

    def test_at_rollout_checks_fields(self) -> None:
        rec = record(body=self.NO_FIELDS_BODY, merged_at="2026-12-29T07:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, ["Lesson", "Plan-doc"])

    def test_after_rollout_checks_fields(self) -> None:
        rec = record(body=self.NO_FIELDS_BODY, merged_at="2026-12-30T07:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, ["Lesson", "Plan-doc"])

    def test_null_merged_at_checks_fields(self) -> None:
        rec = record(body=self.NO_FIELDS_BODY, merged_at=None)
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, ["Lesson", "Plan-doc"])

    def test_rollout_override(self) -> None:
        from datetime import datetime, timezone

        later = datetime(2027, 1, 5, 7, 0, tzinfo=timezone.utc)
        rec = record(body=self.NO_FIELDS_BODY, merged_at="2026-12-30T07:00:00Z")
        self.assertEqual(evaluate_record(rec, later, None).flags, [])

    def test_fields_3_and_4_checked_before_rollout(self) -> None:
        rec = record(
            body=self.NO_FIELDS_BODY + "Card t130u decided elsewhere.\n",
            merged_at="2026-12-23T07:00:00Z",
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-22T11:00:00Z"}],
        )
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, ["Cap+1", "Tom-decision"])


class TimeCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.items = load_linear_items(LINEAR)

    def over_cap_record(self, **overrides) -> dict:
        base = record(
            body=GOOD_BODY + f"Cap+1: {NOTE_URL}\n",
            first_commit_at="2026-12-28T09:00:00Z",
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T11:00:00Z"}],
        )
        base.update(overrides)
        return base

    def test_document_before_first_commit_passes(self) -> None:
        result = evaluate_record(self.over_cap_record(), ROLLOUT_AT, self.items)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.unknowns, [])

    def test_document_equal_to_first_commit_flags(self) -> None:
        rec = self.over_cap_record(first_commit_at="2026-12-28T08:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertIn("Plan-doc", result.flags)

    def test_document_after_first_commit_flags(self) -> None:
        rec = self.over_cap_record(first_commit_at="2026-12-28T07:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertIn("Plan-doc", result.flags)

    def test_missing_document_is_unknown(self) -> None:
        rec = self.over_cap_record(
            body=GOOD_BODY.replace(DOC_URL, DOC_URL + "-missing") + f"Cap+1: {NOTE_URL}\n"
        )
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertNotIn("Plan-doc", result.flags)
        self.assertTrue(any(field == "Plan-doc" for field, _ in result.unknowns))

    def test_missing_first_commit_is_unknown(self) -> None:
        rec = self.over_cap_record()
        del rec["first_commit_at"]
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertNotIn("Plan-doc", result.flags)
        self.assertTrue(any(field == "Plan-doc" for field, _ in result.unknowns))

    def test_note_before_verdict_passes(self) -> None:
        result = evaluate_record(self.over_cap_record(), ROLLOUT_AT, self.items)
        self.assertNotIn("Cap+1", result.flags)

    def test_note_equal_to_verdict_flags(self) -> None:
        rec = self.over_cap_record(
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T10:30:00Z"}]
        )
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertIn("Cap+1", result.flags)

    def test_note_after_verdict_flags(self) -> None:
        rec = self.over_cap_record(
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T09:30:00Z"}]
        )
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertIn("Cap+1", result.flags)

    def test_missing_note_time_is_unknown(self) -> None:
        rec = self.over_cap_record(
            body=GOOD_BODY
            + "Cap+1: https://linear.app/example-org/issue/EX-1/example-slug#comment-zzz999\n"
        )
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertNotIn("Cap+1", result.flags)
        self.assertTrue(any(field == "Cap+1" for field, _ in result.unknowns))

    def test_no_linear_items_means_no_time_checks(self) -> None:
        rec = self.over_cap_record(first_commit_at="2026-12-28T07:00:00Z")
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.unknowns, [])

    def test_plan_doc_time_skipped_before_rollout(self) -> None:
        rec = self.over_cap_record(
            merged_at="2026-12-24T07:00:00Z", first_commit_at="2026-12-28T07:00:00Z"
        )
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        self.assertNotIn("Plan-doc", result.flags)
        self.assertFalse(any(field == "Plan-doc" for field, _ in result.unknowns))

    def test_linear_items_bad_shape_raises(self) -> None:
        for payload in ({"version": 2, "items": []}, {"version": 1, "items": [5]}):
            with self.assertRaises(ValueError):
                load_linear_items(write_json(payload))

    def test_linear_items_missing_file_raises(self) -> None:
        with self.assertRaises(ValueError):
            load_linear_items(FIXTURES / "does-not-exist.json")

    def test_linear_items_bad_json_raises(self) -> None:
        path = write_json([])
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_linear_items(path)

    def test_linear_items_must_be_list(self) -> None:
        with self.assertRaises(ValueError):
            load_linear_items(write_json({"version": 1, "items": {}}))

    def test_linear_items_bad_rows_raise(self) -> None:
        doc_item = {"url": DOC_URL, "created_at": "2026-12-28T08:00:00Z"}
        bad_rows = (
            {},
            {"url": "https://example.com/not-linear", "created_at": "2026-12-28T08:00:00Z"},
            {"url": DOC_URL},
            {"url": DOC_URL, "created_at": "not-a-time"},
            {"created_at": "2026-12-28T08:00:00Z"},
            {"url": DOC_URL, "created_at": None},
            {"url": 5, "created_at": "2026-12-28T08:00:00Z"},
            {"url": ["https://linear.app/example-org/document/x"], "created_at": "2026-12-28T08:00:00Z"},
            {"url": "https://[x]/y", "created_at": "2026-12-28T08:00:00Z"},
        )
        for row in bad_rows:
            with self.assertRaises(ValueError, msg=str(row)):
                load_linear_items(write_json({"version": 1, "items": [row]}))
        self.assertEqual(len(load_linear_items(write_json({"version": 1, "items": [doc_item]}))), 1)

    def test_linear_items_maps_document_and_comment_keys(self) -> None:
        note_item = {"url": NOTE_URL, "created_at": "2026-12-28T10:30:00Z"}
        doc_item = {"url": DOC_URL, "created_at": "2026-12-28T08:00:00Z"}
        mapped = load_linear_items(write_json({"version": 1, "items": [doc_item, note_item]}))
        self.assertEqual(
            set(mapped),
            {
                ("document", "example-org", "example-plan-abc123"),
                ("comment", "EX-1", "abc123"),
            },
        )


class FmtRoundTests(unittest.TestCase):
    def result(self, round_no: int | None, cap: int | None) -> RecordResult:
        return RecordResult(
            repo="example-org/example-repo", number=1,
            round=round_no, cap=cap, source="record",
        )

    def test_half_known_round_is_unknown(self) -> None:
        self.assertEqual(_fmt_round(self.result(2, None)), "unknown")
        self.assertEqual(_fmt_round(self.result(None, 2)), "unknown")

    def test_known_round_formats_both_numbers(self) -> None:
        self.assertEqual(_fmt_round(self.result(2, 2)), "2/2")


class CliTests(unittest.TestCase):
    def test_text_output_shape(self) -> None:
        code, out = run_main(["--replay", str(SYNTHETIC)])
        self.assertEqual(code, 0)
        self.assertIn(
            "PR example-org/example-repo#1 round=2/2 source=body expected=- actual=-", out
        )
        self.assertIn(
            "FLAG example-org/example-repo#3 Cap+1: missing Linear CoS comment link", out
        )
        self.assertIn(
            "FLAG example-org/example-repo#4 Tom-decision: missing Tom decision comment link",
            out,
        )
        self.assertIn("SUMMARY records=5 flagged=2 flags=2 unknown=0 mismatch=0", out)
        self.assertNotIn("BASELINE", out)

    def test_json_output_shape(self) -> None:
        code, out = run_main(["--replay", str(SYNTHETIC), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(
            data["summary"],
            {"records": 5, "flagged": 2, "flags": 2, "unknown": 0, "mismatch": 0},
        )
        by_number = {row["number"]: row for row in data["records"]}
        self.assertEqual(by_number[3]["actual"], ["Cap+1"])
        self.assertEqual(by_number[3]["source"], "record")
        self.assertEqual(by_number[1]["actual"], [])

    def test_expect_match_and_mismatch(self) -> None:
        expect = write_json(
            {
                "example-org/example-repo#3": ["Cap+1"],
                "example-org/example-repo#1": ["Cap+1"],
            }
        )
        code, out = run_main(["--replay", str(SYNTHETIC), "--expect", str(expect), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        # #1 disagrees with its expectation; #4 is an unnamed record with a
        # false flag; every other record matches the empty expectation.
        self.assertEqual(data["summary"]["mismatch"], 2)
        by_number = {row["number"]: row for row in data["records"]}
        self.assertFalse(by_number[3]["mismatch"])
        self.assertTrue(by_number[1]["mismatch"])
        self.assertEqual(by_number[1]["expected"], ["Cap+1"])
        self.assertTrue(by_number[4]["mismatch"])
        self.assertFalse(by_number[5]["mismatch"])

    def test_expect_key_without_record_counts_as_mismatch(self) -> None:
        expect = write_json(
            {
                "example-org/example-repo#3": ["Cap+1"],
                "example-org/example-repo#4": ["Tom-decision"],
                "example-org/example-repo#99": ["Cap+1"],
            }
        )
        code, out = run_main(["--replay", str(SYNTHETIC), "--expect", str(expect), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["summary"]["mismatch"], 1)
        self.assertEqual(data["summary"]["records"], 5)
        self.assertFalse(any(row["mismatch"] for row in data["records"]))

    def test_expect_counts_false_flags_on_unnamed_records(self) -> None:
        expect = write_json(
            {
                "example-org/example-repo#3": ["Cap+1"],
                "example-org/example-repo#4": ["Tom-decision"],
            }
        )
        extra = record(
            number=6,
            merged_at="2026-12-25T08:00:00Z",
            body="Tier: T1\nSummary: pre-rollout card without a decision link.\nCard t130u.\n",
        )
        path = write_json(
            {"version": 1, "records": load_records(SYNTHETIC) + [extra]}
        )
        code, out = run_main(["--replay", str(path), "--expect", str(expect), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["summary"]["mismatch"], 1)
        by_number = {row["number"]: row for row in data["records"]}
        self.assertTrue(by_number[6]["mismatch"])
        self.assertEqual(by_number[6]["expected"], [])
        self.assertEqual(by_number[6]["actual"], ["Tom-decision"])

    def test_expect_covering_every_record_is_a_clean_pass(self) -> None:
        expect = write_json(
            {
                "example-org/example-repo#1": [],
                "example-org/example-repo#2": [],
                "example-org/example-repo#3": ["Cap+1"],
                "example-org/example-repo#4": ["Tom-decision"],
                "example-org/example-repo#5": [],
            }
        )
        code, out = run_main(["--replay", str(SYNTHETIC), "--expect", str(expect), "--format", "json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["summary"]["mismatch"], 0)

    def test_without_expect_flagged_records_never_count_as_mismatch(self) -> None:
        results = evaluate_all(load_records(SYNTHETIC), ROLLOUT_AT, None, None)
        self.assertTrue(any(result.flags for result in results))
        self.assertFalse(any(result.mismatch for result in results))

    def test_expect_empty_list_means_expect_no_flags(self) -> None:
        expect = write_json(
            {"example-org/example-repo#1": [], "example-org/example-repo#4": []}
        )
        code, out = run_main(["--replay", str(SYNTHETIC), "--expect", str(expect), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        # #4 disagrees with its explicit []; #3 is unnamed with a false flag.
        self.assertEqual(data["summary"]["mismatch"], 2)
        by_number = {row["number"]: row for row in data["records"]}
        self.assertFalse(by_number[1]["mismatch"])
        self.assertTrue(by_number[4]["mismatch"])

    def test_rollout_flag_moves_boundary(self) -> None:
        planted = FIXTURES / "planted-packet-95-lesson.json"
        code, out = run_main(
            ["--replay", str(planted), "--rollout", "2027-01-01T00:00:00Z", "--format", "json"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["records"][0]["actual"], [])

    def test_linear_json_unknown_reported(self) -> None:
        code, out = run_main(
            [
                "--replay", str(write_json({"version": 1, "records": [record()]})),
                "--linear-json", str(LINEAR),
                "--format", "json",
            ]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["summary"]["unknown"], 1)
        self.assertEqual(data["records"][0]["unknowns"][0]["field"], "Plan-doc")

    def test_text_unknown_line(self) -> None:
        code, out = run_main(
            [
                "--replay", str(write_json({"version": 1, "records": [record()]})),
                "--linear-json", str(LINEAR),
            ]
        )
        self.assertEqual(code, 0)
        self.assertIn("UNKNOWN example-org/example-repo#1 Plan-doc:", out)

    def test_bad_input_exits_zero_with_error_line(self) -> None:
        non_string_url = write_json(
            {"version": 1, "items": [{"url": 5, "created_at": "2026-12-28T08:00:00Z"}]}
        )
        for argv in (
            ["--replay", str(FIXTURES / "does-not-exist.json")],
            ["--replay", str(write_json({"version": 9, "records": []}))],
            ["--replay", str(SYNTHETIC), "--rollout", "not-a-time"],
            ["--replay", str(SYNTHETIC), "--expect", str(FIXTURES / "does-not-exist.json")],
            ["--replay", str(SYNTHETIC), "--linear-json", str(FIXTURES / "does-not-exist.json")],
            ["--replay", str(SYNTHETIC), "--linear-json", str(non_string_url)],
        ):
            code, out = run_main(argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("error:", out, argv)

    def test_malformed_body_url_replays_without_crash(self) -> None:
        rec = record(
            body=GOOD_BODY.replace(DOC_URL, "https://[x]/y").replace(LESSON_URL, "https://[x]"),
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T11:00:00Z"}],
        )
        path = write_json({"version": 1, "records": [rec]})
        code, out = run_main(["--replay", str(path), "--linear-json", str(LINEAR), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["records"][0]["actual"], ["Cap+1", "Lesson", "Plan-doc"])
        self.assertEqual(data["summary"]["mismatch"], 0)

    def test_overlong_verdict_digits_fall_back_to_body_round(self) -> None:
        huge = "9" * 5000
        rec = record(
            verdicts=[
                {
                    "line": f"Verdict: APPROVE @abcdef1 (round {huge}/2, example-model high)",
                    "created_at": "2026-12-28T11:00:00Z",
                }
            ],
        )
        path = write_json({"version": 1, "records": [rec]})
        code, out = run_main(["--replay", str(path), "--format", "json"])
        self.assertEqual(code, 0)
        row = json.loads(out)["records"][0]
        self.assertEqual((row["round"], row["cap"], row["source"]), (2, 2, "body"))
        self.assertEqual(row["actual"], [])

    def test_bad_flag_exits_zero(self) -> None:
        code, out = run_main(["--replay", str(SYNTHETIC), "--bogus"])
        self.assertEqual(code, 0)
        self.assertIn("error:", out)

    def test_expect_bad_shape_exits_zero(self) -> None:
        code, out = run_main(
            ["--replay", str(SYNTHETIC), "--expect", str(write_json({"a#1": "Cap+1"}))]
        )
        self.assertEqual(code, 0)
        self.assertIn("error:", out)

    def test_output_never_quotes_body_text(self) -> None:
        marker = "sentinel-body-text-42"
        rec = record(body=f"Plan-doc: {marker}\nLesson: {marker}\n{marker}\n")
        path = write_json({"version": 1, "records": [rec]})
        for fmt in ("text", "json"):
            code, out = run_main(["--replay", str(path), "--format", fmt])
            self.assertEqual(code, 0)
            self.assertNotIn(marker, out)
            self.assertNotIn("Tier:", out)

    def test_replay_flag_is_required(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            parse_args([])
        self.assertEqual(caught.exception.code, 2)

    def test_missing_replay_flag_exits_zero_with_error_line(self) -> None:
        code, out = run_main([])
        self.assertEqual(code, 0)
        self.assertIn("error: bad replay arguments (exit 2)", out)

    def test_none_argv_reads_sys_argv_after_program_name(self) -> None:
        argv = ["advisory_pr_body_format.py", "--replay", str(SYNTHETIC)]
        with patch.object(sys, "argv", argv):
            code, out = run_main(None)
        self.assertEqual(code, 0)
        self.assertIn("SUMMARY records=5 flagged=2 flags=2 unknown=0 mismatch=0", out)


class PlantedReplayTests(unittest.TestCase):
    def test_planted_packet_95_flags_lesson(self) -> None:
        code, out = run_main(
            ["--replay", str(FIXTURES / "planted-packet-95-lesson.json"), "--format", "json"]
        )
        self.assertEqual(code, 0)
        row = json.loads(out)["records"][0]
        self.assertEqual(row["repo"], "example-org/packet")
        self.assertEqual(row["number"], 95)
        self.assertEqual(row["actual"], ["Lesson"])

    def test_planted_gville_109_flags_lesson(self) -> None:
        code, out = run_main(
            ["--replay", str(FIXTURES / "planted-gville-109-lesson.json"), "--format", "json"]
        )
        self.assertEqual(code, 0)
        row = json.loads(out)["records"][0]
        self.assertEqual(row["repo"], "example-org/gville")
        self.assertEqual(row["number"], 109)
        self.assertEqual(row["actual"], ["Lesson"])

    def test_test_ids_fixture_has_no_tom_decision_flag(self) -> None:
        code, out = run_main(["--replay", str(SYNTHETIC), "--format", "json"])
        self.assertEqual(code, 0)
        by_number = {row["number"]: row for row in json.loads(out)["records"]}
        self.assertEqual(by_number[5]["actual"], [])


class ExpectLoaderTests(unittest.TestCase):
    def test_valid_expect_loads(self) -> None:
        expect = load_expect(write_json({"a/b#1": ["Cap+1"]}))
        self.assertEqual(expect, {"a/b#1": ["Cap+1"]})

    def test_bad_expect_shapes_raise(self) -> None:
        for payload in ([], {"a/b#1": "Cap+1"}, {"a/b#1": [5]}):
            with self.assertRaises(ValueError):
                load_expect(write_json(payload))


class VerdictUnknownTests(unittest.TestCase):
    """A2/A3: bad times and unreadable lines report UNKNOWN Verdict."""

    def untimed_pair(self) -> list[dict]:
        return [
            {"line": verdict_line(3, 2)},
            {"line": verdict_line(3, 2, "bcdef02"), "created_at": "2026-12-28T11:00:00Z"},
        ]

    def test_missing_verdict_time_is_unknown(self) -> None:
        rec = record(verdicts=[{"line": verdict_line(2, 2)}])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn(("Verdict", "verdict entry 1 has a missing or bad created_at"),
                      result.unknowns)

    def test_bad_verdict_time_is_unknown(self) -> None:
        rec = record(verdicts=[{"line": verdict_line(2, 2), "created_at": "not-a-time"}])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn(("Verdict", "verdict entry 1 has a missing or bad created_at"),
                      result.unknowns)

    def test_untimed_over_cap_verdict_blocks_cap_note_pass(self) -> None:
        items = load_linear_items(LINEAR)
        rec = record(
            body=GOOD_BODY + f"Cap+1: {NOTE_URL}\n",
            first_commit_at="2026-12-28T09:00:00Z",
            verdicts=self.untimed_pair(),
        )
        result = evaluate_record(rec, ROLLOUT_AT, items)
        self.assertEqual((result.round, result.cap, result.source), (3, 2, "record"))
        self.assertNotIn("Cap+1", result.flags)
        self.assertIn(("Cap+1", "note or over-cap verdict time missing from linear json"),
                      result.unknowns)
        self.assertIn(("Verdict", "verdict entry 1 has a missing or bad created_at"),
                      result.unknowns)
        self.assertEqual(
            pick_verdict(self.untimed_pair()),
            (3, 2, None),
        )

    def test_unreadable_verdict_line_is_unknown(self) -> None:
        rec = record(verdicts=[{"line": "Verdict: maybe", "created_at": "2026-12-28T10:00:00Z"}])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn(("Verdict", "verdict entry 1 cannot be read"), result.unknowns)
        self.assertEqual(result.source, "body")

    def test_lowercase_prefix_verdict_is_reported(self) -> None:
        rec = record(verdicts=[{
            "line": "verdict: APPROVE @abcdef1 (round 3/2, example-model high)",
            "created_at": "2026-12-28T11:00:00Z",
        }])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn(("Verdict", "verdict entry 1 cannot be read"), result.unknowns)

    def test_overlong_verdict_digits_are_unknown(self) -> None:
        rec = record(verdicts=[{
            "line": f"Verdict: APPROVE @abcdef1 (round {'9' * 5000}/2, example-model high)",
            "created_at": "2026-12-28T11:00:00Z",
        }])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn(("Verdict", "verdict entry 1 cannot be read"), result.unknowns)

    def test_verdict_unknown_does_not_quote_line(self) -> None:
        marker = "sentinel-body-text-42"
        rec = record(verdicts=[{
            "line": f"Verdict: maybe {marker}", "created_at": "2026-12-28T10:00:00Z",
        }])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertTrue(result.unknowns)
        self.assertNotIn(marker, format_text([result]))
        self.assertNotIn(marker, format_json([result]))

    def test_every_unreadable_entry_is_reported(self) -> None:
        rec = record(verdicts=[
            {"line": "garbage", "created_at": "2026-12-28T09:00:00Z"},
            {"line": "Verdict:", "created_at": "2026-12-28T09:30:00Z"},
            {"line": "Verdict:APPROVE @abcdef1 (round 1/2, example-model high)",
             "created_at": "2026-12-28T09:45:00Z"},
            {"line": verdict_line(2, 2), "created_at": "2026-12-28T10:00:00Z"},
        ])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        for index in (1, 2, 3):
            self.assertIn(("Verdict", f"verdict entry {index} cannot be read"),
                          result.unknowns)
        self.assertNotIn(("Verdict", "verdict entry 4 cannot be read"), result.unknowns)
        self.assertEqual(_verdict_unknowns(rec["verdicts"]),
                         [("Verdict", f"verdict entry {index} cannot be read")
                          for index in (1, 2, 3)])

    def test_unreadable_and_untimed_entry_reports_both(self) -> None:
        self.assertEqual(
            _verdict_unknowns([{"line": "Verdict: maybe"}]),
            [
                ("Verdict", "verdict entry 1 cannot be read"),
                ("Verdict", "verdict entry 1 has a missing or bad created_at"),
            ],
        )


class FirstLineTimeCheckTests(unittest.TestCase):
    """A4: time checks read only the first field line."""

    OTHER_NOTE = "https://linear.app/example-org/issue/EX-2/example-slug#comment-def456"

    def setUp(self) -> None:
        self.items = load_linear_items(LINEAR)

    def over_cap_record(self, **overrides) -> dict:
        base = record(
            body=GOOD_BODY + f"Cap+1: {NOTE_URL}\n",
            first_commit_at="2026-12-28T09:00:00Z",
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T11:00:00Z"}],
        )
        base.update(overrides)
        return base

    def test_absent_plan_doc_adds_no_unknown(self) -> None:
        body = GOOD_BODY.replace(f"Plan-doc: {DOC_URL}\n", "") + f"Cap+1: {NOTE_URL}\n"
        result = evaluate_record(self.over_cap_record(body=body), ROLLOUT_AT, self.items)
        self.assertFalse(any(field == "Plan-doc" for field, _ in result.unknowns))
        self.assertIn("Plan-doc", result.flags)

    def test_invalid_plan_doc_adds_no_unknown(self) -> None:
        body = GOOD_BODY.replace(DOC_URL, "https://example.com/not-linear") + f"Cap+1: {NOTE_URL}\n"
        result = evaluate_record(self.over_cap_record(body=body), ROLLOUT_AT, self.items)
        self.assertFalse(any(field == "Plan-doc" for field, _ in result.unknowns))
        self.assertIn("Plan-doc", result.flags)

    def test_plan_doc_time_uses_first_line(self) -> None:
        late_doc = "https://linear.app/example-org/document/example-plan-late"
        items = dict(self.items)
        items[("document", "example-org", "example-plan-late")] = parse_utc(
            "2026-12-28T10:00:00Z")
        body = GOOD_BODY.replace(
            f"Plan-doc: {DOC_URL}\n",
            f"Plan-doc: https://example.com/not-linear\nPlan-doc: {late_doc}\n",
        ) + f"Cap+1: {NOTE_URL}\n"
        result = evaluate_record(self.over_cap_record(body=body), ROLLOUT_AT, items)
        # The invalid first line is flagged by the field check; the late
        # second line never feeds the time check, so no Plan-doc UNKNOWN
        # and no late-document time flag.
        self.assertIn("Plan-doc", result.flags)
        self.assertFalse(any(field == "Plan-doc" for field, _ in result.unknowns))
        self.assertFalse(any(field == "Plan-doc" and "not before first_commit_at" in rule
                             for field, rule in result.rules))

    def test_cap_note_time_uses_first_line(self) -> None:
        body = GOOD_BODY + f"Cap+1: approved in chat\nCap+1: {NOTE_URL}\n"
        rec = self.over_cap_record(
            body=body,
            verdicts=[{"line": verdict_line(3, 2), "created_at": "2026-12-28T10:00:00Z"}],
        )
        result = evaluate_record(rec, ROLLOUT_AT, self.items)
        # The invalid first line is flagged by the field check; the second
        # line's note is late for this verdict, but it never feeds the time
        # check: no Cap+1 UNKNOWN and no late-note time flag.
        self.assertIn("Cap+1", result.flags)
        self.assertFalse(any(field == "Cap+1" for field, _ in result.unknowns))
        self.assertFalse(any(field == "Cap+1" and "not before the over-cap verdict" in rule
                             for field, rule in result.rules))

    def test_other_ticket_cap_note_skips_time_check(self) -> None:
        body = GOOD_BODY + f"Cap+1: {self.OTHER_NOTE}\n"
        result = evaluate_record(self.over_cap_record(body=body), ROLLOUT_AT, self.items)
        self.assertIn("Cap+1", result.flags)
        self.assertFalse(any(field == "Cap+1" for field, _ in result.unknowns))


class MissingExpectKeyTests(unittest.TestCase):
    """A5: unmatched --expect keys are named in both output formats."""

    def expect_path(self) -> Path:
        return write_json({"example-org/example-repo#99": ["Cap+1"]})

    def test_missing_expect_key_is_named_in_text(self) -> None:
        results = evaluate_all(load_records(SYNTHETIC), ROLLOUT_AT, None,
                               load_expect(self.expect_path()))
        text = format_text(results, load_expect(self.expect_path()))
        lines = text.splitlines()
        mismatch_at = lines.index(
            "MISMATCH example-org/example-repo#99: expect key has no record")
        self.assertEqual(lines[mismatch_at + 1], lines[-1])
        self.assertTrue(lines[-1].startswith("SUMMARY "))
        # 2 flagged records the expect file does not name + 1 missing key.
        self.assertIn("mismatch=3", lines[-1])

    def test_missing_expect_key_is_named_in_json(self) -> None:
        code, out = run_main(
            ["--replay", str(SYNTHETIC), "--expect", str(self.expect_path()), "--format", "json"]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["missing_expect_keys"], ["example-org/example-repo#99"])
        # 2 flagged records the expect file does not name + 1 missing key.
        self.assertEqual(data["summary"]["mismatch"], 3)
        self.assertEqual(
            set(data["summary"]), {"records", "flagged", "flags", "unknown", "mismatch"})

    def test_without_expect_json_has_empty_missing_list(self) -> None:
        code, out = run_main(["--replay", str(SYNTHETIC), "--format", "json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["missing_expect_keys"], [])

    def test_missing_expect_keys_helper_is_sorted(self) -> None:
        expect = {"example-org/example-repo#99": [], "example-org/example-repo#98": []}
        self.assertEqual(
            _missing_expect_keys([], expect),
            ["example-org/example-repo#98", "example-org/example-repo#99"],
        )
        self.assertEqual(_missing_expect_keys([], None), [])


class ReplayRobustnessTests(unittest.TestCase):
    """A7: replay always exits 0, even on hostile or broken inputs."""

    def deep_json_path(self) -> Path:
        path = write_json([])
        path.write_text("[" * 100000, encoding="utf-8")
        return path

    def test_extreme_timestamp_is_rejected(self) -> None:
        extreme = "0001-01-01T00:00:00+01:00"
        self.assertIsNone(parse_utc(extreme))
        rec = record(merged_at=extreme)
        path = write_json({"version": 1, "records": [rec]})
        for argv in (
            ["--replay", str(path)],
            ["--replay", str(SYNTHETIC), "--rollout", extreme],
            ["--replay", str(SYNTHETIC), "--linear-json",
             str(write_json({"version": 1,
                             "items": [{"url": DOC_URL, "created_at": extreme}]}))],
        ):
            code, out = run_main(argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("error:", out, argv)

    def test_deep_json_exits_zero(self) -> None:
        deep = str(self.deep_json_path())
        for argv in (
            ["--replay", deep],
            ["--replay", str(SYNTHETIC), "--expect", deep],
            ["--replay", str(SYNTHETIC), "--linear-json", deep],
        ):
            code, out = run_main(argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("error:", out, argv)
            # _read_json turned the RecursionError into a ValueError; the
            # catch-all in main would print "error: replay failed".
            self.assertNotIn("error: replay failed", out, argv)

    def test_unexpected_error_exits_zero(self) -> None:
        with patch("scripts.pr_body_replay.evaluate_all",
                   side_effect=RuntimeError("sentinel-body-text-42")):
            code, out = run_main(["--replay", str(SYNTHETIC)])
        self.assertEqual(code, 0)
        self.assertIn("error: replay failed (RuntimeError)", out)
        self.assertNotIn("sentinel-body-text-42", out)


DOC_PATH = REPO_ROOT / "docs" / "shared" / "repo-standards-practice.md"
DOC_EXAMPLE_RE = re.compile(
    r"<!-- replay-record-example -->\s*```json\s*(.*?)```", re.S)


class RecordDocTests(unittest.TestCase):
    """A6: the documented record example loads with load_records."""

    def test_documented_record_example_loads(self) -> None:
        text = DOC_PATH.read_text(encoding="utf-8")
        match = DOC_EXAMPLE_RE.search(text)
        self.assertIsNotNone(match, "record example block missing from the doc")
        path = write_json(json.loads(match.group(1)))
        records = load_records(path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["repo"], "example-org/example-repo")


class TomDecisionFixtureTests(unittest.TestCase):
    """A8: a synthetic Tom-decision card replays clean."""

    def test_tom_decision_fixture_passes(self) -> None:
        code, out = run_main(
            ["--replay", str(FIXTURES / "tom-decision.json"), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["records"][0]["actual"], [])
        self.assertEqual(data["summary"]["mismatch"], 0)


class RecordRestampTests(unittest.TestCase):
    """C4: replay checks re-stamp entries against the body's re-stamp block."""

    SHA_A = "a" * 40
    SHA_B = "b" * 40
    SHA_C = "c" * 40
    PHRASE = "APPROVE — CoS may merge"

    def stamp_line(self, head: str, decision: str = "APPROVE") -> str:
        return f"Verdict: {decision} @{head} (round 2/2 re-stamp, example-model high)"

    def restamp_body(self, head: str, approved: str) -> str:
        return (
            GOOD_BODY
            + f"Re-stamp: {approved}..{head}\n"
            + self.stamp_line(head) + "\n"
            + f"Re-stamp-Range: {approved}..{head}\n"
            + "Implementer-Model: other-model\n"
            + "Implementer-Session: impl-stamp-1\n"
            + "Review-Session: rev-stamp-1\n"
            + f"\n{self.PHRASE}\n"
        )

    def entries(self, head: str, **overrides) -> list[dict]:
        base = [
            {"line": verdict_line(1, 2, self.SHA_A), "created_at": "2026-12-28T10:00:00Z"},
            {"line": verdict_line(2, 2, self.SHA_B), "created_at": "2026-12-28T11:00:00Z"},
            {"line": self.stamp_line(head), "created_at": "2026-12-28T12:00:00Z"},
        ]
        for index, patch in overrides.items():
            base[int(index)].update(patch)
        return base

    def test_record_restamp_with_valid_body_passes(self) -> None:
        rec = record(body=self.restamp_body(self.SHA_C, self.SHA_B),
                     verdicts=self.entries(self.SHA_C))
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertEqual(result.flags, [])
        self.assertEqual(result.unknowns, [])

    def test_record_restamp_without_prior_approve_flags(self) -> None:
        entries = self.entries(self.SHA_C)
        entries[1] = {"line": verdict_line(2, 2, self.SHA_B).replace("APPROVE", "REVISE"),
                      "created_at": "2026-12-28T11:00:00Z"}
        rec = record(body=self.restamp_body(self.SHA_C, self.SHA_B), verdicts=entries)
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn("Cap+1", result.flags)

    def test_record_restamp_without_body_block_flags(self) -> None:
        rec = record(verdicts=self.entries(self.SHA_C))
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn("Cap+1", result.flags)

    def test_body_restamp_missing_from_record_flags(self) -> None:
        rec = record(body=self.restamp_body(self.SHA_C, self.SHA_B),
                     verdicts=self.entries(self.SHA_C)[:2])
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn("Cap+1", result.flags)

    def assert_stamp_record_fails(self, entries: list[dict], body: str) -> None:
        stamps = _restamp_entries(entries)
        self.assertFalse(_restamp_record_ok(entries, stamps, body))

    def test_record_restamp_revise_stamp_flags(self) -> None:
        entries = self.entries(self.SHA_C, **{"2": {"line": self.stamp_line(self.SHA_C, "REVISE")}})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_bad_stamp_line_flags(self) -> None:
        bad = f"Verdict: APPROVE @{self.SHA_C} (round xx/2 re-stamp, example-model high)"
        self.assertIsNone(parse_verdict(bad))
        entries = self.entries(self.SHA_C, **{"2": {"line": bad}})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_missing_stamp_time_flags(self) -> None:
        entries = self.entries(self.SHA_C, **{"2": {"created_at": None}})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_missing_base_time_flags(self) -> None:
        entries = self.entries(self.SHA_C, **{"1": {"created_at": None}})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_over_cap_base_flags(self) -> None:
        entries = self.entries(self.SHA_C)
        entries.append({"line": verdict_line(3, 2, "d" * 40),
                        "created_at": "2026-12-28T13:00:00Z"})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_duplicate_base_approve_flags(self) -> None:
        entries = self.entries(self.SHA_C)
        entries.append({"line": verdict_line(2, 2, "d" * 40),
                        "created_at": "2026-12-28T13:00:00Z"})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_range_start_equals_head_flags(self) -> None:
        self.assert_stamp_record_fails(self.entries(self.SHA_C),
                                       self.restamp_body(self.SHA_C, self.SHA_C))

    def test_record_restamp_range_end_mismatch_flags(self) -> None:
        body = self.restamp_body(self.SHA_C, self.SHA_B).replace(
            f"Re-stamp: {self.SHA_B}..{self.SHA_C}",
            f"Re-stamp: {self.SHA_B}..{'d' * 40}")
        self.assert_stamp_record_fails(self.entries(self.SHA_C), body)

    def test_record_restamp_unreadable_body_block_flags(self) -> None:
        unreadable = f"Verdict: APPROVE @{self.SHA_C} (round xx/2 re-stamp, example-model high)"
        self.assertIsNone(parse_verdict(unreadable))
        body = (GOOD_BODY
                + f"Re-stamp: {self.SHA_B}..{self.SHA_C}\n"
                + unreadable + "\n"
                + f"Re-stamp-Range: {self.SHA_B}..{self.SHA_C}\n")
        rec = record(body=body, verdicts=self.entries(self.SHA_C))
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn("Cap+1", result.flags)

    def test_record_restamp_later_base_approve_flags(self) -> None:
        entries = self.entries(self.SHA_C,
                               **{"1": {"created_at": "2026-12-28T13:00:00Z"}})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_later_round_one_verdict_flags(self) -> None:
        entries = self.entries(self.SHA_C,
                               **{"0": {"created_at": "2026-12-28T13:00:00Z"}})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_untimed_round_one_verdict_flags(self) -> None:
        entries = self.entries(self.SHA_C, **{"0": {"created_at": None}})
        self.assert_stamp_record_fails(entries, self.restamp_body(self.SHA_C, self.SHA_B))

    def test_record_restamp_body_range_start_differs_from_base_approve_flags(self) -> None:
        entries = self.entries(self.SHA_C)
        body = self.restamp_body(self.SHA_C, self.SHA_A)
        self.assert_stamp_record_fails(entries, body)
        rec = record(body=body, verdicts=entries)
        self.assertIn("Cap+1", evaluate_record(rec, ROLLOUT_AT, None).flags)

    def test_record_restamp_without_body_verdict_block_flags(self) -> None:
        body = GOOD_BODY + f"Re-stamp: {self.SHA_B}..{self.SHA_C}\n"
        rec = record(body=body, verdicts=self.entries(self.SHA_C))
        result = evaluate_record(rec, ROLLOUT_AT, None)
        self.assertIn("Cap+1", result.flags)


if __name__ == "__main__":
    unittest.main()
