#!/usr/bin/env python3
"""Report-only exact-SHA verdict check (GMA-784).

Reads one PR snapshot JSON and reports three gates:
  (a) the latest verdict comment matches the PR head SHA (APPROVE or REVISE)
    and its author is in review.verdict_authors,
  (b) that verdict passes the independence lint,
  (c) every required GitHub Actions pull_request check on the head SHA is green;
    any pull_request run on head that is not complete keeps (c) pending, and
    no pull_request run or check on head keeps (c) pending too.
A completed check or run passes only on success; every other conclusion,
including neutral, stale and null, fails. Covered skipped runs let their kept
checks decide. Only the latest attempt of each job gates (c), and only when
its run_attempt and id data orders the group safely.
A PR that changes the checker itself fails unless the report comes from the
default-branch checker (checker_source "default_branch").
Always exits 0; findings print as GitHub ::warning lines. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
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
ABNORMAL_CONCLUSIONS = frozenset({"timed_out", "action_required", "startup_failure"})
FAIL_CONCLUSIONS = BAD_CONCLUSIONS | ABNORMAL_CONCLUSIONS
FULL_SHA_RE = re.compile(r"[0-9a-f]{40}")
VERDICT_PREFIX_RE = re.compile(r"^verdict:", re.I)
RUN_ID_RE = re.compile(r"/actions/runs/(\d+)")
RESULT_RANK = {"pass": 0, "pending": 1, "fail": 2}
SELF_PATCH_FILES = (
    "scripts/exact_sha_verdict.py",
    "scripts/collect_exact_sha_snapshot.py",
    "scripts/review_policy.py",
    "docs/shared/policy/review-autonomy.json",
    ".github/workflows/exact-sha-verdict.yml",
)


def _glob_token(pattern: str, i: int) -> tuple[str, int]:
    """One regex piece and the next index. '**/' at the pattern start or
    after '/' also matches zero directories."""
    if pattern[i:i + 3] == "**/" and (i == 0 or pattern[i - 1] == "/"):
        return "(?:.*/)?", i + 3
    if pattern[i:i + 2] == "**":
        return ".*", i + 2
    if pattern[i] == "*":
        return "[^/]*", i + 1
    if pattern[i] == "?":
        return "[^/]", i + 1
    return re.escape(pattern[i]), i + 1


def glob_match(pattern: str, path: str) -> bool:
    """GitHub-style path glob: ** spans directories, * stays in one segment,
    ? matches one character, and a leading ! negates the match."""
    negate = pattern.startswith("!")
    if negate:
        pattern = pattern[1:]
    parts: list[str] = []
    i = 0
    while i < len(pattern):
        token, i = _glob_token(pattern, i)
        parts.append(token)
    matched = re.fullmatch("".join(parts), path) is not None
    return not matched if negate else matched


def filter_matches(path_filter: dict, changed_files: list[str]) -> bool:
    paths = path_filter.get("paths") or []
    paths_ignore = path_filter.get("paths_ignore") or []
    positives = [p for p in paths if not p.startswith("!")]
    negatives = [p for p in paths if p.startswith("!")]
    for path in changed_files:
        included = any(glob_match(p, path) for p in positives) if positives else not negatives
        ignored = (any(glob_match(p, path) for p in paths_ignore)
                   or any(glob_match(p[1:], path) for p in negatives))
        if included and not ignored:
            return True
    return False


def _comment_sort_key(comment: dict) -> tuple[str, int]:
    created = comment.get("created_at")
    ident = comment.get("id")
    return (created if isinstance(created, str) else "",
            ident if isinstance(ident, int) else 0)


def _is_verdict_candidate(comment: dict) -> bool:
    body = comment.get("body")
    if not isinstance(body, str):
        return False
    first = body.strip().splitlines()[0].strip() if body.strip() else ""
    return VERDICT_PREFIX_RE.match(first) is not None


def latest_verdict_comment(comments: list[dict]) -> dict | None:
    """Newest comment whose first line starts with 'Verdict:' in any case,
    parseable or not; a malformed latest verdict must not fall back to an
    older one."""
    for comment in sorted(comments, key=_comment_sort_key, reverse=True):
        if _is_verdict_candidate(comment):
            return comment
    return None


def _author_errors(comment: dict, policy: dict) -> list[str]:
    login = rp._comment_login(comment)
    if login is None:
        return [f"latest verdict comment {comment.get('id')} has no author"]
    if login.strip().lower() not in rp._verdict_author_set(policy):
        return [f"latest verdict author {login} is not in review.verdict_authors"]
    return []


def _verdict_gate(comment: dict | None, policy: dict,
                  head_sha: object) -> tuple[str, list[str], rp.Verdict | None]:
    if comment is None:
        return "fail", ["no parseable verdict comment on the PR"], None
    errors = _author_errors(comment, policy)
    body = comment.get("body", "")
    verdict = rp.parse_verdict(body)
    if verdict is None:
        lint = rp.lint_verdict(policy, body)
        errors.append(f"latest verdict comment {comment.get('id')} is malformed: "
                      + "; ".join(lint))
        return "fail", errors, None
    errors.extend(rp.lint_verdict(policy, body))
    if not _full_head_sha(head_sha):
        errors.append(f"head_sha {head_sha!r} is not 40 lowercase hex characters")
    if not errors and not rp.same_sha(verdict.sha, head_sha):
        errors.append(f"latest verdict sha {verdict.sha} does not match head {head_sha}")
    return ("fail" if errors else "pass"), errors, verdict


def _full_head_sha(head_sha: object) -> bool:
    return isinstance(head_sha, str) and FULL_SHA_RE.fullmatch(head_sha) is not None


def _independence_gate(comment: dict | None, policy: dict) -> tuple[str, list[str]]:
    if comment is None:
        return "fail", ["no verdict comment to check for independence"]
    body = comment.get("body", "")
    if rp.parse_verdict(body) is None:
        return "fail", ["latest verdict comment is not parseable"]
    errors = rp.lint_independence(policy, body)
    return ("fail" if errors else "pass"), errors


def _excluded_check_name(name: str) -> bool:
    if name == REPORTER_CHECK_NAME or any(m in name for m in EXCLUDED_NAME_MARKERS):
        return True
    return name.endswith((f"/{REPORTER_CHECK_NAME}.yml", f"/{REPORTER_CHECK_NAME}.yaml"))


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


def _latest_attempt(checks: list[dict]) -> dict | None:
    """The newest attempt of one job, or None when the group cannot be
    ordered safely. Every check needs an integer id and an integer
    run_attempt >= 1, the attempts must be distinct (equal attempts mean
    different jobs sharing a display name), and the highest attempt must
    also carry the highest id (a rerun always creates a newer job id)."""
    attempts = [check.get("run_attempt") for check in checks]
    ids = [check.get("id") for check in checks]
    if any(not isinstance(value, int) or value < 1 for value in attempts):
        return None
    if any(not isinstance(ident, int) for ident in ids):
        return None
    if len(set(attempts)) != len(checks):
        return None
    latest = max(checks, key=lambda check: check["run_attempt"])
    if latest["id"] != max(ids):
        return None
    return latest


def _keep_latest_attempts(kept: list[dict]) -> list[dict]:
    """One check per (run_id, name) group only with consistent attempt data;
    unjoinable checks and unordered groups keep every row."""
    groups: dict[tuple, list[dict]] = {}
    for check in kept:
        if check.get("event") == "pull_request" and check.get("run_id") is not None:
            groups.setdefault((check["run_id"], check.get("name")), []).append(check)
    dropped: set[int] = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        latest = _latest_attempt(group)
        if latest is not None:
            dropped.update(id(check) for check in group if check is not latest)
    return [check for check in kept if id(check) not in dropped]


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
            kept.append(dict(check, event="pull_request", run_id=run.get("id")))
    return _keep_latest_attempts(kept), warnings


def _gating_pr_runs(snapshot: dict, head_sha: object) -> list[dict]:
    """pull_request runs on the head SHA, minus push, other SHAs, reporter."""
    return [run for run in snapshot.get("workflow_runs") or []
            if run.get("event") == "pull_request"
            and run.get("head_sha") == head_sha
            and not _excluded_check_name(run.get("path") or "")]


def _covered_run_keys(kept: list[dict]) -> tuple[set, set]:
    pr_checks = [check for check in kept if check.get("event") == "pull_request"]
    return ({check.get("check_suite_id") for check in pr_checks},
            {check.get("run_id") for check in pr_checks})


def _run_has_checks(run: dict, covered_suites: set, covered_runs: set) -> bool:
    return (run.get("check_suite_id") in covered_suites
            or run.get("id") in covered_runs)


def _bad_run_warning(run: dict) -> str | None:
    conclusion = run.get("conclusion")
    if conclusion != "success":
        return (f"pull_request run {run.get('path')} concluded {conclusion} "
                f"with no check runs on head; failing (c)")
    return None


def _bare_run_status(run: dict) -> tuple[str | None, str | None]:
    """A completed pull_request run with no kept check run still gates (c):
    only a success conclusion passes; every other value fails."""
    warning = _bad_run_warning(run)
    return ("fail", warning) if warning is not None else (None, None)


def _covered_run_status(run: dict) -> tuple[str | None, str | None]:
    """With kept checks, only a skipped run lets the checks decide; failure,
    cancelled, abnormal, and any other non-success conclusion fails (c)."""
    conclusion = run.get("conclusion")
    if conclusion == "success":
        return None, None
    warning = (f"pull_request run {run.get('path')} concluded {conclusion}; ")
    if conclusion == "skipped":
        return None, warning + "its kept checks decide (c)"
    return "fail", warning + "failing (c)"


def _run_level_status(snapshot: dict, head_sha: object,
                      kept: list[dict]) -> tuple[list[str], list[str]]:
    covered_suites, covered_runs = _covered_run_keys(kept)
    statuses: list[str] = []
    warnings: list[str] = []
    for run in _gating_pr_runs(snapshot, head_sha):
        if run.get("status") != "completed":
            status, warning = "pending", None
        elif _run_has_checks(run, covered_suites, covered_runs):
            status, warning = _covered_run_status(run)
        else:
            status, warning = _bare_run_status(run)
        if status is not None:
            statuses.append(status)
        if warning is not None:
            warnings.append(warning)
    return statuses, warnings


def _check_status(check: dict) -> tuple[str, str | None]:
    conclusion = check.get("conclusion")
    if check.get("status") != "completed":
        return "pending", None
    if conclusion != "success":
        return "fail", f"check {check.get('name')!r} concluded {conclusion}"
    return "pass", None


def _checks_report(snapshot: dict, head_sha: object) -> tuple[str, list[dict], list[str]]:
    kept, unjoinable = _kept_checks(snapshot, head_sha)
    gating_runs = _gating_pr_runs(snapshot, head_sha)
    run_statuses, warnings = _run_level_status(snapshot, head_sha, kept)
    warnings = unjoinable + warnings
    statuses = [_check_status(check)[0] for check in kept]
    warnings.extend(warning for check in kept
                    if (warning := _check_status(check)[1]) is not None)
    statuses.extend(run_statuses)
    if unjoinable:
        statuses.append("fail")
    if not gating_runs and not kept:
        return "pending", kept, warnings + [
            "no pull_request run or check on head; (c) pending"]
    return max(statuses, key=RESULT_RANK.get, default="pass"), kept, warnings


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


def _self_patch_warning(snapshot: dict) -> str | None:
    """A pull_request report runs the PR head copy of the checker, so a PR
    that edits the checker cannot vouch for itself. Advisory by nature: a
    changed checker can remove this guard itself."""
    if snapshot.get("checker_source") == "default_branch":
        return None
    changed = set(snapshot.get("changed_files") or [])
    hits = [path for path in SELF_PATCH_FILES if path in changed]
    if not hits:
        return None
    return ("PR changes the checker itself: " + ", ".join(hits)
            + "; the pull_request report runs the PR head copy")


def evaluate(snapshot: dict, policy: dict | None = None) -> dict:
    policy = policy if policy is not None else rp.load_policy()
    head_sha = snapshot.get("head_sha")
    comment = latest_verdict_comment(snapshot.get("comments") or [])
    a_status, a_errors, verdict = _verdict_gate(comment, policy, head_sha)
    b_status, b_errors = _independence_gate(comment, policy)
    c_status, kept, warnings = _checks_report(snapshot, head_sha)
    self_patch = _self_patch_warning(snapshot)
    if self_patch is not None:
        warnings.append(self_patch)
    skips = _path_filter_skips(snapshot, head_sha)
    statuses = [a_status, b_status, c_status]
    if self_patch is not None:
        statuses.append("fail")
    result = max(statuses, key=RESULT_RANK.get)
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
        "warnings": warnings,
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


def _write_step_summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("```\n" + text + "\n```\n")
    except OSError as err:
        print(f"{WARNING_PREFIX}cannot write GITHUB_STEP_SUMMARY: {err}")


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
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        print(f"{WARNING_PREFIX}cannot evaluate snapshot {args.snapshot}: {err}")
        print(json.dumps({"result": "fail", "error": str(err)}) if args.json
              else "result: fail")
        _write_step_summary(f"exact-sha-verdict: cannot evaluate snapshot {args.snapshot}\n"
                            f"result: fail\n{err}")
        return 0
    text = format_text(report)
    if report["result"] == "fail":
        print(f"{WARNING_PREFIX}result: fail for {report.get('repo')}#{report.get('pr')}",
              file=sys.stderr)
    print(json.dumps(report, indent=2) if args.json else text)
    _write_step_summary(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
