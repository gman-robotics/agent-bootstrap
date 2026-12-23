#!/usr/bin/env python3
"""Expiring allowlist exceptions CI check (GMA-761).

Validates allowlist-exceptions.json: every lint/test/CI allowlist exception
must carry approved-by (morgan or tom) and an until date (YYYY-MM-DD, UTC).
CI fails once until passes or required metadata is missing. Stdlib only.

Exit codes: 0 pass, 1 findings, 2 usage error (bad CLI, missing registry,
invalid JSON, or wrong top-level JSON shape).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ALLOWED_APPROVERS = frozenset({"morgan", "tom"})
ALLOWED_KINDS = frozenset({"lint", "test", "ci"})

_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_UNTIL_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_iso_date(value: str) -> date | None:
    """Return the calendar date for an exact YYYY-MM-DD string, else None."""
    if not isinstance(value, str) or not _UNTIL_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _rows_shape_error(data: dict) -> str | None:
    for key in ("exceptions", "registered_allowlists"):
        rows = data.get(key, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            return f"registry {key} must be a list of objects"
    return None


def _row_fields_error(row: dict) -> str | None:
    for field in ("id", "path", "symbol"):
        value = row.get(field)
        if not isinstance(value, str) or not value.strip():
            return f"registered_allowlists rows must have non-empty {field}"
    return None


def _registry_shape_error(data: object) -> str | None:
    """First shape violation in a decoded registry, or None when the shape is valid."""
    if not isinstance(data, dict):
        return "registry top-level JSON must be an object"
    rows_error = _rows_shape_error(data)
    if rows_error is not None:
        return rows_error
    for row in data.get("registered_allowlists", []):
        fields_error = _row_fields_error(row)
        if fields_error is not None:
            return fields_error
    return None


def load_registry(path: Path) -> dict | None:
    """Load and shape-check the registry; print to stderr and return None on error."""
    if not path.is_file():
        print(f"registry not found: {path}", file=sys.stderr)
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"registry is not valid JSON: {exc}", file=sys.stderr)
        return None
    shape_error = _registry_shape_error(data)
    if shape_error is not None:
        print(shape_error, file=sys.stderr)
        return None
    return data


def _text_field(entry: dict, field: str) -> list[str]:
    value = entry.get(field)
    if not isinstance(value, str) or not value.strip():
        return [f"{field} must be non-empty"]
    return []


def _approver_findings(entry: dict) -> list[str]:
    if "approved-by" not in entry:
        return ["missing approved-by"]
    value = entry["approved-by"]
    if not isinstance(value, str) or value.lower() not in ALLOWED_APPROVERS:
        return [f'approved-by must be morgan or tom, got "{value}"']
    return []


def _until_findings(entry: dict, today: date) -> list[str]:
    if "until" not in entry:
        return ["missing until"]
    value = entry["until"]
    until = parse_iso_date(value)
    if until is None:
        return [f'until must be YYYY-MM-DD, got "{value}"']
    if today > until:
        return [f"expired: until {value} passed (today {today.isoformat()}); remove or renew the exception"]
    return []


def is_expired(entry: dict, today: date) -> bool:
    until = parse_iso_date(entry.get("until"))
    return until is not None and today > until


def exception_findings(entry: dict, today: date, seen_ids: set[str]) -> list[str]:
    """All findings for one exception entry; an expired entry reports expired only."""
    entry_id = entry.get("id")
    findings: list[str] = []
    if isinstance(entry_id, str):
        if entry_id in seen_ids:
            findings.append(f'duplicate id "{entry_id}"')
        seen_ids.add(entry_id)
        if not _ID_RE.match(entry_id):
            findings.append("id must match ^[a-z0-9]+(-[a-z0-9]+)*$")
    else:
        findings.append("id must match ^[a-z0-9]+(-[a-z0-9]+)*$")
    findings.extend(_text_field(entry, "tool"))
    findings.extend(_text_field(entry, "path"))
    if "reason" not in entry:
        findings.append("missing reason")
    else:
        findings.extend(_text_field(entry, "reason"))
    if entry.get("kind") not in ALLOWED_KINDS:
        findings.append("kind must be lint, test, or ci")
    findings.extend(_approver_findings(entry))
    until_findings = _until_findings(entry, today)
    if is_expired(entry, today):
        return until_findings
    findings.extend(until_findings)
    return findings


def _registration_target_missing(row: dict, matches: list[dict], root: Path) -> bool:
    target = root / row["path"]
    if not target.is_file():
        return True
    if row["symbol"] not in target.read_text(encoding="utf-8", errors="replace"):
        return True
    return not any(entry.get("path") == row["path"] for entry in matches)


def registered_findings(row: dict, entries: list[dict], root: Path, today: date) -> list[str]:
    """Findings for one registered allowlist row against its exception entry."""
    row_id = row["id"]
    matches = [entry for entry in entries if entry.get("id") == row_id]
    if not matches:
        return [f'registered allowlist "{row_id}" has no exception entry with approved-by and until']
    # An expired entry already reports expired; skip its registration checks to avoid duplicate noise.
    if all(is_expired(entry, today) for entry in matches):
        return []
    if _registration_target_missing(row, matches, root):
        return [f'registered allowlist "{row_id}" path or symbol not found']
    return []


def check_registry(data: dict, root: Path, today: date) -> list[str]:
    """All findings for the registry, each prefixed with the owning id."""
    findings: list[str] = []
    seen_ids: set[str] = set()
    entries = data.get("exceptions", [])
    for entry in entries:
        entry_id = entry.get("id")
        label = entry_id if isinstance(entry_id, str) and entry_id else "unknown"
        for finding in exception_findings(entry, today, seen_ids):
            findings.append(f"allowlist-exceptions.json:{label}: {finding}")
    for row in data.get("registered_allowlists", []):
        for finding in registered_findings(row, entries, root, today):
            findings.append(f"allowlist-exceptions.json:{row['id']}: {finding}")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check allowlist exceptions for approval and expiry (GMA-761).")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    parser.add_argument("--registry", type=Path, default=None, help="registry path (default: <root>/allowlist-exceptions.json)")
    parser.add_argument("--today", default=None, help="override today's UTC date (tests only)")
    args = parser.parse_args(argv)

    if args.today is None:
        today = datetime.now(timezone.utc).date()
    else:
        today = parse_iso_date(args.today)
        if today is None:
            parser.error(f"--today must be YYYY-MM-DD, got {args.today!r}")

    registry_path = args.registry if args.registry is not None else args.root / "allowlist-exceptions.json"
    data = load_registry(registry_path)
    if data is None:
        return 2

    findings = check_registry(data, args.root, today)
    if findings:
        for finding in findings:
            print(finding)
        return 1
    print(f"allowlist-exceptions: OK ({len(data.get('exceptions', []))} exceptions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
