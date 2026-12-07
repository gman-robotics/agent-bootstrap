#!/usr/bin/env python3
"""Review cap and autonomy tiers v1 (GMA-552).

The numbers and action names live in docs/shared/policy/review-autonomy.json.
This module only reads them. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().parent.parent / "docs" / "shared" / "policy" / "review-autonomy.json"
DECISIONS = ("APPROVE", "REVISE")
VERDICT_RE = re.compile(
    r"^Verdict: (?P<decision>APPROVE|REVISE) @(?P<sha>[0-9a-f]{7,40}) "
    r"\(round (?P<round>\d+)/(?P<cap>\d+), (?P<model>[^)]+)\)$"
)
TICKET_IN_LINEAR_RE = re.compile(r"linear\.app/[^\s]+/issue/(GMA-\d+)", re.I)
TICKET_TOKEN_RE = re.compile(r"\b(GMA-\d+)\b", re.I)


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
    return Verdict(match["decision"], match["sha"], int(match["round"]), int(match["cap"]), match["model"])


def format_verdict(decision: str, sha: str, round_no: int, cap: int, model: str) -> str:
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}")
    return f"Verdict: {decision} @{sha} (round {round_no}/{cap}, {model})"


def same_sha(a: str, b: str) -> bool:
    return a.startswith(b) or b.startswith(a)


def unique_reviewed_shas(history: list[Verdict]) -> list[str]:
    reviewed: list[str] = []
    for v in history:
        if not any(same_sha(v.sha, seen) for seen in reviewed):
            reviewed.append(v.sha)
    return reviewed


def ticket_exception_used(history: list[Verdict], cap: int) -> bool:
    if any(v.round > cap for v in history):
        return True
    return len(unique_reviewed_shas(history)) > cap


def _ticket_from_linear_line(line: str) -> str | None:
    if not line.strip().lower().startswith("linear:"):
        return None
    match = TICKET_IN_LINEAR_RE.search(line) or TICKET_TOKEN_RE.search(line)
    return match.group(1).upper() if match else None


def _ticket_from_body_fallback(body: str) -> str | None:
    match = TICKET_IN_LINEAR_RE.search(body)
    if match:
        return match.group(1).upper()
    tokens = TICKET_TOKEN_RE.findall(body)
    return tokens[0].upper() if tokens else None


def parse_ticket_id(body: str) -> str | None:
    for line in body.splitlines():
        found = _ticket_from_linear_line(line)
        if found is not None:
            return found
    return _ticket_from_body_fallback(body)


def resolve_ticket_id(explicit: str | None, body: str) -> str | None:
    if explicit:
        return explicit.upper()
    found = parse_ticket_id(body)
    return found.upper() if found else None


def verdicts_from_comments(comments: list[dict]) -> list[Verdict]:
    found = (parse_verdict(c.get("body", "")) for c in comments)
    return [v for v in found if v is not None]


def ticket_verdict_history(current_pr: dict, prior_prs: list[dict]) -> list[Verdict]:
    comments: list[dict] = []
    for pr in prior_prs:
        comments.extend(pr.get("comments", []))
    comments.extend(current_pr.get("comments", []))
    return verdicts_from_comments(comments)


def round_status_past_base_cap(
    next_no: int, cap: int, used_extra: bool, cap_plus_one_approver: str,
) -> str:
    if next_no == cap + 1:
        if used_extra:
            return "cap_exception_refused_replan"
        return f"cap_plus_one_needs_{cap_plus_one_approver}"
    if used_extra and next_no == cap + 2:
        return "cap_exception_refused_replan"
    return "cap_reached"


def next_round(policy: dict, history: list[Verdict], head_sha: str, tier: str,
               labels: list[str] | tuple[str, ...] = ()) -> tuple[str, int]:
    """Return (status, round) for the next review round.

    status is ok, unchanged_sha, cap_reached, cap_exception_refused_replan,
    or cap_plus_one_needs_<approver>.
    """
    reviewed = unique_reviewed_shas(history)
    next_no = len(reviewed) + 1
    if any(same_sha(sha, head_sha) for sha in reviewed):
        return "unchanged_sha", next_no
    cap = cap_for(policy, tier, labels)
    used_extra = ticket_exception_used(history, cap)
    if next_no <= cap:
        return "ok", next_no
    approver = policy["review"]["cap_plus_one_approver"]
    status = round_status_past_base_cap(next_no, cap, used_extra, approver)
    return status, next_no


def approver_for(policy: dict, action: str) -> str:
    return policy["actions"].get(action, policy["default_approver"])


def merge_approver(policy: dict, decision: str, must_fixes: int, docs_only: bool,
                   greenfield_no_ci: bool, final_round: bool) -> str:
    """Who may merge. Returns an approver name from the JSON, or 'blocked'.

    final_round is True when the last verdict used the last allowed round.
    """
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
    if verdict.model != policy["review"]["model"]:
        errors.append(f"model {verdict.model!r} is not {policy['review']['model']!r}")
    return errors


def _run_gh_json(argv: list[str]) -> object:
    out = subprocess.run(argv, check=True, capture_output=True, text=True)
    return json.loads(out.stdout)


def _pr_view(pr: str) -> dict:
    fields = "headRefOid,comments,labels,body,number"
    result = _run_gh_json(["gh", "pr", "view", pr, "--json", fields])
    assert isinstance(result, dict)
    return result


def _search_prs_for_ticket(ticket: str, repo: str) -> list[dict]:
    query = f"{ticket} in:body repo:{repo}"
    result = _run_gh_json(["gh", "search", "prs", "--json", "number,comments", "--", query])
    assert isinstance(result, list)
    return result


def _prior_comment_rows(rows: list[dict], current_number: int | None) -> list[dict]:
    prior: list[dict] = []
    for row in rows:
        number = row.get("number")
        if current_number is not None and number == current_number:
            continue
        prior.append({"comments": row.get("comments", [])})
    return prior


def _prior_prs_for_ticket(ticket: str, current_number: int | None) -> list[dict]:
    repo = _run_gh_json(["gh", "repo", "view", "--json", "nameWithOwner"])
    assert isinstance(repo, dict)
    name = repo["nameWithOwner"]
    rows = _search_prs_for_ticket(ticket, name)
    return _prior_comment_rows(rows, current_number)


def should_load_prior_prs_via_gh(
    ticket: str | None, prior_pr_json: list[Path], pr_json: Path | None,
) -> bool:
    return ticket is not None and not prior_pr_json and pr_json is None


def load_prior_pr_snapshots(
    ticket: str | None,
    current_number: int | None,
    prior_paths: list[Path],
    pr_json: Path | None,
) -> list[dict]:
    if prior_paths:
        return [json.loads(p.read_text()) for p in prior_paths]
    if should_load_prior_prs_via_gh(ticket, prior_paths, pr_json):
        if ticket is None:
            return []
        return _prior_prs_for_ticket(ticket, current_number)
    return []


def cap_plus_one_status(policy: dict) -> str:
    return f"cap_plus_one_needs_{policy['review']['cap_plus_one_approver']}"


def apply_morgan_ok(status: str, morgan_ok: bool, policy: dict) -> str:
    approver = policy["review"]["cap_plus_one_approver"]
    plus_one = cap_plus_one_status(policy)
    if morgan_ok and approver == "morgan" and status == plus_one:
        return "ok"
    return status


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
    chk = sub.add_parser("check-round", help="may the next review round run?")
    chk.add_argument("--tier", required=True)
    chk.add_argument("--label", action="append", default=[])
    chk.add_argument("--ticket", help="Linear ticket id (GMA-123); default from PR body")
    chk.add_argument("--morgan-ok", action="store_true",
                     help="morgan already said yes to the cap+1 round; allow that one round")
    chk.add_argument("--prior-pr-json", action="append", type=Path, default=[],
                     help="other PR snapshots for the same ticket (repeatable)")
    src = chk.add_mutually_exclusive_group(required=True)
    src.add_argument("--pr", help="PR number or URL (reads gh pr view)")
    src.add_argument("--pr-json", type=Path, help="saved `gh pr view --json headRefOid,comments,labels,body`")
    return parser.parse_args(argv)


def _check_round(policy: dict, args: argparse.Namespace) -> int:
    data = json.loads(args.pr_json.read_text()) if args.pr_json else _pr_view(args.pr)
    labels = list(args.label) + [lab.get("name", "") for lab in data.get("labels", [])]
    ticket = resolve_ticket_id(args.ticket, data.get("body", ""))
    prior_data = load_prior_pr_snapshots(
        ticket, data.get("number"), args.prior_pr_json, args.pr_json,
    )
    history = ticket_verdict_history(data, prior_data)
    status, round_no = next_round(policy, history, data["headRefOid"], args.tier, labels)
    status = apply_morgan_ok(status, args.morgan_ok, policy)
    print(f"{status} round={round_no} cap={cap_for(policy, args.tier, labels)}")
    return 0 if status == "ok" else 3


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
            cap = cap_for(policy, args.tier, args.label)
            print(format_verdict(args.decision, args.sha, args.round, cap, policy["review"]["model"]))
            return 0
        if args.cmd == "lint-verdict":
            errors = lint_verdict(policy, args.text)
            for err in errors:
                print(err, file=sys.stderr)
            return 1 if errors else 0
        return _check_round(policy, args)
    except ValueError as err:
        print(f"review_policy: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())