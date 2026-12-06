#!/usr/bin/env python3
"""Shared helpers for hub T3 plan template body. Body starts at the first `TLDR:` line."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL_DOC = REPO_ROOT / "docs" / "shared" / "t3-plan-template.md"

COPY_COMMAND = (
    "mkdir -p docs/shared\n"
    "python3 /path/to/agent-bootstrap/scripts/hub_t3_plan_template.py "
    "copy --out docs/shared/t3-plan-template.md"
)
CHECK_COMMAND = (
    "python3 /path/to/agent-bootstrap/scripts/hub_t3_plan_template.py "
    "check --file docs/shared/t3-plan-template.md"
)

HEADER_LABELS = (
    "TLDR:",
    "Freshness check:",
    "Real user problem? y/n",
)


def body_from_canonical_markdown(text: str) -> str:
    """Extract installable body from first line starting with `TLDR:` through EOF."""
    lines = text.splitlines()
    out: list[str] = []
    found = False
    for line in lines:
        if line.startswith("TLDR:"):
            found = True
        if found:
            out.append(line)
    if not out:
        raise ValueError("canonical markdown has no TLDR: line")
    return "\n".join(out).rstrip() + "\n"


def validate_installed_body_header(body: str) -> str | None:
    """Return an error when the three header labels do not lead the installable body in order."""
    lines = body.splitlines()
    first_non_blank = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first_non_blank is None:
        return "empty installable body"
    if lines[first_non_blank].strip() != HEADER_LABELS[0]:
        return (
            f"installed body must lead with {HEADER_LABELS[0]!r}, "
            f"got {lines[first_non_blank].strip()!r}"
        )
    pos = first_non_blank + 1
    for expected in HEADER_LABELS[1:]:
        found = False
        while pos < len(lines):
            stripped = lines[pos].strip()
            if stripped == expected:
                pos += 1
                found = True
                break
            if stripped in HEADER_LABELS:
                return f"label {expected!r} must appear before {stripped!r}"
            pos += 1
        if not found:
            return f"missing label {expected!r}"
    return None


def hub_root_from_args(hub_root: Path | None) -> Path:
    return (hub_root or REPO_ROOT).resolve()


def read_canonical_body(hub_root: Path | None = None) -> str:
    doc = hub_root_from_args(hub_root) / CANONICAL_DOC.relative_to(REPO_ROOT)
    return body_from_canonical_markdown(doc.read_text(encoding="utf-8"))


def check_t3_plan_template_file(hub_root: Path, plan_file: Path) -> str | None:
    """Return None if match, else a short error message."""
    expected = read_canonical_body(hub_root)
    if not plan_file.is_file():
        return f"missing {plan_file}"
    actual = plan_file.read_text(encoding="utf-8")
    if actual != expected:
        return (
            f"{plan_file} body (from TLDR:) does not match hub "
            "docs/shared/t3-plan-template.md"
        )
    err = validate_installed_body_header(actual)
    if err:
        return err
    return None


def check_canonical_doc(hub_root: Path) -> str | None:
    doc = hub_root / CANONICAL_DOC.relative_to(REPO_ROOT)
    if not doc.is_file():
        return f"missing {doc}"
    text = doc.read_text(encoding="utf-8")
    try:
        body = body_from_canonical_markdown(text)
    except ValueError as exc:
        return str(exc)
    err = validate_installed_body_header(body)
    if err:
        return f"{doc}: {err}"
    return None


def cmd_copy(hub_root: Path, out: Path) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    body = read_canonical_body(hub_root)
    out.write_text(body, encoding="utf-8")
    return 0


def cmd_check(hub_root: Path, plan_file: Path) -> int:
    err = check_t3_plan_template_file(hub_root, plan_file)
    if err:
        print(err, file=sys.stderr)
        return 1
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=f"Install:\n{COPY_COMMAND}\n\nVerify:\n{CHECK_COMMAND}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--hub-root",
        type=Path,
        default=None,
        help="agent-bootstrap root (default: parent of scripts/)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    copy_p = sub.add_parser("copy", help="Write T3 plan template body starting at TLDR:")
    copy_p.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Destination docs/shared/t3-plan-template.md path",
    )
    check_p = sub.add_parser("check", help="Verify T3 plan template matches hub canonical TLDR: body")
    check_p.add_argument(
        "--file",
        type=Path,
        required=True,
        help="Path to docs/shared/t3-plan-template.md to verify",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    hub_root = hub_root_from_args(args.hub_root)
    if args.command == "copy":
        return cmd_copy(hub_root, args.out)
    if args.command == "check":
        return cmd_check(hub_root, args.file)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
