#!/usr/bin/env python3
"""Blocking PR body blast-radius section check (GMA-509).

Section, comment, and fence parsing lives in scripts/markdown_sections.py
(GMA-774). The result mapping is locked: section_range() returning None is
MISSING; a range whose content is blank after comment masking and
unchecked-box removal is EMPTY. Fenced and indented lines stay content.
"""

from __future__ import annotations

import os
import re
import sys

try:
    from scripts import markdown_sections as md
except ModuleNotFoundError as err:  # run as `python3 scripts/check_pr_body_blast_radius.py`
    if err.name != "scripts":
        raise
    import markdown_sections as md

_HEADING = "## blast radius"
_UNCHECKED_BOX = re.compile(r"^\s*[-*]\s*\[ \]")

MISSING = "Missing `## Blast radius` section (hub template, GMA-509)"
EMPTY = (
    "`## Blast radius` section is empty: describe the blast radius, "
    "tick the checkbox, or write `N/A (docs-only)`"
)


def section_text(body: str) -> str | None:
    """Masked content of the first visible `## Blast radius` section, or None."""
    lines = md.section_range(md.scan(body), _HEADING)
    if lines is None:
        return None
    return "\n".join(line.text for line in lines)


def meaningful(text: str) -> str:
    """Drop unchecked boxes from comment-masked text; return the remaining text."""
    kept = [line for line in text.splitlines() if not _UNCHECKED_BOX.match(line)]
    return "\n".join(kept).strip()


def check_body(body: str) -> list[str]:
    text = section_text(body)
    if text is None:
        return [MISSING]
    if not meaningful(text):
        return [EMPTY]
    return []


def main() -> int:
    body = os.environ.get("PR_BODY", "")
    if not body and not sys.stdin.isatty():
        body = sys.stdin.read()
    errors = check_body(body)
    for msg in errors:
        print(f"::error title=PR body blast radius::{msg}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
