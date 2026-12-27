#!/usr/bin/env python3
"""Every ruff ignore must carry an expiring allowlist exception (GMA-773).

Shared hub gate, copied into re-crm-poc and packet by the GMA-773 rollouts.
Reads ``ignore``, ``extend-ignore``, ``per-file-ignores``, and
``extend-per-file-ignores`` from both ``[tool.ruff]`` and ``[tool.ruff.lint]``
in pyproject.toml; findings name the table that holds the key. Each ignored
rule code needs an unexpired ``kind == "lint"``, ``tool == "ruff"`` entry in
allowlist-exceptions.json: global ignores match ``path == "pyproject.toml"``;
per-file patterns match the exact pattern string or ``"pyproject.toml"``.
The Phase 1 schema has no per-rule code field, so one entry covers every
code at a matching path. When REQUIRE_REGISTERED_ROW is True (packet), each
code also needs a ``registered_allowlists`` row with the same id,
``path == "pyproject.toml"``, and ``symbol == "<rule-code>"``.

The gate also walks the root tree and fails on unmanaged ruff configs:
any ``ruff.toml`` or ``.ruff.toml`` (also symlinks and broken symlinks), any
nested pyproject.toml with a ``[tool.ruff]`` table or invalid TOML, and any
``[tool.ruff] extend`` in the config file the gate reads. Approver and expiry
rules come from check_allowlist_exceptions (GMA-761). Stdlib only.

Exit codes: 0 pass, 1 findings, 2 usage error (bad CLI, missing or invalid
pyproject/registry, or wrong registry shape).
"""

from __future__ import annotations

import argparse
import os
import sys
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path

# Direct CLI use (python3 scripts/check_ruff_allowlist.py) puts only scripts/
# on sys.path; the repo root must be importable for the shared GMA-761 helpers.
_ROOT = Path(__file__).parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.check_allowlist_exceptions import (  # noqa: E402 — repo-root insert above must run first
    ALLOWED_APPROVERS,
    is_expired,
    load_registry,
    parse_iso_date,
)

# The packet rollout sets True: each ignored code then needs an exception AND
# a registered_allowlists row. The hub and re-crm-poc keep False.
REQUIRE_REGISTERED_ROW = False

_SKIP_DIRS = frozenset(
    {".git", ".venv", "venv", "node_modules", ".ruff_cache", ".mypy_cache", ".pytest_cache", "__pycache__"}
)
_RUFF_CONFIG_NAMES = frozenset({"ruff.toml", ".ruff.toml"})


def _load_pyproject(pyproject: Path) -> dict | None:
    """The decoded pyproject.toml, or None (printed to stderr) on load error."""
    if not pyproject.is_file():
        print(f"pyproject not found: {pyproject}", file=sys.stderr)
        return None
    try:
        return tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
        print(f"pyproject is not valid TOML: {exc}", file=sys.stderr)
        return None


def _ruff_table(data: dict) -> dict | None:
    """The ``[tool.ruff]`` table ({} when absent), or None when it is not a table."""
    ruff = data.get("tool", {}).get("ruff", {})
    if not isinstance(ruff, dict):
        print("tool.ruff must be a table", file=sys.stderr)
        return None
    return ruff


def _ruff_lint(pyproject: Path) -> dict | None:
    """The ``[tool.ruff.lint]`` table, or None (printed to stderr) on load error."""
    data = _load_pyproject(pyproject)
    if data is None:
        return None
    lint = data.get("tool", {}).get("ruff", {}).get("lint", {})
    if not isinstance(lint, dict):
        print("tool.ruff.lint must be a table", file=sys.stderr)
        return None
    return lint


def _rule_codes(value: object, where: str) -> tuple[list[str], list[str]]:
    """Rule codes from one ignore value: a list of codes, or a single code string."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(code, str) and code.strip() for code in value):
        return [], [f"{where} must be a rule code or a list of rule codes"]
    return [code.strip() for code in value], []


def _global_ignores(table: dict, key: str, where: str, ignored: dict[str, list[str]]) -> list[str]:
    """Merge one global ignore key (``ignore`` or ``extend-ignore``) into the pyproject.toml bucket."""
    codes, findings = _rule_codes(table.get(key, []), f"{where}.{key}")
    if codes:
        ignored.setdefault("pyproject.toml", []).extend(codes)
    return findings


def _per_file_ignores(table: dict, key: str, where: str, ignored: dict[str, list[str]]) -> list[str]:
    """Merge one per-file ignore key (``per-file-ignores`` or its ``extend-*`` twin)."""
    value = table.get(key, {})
    if not isinstance(value, dict):
        return [f"{where}.{key} must be a table"]
    findings: list[str] = []
    for pattern, codes_value in value.items():
        codes, errors = _rule_codes(codes_value, f'{where}.{key}["{pattern}"]')
        findings.extend(errors)
        if codes:
            ignored.setdefault(pattern, []).extend(codes)
    return findings


def _table_ignores(table: dict, where: str) -> tuple[dict[str, list[str]], list[str]]:
    """Ignored codes from the 4 keys of one ruff table, keyed by the exception path."""
    ignored: dict[str, list[str]] = {}
    findings: list[str] = []
    for key in ("ignore", "extend-ignore"):
        findings.extend(_global_ignores(table, key, where, ignored))
    for key in ("per-file-ignores", "extend-per-file-ignores"):
        findings.extend(_per_file_ignores(table, key, where, ignored))
    return ignored, findings


def _lint_ignores(lint: dict) -> tuple[dict[str, list[str]], list[str]]:
    """Ignored codes keyed by the exception path that must cover them."""
    return _table_ignores(lint, "tool.ruff.lint")


def _path_matches(path: object, pattern: str) -> bool:
    """Exact pattern match; a pyproject.toml exception also covers per-file patterns."""
    if path == pattern:
        return True
    return pattern != "pyproject.toml" and path == "pyproject.toml"


def _is_active_approval(entry: dict, today: date) -> bool:
    """Allowed approver plus a valid, unexpired until date."""
    approver = entry.get("approved-by")
    if not isinstance(approver, str) or approver.lower() not in ALLOWED_APPROVERS:
        return False
    until = parse_iso_date(entry.get("until"))
    return until is not None and not is_expired(entry, today)


def _covers(entry: object, pattern: str, today: date) -> bool:
    """One lint exception covers every ignored code at a matching path.

    The Phase 1 schema has no per-rule code field, so coverage keys on
    tool == "ruff", kind == "lint", a matching path, and an active approval.
    """
    if not isinstance(entry, dict):
        return False
    if entry.get("tool") != "ruff" or entry.get("kind") != "lint":
        return False
    return _path_matches(entry.get("path"), pattern) and _is_active_approval(entry, today)


def _active_exceptions(entries: list[dict], pattern: str, today: date) -> list[dict]:
    """Unexpired lint/ruff exceptions whose path covers one ignore pattern."""
    active: list[dict] = []
    for entry in entries:
        if entry.get("tool") != "ruff" or entry.get("kind") != "lint":
            continue
        if _path_matches(entry.get("path"), pattern) and _is_active_approval(entry, today):
            active.append(entry)
    return active


def _registered_covers(row: object, code: str, exception_ids: set[str]) -> bool:
    """One registered allowlist row pins one rule code back to an exception id."""
    if not isinstance(row, dict):
        return False
    if row.get("path") != "pyproject.toml" or row.get("symbol") != code:
        return False
    return row.get("id") in exception_ids


def _no_exception_finding(pattern: str, code: str) -> str:
    return (
        f'ruff ignore "{code}" for "{pattern}" has no unexpired allowlist exception '
        f'(kind=lint, tool=ruff, path="{pattern}" or "pyproject.toml", approved-by morgan or tom)'
    )


def _code_findings(pattern: str, code: str, active: list[dict], rows: list[dict]) -> list[str]:
    """Findings for one ignored rule code: it needs an exception AND a registration."""
    if not active:
        return [_no_exception_finding(pattern, code)]
    exception_ids = {entry["id"] for entry in active if isinstance(entry.get("id"), str)}
    if not any(_registered_covers(row, code, exception_ids) for row in rows):
        return [
            f'ruff ignore "{code}" for "{pattern}" has no registered_allowlists row '
            f'(same id as the exception, path="pyproject.toml", symbol="{code}")'
        ]
    return []


def _coverage_findings(
    ignored: dict[str, list[str]], entries: list[dict], today: date, rows: list[dict] | None
) -> list[str]:
    """Coverage findings for one merged code map, under the active coverage rule."""
    findings: list[str] = []
    for pattern, codes in ignored.items():
        if REQUIRE_REGISTERED_ROW:
            active = _active_exceptions(entries, pattern, today)
            for code in codes:
                findings.extend(_code_findings(pattern, code, active, rows or []))
        else:
            for code in codes:
                if not any(_covers(entry, pattern, today) for entry in entries):
                    findings.append(_no_exception_finding(pattern, code))
    return findings


def check_ruff_ignores(lint: dict, entries: list[dict], today: date, rows: list[dict] | None = None) -> list[str]:
    """Findings for every ignored rule lacking a matching, unexpired exception.

    The first argument stays lint-shaped so the re-crm-poc direct-call tests
    keep working. With REQUIRE_REGISTERED_ROW, each code also needs a
    registered_allowlists row; rows=None fails closed.
    """
    ignored, findings = _lint_ignores(lint)
    findings.extend(_coverage_findings(ignored, entries, today, rows))
    return findings


def _merge_new_codes(base: dict[str, list[str]], extra: dict[str, list[str]]) -> dict[str, list[str]]:
    """Codes in extra that base does not already report, so one code gets one finding."""
    merged: dict[str, list[str]] = {}
    for pattern, codes in extra.items():
        known = base.get(pattern, [])
        new_codes = [code for code in codes if code not in known]
        if new_codes:
            merged[pattern] = new_codes
    return merged


def _extend_findings(ruff: dict, pyproject: Path) -> list[str]:
    """[tool.ruff] extend imports settings the gate cannot see; reject every value."""
    if "extend" not in ruff:
        return []
    return [
        f'ruff extend in "{pyproject}": [tool.ruff] extend is not allowed; move the settings '
        f"into the root pyproject.toml [tool.ruff.lint], or record an approved exception"
    ]


def _unmanaged_message(path: Path) -> str:
    return (
        f'unmanaged ruff config "{path}": move the settings into the root pyproject.toml '
        f"[tool.ruff.lint], or record an approved exception"
    )


def _nested_pyproject_unmanaged(path: Path) -> bool:
    """A nested pyproject.toml is unmanaged when it holds [tool.ruff] or is invalid TOML."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError):
        return True
    tool = data.get("tool")
    return isinstance(tool, dict) and "ruff" in tool


def _unmanaged_findings(root: Path, pyproject: Path) -> list[str]:
    """Findings for ruff config files the root pyproject.toml does not manage."""
    findings: list[str] = []
    managed = {pyproject.resolve(), (root / "pyproject.toml").resolve()}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name not in _SKIP_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if name in _RUFF_CONFIG_NAMES:
                findings.append(_unmanaged_message(path))
            elif name == "pyproject.toml" and path.resolve() not in managed:
                if _nested_pyproject_unmanaged(path):
                    findings.append(_unmanaged_message(path))
    return findings


def _resolve_today(parser: argparse.ArgumentParser, value: str | None) -> date:
    """Today's UTC date, or the parsed --today override (parser.error on a bad value)."""
    if value is None:
        return datetime.now(timezone.utc).date()
    today = parse_iso_date(value)
    if today is None:
        parser.error(f"--today must be YYYY-MM-DD, got {value!r}")
    return today


def _resolve_paths(args: argparse.Namespace) -> tuple[Path, Path, Path]:
    """The (walk root, pyproject, registry) triple from the parsed CLI options."""
    if args.root is not None:
        root = args.root
    elif args.pyproject is not None:
        root = args.pyproject.parent
    else:
        root = Path.cwd()
    pyproject = args.pyproject if args.pyproject is not None else root / "pyproject.toml"
    registry = args.registry if args.registry is not None else root / "allowlist-exceptions.json"
    return root, pyproject, registry


def _load_gate_inputs(pyproject: Path, registry_path: Path) -> tuple[dict, dict, dict] | None:
    """The (ruff, lint, registry) tables, or None on a usage error (exit 2)."""
    data = _load_pyproject(pyproject)
    if data is None:
        return None
    ruff = _ruff_table(data)
    if ruff is None:
        return None
    lint = ruff.get("lint", {})
    if not isinstance(lint, dict):
        print("tool.ruff.lint must be a table", file=sys.stderr)
        return None
    registry = load_registry(registry_path)
    if registry is None:
        return None
    return ruff, lint, registry


def _gate_findings(
    root: Path, pyproject: Path, ruff: dict, lint: dict, registry: dict, today: date
) -> list[str]:
    """All gate findings in report order: extend, unmanaged configs, ignore coverage."""
    entries = registry.get("exceptions", [])
    rows = registry.get("registered_allowlists", [])
    findings = _extend_findings(ruff, pyproject)
    findings.extend(_unmanaged_findings(root, pyproject))
    findings.extend(check_ruff_ignores(lint, entries, today, rows))
    lint_ignored, _ = _lint_ignores(lint)
    top_ignored, top_shape_findings = _table_ignores(ruff, "tool.ruff")
    findings.extend(top_shape_findings)
    findings.extend(_coverage_findings(_merge_new_codes(lint_ignored, top_ignored), entries, today, rows))
    return findings


def _report(findings: list[str]) -> int:
    """Print findings (exit 1) or the OK line (exit 0)."""
    if findings:
        for finding in findings:
            print(finding)
        return 1
    print("ruff-allowlist: OK (no unapproved ruff ignores)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check ruff ignores against expiring allowlist exceptions (GMA-773).")
    parser.add_argument("--root", type=Path, default=None, help="repo root (default: cwd, or the --pyproject directory)")
    parser.add_argument("--registry", type=Path, default=None, help="registry path (default: <root>/allowlist-exceptions.json)")
    parser.add_argument("--today", default=None, help="override today's UTC date (tests only)")
    parser.add_argument("--pyproject", type=Path, default=None, help="pyproject path (default: <root>/pyproject.toml)")
    args = parser.parse_args(argv)

    today = _resolve_today(parser, args.today)
    root, pyproject, registry_path = _resolve_paths(args)
    inputs = _load_gate_inputs(pyproject, registry_path)
    if inputs is None:
        return 2
    ruff, lint, registry = inputs
    return _report(_gate_findings(root, pyproject, ruff, lint, registry, today))


if __name__ == "__main__":
    raise SystemExit(main())
