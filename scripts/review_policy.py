#!/usr/bin/env python3
"""Review cap and autonomy tiers v1 (GMA-552).

The numbers and action names live in docs/shared/policy/review-autonomy.json.
This module only reads them. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().parent.parent / "docs" / "shared" / "policy" / "review-autonomy.json"
DECISIONS = ("APPROVE", "REVISE")
VERDICT_RE = re.compile(
    r"^Verdict: (?P<decision>(?i:approve|revise)) @(?P<sha>[0-9a-f]{7,40}) "
    r"\(round (?P<round>\d+)/(?P<cap>\d+)(?: [^,)]+)?, (?P<model>[^)]+)\)$"
)
LINEAR_API_URL = "https://api.linear.app/graphql"
LINEAR_ISSUE_COMMENTS_PAGE = """
query($id: String!, $after: String) {
  issue(id: $id) {
    identifier
    comments(first: 50, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { body }
    }
  }
}
"""
VERDICT_PREFIX_RE = re.compile(r"^Verdict:\s", re.I)
TICKET_IN_LINEAR_RE = re.compile(r"linear\.app/[^\s]+/issue/(GMA-\d+)", re.I)
TICKET_TOKEN_RE = re.compile(r"\b(GMA-\d+)\b", re.I)
TICKET_ARG_RE = re.compile(r"^GMA-\d+$", re.I)
LEGACY_CAP_PLUS_ONE_ACTION = "review-cap-plus-one-small"
CAP_PLUS_ONE_ACTION = "review-cap-plus-one"
RESTAMP_ACTION = "post-approve-restamp"
RESTAMP_MARKER = "re-stamp"
RESTAMP_RANGE_RE = re.compile(r"^Re-stamp-Range:\s*([0-9a-f]{40})\.\.([0-9a-f]{40})\s*$", re.M)
SHA40_RE = re.compile(r"[0-9a-f]{40}")
ROUND_SUFFIX_RE = re.compile(r"round \d+/\d+ (?P<suffix>[^,)]+),")

INDEP_FIELD_RE = re.compile(
    r"^(Implementer-Model|Implementer-Session|Review-Session):[^\S\r\n]*(.*)$", re.I | re.M,
)
BANNED_TOKENS = frozenset({"n/a", "none", "unknown", "direct"})
TRAILING_PAREN_RE = re.compile(r"\s*\([^()]*\)$")
TRAILING_EFFORT_RE = re.compile(r"\s+(low|medium|high|xhigh|max)$")

CHECK_ROUND_FAIL_EXIT = 3

CLOSE_OUT_PHRASES = {
    "cos-may-merge": "APPROVE — CoS may merge",
    "hold-for-tom": "APPROVE — hold for Tom stamp",
    "cos-gate-only": "APPROVE — CoS gate only; apply still blocked",
}
CLOSE_OUT_DEFAULT = "cos-may-merge"


SEARCH_PAGE_LIMIT = 100


class GhError(Exception):
    """GitHub CLI invocation or JSON parse failed."""


class LinearError(Exception):
    """Linear API request failed."""


CHECK_ROUND_HINTS = {
    "ticket_missing": "add a Linear: https://linear.app/... issue URL line to the PR body",
    "ticket_ambiguous": "use one ticket id in the PR body or pass --ticket GMA-###",
    "ticket_invalid": "--ticket must match GMA-###",
    "ticket_mismatch": "--ticket must match the PR Linear: issue id",
    "ticket_siblings_required": "pass --prior-pr-json for offline snapshots or use --pr for gh lookup",
    "gh_search_limit": "PR search returned 100 hits (per state); pass --prior-pr-json or narrow query",
    "gh_error": "gh command failed; check GH_TOKEN and network",
    "t3_round5_needs_cos_note": "add a Linear CoS comment per policy t3_round5_cos_note",
    "linear_error": "Linear comments unavailable; set LINEAR_API_KEY or pass --linear-comments-json",
    "restamp_refused": "re-stamp needs --restamp, cap 2, two reviewed SHAs, an APPROVE 2/2 on this PR, a new head, and a self action approver",
    "restamp_invalid": "the recorded re-stamp is malformed, its range start differs from the base APPROVE, or an extra verdict sits outside the two base rounds and the re-stamp",
    "restamp_escalate": "REVISE, a repeated re-stamp, a second re-stamp, or a new head after a re-stamp: stop and escalate to the coordinator",
}


@dataclass(frozen=True)
class Verdict:
    decision: str
    sha: str
    round: int
    cap: int
    model: str


def load_policy(path: Path | None = None) -> dict:
    return json.loads((path or POLICY_PATH).read_text(encoding="utf-8"))


def is_small(policy: dict, tier: str, labels: list[str] | tuple[str, ...] = ()) -> bool:
    review = policy["review"]
    return tier in review["small_tiers"] or any(label in review["small_labels"] for label in labels)


def cap_for(policy: dict, tier: str, labels: list[str] | tuple[str, ...] = ()) -> int:
    caps = policy["review"]["caps"]
    if tier not in caps:
        raise ValueError(f"unknown tier {tier!r}; expected one of {sorted(caps)}")
    if is_small(policy, tier, labels):
        return min(caps[tier], caps[policy["review"]["small_tiers"][0]])
    return caps[tier]


def parse_verdict(text: str) -> Verdict | None:
    first = text.strip().splitlines()[0] if text.strip() else ""
    match = VERDICT_RE.match(first.strip())
    if not match:
        return None
    return Verdict(
        match["decision"].upper(),
        match["sha"],
        int(match["round"]),
        int(match["cap"]),
        match["model"],
    )


def format_verdict(decision: str, sha: str, round_no: int, cap: int, model: str, *,
                   implementer_models: list[str] | None = None,
                   implementer_sessions: list[str] | None = None,
                   review_session: str | None = None,
                   close_out: str | None = None,
                   suffix: str | None = None) -> str:
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}")
    if decision == "REVISE" and close_out is not None:
        raise ValueError("--close-out is only valid with APPROVE")
    marker = f" {suffix}" if suffix else ""
    line = f"Verdict: {decision} @{sha} (round {round_no}/{cap}{marker}, {model})"
    groups = (implementer_models, implementer_sessions, review_session)
    if any(groups):
        if not all(groups):
            raise ValueError(
                "--implementer-model, --implementer-session and --review-session must be given together"
            )
        line = (
            f"{line}\n"
            f"Implementer-Model: {', '.join(implementer_models)}\n"
            f"Implementer-Session: {', '.join(implementer_sessions)}\n"
            f"Review-Session: {review_session}"
        )
    if decision == "APPROVE":
        line += f"\n\n{CLOSE_OUT_PHRASES[close_out or CLOSE_OUT_DEFAULT]}"
    return line


def is_restamp(text: str) -> bool:
    """True when the first line is a verdict whose round suffix is exactly
    the re-stamp marker, in any case."""
    first = _first_verdict_line(text)
    if not VERDICT_PREFIX_RE.match(first):
        return False
    match = ROUND_SUFFIX_RE.search(first)
    return match is not None and match["suffix"].strip().lower() == RESTAMP_MARKER


def _long_digits(text: str) -> bool:
    """True when a digit run exceeds int()'s conversion limit; a real
    round or cap never has more than a few digits."""
    return any(len(digits) > 100 for digits in re.findall(r"\d+", text))


def _restamp_verdict(text: str) -> Verdict | None:
    """parse_verdict with the overlong-digit guard."""
    if _long_digits(text):
        return None
    return parse_verdict(text)


def restamp_shape_errors(text: str) -> list[str]:
    """Empty when is_restamp is false. Otherwise: parsed 2/2 verdict,
    40-hex head, exactly one Re-stamp-Range whose end equals the head and
    whose start differs."""
    if not is_restamp(text):
        return []
    errors: list[str] = []
    verdict = _restamp_verdict(text)
    if verdict is None:
        return ["re-stamp first line does not parse as a verdict"]
    if (verdict.round, verdict.cap) != (2, 2):
        errors.append("re-stamp verdict must be round 2/2")
    if not SHA40_RE.fullmatch(verdict.sha):
        errors.append("re-stamp head must be a 40-hex SHA")
    ranges = RESTAMP_RANGE_RE.findall(text)
    if len(ranges) != 1:
        errors.append("re-stamp needs exactly one Re-stamp-Range: <approved40>..<head40> line")
        return errors
    start, end = ranges[0]
    if end != verdict.sha:
        errors.append("Re-stamp-Range end must equal the verdict head SHA")
    if start == end:
        errors.append("Re-stamp-Range start must differ from the head SHA")
    return errors


def lint_restamp(text: str) -> list[str]:
    """Shape errors plus the independence problem and the close-out check."""
    errors = restamp_shape_errors(text)
    if not is_restamp(text):
        return errors
    verdict = _restamp_verdict(text)
    if verdict is None:
        return errors
    problem = _independence_problem(text, verdict.model)
    if problem is not None:
        errors.append(f"{problem[0]}: {problem[1]}")
    return errors + lint_close_out(text)


def format_restamp(base_text: str, approved_sha: str) -> str:
    """Insert the re-stamp marker and the range into a formatted verdict.
    Requires round 2, cap 2, both SHAs 40-hex and different, and valid
    independence labels. A bad input raises ValueError."""
    verdict = parse_verdict(base_text)
    if verdict is None:
        raise ValueError("re-stamp base must be a formatted verdict")
    if (verdict.round, verdict.cap) != (2, 2):
        raise ValueError("re-stamp requires round 2 and cap 2")
    if not SHA40_RE.fullmatch(verdict.sha) or not SHA40_RE.fullmatch(approved_sha):
        raise ValueError("re-stamp SHAs must be 40-hex")
    if verdict.sha == approved_sha:
        raise ValueError("re-stamp head must differ from the approved SHA")
    if _independence_problem(base_text, verdict.model) is not None:
        raise ValueError("re-stamp requires the three independence labels")
    lines = base_text.splitlines()
    lines[0] = lines[0].replace(
        f"(round {verdict.round}/{verdict.cap},",
        f"(round {verdict.round}/{verdict.cap} {RESTAMP_MARKER},", 1,
    )
    lines.insert(1, f"Re-stamp-Range: {approved_sha}..{verdict.sha}")
    return "\n".join(lines)


def same_sha(a: str, b: str) -> bool:
    return a.startswith(b) or b.startswith(a)


def unique_reviewed_shas(history: list[Verdict]) -> list[str]:
    reviewed: list[str] = []
    for v in history:
        if not any(same_sha(v.sha, seen) for seen in reviewed):
            reviewed.append(v.sha)
    return reviewed


def ticket_exception_used(history: list[Verdict]) -> bool:
    """True when a verdict used cap+1 (round > that verdict's recorded cap)."""
    return any(v.round > v.cap for v in history)


def unique_ticket_tokens(text: str) -> list[str]:
    seen: list[str] = []
    for token in TICKET_TOKEN_RE.findall(text):
        upper = token.upper()
        if upper not in seen:
            seen.append(upper)
    return seen


def _ticket_from_linear_line(line: str) -> str | None:
    if not line.strip().lower().startswith("linear:"):
        return None
    match = TICKET_IN_LINEAR_RE.search(line) or TICKET_TOKEN_RE.search(line)
    return match.group(1).upper() if match else None


def _linear_header_value(line: str) -> str:
    return line.split(":", 1)[1].strip() if ":" in line else ""


def _fallback_ticket_from_tokens(body: str) -> tuple[str | None, str | None]:
    tokens = unique_ticket_tokens(body)
    if len(tokens) > 1:
        return None, "ticket_ambiguous"
    if len(tokens) == 1:
        return tokens[0], None
    return None, "ticket_missing"


def check_round_fail_exit() -> int:
    return CHECK_ROUND_FAIL_EXIT


def _linear_line_ticket(line: str) -> tuple[str | None, str | None]:
    value = _linear_header_value(line)
    if re.fullmatch(r"N/A", value, flags=re.I):
        return None, "ticket_missing"
    tokens = unique_ticket_tokens(line)
    if len(tokens) > 1:
        return None, "ticket_ambiguous"
    if len(tokens) == 1:
        return tokens[0], None
    found = _ticket_from_linear_line(line)
    if found:
        return found, None
    return None, "ticket_missing"


def parse_ticket_from_body(body: str) -> tuple[str | None, str | None]:
    """Return (ticket_id, problem). problem is ticket_missing, ticket_ambiguous, or None."""
    linear_tickets: list[str] = []
    for line in body.splitlines():
        if not line.strip().lower().startswith("linear:"):
            continue
        ticket, problem = _linear_line_ticket(line)
        if problem:
            return None, problem
        if ticket:
            linear_tickets.append(ticket)
    if linear_tickets:
        distinct = list(dict.fromkeys(linear_tickets))
        if len(distinct) > 1:
            return None, "ticket_ambiguous"
        return distinct[0], None
    return _fallback_ticket_from_tokens(body)


def parse_ticket_id(body: str) -> str | None:
    ticket, problem = parse_ticket_from_body(body)
    return None if problem else ticket


def normalize_ticket_arg(explicit: str) -> str:
    ticket = explicit.strip().upper()
    if not TICKET_ARG_RE.fullmatch(ticket):
        raise ValueError(f"--ticket must match GMA-###, got {explicit!r}")
    return ticket


def explicit_body_ticket_conflict(
    arg_ticket: str, body_ticket: str | None, body_problem: str | None,
) -> bool:
    return body_problem is None and body_ticket is not None and arg_ticket != body_ticket


def resolve_ticket_for_check(explicit: str | None, body: str) -> tuple[str | None, str | None]:
    body_ticket, body_problem = parse_ticket_from_body(body)
    if explicit:
        try:
            arg_ticket = normalize_ticket_arg(explicit)
        except ValueError:
            return None, "ticket_invalid"
        if body_problem == "ticket_ambiguous":
            tokens = unique_ticket_tokens(body)
            if arg_ticket in tokens:
                return None, "ticket_ambiguous"
            return None, "ticket_mismatch"
        if explicit_body_ticket_conflict(arg_ticket, body_ticket, body_problem):
            return None, "ticket_mismatch"
        return arg_ticket, None
    if body_problem:
        return None, body_problem
    return body_ticket, None


def resolve_ticket_id(explicit: str | None, body: str) -> str | None:
    ticket, problem = resolve_ticket_for_check(explicit, body)
    return None if problem else ticket


def body_ticket_matches(body: str, ticket: str) -> bool:
    found, problem = parse_ticket_from_body(body)
    return problem is None and found == ticket.upper()


def _first_verdict_line(body: str) -> str:
    return body.strip().splitlines()[0].strip() if body.strip() else ""


def _parse_utc(raw: str) -> datetime | None:
    """Aware UTC datetime, or None. A trailing Z is replaced for Python 3.9.
    A naive value keeps tzinfo None; callers decide what that means."""
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(timezone.utc)


def _independence_cutoff(policy: dict) -> datetime | None:
    raw = policy["review"].get("independence_cutoff")
    if raw is None:
        return None
    cutoff = _parse_utc(str(raw))
    if cutoff is None or cutoff.tzinfo is None:
        raise ValueError(f"invalid review.independence_cutoff {raw!r}")
    return cutoff


def is_grandfathered(comment: dict, policy: dict) -> bool:
    cutoff = _independence_cutoff(policy)
    created = comment.get("createdAt")
    if cutoff is None or not isinstance(created, str):
        return False
    moment = _parse_utc(created)
    return moment is not None and moment.tzinfo is not None and moment < cutoff


def _verdict_author_set(policy: dict) -> set[str]:
    authors = policy["review"].get("verdict_authors")
    if not isinstance(authors, list):
        raise ValueError("review.verdict_authors must be a list of logins")
    logins: set[str] = set()
    for entry in authors:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(f"review.verdict_authors entry invalid: {entry!r}")
        logins.add(entry.strip().lower())
    return logins


def _comment_login(comment: dict) -> str | None:
    author = comment.get("author")
    if not isinstance(author, dict):
        return None
    login = author.get("login")
    if not isinstance(login, str) or not login.strip():
        return None
    return login


def _banned_token(token: str) -> bool:
    if token in BANNED_TOKENS:
        return True
    return any(token.endswith("/" + banned) for banned in BANNED_TOKENS)


def normalize_model(raw: str) -> str:
    """Lowercased model id: effort suffixes and provider prefixes stripped; '' when banned."""
    token = raw.strip().lower()
    while True:
        stripped = TRAILING_PAREN_RE.sub("", token)
        match = TRAILING_EFFORT_RE.search(stripped)
        if match:
            stripped = stripped[:match.start()]
        stripped = stripped.strip()
        if stripped == token:
            break
        token = stripped
    if _banned_token(token):
        return ""
    segment = token.rsplit("/", 1)[-1].strip()
    return "" if segment in BANNED_TOKENS else segment


def _independence_fields(text: str) -> dict[str, str]:
    """Line-start label values; the first copy of a key wins."""
    fields: dict[str, str] = {}
    for match in INDEP_FIELD_RE.finditer(text):
        fields.setdefault(match.group(1).lower(), match.group(2).rstrip("\r").strip())
    return fields


def _split_tokens(value: str) -> list[str]:
    return [token.strip() for token in value.split(",") if token.strip()]


def _models_ok(tokens: list[str]) -> bool:
    return bool(tokens) and all(normalize_model(t) for t in tokens)


def _sessions_ok(tokens: list[str]) -> bool:
    return bool(tokens) and all(not _banned_token(t.lower()) for t in tokens)


def _review_session_ok(value: str) -> bool:
    return bool(value) and "," not in value and not _banned_token(value.lower())


def _missing_field_detail(fields: dict[str, str]) -> str | None:
    if not _models_ok(_split_tokens(fields.get("implementer-model", ""))):
        return "implementer-model"
    if not _sessions_ok(_split_tokens(fields.get("implementer-session", ""))):
        return "implementer-session"
    if not _review_session_ok(fields.get("review-session", "")):
        return "review-session"
    return None


def _same_session_detail(fields: dict[str, str]) -> str | None:
    review = fields["review-session"].strip()
    for token in _split_tokens(fields["implementer-session"]):
        if token == review:
            return review
    return None


def _same_model_detail(fields: dict[str, str], review_model: str) -> str | None:
    reviewer = normalize_model(review_model)
    for token in _split_tokens(fields["implementer-model"]):
        model = normalize_model(token)
        if model and model == reviewer:
            return model
    return None


def _independence_problem(text: str, review_model: str) -> tuple[str, str] | None:
    fields = _independence_fields(text)
    detail = _missing_field_detail(fields)
    if detail:
        return "missing_independence_field", detail
    if not normalize_model(review_model):
        return "missing_independence_field", "reviewer-model"
    detail = _same_session_detail(fields)
    if detail:
        return "same_session", detail
    detail = _same_model_detail(fields, review_model)
    if detail:
        return "same_model", detail
    return None


def classify_verdict_comment(
    comment: dict, policy: dict,
) -> tuple[Verdict | None, str | None]:
    """One comment. (None, None) means it is not a verdict.
    (Verdict, None) means it counts, before the ticket reuse pass.
    (None, reason) means it is ignored: malformed, no_author, author,
    missing_independence_field, same_session, or same_model."""
    body = comment.get("body", "")
    first = _first_verdict_line(body)
    if not first or not VERDICT_PREFIX_RE.match(first):
        return None, None
    verdict = parse_verdict(body)
    if verdict is None:
        return None, "malformed"
    login = _comment_login(comment)
    if login is None:
        return None, "no_author"
    if login.strip().lower() not in _verdict_author_set(policy):
        return None, "author"
    if is_grandfathered(comment, policy):
        return verdict, None
    problem = _independence_problem(body, verdict.model)
    if problem is not None:
        return None, problem[0]
    return verdict, None


def _warning_line(reason: str, detail: str) -> str:
    return f"warning: verdict ignored ({reason}): {detail}"


def _comment_warning(comment: dict, reason: str) -> str:
    body = comment.get("body", "")
    first = _first_verdict_line(body)
    if reason == "malformed":
        return f"warning: malformed verdict first line (ignored): {first}"
    if reason in ("missing_independence_field", "same_session", "same_model"):
        problem = _independence_problem(body, parse_verdict(body).model)
        return _warning_line(reason, f"{problem[1]}: {first}")
    if reason == "no_author":
        return _warning_line(reason, first)
    return _warning_line(reason, f"{_comment_login(comment)}: {first}")


def _session_reused(comment: dict, policy: dict, sessions: set[str]) -> bool:
    """True when this comment's review session already counted on the ticket."""
    if is_grandfathered(comment, policy):
        return False
    session = _independence_fields(comment.get("body", ""))["review-session"].strip()
    if session in sessions:
        return True
    sessions.add(session)
    return False


def _counted_comments(
    comments: list[dict], policy: dict,
) -> tuple[list[tuple[Verdict, dict]], list[str]]:
    """Ticket order. Returns (Verdict, comment) pairs and warning lines."""
    counted: list[tuple[Verdict, dict]] = []
    warnings: list[str] = []
    sessions: set[str] = set()
    for comment in comments:
        verdict, reason = classify_verdict_comment(comment, policy)
        if verdict is None:
            if reason is not None:
                warnings.append(_comment_warning(comment, reason))
            continue
        if _session_reused(comment, policy, sessions):
            session = _independence_fields(comment.get("body", ""))["review-session"].strip()
            warnings.append(_warning_line(
                "reused_session", f"{session}: {_first_verdict_line(comment.get('body', ''))}",
            ))
            continue
        counted.append((verdict, comment))
    return counted, warnings


def select_ticket_verdicts(
    comments: list[dict], policy: dict,
) -> tuple[list[Verdict], list[str]]:
    """Ticket order. Returns counted verdicts and warning lines."""
    counted, warnings = _counted_comments(comments, policy)
    return [verdict for verdict, _comment in counted], warnings


def verdicts_from_comments(comments: list[dict], policy: dict) -> list[Verdict]:
    return select_ticket_verdicts(comments, policy)[0]


def verdict_warnings_from_comments(comments: list[dict], policy: dict) -> list[str]:
    return select_ticket_verdicts(comments, policy)[1]


def ticket_verdict_history(
    current_pr: dict, prior_prs: list[dict], policy: dict,
) -> list[Verdict]:
    return verdicts_from_comments(_all_comment_sources(current_pr, prior_prs), policy)


def round_status_past_base_cap(
    next_no: int, cap: int, used_extra: bool, cap_plus_one_approver: str,
) -> str:
    if next_no == cap + 1:
        if used_extra:
            return "cap_exception_refused_replan"
        return f"cap_plus_one_needs_{cap_plus_one_approver}"
    if used_extra:
        return "cap_exception_refused_replan"
    return "cap_reached"


def next_round(policy: dict, history: list[Verdict], head_sha: str, tier: str,
               labels: list[str] | tuple[str, ...] = ()) -> tuple[str, int]:
    """Return (status, round) for the next review round."""
    reviewed = unique_reviewed_shas(history)
    next_no = len(reviewed) + 1
    if any(same_sha(sha, head_sha) for sha in reviewed):
        return "unchanged_sha", next_no
    cap = cap_for(policy, tier, labels)
    if ticket_exception_used(history):
        return "cap_exception_refused_replan", next_no
    if next_no <= cap:
        return "ok", next_no
    approver = policy["review"]["cap_plus_one_approver"]
    status = round_status_past_base_cap(next_no, cap, False, approver)
    return status, next_no


def approver_for(policy: dict, action: str) -> str:
    if action == LEGACY_CAP_PLUS_ONE_ACTION:
        action = CAP_PLUS_ONE_ACTION
    return policy["actions"].get(action, policy["default_approver"])


def merge_approver(policy: dict, decision: str, must_fixes: int, docs_only: bool,
                   greenfield_no_ci: bool, final_round: bool) -> str:
    if must_fixes > 0:
        return "blocked"
    if decision == "APPROVE":
        action = "merge-greenfield-poc-no-ci" if greenfield_no_ci else "merge-approved-pr"
        return approver_for(policy, action)
    if docs_only and final_round:
        return approver_for(policy, "merge-docs-only-final-revise-no-must-fix")
    return "blocked"


def lint_verdict(policy: dict, text: str) -> list[str]:
    verdict = parse_verdict(text)
    if verdict is None:
        return ["first line is not 'Verdict: APPROVE|REVISE @sha (round N/cap, model)'"]
    errors: list[str] = []
    caps = set(policy["review"]["caps"].values())
    if verdict.cap not in caps:
        errors.append(f"cap {verdict.cap} is not a policy cap {sorted(caps)}")
    if verdict.round < 1 or verdict.round > verdict.cap + 1:
        errors.append(f"round {verdict.round} is outside 1..{verdict.cap + 1}")
    if not normalize_model(verdict.model):
        errors.append(f"model {verdict.model!r} is not a named model")
    return errors


def lint_independence(policy: dict, text: str) -> list[str]:
    """Empty when the three lines show an independent review.
    Empty when the first line does not parse; lint_verdict owns that error."""
    verdict = parse_verdict(text)
    if verdict is None:
        return []
    problem = _independence_problem(text, verdict.model)
    return [] if problem is None else [f"{problem[0]}: {problem[1]}"]


def _is_near_miss(stripped: str) -> bool:
    if not stripped.startswith("APPROVE"):
        return False
    return any(
        fragment in stripped
        for fragment in ("CoS may merge", "hold for Tom stamp", "apply still blocked")
    )


def _close_out_lines(text: str) -> tuple[list[str], list[str]]:
    """(phrase lines, near-miss lines). Phrase lines are stripped; near-miss
    lines keep the original line so the error can quote it."""
    phrase_lines: list[str] = []
    near_miss_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped in CLOSE_OUT_PHRASES.values():
            phrase_lines.append(stripped)
        elif _is_near_miss(stripped):
            near_miss_lines.append(line)
    return phrase_lines, near_miss_lines


def lint_close_out(text: str) -> list[str]:
    """Empty when line 1 does not parse; lint_verdict owns that error.
    A phrase line equals a locked phrase after strip(). A near-miss line
    starts with APPROVE and contains a phrase fragment but is not exact."""
    verdict = parse_verdict(text)
    if verdict is None:
        return []
    phrase_lines, near_miss_lines = _close_out_lines(text)
    if verdict.decision == "REVISE":
        if phrase_lines or near_miss_lines:
            return ["REVISE verdict must not contain an APPROVE close-out phrase"]
        return []
    if near_miss_lines:
        return [f"close-out phrase is not exact: {near_miss_lines[0]}"]
    if not phrase_lines:
        return ["missing locked close-out phrase"]
    if len(phrase_lines) > 1:
        return ["more than one locked close-out phrase"]
    return []


def _run_gh_json(argv: list[str]) -> object:
    try:
        proc = subprocess.run(argv, check=True, capture_output=True, text=True)
    except FileNotFoundError as err:
        raise GhError("gh binary not found") from err
    except subprocess.CalledProcessError as err:
        raise GhError(str(err)) from err
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as err:
        raise GhError("invalid json from gh") from err


def _gh_repo_name() -> str:
    result = _run_gh_json(["gh", "repo", "view", "--json", "nameWithOwner"])
    assert isinstance(result, dict)
    return str(result["nameWithOwner"])


def _pr_view(pr: str) -> dict:
    fields = "headRefOid,comments,labels,body,number"
    result = _run_gh_json(["gh", "pr", "view", pr, "--json", fields])
    assert isinstance(result, dict)
    return result


def _pr_view_by_number(number: int) -> dict:
    fields = "number,body,comments"
    result = _run_gh_json(["gh", "pr", "view", str(number), "--json", fields])
    assert isinstance(result, dict)
    return result


def _search_pr_candidates(ticket: str, repo: str) -> tuple[list[dict], str | None]:
    query = f"{ticket} in:body"
    by_number: dict[int, dict] = {}
    for state in ("open", "closed"):
        chunk = _run_gh_json([
            "gh", "search", "prs", "--repo", repo, "--state", state,
            "--limit", str(SEARCH_PAGE_LIMIT), "--json", "number,body", query,
        ])
        if not isinstance(chunk, list):
            return [], "gh_error"
        if len(chunk) >= SEARCH_PAGE_LIMIT:
            return [], "gh_search_limit"
        for row in chunk:
            number = row.get("number")
            if number is None or row.get("body") is None:
                return [], "gh_error"
            by_number[int(number)] = row
    return list(by_number.values()), None


def _sibling_body_ok(body: str, ticket: str) -> tuple[bool, str | None]:
    _, problem = parse_ticket_from_body(body)
    if problem == "ticket_ambiguous":
        return False, "ticket_ambiguous"
    if problem is not None:
        return False, None
    return body_ticket_matches(body, ticket), None


def _prior_snapshot_from_row(
    row: dict, ticket: str, current_number: int | None,
) -> tuple[dict | None, str | None]:
    number = row.get("number")
    if current_number is not None and number == current_number:
        return None, None
    ok, err = _sibling_body_ok(row.get("body", ""), ticket)
    if err:
        return None, err
    if not ok:
        return None, None
    snap = _pr_view_by_number(int(number))
    ok2, err2 = _sibling_body_ok(snap.get("body", ""), ticket)
    if err2:
        return None, err2
    if not ok2:
        return None, None
    return {"comments": snap.get("comments", [])}, None


def _prior_prs_for_ticket(
    ticket: str, current_number: int | None, repo: str | None = None,
) -> tuple[list[dict], str | None]:
    owner_repo = repo or _gh_repo_name()
    rows, search_err = _search_pr_candidates(ticket, owner_repo)
    if search_err:
        return [], search_err
    prior: list[dict] = []
    for row in rows:
        snap, err = _prior_snapshot_from_row(row, ticket, current_number)
        if err:
            return [], err
        if snap is not None:
            prior.append(snap)
    return prior, None


def prior_snapshot_load_error(
    ticket: str | None, prior_paths: list[Path], pr_json: Path | None, pr_cli: str | None,
) -> str | None:
    if ticket is None or pr_cli is not None or prior_paths or pr_json is None:
        return None
    return "ticket_siblings_required"


def _snapshots_from_paths(prior_paths: list[Path]) -> list[dict]:
    return [json.loads(p.read_text()) for p in prior_paths]


def _merge_gh_siblings(
    snapshots: list[dict], ticket: str, current_number: int | None,
) -> tuple[list[dict], str | None]:
    gh_prior, gh_err = _prior_prs_for_ticket(ticket, current_number)
    if gh_err:
        return snapshots, gh_err
    snapshots.extend(gh_prior)
    return snapshots, None


def needs_gh_sibling_lookup(
    prior_paths: list[Path], pr_json: Path | None, pr_cli: str | None,
) -> bool:
    if pr_cli is not None:
        return True
    return not prior_paths and pr_json is None


def load_prior_pr_snapshots(
    ticket: str | None,
    current_number: int | None,
    prior_paths: list[Path],
    pr_json: Path | None,
    pr_cli: str | None,
) -> tuple[list[dict], str | None]:
    if err := prior_snapshot_load_error(ticket, prior_paths, pr_json, pr_cli):
        return [], err
    snapshots = _snapshots_from_paths(prior_paths)
    if not needs_gh_sibling_lookup(prior_paths, pr_json, pr_cli):
        return snapshots, None
    assert ticket is not None
    return _merge_gh_siblings(snapshots, ticket, current_number)


def cap_plus_one_status(policy: dict) -> str:
    return f"cap_plus_one_needs_{policy['review']['cap_plus_one_approver']}"


def apply_morgan_ok(status: str, morgan_ok: bool, policy: dict) -> str:
    approver = policy["review"]["cap_plus_one_approver"]
    plus_one = cap_plus_one_status(policy)
    if morgan_ok and approver == "morgan" and status == plus_one:
        return "ok"
    return status


def cos_note_config(policy: dict) -> tuple[str, str]:
    note = policy["review"]["t3_round5_cos_note"]
    return note["header_first_line"], note["tom_confirmation"]


def cos_note_header_matches(first_line: str, header: str) -> bool:
    """First line must be the policy header token, not a longer word with the same prefix."""
    token = first_line.strip()
    boundary = rf"(?:$|:| -|\s+[^A-Za-z])"
    return bool(re.match(rf"^{re.escape(header)}{boundary}", token))


def has_valid_cos_extra_round_note(bodies: list[str], policy: dict) -> bool:
    header, phrase = cos_note_config(policy)
    for body in bodies:
        if not body.strip():
            continue
        first = body.strip().splitlines()[0].strip()
        if not cos_note_header_matches(first, header):
            continue
        if phrase in body:
            return True
    return False


def needs_t3_cos_note_check(tier: str, round_no: int, cap: int) -> bool:
    return tier == "T3" and round_no == cap + 1


def finalize_check_round_status(
    policy: dict,
    tier: str,
    round_no: int,
    cap: int,
    status: str,
    morgan_ok: bool,
    cos_ok: bool,
) -> str:
    if status in ("unchanged_sha", "cap_exception_refused_replan"):
        return status
    if needs_t3_cos_note_check(tier, round_no, cap):
        if not cos_ok:
            return "t3_round5_needs_cos_note"
    return apply_morgan_ok(status, morgan_ok, policy)


def linear_bodies_from_json(path: Path) -> list[str]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise LinearError("linear comments json must be an array")
    bodies: list[str] = []
    for item in raw:
        if isinstance(item, str):
            bodies.append(item)
        elif isinstance(item, dict):
            bodies.append(str(item.get("body", "")))
        else:
            raise LinearError("linear comments json items must be strings or objects")
    return bodies


def _linear_graphql(query: str, variables: dict) -> dict:
    api_key = os.environ.get("LINEAR_API_KEY")
    if not api_key:
        raise LinearError("LINEAR_API_KEY not set")
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    request = urllib.request.Request(
        LINEAR_API_URL,
        data=payload,
        headers={"Authorization": api_key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
        raise LinearError(str(err)) from err
    if body.get("errors"):
        raise LinearError("graphql errors")
    data = body.get("data")
    if data is None:
        raise LinearError("graphql data is null")
    if not isinstance(data, dict):
        raise LinearError("graphql data is not an object")
    return data


def _linear_body_from_comment_node(node: object) -> str:
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        return str(node.get("body", ""))
    raise LinearError("issue comment node invalid")


def _linear_bodies_from_comment_nodes(nodes: object) -> list[str]:
    if not isinstance(nodes, list):
        raise LinearError("issue comments nodes invalid")
    return [_linear_body_from_comment_node(node) for node in nodes]


def _linear_issue_matches_ticket(issue: object, ticket: str) -> dict:
    if issue is None:
        raise LinearError("issue not found")
    if not isinstance(issue, dict):
        raise LinearError("issue payload invalid")
    identifier = str(issue.get("identifier", "")).upper()
    if identifier != ticket.upper():
        raise LinearError(f"issue identifier {identifier!r} != {ticket!r}")
    return issue


def fetch_linear_comment_bodies(ticket: str) -> list[str]:
    ticket_id = ticket.strip().upper()
    bodies: list[str] = []
    cursor: str | None = None
    while True:
        data = _linear_graphql(LINEAR_ISSUE_COMMENTS_PAGE, {"id": ticket_id, "after": cursor})
        issue = _linear_issue_matches_ticket(data.get("issue"), ticket_id)
        comments = issue.get("comments")
        if comments is None:
            raise LinearError("issue comments missing")
        bodies.extend(_linear_bodies_from_comment_nodes(comments.get("nodes")))
        page_info = comments.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
        if not cursor:
            raise LinearError("issue comments pageInfo invalid")
    return bodies


def load_linear_comment_bodies(
    ticket: str, json_path: Path | None,
) -> tuple[list[str], str | None]:
    if json_path is not None:
        try:
            return linear_bodies_from_json(json_path), None
        except (OSError, json.JSONDecodeError, LinearError):
            return [], "linear_error"
    if os.environ.get("LINEAR_API_KEY"):
        try:
            return fetch_linear_comment_bodies(ticket), None
        except LinearError:
            return [], "linear_error"
    return [], "linear_error"


def _restamp_no_stamp_status(
    policy: dict, counted: list[tuple[Verdict, dict]], head: str, cap: int, requested: bool,
    ignored_markers: list[dict] | None, approve_on_current: bool,
) -> tuple[str, int]:
    if ignored_markers or not requested:
        return "restamp_invalid", cap
    return _restamp_grant_status(policy, counted, head, cap, requested, approve_on_current)


def _restamp_single_status(
    verdict: Verdict, comment: dict, base: list[tuple[Verdict, dict]], head: str, cap: int,
    requested: bool, ignored_markers: list[dict] | None, approve_on_current: bool,
) -> tuple[str, int]:
    if ignored_markers or _restamp_record_invalid(verdict, comment, base, approve_on_current):
        return "restamp_invalid", cap
    if verdict.decision == "REVISE" or requested:
        return "restamp_escalate", cap
    if head == verdict.sha:
        return "unchanged_sha", cap
    return "restamp_escalate", cap


def restamp_status(
    policy: dict, counted: list[tuple[Verdict, dict]], head: str, cap: int, requested: bool,
    ignored_markers: list[dict] | None = None, approve_on_current: bool = False,
) -> tuple[str, int]:
    """(status, round) for a re-stamp request or a recorded re-stamp marker.
    Runs before next_round; the T3 note check and --morgan-ok never apply."""
    stamps = [(v, c) for v, c in counted if is_restamp(c.get("body", ""))]
    if not stamps:
        return _restamp_no_stamp_status(
            policy, counted, head, cap, requested, ignored_markers, approve_on_current,
        )
    if len(stamps) >= 2:
        return "restamp_escalate", cap
    verdict, comment = stamps[0]
    base = [(v, c) for v, c in counted if not is_restamp(c.get("body", ""))]
    return _restamp_single_status(
        verdict, comment, base, head, cap, requested, ignored_markers, approve_on_current,
    )


def _restamp_grant_ok(
    policy: dict, history: list[Verdict], reviewed: list[str], approves: list[Verdict],
    head: str, cap: int, approve_on_current: bool,
) -> bool:
    return (
        cap == 2
        and approver_for(policy, RESTAMP_ACTION) == "self"
        and len(reviewed) == 2
        and len(approves) == 1
        and approve_on_current
        and not ticket_exception_used(history)
        and SHA40_RE.fullmatch(head) is not None
        and not any(same_sha(sha, head) for sha in reviewed)
    )


def _restamp_grant_status(
    policy: dict, counted: list[tuple[Verdict, dict]], head: str, cap: int, requested: bool,
    approve_on_current: bool,
) -> tuple[str, int]:
    history = [v for v, _c in counted]
    reviewed = unique_reviewed_shas(history)
    full_round = [v for v in history if (v.round, v.cap) == (2, 2)]
    approves = [v for v in full_round if v.decision == "APPROVE"]
    ok = (len(full_round) == 1
          and _restamp_grant_ok(policy, history, reviewed, approves, head, cap,
                                approve_on_current))
    return ("ok", 2) if ok else ("restamp_refused", cap)


def _restamp_base_shape_ok(stamp_head: str, base: list[tuple[Verdict, dict]]) -> bool:
    """One 1/2 verdict and one APPROVE 2/2 on two distinct SHAs; the
    re-stamp head must be neither of them."""
    if len(base) != 2:
        return False
    first_round = [v for v, _c in base if (v.round, v.cap) == (1, 2)]
    approves = [v for v, _c in base
                if v.decision == "APPROVE" and (v.round, v.cap) == (2, 2)]
    if len(first_round) != 1 or len(approves) != 1:
        return False
    shas = [v.sha for v, _c in base] + [stamp_head]
    return all(not same_sha(a, b)
               for index, a in enumerate(shas) for b in shas[index + 1:])


def _restamp_range_start_ok(body: str, approves: list[Verdict]) -> bool:
    ranges = RESTAMP_RANGE_RE.findall(body)
    return not (len(ranges) == 1 and ranges[0][0] != approves[0].sha)


def _restamp_record_invalid(
    verdict: Verdict, comment: dict, base: list[tuple[Verdict, dict]],
    approve_on_current: bool,
) -> bool:
    """A lint error, a base that is not one 1/2 plus one APPROVE 2/2 on two
    distinct SHAs with a new re-stamp head, a missing base APPROVE on the
    current PR, or a range start that differs from that APPROVE."""
    if lint_restamp(comment.get("body", "")):
        return True
    if not approve_on_current or not _restamp_base_shape_ok(verdict.sha, base):
        return True
    approves = [v for v, _c in base
                if v.decision == "APPROVE" and (v.round, v.cap) == (2, 2)]
    return not _restamp_range_start_ok(comment.get("body", ""), approves)


def _ignored_restamp_markers(
    comments: list[dict], policy: dict, counted: list[tuple[Verdict, dict]],
) -> list[dict]:
    """Re-stamp comments from a verdict author that the count ignores,
    including a comment dropped for a reused review session."""
    counted_ids = {id(comment) for _verdict, comment in counted}
    markers = []
    for comment in comments:
        if not is_restamp(comment.get("body", "")):
            continue
        login = _comment_login(comment)
        if login is None or login.strip().lower() not in _verdict_author_set(policy):
            continue
        if id(comment) not in counted_ids:
            markers.append(comment)
    return markers


def emit_check_round(status: str, round_no: int, cap: int) -> None:
    hint = CHECK_ROUND_HINTS.get(status)
    line = f"{status} round={round_no} cap={cap}"
    if hint:
        line = f"{line} ({hint})"
    print(line)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    cap = sub.add_parser("cap", help="print the round cap")
    cap.add_argument("--tier", required=True)
    cap.add_argument("--label", action="append", default=[])
    appr = sub.add_parser("approver", help="print who approves an action")
    appr.add_argument("action")
    lint = sub.add_parser("lint-verdict", help="check a verdict line")
    lint.add_argument("text")
    fmt = sub.add_parser("format-verdict", help="print a verdict line")
    fmt.add_argument("decision", choices=DECISIONS)
    fmt.add_argument("sha")
    fmt.add_argument("round", type=int)
    fmt.add_argument("--tier", required=True)
    fmt.add_argument("--label", action="append", default=[])
    fmt.add_argument("--reviewer-model", default=None,
                     help="reviewer model id for line 1; default is review.model from the policy")
    fmt.add_argument("--implementer-model", action="append", default=[],
                     help="implementer model id (repeatable); requires the other two flags")
    fmt.add_argument("--implementer-session", action="append", default=[],
                     help="implementer session id (repeatable); requires the other two flags")
    fmt.add_argument("--review-session", default=None,
                     help="fresh review session id; requires the other two flags")
    fmt.add_argument("--close-out", choices=tuple(CLOSE_OUT_PHRASES), default=None,
                     help="locked APPROVE close-out phrase (default cos-may-merge); invalid with REVISE")
    fmt.add_argument("--restamp-from", default=None, metavar="SHA",
                     help="approved 40-hex SHA; prints a round 2/2 re-stamp verdict with the range")
    chk = sub.add_parser("check-round", help="may the next review round run?")
    chk.add_argument("--tier", required=True)
    chk.add_argument("--label", action="append", default=[])
    chk.add_argument("--ticket", help="Linear ticket id (GMA-123); default from PR body")
    chk.add_argument("--morgan-ok", action="store_true",
                     help="morgan already said yes to the cap+1 round; allow that one round")
    chk.add_argument("--restamp", action="store_true",
                     help="request a post-APPROVE re-stamp round (small no-logic CI fix attestation)")
    chk.add_argument("--prior-pr-json", action="append", type=Path, default=[],
                     help="other PR snapshots for the same ticket (repeatable)")
    chk.add_argument("--linear-comments-json", type=Path, default=None,
                     help="offline Linear issue comment bodies (JSON array)")
    src = chk.add_mutually_exclusive_group(required=True)
    src.add_argument("--pr", help="PR number or URL (reads gh pr view)")
    src.add_argument("--pr-json", type=Path, help="saved `gh pr view --json headRefOid,comments,labels,body`")
    return parser.parse_args(argv)


def reviewer_model_for_format(policy: dict, flag: str | None) -> str:
    """Print text for line 1: the stripped flag wins; an omitted flag uses the policy model."""
    if flag is None:
        return policy["review"]["model"]
    model = flag.strip()
    if ")" in model:
        raise ValueError("reviewer model must not contain ')'")
    if not normalize_model(model):
        raise ValueError(f"reviewer model {model!r} is not a named model")
    return model


def _all_comment_sources(data: dict, prior_data: list[dict]) -> list[dict]:
    comments: list[dict] = []
    for pr in prior_data:
        comments.extend(pr.get("comments", []))
    comments.extend(data.get("comments", []))
    return comments


def _standard_round(
    policy: dict, args: argparse.Namespace, history: list[Verdict], head: str,
    labels: list[str], cap: int, ticket: str | None,
) -> tuple[str, int, str | None]:
    """next_round plus the T3 CoS note check and --morgan-ok. The third
    value is a load error status that stops the round."""
    status, round_no = next_round(policy, history, head, args.tier, labels)
    if needs_t3_cos_note_check(args.tier, round_no, cap):
        assert ticket is not None
        bodies, linear_err = load_linear_comment_bodies(ticket, args.linear_comments_json)
        if linear_err:
            return linear_err, round_no, linear_err
        cos_ok = has_valid_cos_extra_round_note(bodies, policy)
        status = finalize_check_round_status(
            policy, args.tier, round_no, cap, status, args.morgan_ok, cos_ok,
        )
    else:
        status = apply_morgan_ok(status, args.morgan_ok, policy)
    return status, round_no, None


def _approve_on_current(counted: list[tuple[Verdict, dict]], data: dict) -> bool:
    """True when the base APPROVE 2/2 comment sits on the current PR.
    A re-stamp comment never satisfies this check by itself."""
    current_ids = {id(c) for c in data.get("comments", [])}
    return any(
        v.decision == "APPROVE" and (v.round, v.cap) == (2, 2) and id(c) in current_ids
        and not is_restamp(c.get("body", ""))
        for v, c in counted
    )


def _round_decision(
    policy: dict, args: argparse.Namespace, data: dict, prior_data: list[dict],
    labels: list[str], cap: int, ticket: str | None,
) -> tuple[str, int, str | None]:
    sources = _all_comment_sources(data, prior_data)
    counted, warnings = _counted_comments(sources, policy)
    for warning in warnings:
        print(warning, file=sys.stderr)
    ignored = _ignored_restamp_markers(sources, policy, counted)
    requested = getattr(args, "restamp", False)
    if requested or any(is_restamp(c.get("body", "")) for _v, c in counted) or ignored:
        status, round_no = restamp_status(
            policy, counted, data["headRefOid"], cap, requested, ignored,
            _approve_on_current(counted, data),
        )
        return status, round_no, None
    history = [verdict for verdict, _comment in counted]
    return _standard_round(policy, args, history, data["headRefOid"], labels, cap, ticket)


def _check_round(policy: dict, args: argparse.Namespace) -> int:
    cap = cap_for(policy, args.tier, list(args.label))
    try:
        data = json.loads(args.pr_json.read_text()) if args.pr_json else _pr_view(args.pr)
        labels = list(args.label) + [lab.get("name", "") for lab in data.get("labels", [])]
        cap = cap_for(policy, args.tier, labels)
        ticket, ticket_err = resolve_ticket_for_check(args.ticket, data.get("body", ""))
        if ticket_err:
            emit_check_round(ticket_err, 0, cap)
            return check_round_fail_exit()
        prior_data, load_err = load_prior_pr_snapshots(
            ticket, data.get("number"), args.prior_pr_json, args.pr_json, args.pr,
        )
        if load_err:
            emit_check_round(load_err, 0, cap)
            return check_round_fail_exit()
        status, round_no, stop_err = _round_decision(
            policy, args, data, prior_data, labels, cap, ticket,
        )
        if stop_err:
            emit_check_round(stop_err, round_no, cap)
            return check_round_fail_exit()
        emit_check_round(status, round_no, cap)
    except GhError:
        emit_check_round("gh_error", 0, cap)
        return check_round_fail_exit()
    if status == "ok":
        return 0
    return check_round_fail_exit()


def _cmd_format(policy: dict, args: argparse.Namespace) -> int:
    cap = cap_for(policy, args.tier, args.label)
    text = format_verdict(
        args.decision, args.sha, args.round, cap,
        reviewer_model_for_format(policy, args.reviewer_model),
        implementer_models=args.implementer_model,
        implementer_sessions=args.implementer_session,
        review_session=args.review_session,
        close_out=args.close_out,
    )
    if args.restamp_from is not None:
        text = format_restamp(text, args.restamp_from)
    print(text)
    return 0


def _cmd_lint(policy: dict, args: argparse.Namespace) -> int:
    if (is_restamp(args.text) and _restamp_verdict(args.text) is None
            and _long_digits(_first_verdict_line(args.text))):
        errors = restamp_shape_errors(args.text)
    else:
        errors = (lint_verdict(policy, args.text) + lint_independence(policy, args.text)
                  + lint_close_out(args.text) + restamp_shape_errors(args.text))
    for err in errors:
        print(err, file=sys.stderr)
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    policy = load_policy(args.policy)
    try:
        if args.cmd == "cap":
            print(cap_for(policy, args.tier, args.label))
            return 0
        if args.cmd == "approver":
            print(approver_for(policy, args.action))
            return 0
        if args.cmd == "format-verdict":
            return _cmd_format(policy, args)
        if args.cmd == "lint-verdict":
            return _cmd_lint(policy, args)
        return _check_round(policy, args)
    except ValueError as err:
        print(f"review_policy: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())