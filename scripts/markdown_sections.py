#!/usr/bin/env python3
"""Shared Markdown section, comment, and fence helper for PR-body checks (GMA-774).

One left-to-right scan tracks fence state and comment state together: a
`<!--` inside a fence is literal text, and a fence line inside a comment
never opens a fence. On a fence opener line, everything after the marker
is the info string, so a `<!--` there is literal and cannot leave a
comment open past the fence. Comment characters are masked with spaces,
so line indexes stay aligned with `body.splitlines()`.

Recorded limits (plan section 8): a fence inside a blockquote is not tracked
(F30), and a tab-indented fence opener or closer still works under the
historical `\\s{0,3}` indent rule (F31, F47).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_CLOSER = re.compile(r"^\s{0,3}(`{3,}|~{3,})[ \t]*$")
_BACKTICK_RUN = re.compile(r"`+")
_QUOTED = re.compile(r"^ {0,3}>")
_COMMENT_OPEN = "<!--"
_COMMENT_CLOSE = "-->"


@dataclass(frozen=True)
class MdLine:
    index: int
    text: str
    raw: str
    in_fence: bool
    quoted: bool
    indented_code: bool


def _mask_comment_chars(text: str) -> str:
    return " " * len(text)


def _code_span_end(line: str, opening: re.Match) -> int | None:
    """Index just past the closing run of exactly the opening run's length."""
    for run in _BACKTICK_RUN.finditer(line, opening.end()):
        if len(run.group(0)) == len(opening.group(0)):
            return run.end()
    return None


def _mask_line_comments(line: str, in_comment: bool) -> tuple[str, bool]:
    """Mask comment text with spaces; return the masked line and comment state."""
    parts: list[str] = []
    pos = 0
    # Each step breaks or advances pos by at least one character, so
    # len(line) steps always suffice; exhausting the range can only leave
    # pos == len(line), where the trailing append would be empty anyway.
    for _ in range(len(line)):
        if in_comment:
            close = line.find(_COMMENT_CLOSE, pos)
            if close == -1:
                parts.append(_mask_comment_chars(line[pos:]))
                break
            parts.append(_mask_comment_chars(line[pos : close + len(_COMMENT_CLOSE)]))
            pos = close + len(_COMMENT_CLOSE)
            in_comment = False
            continue
        span = _BACKTICK_RUN.search(line, pos)
        open_at = line.find(_COMMENT_OPEN, pos)
        if span is not None and (open_at == -1 or span.start() < open_at):
            span_end = _code_span_end(line, span)
            skip_to = span.end() if span_end is None else span_end
            parts.append(line[pos:skip_to])
            pos = skip_to
            continue
        if open_at == -1:
            parts.append(line[pos:])
            break
        parts.append(line[pos:open_at])
        parts.append(_mask_comment_chars(_COMMENT_OPEN))
        pos = open_at + len(_COMMENT_OPEN)
        in_comment = True
    return "".join(parts), in_comment


def is_indented_code(line: str) -> bool:
    """4+ spaces of indent after optional blockquote markers, on non-blank text."""
    rest = line
    # Each marker strip consumes at least one character, so len(line)
    # iterations strip every marker; later iterations are no-ops.
    for _ in range(len(line)):
        if rest.lstrip().startswith(">"):
            rest = rest.lstrip()[1:]
            if rest.startswith(" "):
                rest = rest[1:]
    return bool(rest.startswith("    ") and rest.strip())


def _is_quoted(line: str) -> bool:
    return bool(_QUOTED.match(line))


def _closing_marker(line: str, fence_char: str, fence_len: int) -> bool:
    closer = _CLOSER.match(line)
    return bool(
        closer
        and closer.group(1)[:1] == fence_char
        and len(closer.group(1)) >= fence_len
    )


def scan(body: str) -> list[MdLine]:
    """Every line of the body, with fence, quote, and indent flags, comments masked."""
    lines: list[MdLine] = []
    fence_char = ""
    fence_len = 0
    in_comment = False
    for index, raw in enumerate(body.splitlines()):
        raw = raw.replace("\r", "")
        if fence_char:
            if _closing_marker(raw, fence_char, fence_len):
                fence_char = ""
            lines.append(MdLine(index, raw, raw, True, _is_quoted(raw), False))
            continue
        text, in_comment = _mask_line_comments(raw, in_comment)
        opener = _FENCE.match(text)
        if opener:
            fence_char = opener.group(1)[:1]
            fence_len = len(opener.group(1))
            # A comment open before the marker would have masked the marker,
            # so an opener line always leaves the fence with no open comment.
            # Everything after the marker is the info string: restore it from
            # raw so a `<!--` there cannot leak comment state past the fence.
            text = raw
            in_comment = False
            lines.append(MdLine(index, text, raw, True, _is_quoted(text), False))
            continue
        lines.append(
            MdLine(index, text, raw, False, _is_quoted(text), is_indented_code(text))
        )
    return lines


def visible(lines: list[MdLine]) -> list[MdLine]:
    """Drop fence lines and lines inside fences."""
    return [line for line in lines if not line.in_fence]


def _heading_index(lines: list[MdLine], heading: str) -> int | None:
    wanted = heading.strip().lower()
    for position, line in enumerate(lines):
        if (
            not line.in_fence
            and not line.indented_code
            and line.text.strip().lower() == wanted
        ):
            return position
    return None


def _section_end(lines: list[MdLine], start: int) -> int:
    for position in range(start + 1, len(lines)):
        line = lines[position]
        if line.in_fence or line.indented_code:
            continue
        if line.text.startswith("## ") or line.text.startswith("# "):
            return position
    return len(lines)


def section(lines: list[MdLine], heading: str) -> list[MdLine] | None:
    """Visible lines of the first matching section, or None when no heading matches."""
    start = _heading_index(lines, heading)
    if start is None:
        return None
    end = _section_end(lines, start)
    return [line for line in lines[start + 1 : end] if not line.in_fence]


def section_range(lines: list[MdLine], heading: str) -> list[MdLine] | None:
    """Every line of the first matching section, fences and indented code kept.

    Returns None only when no heading matches. Comment text stays masked in
    each line's text, so the blast-radius check can treat a range whose
    masked, box-stripped content is blank as EMPTY.
    """
    start = _heading_index(lines, heading)
    if start is None:
        return None
    end = _section_end(lines, start)
    return lines[start + 1 : end]


def countable(lines: list[MdLine]) -> list[MdLine]:
    """Drop indented code lines. Keep blockquoted lines that are not indented code."""
    return [line for line in lines if not line.indented_code]
