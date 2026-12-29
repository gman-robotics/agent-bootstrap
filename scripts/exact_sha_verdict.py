#!/usr/bin/env python3
"""Report-only exact-SHA verdict check (GMA-784).

Reads one PR snapshot JSON and reports three gates:
  (a) the latest verdict comment matches the PR head SHA (APPROVE or REVISE),
  (b) that verdict passes the independence lint,
  (c) every required GitHub Actions pull_request check on the head SHA is green.
Always exits 0; findings print as GitHub ::warning lines. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts import review_policy as rp  # noqa: E402

WARNING_PREFIX = "::warning title=Exact-SHA verdict::"
REPORTER_CHECK_NAME = "exact-sha-verdict"
EXCLUDED_NAME_MARKERS = ("Cursor Approval Agent", "Cursor Security Agent")
BAD_CONCLUSIONS = frozenset({"failure", "cancelled", "skipped"})
FULL_SHA_RE = re.compile(r"[0-9a-f]{40}")
RUN_ID_RE = re.compile(r"/actions/runs/(\d+)")
RESULT_RANK = {"pass": 0, "pending": 1, "fail": 2}


def glob_match(pattern: str, path: str) -> bool:
    """GitHub-style path glob: ** spans directories, * stays in one segment,
    ? matches one character, and a leading ! negates the match."""
    negate = pattern.startswith("!")
    if negate:
        pattern = pattern[1:]
    parts: list[str] = []
    i = 0
    while i < len(pattern):
        char = pattern[i]
        if char == "*":
            if pattern[i:i + 2] == "**":
                parts.append(".*")
                i += 2
                continue
            parts.append("[^/]*")
        elif char == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(char))
        i += 1
    matched = re.fullmatch("".join(parts), path) is not None
    return not matched if negate else matched


def filter_matches(path_filter: dict, changed_files: list[str]) -> bool:
    paths = path_filter.get("paths") or []
    paths_ignore = path_filter.get("paths_ignore") or []
    for path in changed_files:
        included = not paths or any(glob_match(p, path) for p in paths)
        ignored = any(glob_match(p, path) for p in paths_ignore)
        if included and not ignored:
            return True
    return False


def _comment_sort_key(comment: dict) -> tuple[str, int]:
    created = comment.get("created_at")
    ident = comment.get("id")
    return (created if isinstance(created, str) else "",
            ident if isinstance(ident, int) else 0)


def latest_verdict_comment(comments: list[dict]) -> dict | None:
    for comment in sorted(comments, key=_comment_sort_key, reverse=True):
        body = comment.get("body")
        if isinstance(body, str) and rp.parse_verdict(body) is not None:
            return comment
    return None


def _full_head_sha(head_sha: object) -> bool:
    return isinstance(head_sha, str) and FULL_SHA_RE.fullmatch(head_sha) is not None


def _sha_gate(verdict: rp.Verdict | None, lint_errors: list[str],
              head_sha: object) -> tuple[str, list[str]]:
    errors = list(lint_errors)
    if not _full_head_sha(head_sha):
        errors.append(f"head_sha {head_sha!r} is not 40 lowercase hex characters")
    if verdict is None:
        errors.append("no parseable verdict comment on the PR")
    elif not lint_errors and not errors and not rp.same_sha(verdict.sha, head_sha):
        errors.append(f"latest verdict sha {verdict.sha} does not match head {head_sha}")
    return ("fail" if errors else "pass"), errors


def _independence_gate(comment: dict | None, policy: dict) -> tuple[str, list[str]]:
    if comment is None:
        return "fail", ["no verdict comment to check for independence"]
    errors = rp.lint_independence(policy, comment.get("body", ""))
    return ("fail" if errors else "pass"), errors


def _excluded_check_name(name: str) -> bool:
    return name == REPORTER_CHECK_NAME or any(m in name for m in EXCLUDED_NAME_MARKERS)


def _run_indexes(workflow_runs: list[dict]) -> tuple[dict, dict]:
    by_suite: dict[object, dict] = {}
    by_id: dict[object, dict] = {}
    for run in workflow_runs:
        suite = run.get("check_suite_id")
        if suite is not None:
            by_suite.setdefault(suite, run)
        run_id = run.get("id")
        if run_id is not None:
            by_id.setdefault(run_id, run)
            by_id.setdefault(str(run_id), run)
    return by_suite, by_id


def _joined_run(check: dict, by_suite: dict, by_id: dict) -> dict | None:
    run = by_suite.get(check.get("check_suite_id"))
    if run is not None:
        return run
    url = check.get("details_url")
    match = RUN_ID_RE.search(url) if isinstance(url, str) else None
    return by_id.get(match.group(1)) if match else None


def _kept_checks(snapshot: dict, head_sha: object) -> tuple[list[dict], list[str]]:
    by_suite, by_id = _run_indexes(snapshot.get("workflow_runs") or [])
    kept: list[dict] = []
    warnings: list[str] = []
    for check in snapshot.get("check_runs") or []:
        name = check.get("name", "")
        if check.get("app_slug") != "github-actions" or check.get("head_sha") != head_sha:
            continue
        if _excluded_check_name(name):
            continue
        run = _joined_run(check, by_suite, by_id)
        if run is None:
            warnings.append(
                f"check {name!r} cannot be joined to a workflow run event; failing (c)"
            )
            kept.append(dict(check, event=None))
            continue
        if run.get("event") == "pull_request":
            kept.append(dict(check, event="pull_request"))
    return kept, warnings


def _checks_gate(kept: list[dict], unjoinable: list[str]) -> str:
    statuses = []
    for check in kept:
        if check.get("status") != "completed":
            statuses.append("pending")
        elif check.get("conclusion") in BAD_CONCLUSIONS:
            statuses.append("fail")
        else:
            statuses.append("pass")
    if unjoinable:
        statuses.append("fail")
    return max(statuses, key=RESULT_RANK.get, default="pass")


def _pull_request_paths(snapshot: dict, head_sha: object) -> set:
    return {
        run.get("path") for run in snapshot.get("workflow_runs") or []
        if run.get("event") == "pull_request" and run.get("head_sha") == head_sha
    }


def _is_path_filter_skip(filt: dict, pr_paths: set, changed: list) -> bool:
    path = filt.get("workflow_path")
    if not path or path in pr_paths:
        return False
    if not (filt.get("paths") or filt.get("paths_ignore")):
        return False
    return not filter_matches(filt, changed)


def _path_filter_skips(snapshot: dict, head_sha: object) -> list[str]:
    pr_paths = _pull_request_paths(snapshot, head_sha)
    changed = snapshot.get("changed_files") or []
    skips = []
    for filt in snapshot.get("path_filters") or []:
        if _is_path_filter_skip(filt, pr_paths, changed):
            skips.append(f"path-filter skip: {filt.get('workflow_path')}")
    return skips


def _verdict_summary(verdict: rp.Verdict | None) -> dict | None:
    if verdict is None:
        return None
    return {"decision": verdict.decision, "sha": verdict.sha, "round": verdict.round,
            "cap": verdict.cap, "model": verdict.model}


def evaluate(snapshot: dict, policy: dict | None = None) -> dict:
    policy = policy if policy is not None else rp.load_policy()
    head_sha = snapshot.get("head_sha")
    comment = latest_verdict_comment(snapshot.get("comments") or [])
    body = comment.get("body", "") if comment is not None else ""
    verdict = rp.parse_verdict(body) if comment is not None else None
    lint_errors = rp.lint_verdict(policy, body) if verdict is not None else []
    a_status, a_errors = _sha_gate(verdict, lint_errors, head_sha)
    b_status, b_errors = _independence_gate(comment, policy)
    kept, unjoinable = _kept_checks(snapshot, head_sha)
    c_status = _checks_gate(kept, unjoinable)
    skips = _path_filter_skips(snapshot, head_sha)
    result = max((a_status, b_status, c_status), key=RESULT_RANK.get)
    return {
        "repo": snapshot.get("repo"),
        "pr": snapshot.get("pr"),
        "head_sha": head_sha,
        "base_ref": snapshot.get("base_ref"),
        "result": result,
        "a": a_status,
        "a_errors": a_errors,
        "b": b_status,
        "b_errors": b_errors,
        "c": c_status,
        "verdict": _verdict_summary(verdict),
        "checks": {"kept": kept},
        "path_filter_skips": skips,
        "warnings": unjoinable,
    }


def format_text(report: dict) -> str:
    lines = [
        f"exact-sha-verdict: {report.get('repo')}#{report.get('pr')} "
        f"head {report.get('head_sha')}",
        f"result: {report['result']}",
        f"(a) exact-SHA verdict: {report['a']}",
    ]
    verdict = report.get("verdict")
    if verdict:
        lines.append(
            f"    latest verdict: {verdict['decision']} @{verdict['sha']} "
            f"(round {verdict['round']}/{verdict['cap']}, {verdict['model']})"
        )
    lines.extend(f"    {err}" for err in report["a_errors"])
    lines.append(f"(b) independence: {report['b']}")
    lines.extend(f"    {err}" for err in report["b_errors"])
    lines.append(f"(c) required checks: {report['c']}")
    for check in report["checks"]["kept"]:
        lines.append(
            f"    {check.get('name')}: {check.get('status')}/{check.get('conclusion')} "
            f"(event {check.get('event')})"
        )
    lines.extend(report["path_filter_skips"])
    lines.extend(f"{WARNING_PREFIX}{warning}" for warning in report["warnings"])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="PR snapshot JSON from collect_exact_sha_snapshot.py")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    try:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        if not isinstance(snapshot, dict):
            raise ValueError("snapshot must be a JSON object")
        report = evaluate(snapshot)
    except (OSError, ValueError, KeyError, TypeError) as err:
        print(f"{WARNING_PREFIX}cannot evaluate snapshot {args.snapshot}: {err}")
        if args.json:
            print(json.dumps({"result": "fail", "error": str(err)}))
        else:
            print("result: fail")
        return 0
    print(json.dumps(report, indent=2) if args.json else format_text(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
