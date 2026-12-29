#!/usr/bin/env python3
"""Process-field rules for PR bodies (GMA-783). Report-only helpers; stdlib only.

Fields: Plan-doc, Lesson, Cap+1, Tom-decision. Field lines come from
countable visible Markdown lines (scripts/markdown_sections.py); quoted
lines never supply a field. Card ids are scanned on all countable visible
lines, including quoted lines and inline code, after URLs are removed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import SplitResult, urlsplit

try:
    from scripts import markdown_sections as md
    from scripts.review_policy import parse_verdict
except ModuleNotFoundError as err:  # run as `python3 scripts/pr_body_fields.py`
    if err.name != "scripts":
        raise
    import markdown_sections as md
    from review_policy import parse_verdict

FIELDS = ("Plan-doc", "Lesson", "Cap+1", "Tom-decision")
_LABELS = {field.lower(): field for field in FIELDS}

_FIELD_LINE = re.compile(r"^\s*(?:[-*]\s+)?([A-Za-z0-9+-]+):[ \t]*(.*)$")
_REVIEW_ROUND = re.compile(r"^\s*(?:[-*]\s+)?review-round:\s*(\d+)\s*/\s*(\d+)\s*$", re.I)
_VERDICT_LINE = re.compile(r"^\s*(?:[-*]\s+)?(Verdict:.*)$", re.I)
_URL_TOKEN = re.compile(r"https?://[^\s<>`\[\]()]+")
_CARD_ID = re.compile(r"(?<![A-Za-z0-9_])t[0-9]+(?:u|s[0-9]+)(?![A-Za-z0-9_])")
_TICKET = re.compile(r"linear\.app/[^\s/]+/issue/([A-Za-z][A-Za-z0-9]*-\d+)", re.I)
_ISSUE_ID = re.compile(r"[A-Za-z][A-Za-z0-9]*-\d+")
_NONE_REASON = re.compile(r"^none:\s*(.*)$", re.I)
_BAD_REASONS = frozenset({"todo", "tbd", "n/a"})
_PLACEHOLDER = re.compile(r"^<[^>]*>$")
_HAS_LETTER = re.compile(r"[A-Za-z]")

PLAN_DOC_RULE = "must be a https://linear.app/<org>/document/<slug> URL"
LESSON_RULE = "must be a lesson link or `none: <reason>` with a real reason"
CAP_MISSING_RULE = (
    "missing Linear CoS comment link for the over-cap round; "
    "Cap+1 must be https://linear.app/<org>/issue/<KEY-N>#comment-<id>"
)
CAP_INVALID_RULE = "must be a Linear comment URL on the PR's Linear ticket"
TOM_INVALID_RULE = "must be a Linear comment URL (the Tom decision record)"
TOM_MISSING_RULE = (
    "missing Tom decision comment link (Tom-decision) for each distinct card id "
    "cited in the body"
)


@dataclass(frozen=True)
class FieldFlag:
    field: str
    rule: str


def field_lines(body: str) -> list[tuple[str, str]]:
    """(label, value) pairs from countable visible non-quoted field lines."""
    pairs: list[tuple[str, str]] = []
    for line in md.countable(md.visible(md.scan(body))):
        if line.quoted:
            continue
        match = _FIELD_LINE.match(line.text)
        if match and match.group(1).lower() in _LABELS:
            pairs.append((_LABELS[match.group(1).lower()], match.group(2).strip()))
    return pairs


def field_values(body: str, field: str) -> list[str]:
    return [value for label, value in field_lines(body) if label == field]


def extract_url(value: str) -> str | None:
    """One link value: bare URL, <URL>, [text](URL), or `URL`; else None."""
    text = value.strip()
    if text.startswith("<") and text.endswith(">"):
        text = text[1:-1].strip()
    elif text.startswith("`") and text.endswith("`"):
        text = text.strip("`").strip()
    else:
        markdown = re.fullmatch(r"\[[^\]]*\]\(([^)\s]+)\)", text)
        if markdown:
            text = markdown.group(1)
    if re.fullmatch(r"https?://[^\s<>`]+", text):
        return text
    return None


def linear_document_key(url: str) -> tuple[str, str] | None:
    """(org, slug) for https://linear.app/<org>/document/<slug>; query/fragment ignored."""
    parts = _linear_https_parts(url)
    if parts is None:
        return None
    segments = _path_segments(parts.path)
    if len(segments) != 3 or segments[1] != "document":
        return None
    return segments[0], segments[2]


def plan_doc_ok(value: str) -> bool:
    url = extract_url(value)
    return url is not None and linear_document_key(url) is not None


def _none_reason_ok(reason: str) -> bool:
    text = reason.strip()
    if text.lower() in _BAD_REASONS or _PLACEHOLDER.match(text):
        return False
    return bool(_HAS_LETTER.search(text))


def lesson_ok(value: str) -> bool:
    none_match = _NONE_REASON.match(value.strip())
    if none_match:
        return _none_reason_ok(none_match.group(1))
    url = extract_url(value)
    if url is None:
        return False
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.netloc) and parts.path.strip("/") != ""


def _linear_https_parts(url: str) -> SplitResult | None:
    """SplitResult for an https://linear.app URL; None for any other URL."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() != "linear.app":
        return None
    return parts


def _path_segments(path: str) -> list[str]:
    return [segment for segment in path.split("/") if segment]


def _comment_id(fragment: str) -> str | None:
    if fragment.startswith("comment-") and fragment != "comment-":
        return fragment[len("comment-"):]
    return None


def _issue_id(segments: list[str]) -> str | None:
    # len == 2 pads issue to "" and _ISSUE_ID rejects it; a valid issue id
    # sits at index 2, so `< 3` and `<= 2` accept the same inputs.
    if len(segments) < 3 or segments[1] != "issue":
        return None
    issue = segments[2] if len(segments) >= 3 else ""
    if not _ISSUE_ID.fullmatch(issue):
        return None
    return issue.upper()


def linear_comment_key(url: str) -> tuple[str, str] | None:
    """(issue id upper, comment id) for a Linear issue comment URL."""
    parts = _linear_https_parts(url)
    if parts is None:
        return None
    comment = _comment_id(parts.fragment)
    issue = _issue_id(_path_segments(parts.path))
    if comment is None or issue is None:
        return None
    return issue, comment


def body_ticket(body: str) -> str | None:
    """Ticket id from the first Linear: field line that carries an issue URL."""
    for line in md.countable(md.visible(md.scan(body))):
        if line.quoted or not re.match(r"^\s*(?:[-*]\s+)?linear:", line.text, re.I):
            continue
        match = _TICKET.search(line.text)
        if match:
            return match.group(1).upper()
    return None


def body_round(body: str) -> tuple[int | None, int | None, str]:
    """(round, cap, source) from Review-round: or a copied Verdict: line."""
    for line in md.countable(md.visible(md.scan(body))):
        if line.quoted:
            continue
        match = _REVIEW_ROUND.match(line.text)
        if match:
            return int(match.group(1)), int(match.group(2)), "body"
        verdict_match = _VERDICT_LINE.match(line.text)
        if verdict_match:
            verdict = parse_verdict(verdict_match.group(1))
            if verdict is not None:
                return verdict.round, verdict.cap, "body"
    return None, None, "unknown"


def card_ids(body: str) -> set[str]:
    """Distinct card ids on countable visible lines, URLs removed first."""
    ids: set[str] = set()
    for line in md.countable(md.visible(md.scan(body))):
        ids.update(_CARD_ID.findall(_URL_TOKEN.sub(" ", line.text)))
    return ids


def _duplicate_flags(pairs: list[tuple[str, str]]) -> list[FieldFlag]:
    flags: list[FieldFlag] = []
    for field in ("Plan-doc", "Lesson", "Cap+1"):
        if sum(1 for label, _ in pairs if label == field) > 1:
            flags.append(FieldFlag(field, f"Duplicate `{field}:` line"))
    return flags


def _single_field_flags(
    pairs: list[tuple[str, str]], field: str, ok, rule: str,
) -> list[FieldFlag]:
    values = [value for label, value in pairs if label == field]
    if not values:
        return [FieldFlag(field, f"Missing `{field}:` line; {rule}")]
    if not ok(values[0]):
        return [FieldFlag(field, f"{field}: {rule}")]
    return []


def cap_plus_one_required(round_no: int | None, cap: int | None) -> bool:
    return round_no is not None and cap is not None and round_no > cap


def _cap_value_ok(value: str, ticket: str | None) -> bool:
    url = extract_url(value)
    key = linear_comment_key(url) if url else None
    if key is None:
        return False
    return ticket is None or key[0] == ticket


def _cap_flags(pairs: list[tuple[str, str]], required: bool, ticket: str | None) -> list[FieldFlag]:
    values = [value for label, value in pairs if label == "Cap+1"]
    if not values:
        if required:
            return [FieldFlag("Cap+1", CAP_MISSING_RULE)]
        return []
    if not _cap_value_ok(values[0], ticket):
        return [FieldFlag("Cap+1", f"Cap+1: {CAP_INVALID_RULE}")]
    return []


def _tom_flags(pairs: list[tuple[str, str]], ids: set[str]) -> list[FieldFlag]:
    values = [value for label, value in pairs if label == "Tom-decision"]
    links: set[tuple[str, str]] = set()
    invalid = False
    for value in values:
        url = extract_url(value)
        key = linear_comment_key(url) if url else None
        if key is None:
            invalid = True
        else:
            links.add(key)
    flags: list[FieldFlag] = []
    if invalid:
        flags.append(FieldFlag("Tom-decision", f"Tom-decision: {TOM_INVALID_RULE}"))
    if len(links) < len(ids):
        flags.append(FieldFlag("Tom-decision", TOM_MISSING_RULE))
    return flags


def check_fields(
    body: str,
    *,
    require_forward: bool = True,
    round_no: int | None = None,
    cap: int | None = None,
    ticket: str | None = None,
) -> list[FieldFlag]:
    """All field findings. round/cap/ticket default to the body's own values.

    Finding order is stable: duplicate-line warnings first (Plan-doc, Lesson,
    Cap+1), then field checks in FIELDS order (Plan-doc, Lesson, Cap+1,
    Tom-decision). Every rule text names its field and never quotes body text.
    """
    if not body.strip():
        return []
    pairs = field_lines(body)
    if round_no is None and cap is None:
        round_no, cap, _ = body_round(body)
    if ticket is None:
        ticket = body_ticket(body)
    flags = _duplicate_flags(pairs)
    if require_forward:
        flags.extend(_single_field_flags(pairs, "Plan-doc", plan_doc_ok, PLAN_DOC_RULE))
        flags.extend(_single_field_flags(pairs, "Lesson", lesson_ok, LESSON_RULE))
    flags.extend(_cap_flags(pairs, cap_plus_one_required(round_no, cap), ticket))
    flags.extend(_tom_flags(pairs, card_ids(body)))
    return flags
