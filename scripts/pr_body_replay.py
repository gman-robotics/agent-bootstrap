#!/usr/bin/env python3
"""Replay the GMA-783 process-field rules over saved PR records. Report-only.

Reads {"version": 1, "records": [...]} JSON written by an operator; makes no
network call and reads no API key. Plan-doc and Lesson are forward-only from
ROLLOUT_AT; Cap+1 and Tom-decision are always checked. Optional --linear-json
items add local time checks (UNKNOWN when data is missing). Always exits 0.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

try:
    from scripts import pr_body_fields as pf
    from scripts.review_policy import parse_verdict
except ModuleNotFoundError as err:  # run as `python3 scripts/pr_body_replay.py`
    if err.name != "scripts":
        raise
    import pr_body_fields as pf
    from review_policy import parse_verdict

ROLLOUT_AT = datetime(2026, 12, 29, 7, 0, 0, tzinfo=timezone.utc)


@dataclass
class RecordResult:
    repo: str
    number: int
    round: int | None
    cap: int | None
    source: str
    flags: list[str] = field(default_factory=list)
    rules: list[tuple[str, str]] = field(default_factory=list)
    unknowns: list[tuple[str, str]] = field(default_factory=list)
    expected: list[str] = field(default_factory=list)
    mismatch: bool = False


def parse_utc(raw: object) -> datetime | None:
    """Aware UTC datetime or None; a trailing Z is replaced for Python 3.9."""
    if not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _time_fields_error(record: dict) -> str | None:
    if "merged_at" not in record:
        return "record merged_at is required (UTC ISO time or null)"
    merged = record["merged_at"]
    if merged is not None and parse_utc(merged) is None:
        return "record merged_at must be a UTC ISO time or null"
    first = record.get("first_commit_at")
    if first is not None and parse_utc(first) is None:
        return "record first_commit_at must be a UTC ISO time"
    return None


def _record_shape_error(record: object) -> str | None:
    if not isinstance(record, dict):
        return "each record must be an object"
    if not isinstance(record.get("repo"), str):
        return "record repo must be a string"
    if not isinstance(record.get("number"), int) or isinstance(record.get("number"), bool):
        return "record number must be an integer"
    if not isinstance(record.get("body"), str):
        return "record body must be a string"
    return _time_fields_error(record)


def _verdicts_shape_error(record: dict) -> str | None:
    verdicts = record.get("verdicts", [])
    if not isinstance(verdicts, list):
        return "record verdicts must be a list"
    for entry in verdicts:
        if not isinstance(entry, dict) or not isinstance(entry.get("line"), str):
            return "each verdict must be an object with a string line"
    return None


def load_records(path: Path) -> list[dict]:
    """Validated record list; ValueError on any schema problem."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ValueError(f"cannot read records file: {err}") from err
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError('records file must be {"version": 1, "records": [...]}')
    records = data.get("records")
    if not isinstance(records, list):
        raise ValueError("records must be a list")
    for record in records:
        problem = _record_shape_error(record) or _verdicts_shape_error(record)
        if problem:
            raise ValueError(problem)
    return records


def load_expect(path: Path) -> dict[str, list[str]]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ValueError(f"cannot read expect file: {err}") from err
    if not isinstance(data, dict):
        raise ValueError("expect file must be an object of repo#N -> field list")
    for key, fields in data.items():
        if not isinstance(fields, list) or not all(isinstance(f, str) for f in fields):
            raise ValueError(f"expect entry {key} must be a list of field names")
    return data


def linear_item_key(url: str) -> tuple | None:
    document = pf.linear_document_key(url)
    if document is not None:
        return ("document",) + document
    comment = pf.linear_comment_key(url)
    if comment is not None:
        return ("comment",) + comment
    return None


def _linear_item_entry(item: object) -> tuple[tuple, datetime]:
    if not isinstance(item, dict) or not isinstance(item.get("url"), str):
        raise ValueError("each linear item needs a Linear url and a UTC created_at")
    key = linear_item_key(item["url"])
    created = parse_utc(item.get("created_at"))
    if key is None or created is None:
        raise ValueError("each linear item needs a Linear url and a UTC created_at")
    return key, created


def load_linear_items(path: Path) -> dict[tuple, datetime]:
    """Map (kind, org/issue, slug/comment) -> created_at for time checks."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ValueError(f"cannot read linear json file: {err}") from err
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError('linear json must be {"version": 1, "items": [...]}')
    items = data.get("items")
    if not isinstance(items, list):
        raise ValueError("linear items must be a list")
    return dict(_linear_item_entry(item) for item in items)


def _entry_verdict(entry: dict):
    line = entry.get("line", "")
    # int() raises on very long digit strings (Python's conversion limit).
    if any(len(digits) > 100 for digits in re.findall(r"\d+", line)):
        return None
    return parse_verdict(line)


def pick_verdict(entries: list[dict]) -> tuple[int | None, int | None, datetime | None]:
    """Earliest over-cap verdict, else the highest round; (None, None, None) if none parse."""
    parsed = []
    for entry in entries:
        verdict = _entry_verdict(entry)
        if verdict is not None:
            parsed.append((verdict, parse_utc(entry.get("created_at"))))
    if not parsed:
        return None, None, None
    over = [pair for pair in parsed if pair[0].round > pair[0].cap]
    if over:
        chosen = min(over, key=_verdict_time_key)
    else:
        chosen = max(parsed, key=lambda pair: pair[0].round)
    return chosen[0].round, chosen[0].cap, chosen[1]


def _verdict_time_key(pair: tuple) -> datetime:
    return pair[1] or datetime.max.replace(tzinfo=timezone.utc)


def _round_for_record(record: dict) -> tuple[int | None, int | None, str, datetime | None]:
    round_no, cap, created = pick_verdict(record.get("verdicts", []))
    if round_no is not None:
        return round_no, cap, "record", created
    round_no, cap, source = pf.body_round(record["body"])
    return round_no, cap, source, None


def _time_checks(
    record: dict,
    in_scope: bool,
    over_cap: bool,
    verdict_created: datetime | None,
    linear: dict[tuple, datetime] | None,
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(flags, unknowns) from local Linear item times; nothing without --linear-json."""
    flags: list[tuple[str, str]] = []
    unknowns: list[tuple[str, str]] = []
    if linear is None:
        return flags, unknowns
    if in_scope:
        _plan_doc_time(record, linear, flags, unknowns)
    if over_cap:
        _cap_note_time(record, verdict_created, linear, flags, unknowns)
    return flags, unknowns


def _first_link_key(body: str, field_name: str, key_fn) -> tuple | None:
    for value in pf.field_values(body, field_name):
        url = pf.extract_url(value)
        key = key_fn(url) if url else None
        if key is not None:
            return key
    return None


def _plan_doc_time(
    record: dict, linear: dict[tuple, datetime],
    flags: list[tuple[str, str]], unknowns: list[tuple[str, str]],
) -> None:
    key = _first_link_key(record["body"], "Plan-doc", pf.linear_document_key)
    first_commit = parse_utc(record.get("first_commit_at"))
    created = linear.get(("document",) + key) if key else None
    if created is None or first_commit is None:
        unknowns.append(("Plan-doc", "document or first-commit time missing from linear json"))
    elif created >= first_commit:
        flags.append(("Plan-doc", "document created_at is not before first_commit_at"))


def _cap_note_time(
    record: dict, verdict_created: datetime | None, linear: dict[tuple, datetime],
    flags: list[tuple[str, str]], unknowns: list[tuple[str, str]],
) -> None:
    key = _first_link_key(record["body"], "Cap+1", pf.linear_comment_key)
    if key is None:
        return
    created = linear.get(("comment",) + key)
    if created is None or verdict_created is None:
        unknowns.append(("Cap+1", "note or over-cap verdict time missing from linear json"))
    elif created >= verdict_created:
        flags.append(("Cap+1", "CoS note created_at is not before the over-cap verdict"))


def _in_scope(record: dict, rollout: datetime) -> bool:
    merged = parse_utc(record.get("merged_at"))
    return merged is None or merged >= rollout


def evaluate_record(
    record: dict, rollout: datetime, linear: dict[tuple, datetime] | None,
) -> RecordResult:
    round_no, cap, source, verdict_created = _round_for_record(record)
    in_scope = _in_scope(record, rollout)
    findings = pf.check_fields(
        record["body"], round_no=round_no, cap=cap, require_forward=in_scope,
    )
    time_flags, unknowns = _time_checks(
        record, in_scope, pf.cap_plus_one_required(round_no, cap), verdict_created, linear,
    )
    rules = [(f.field, f.rule) for f in findings] + time_flags
    return RecordResult(
        repo=record["repo"],
        number=record["number"],
        round=round_no,
        cap=cap,
        source=source,
        flags=sorted({field_name for field_name, _ in rules}),
        rules=rules,
        unknowns=unknowns,
    )


def evaluate_all(
    records: list[dict], rollout: datetime,
    linear: dict[tuple, datetime] | None, expect: dict[str, list[str]] | None,
) -> list[RecordResult]:
    """With an expect mapping, every record is compared to its expectation;
    an unnamed record expects no flags. None (no --expect) means no
    expectations and mismatch stays 0."""
    results = [evaluate_record(record, rollout, linear) for record in records]
    for result in results:
        key = f"{result.repo}#{result.number}"
        result.expected = sorted(expect.get(key, [])) if expect is not None else []
        result.mismatch = expect is not None and result.expected != result.flags
    return results


def _missing_expect_keys(results: list[RecordResult], expect: dict[str, list[str]] | None) -> int:
    if expect is None:
        return 0
    present = {f"{r.repo}#{r.number}" for r in results}
    return sum(1 for key in expect if key not in present)


def _summary(results: list[RecordResult], expect: dict[str, list[str]] | None = None) -> dict[str, int]:
    return {
        "records": len(results),
        "flagged": sum(1 for r in results if r.flags),
        "flags": sum(len(r.rules) for r in results),
        "unknown": sum(len(r.unknowns) for r in results),
        "mismatch": sum(1 for r in results if r.mismatch) + _missing_expect_keys(results, expect),
    }


def _fmt_fields(fields: list[str]) -> str:
    return ",".join(fields) if fields else "-"


def _fmt_round(result: RecordResult) -> str:
    if result.round is None or result.cap is None:
        return "unknown"
    return f"{result.round}/{result.cap}"


def format_text(results: list[RecordResult], expect: dict[str, list[str]] | None = None) -> str:
    lines: list[str] = []
    for result in results:
        pr = f"{result.repo}#{result.number}"
        lines.append(
            f"PR {pr} round={_fmt_round(result)} source={result.source} "
            f"expected={_fmt_fields(result.expected)} actual={_fmt_fields(result.flags)}"
        )
        lines.extend(f"FLAG {pr} {name}: {rule}" for name, rule in result.rules)
        lines.extend(f"UNKNOWN {pr} {name}: {reason}" for name, reason in result.unknowns)
    summary = " ".join(f"{key}={value}" for key, value in _summary(results, expect).items())
    lines.append(f"SUMMARY {summary}")
    return "\n".join(lines)


def format_json(results: list[RecordResult], expect: dict[str, list[str]] | None = None) -> str:
    rows = [
        {
            "repo": r.repo,
            "number": r.number,
            "round": r.round,
            "cap": r.cap,
            "source": r.source,
            "expected": r.expected,
            "actual": r.flags,
            "flags": [{"field": name, "rule": rule} for name, rule in r.rules],
            "unknowns": [{"field": name, "reason": reason} for name, reason in r.unknowns],
            "mismatch": r.mismatch,
        }
        for r in results
    ]
    return json.dumps({"records": rows, "summary": _summary(results, expect)}, indent=2)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, required=True, help="saved records JSON")
    parser.add_argument("--rollout", default=None, help="UTC ISO rollout boundary override")
    parser.add_argument("--linear-json", type=Path, default=None, help="Linear item times JSON")
    parser.add_argument("--expect", type=Path, default=None, help="expected flags JSON")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser.parse_args(argv)


def _load_inputs(args: argparse.Namespace) -> tuple[list[dict], datetime, dict | None, dict | None]:
    records = load_records(args.replay)
    rollout = ROLLOUT_AT if args.rollout is None else parse_utc(args.rollout)
    if rollout is None:
        raise ValueError("--rollout must be a UTC ISO time")
    linear = None if args.linear_json is None else load_linear_items(args.linear_json)
    expect = None if args.expect is None else load_expect(args.expect)
    return records, rollout, linear, expect


def main(argv: list[str] | None = None) -> int:
    args_list = sys.argv[1:] if argv is None else argv
    try:
        args = parse_args(args_list)
    except SystemExit as err:
        print(f"error: bad replay arguments (exit {err.code})")
        return 0
    try:
        records, rollout, linear, expect = _load_inputs(args)
        results = evaluate_all(records, rollout, linear, expect)
        print(format_json(results, expect) if args.format == "json" else format_text(results, expect))
    except ValueError as err:
        print(f"error: {err}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
