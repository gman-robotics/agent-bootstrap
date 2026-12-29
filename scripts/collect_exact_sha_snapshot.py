#!/usr/bin/env python3
"""Collect a read-only exact-SHA verdict snapshot for one PR (GMA-784).

Uses `gh api` GET with pagination, joins check runs to workflow runs, and
parses pull_request path filters from workflow YAML with a small line parser
(no PyYAML). When a check cannot be joined to a workflow run, the runs are
re-read once; a run with duplicate check names gets run_attempt from its
jobs. --sanitize strips comment text down to the verdict first line
and the first independence lines so the snapshot carries no extra prose.
Without --pr, PRs come from the workflow_run event payload (GITHUB_EVENT_PATH).
The PR-number placeholder in --out is replaced by the PR number so several
PRs never overwrite one file.
Exit codes: 0 collected, 1 collection failed, 2 writing the output failed.
The CI wrapper treats every non-zero exit as a warning, never a failed job.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts import exact_sha_verdict as esv  # noqa: E402
from scripts import review_policy as rp  # noqa: E402

INDEP_LABELS = ("Implementer-Model:", "Implementer-Session:", "Review-Session:")
FLOW_LIST_RE = re.compile(r"^\[(.*)\]$")
RAW_ACCEPT = "application/vnd.github.raw+json"


class CollectError(Exception):
    """A gh api call or payload failed."""


def _run_gh(argv: list[str]) -> object:
    try:
        proc = subprocess.run(argv, check=True, capture_output=True, text=True)
    except FileNotFoundError as err:
        raise CollectError("gh binary not found") from err
    except subprocess.CalledProcessError as err:
        raise CollectError(f"gh api failed: {err.stderr.strip() or err}") from err
    if any(RAW_ACCEPT in str(arg) for arg in argv):
        return proc.stdout
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as err:
        raise CollectError("invalid json from gh api") from err


def gh_api_paginate(endpoint: str, key: str | None = None, runner=_run_gh) -> list:
    rows: list = []
    page = 1
    while True:
        sep = "&" if "?" in endpoint else "?"
        payload = runner(["gh", "api", "--method", "GET",
                          f"{endpoint}{sep}per_page=100&page={page}"])
        chunk = payload.get(key, []) if key is not None and isinstance(payload, dict) else payload
        if not isinstance(chunk, list):
            raise CollectError(f"unexpected payload for {endpoint}")
        rows.extend(chunk)
        if len(chunk) < 100:
            return rows
        page += 1


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _flow_items(raw: str) -> list[str]:
    match = FLOW_LIST_RE.match(raw.strip())
    if match is None:
        return []
    return [_strip_quotes(item) for item in match.group(1).split(",") if item.strip()]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _quote_state(char: str, quote: str | None, opens: bool) -> str | None:
    if quote is not None:
        return None if char == quote else quote
    return char if opens and char in ("'", '"') else None


def _quote_opens(line: str, i: int) -> bool:
    """A quote starts a quoted scalar only at the beginning of a value or
    list item; an apostrophe inside a plain scalar stays plain text."""
    prefix = line[:i].rstrip()
    return not prefix or prefix.endswith(("-", ":", "[", ","))


def _strip_inline_comment(line: str) -> str:
    """A '#' starts a comment only outside quotes and only at the line start
    or after whitespace."""
    quote: str | None = None
    for i, char in enumerate(line):
        if char == "#" and quote is None and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip()
        quote = _quote_state(char, quote, _quote_opens(line, i))
    return line


def _list_after_key(lines: list[str], start: int, key_indent: int) -> tuple[list[str], int]:
    """Block or flow list items under a `paths:`/`paths-ignore:` key line."""
    inline = lines[start].split(":", 1)[1].strip()
    if inline.startswith("["):
        return _flow_items(inline), start + 1
    items: list[str] = []
    i = start + 1
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if stripped.startswith("- ") and _indent(lines[i]) >= key_indent:
            items.append(_strip_quotes(stripped[2:]))
            i += 1
            continue
        break
    return items, i


def _pull_request_filters(lines: list[str], start: int, pr_indent: int) -> dict:
    filters = {"paths": [], "paths_ignore": []}
    i = start + 1
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        indent = _indent(lines[i])
        if indent <= pr_indent:
            break
        key = stripped.split(":", 1)[0].strip()
        if key in ("paths", "paths-ignore"):
            items, i = _list_after_key(lines, i, indent)
            filters["paths" if key == "paths" else "paths_ignore"].extend(items)
        else:
            i += 1
    return filters


def _on_section_filters(lines: list[str], start: int) -> dict:
    on_indent = _indent(lines[start])
    inline = lines[start].split(":", 1)[1].strip()
    if inline.startswith("["):
        return {"paths": [], "paths_ignore": []}
    i = start + 1
    pr_indent = None
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        indent = _indent(lines[i])
        if indent <= on_indent:
            break
        if pr_indent is None:
            pr_indent = indent
        key = stripped.split(":", 1)[0].strip()
        if key == "pull_request" and indent == pr_indent:
            return _pull_request_filters(lines, i, indent)
        i += 1
    return {"paths": [], "paths_ignore": []}


def parse_path_filters(text: str) -> dict:
    """pull_request paths / paths-ignore from a workflow YAML, stdlib only.
    Inline comments are stripped outside quotes before parsing."""
    lines = [_strip_inline_comment(line) for line in text.splitlines()]
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped in ("on:", "'on':", '"on":') and _indent(line) == 0:
            return _on_section_filters(lines, i)
    return {"paths": [], "paths_ignore": []}


def sanitize_comment(comment: dict) -> dict:
    body = comment.get("body") or ""
    lines = body.strip().splitlines()
    first = lines[0].strip() if lines else ""
    kept: list[str] = []
    if esv.VERDICT_PREFIX_RE.match(first):
        kept.append(first)
        seen: set[str] = set()
        for line in lines:
            for label in INDEP_LABELS:
                if label in seen:
                    continue
                if line.lower().startswith(label.lower()):
                    kept.append(line)
                    seen.add(label)
    return {"id": comment.get("id"), "created_at": comment.get("created_at"),
            "body": "\n".join(kept), "author": _comment_author(comment)}


def _comment_author(comment: dict) -> dict | None:
    login = rp._comment_login({"author": comment.get("user")})
    return {"login": login} if login is not None else None


def _comment_rows(raw_comments: list[dict], sanitize: bool) -> list[dict]:
    rows = []
    for comment in raw_comments:
        if sanitize:
            rows.append(sanitize_comment(comment))
        else:
            rows.append({"id": comment.get("id"),
                         "created_at": comment.get("created_at"),
                         "body": comment.get("body", ""),
                         "author": _comment_author(comment)})
    return rows


def _check_run_rows(raw_checks: list[dict]) -> list[dict]:
    rows = []
    for check in raw_checks:
        app = check.get("app") or {}
        rows.append({
            "id": check.get("id"),
            "name": check.get("name"),
            "head_sha": check.get("head_sha"),
            "status": check.get("status"),
            "conclusion": check.get("conclusion"),
            "started_at": check.get("started_at"),
            "run_attempt": check.get("run_attempt"),
            "app_slug": app.get("slug"),
            "check_suite_id": (check.get("check_suite") or {}).get("id"),
            "details_url": check.get("details_url"),
        })
    return rows


def _workflow_run_rows(raw_runs: list[dict]) -> list[dict]:
    rows = []
    for run in raw_runs:
        rows.append({
            "id": run.get("id"),
            "check_suite_id": run.get("check_suite_id"),
            "path": (run.get("path") or "").split("@")[0],
            "event": run.get("event"),
            "head_sha": run.get("head_sha"),
            "created_at": run.get("created_at"),
            "run_attempt": run.get("run_attempt"),
            "status": run.get("status"),
            "conclusion": run.get("conclusion"),
        })
    return rows


def _runs_endpoint(repo: str, head_sha: str) -> str:
    return f"repos/{repo}/actions/runs?head_sha={head_sha}"


def _run_join_indexes(raw_runs: list[dict]) -> tuple[set, set]:
    suites = {run.get("check_suite_id") for run in raw_runs
              if run.get("check_suite_id") is not None}
    ids = {str(run.get("id")) for run in raw_runs if run.get("id") is not None}
    return suites, ids


def _check_run_id(check: dict) -> str | None:
    url = check.get("details_url")
    match = esv.RUN_ID_RE.search(url) if isinstance(url, str) else None
    return match.group(1) if match else None


def _check_joins_run(check: dict, suites: set, ids: set) -> bool:
    suite = check.get("check_suite_id")
    if suite is not None and suite in suites:
        return True
    run_id = _check_run_id(check)
    return run_id is not None and run_id in ids


def _needs_run_refresh(raw_checks: list[dict], raw_runs: list[dict],
                       head_sha: str) -> bool:
    """A relevant Actions check that cannot be joined may belong to a run
    created after the runs read; only that case triggers one re-read."""
    suites, ids = _run_join_indexes(raw_runs)
    for check in raw_checks:
        app = check.get("app") or {}
        name = check.get("name") or ""
        if (app.get("slug") != "github-actions"
                or check.get("head_sha") != head_sha
                or esv._excluded_check_name(name)):
            continue
        if not _check_joins_run(check, suites, ids):
            return True
    return False


def _refresh_workflow_runs(repo: str, head_sha: str, raw_runs: list[dict],
                           raw_checks: list[dict], runner) -> list[dict]:
    """Re-read the runs once when a check cannot join (read-order window).
    Refreshed rows win per run id; runs missing from the refresh stay."""
    if not _needs_run_refresh(raw_checks, raw_runs, head_sha):
        return raw_runs
    refreshed = gh_api_paginate(_runs_endpoint(repo, head_sha),
                                key="workflow_runs", runner=runner)
    merged = {run["id"]: run for run in refreshed
              if isinstance(run, dict) and run.get("id") is not None}
    for position, run in enumerate(raw_runs):
        key = run.get("id")
        if key is None or key not in merged:
            merged[("earlier", position)] = run
    return list(merged.values())


def _duplicate_check_run_keys(raw_checks: list[dict], raw_runs: list[dict],
                              head_sha: str) -> set:
    """Run-id (or check-suite) keys whose Actions checks on head repeat a
    display name."""
    suites, ids = _run_join_indexes(raw_runs)
    counts: dict[str, dict[str, int]] = {}
    for check in raw_checks:
        app = check.get("app") or {}
        if app.get("slug") != "github-actions" or check.get("head_sha") != head_sha:
            continue
        if not _check_joins_run(check, suites, ids):
            continue
        key = _check_run_id(check) or f"suite:{check.get('check_suite_id')}"
        name = check.get("name") or ""
        counts.setdefault(key, {})
        counts[key][name] = counts[key].get(name, 0) + 1
    return {key for key, names in counts.items()
            if any(count > 1 for count in names.values())}


def _pr_runs_with_duplicate_checks(raw_runs: list[dict], raw_checks: list[dict],
                                   head_sha: str) -> list[dict]:
    """Only pull_request runs on head whose checks repeat a display name
    need the jobs endpoint (the check-runs API omits run_attempt)."""
    keys = _duplicate_check_run_keys(raw_checks, raw_runs, head_sha)
    runs = []
    for run in raw_runs:
        if run.get("event") != "pull_request" or run.get("head_sha") != head_sha:
            continue
        if str(run.get("id")) in keys or f"suite:{run.get('check_suite_id')}" in keys:
            runs.append(run)
    return runs


def _job_attempt_map(jobs: list) -> dict[int, object]:
    """The job id equals the check run id; check_run_url carries the same id
    in its last path segment."""
    attempts: dict[int, object] = {}
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if isinstance(job.get("id"), int):
            attempts[job["id"]] = job.get("run_attempt")
        url = job.get("check_run_url")
        tail = url.rstrip("/").rsplit("/", 1)[-1] if isinstance(url, str) else ""
        if tail.isdigit():
            attempts[int(tail)] = job.get("run_attempt")
    return attempts


def _attach_run_attempts(repo: str, raw_runs: list[dict], raw_checks: list[dict],
                         head_sha: str, runner) -> None:
    """Each rerun creates a new job id equal to the check run id; match on
    that id, or on the last segment of check_run_url."""
    for run in _pr_runs_with_duplicate_checks(raw_runs, raw_checks, head_sha):
        jobs = gh_api_paginate(f"repos/{repo}/actions/runs/{run.get('id')}/jobs?filter=all",
                               key="jobs", runner=runner)
        attempts = _job_attempt_map(jobs)
        for check in raw_checks:
            ident = check.get("id")
            if isinstance(ident, int) and ident in attempts:
                check["run_attempt"] = attempts[ident]


def _workflow_paths(repo: str, ref: str, runner) -> list[str]:
    """List workflow files at ref. A path-filtered workflow may have no run."""
    try:
        listing = runner(["gh", "api", "--method", "GET",
                          f"repos/{repo}/contents/.github/workflows?ref={ref}"])
    except CollectError:
        return []
    if not isinstance(listing, list):
        return []
    paths = []
    for item in listing:
        path = item.get("path") if isinstance(item, dict) else None
        if isinstance(path, str) and path.endswith((".yml", ".yaml")):
            paths.append(path)
    return sorted(paths)


def _workflow_file(repo: str, path: str, ref: str, runner) -> str | None:
    payload = runner(["gh", "api", "--method", "GET",
                      f"repos/{repo}/contents/{path}?ref={ref}",
                      "-H", f"Accept: {RAW_ACCEPT}"])
    return payload if isinstance(payload, str) else None


def _path_filter_rows(repo: str, raw_runs: list[dict], ref: str, runner) -> list[dict]:
    rows = []
    for path in _workflow_paths(repo, ref, runner):
        try:
            text = _workflow_file(repo, path, ref, runner)
        except CollectError:
            text = None
        if text is None:
            continue
        filters = parse_path_filters(text)
        if filters["paths"] or filters["paths_ignore"]:
            rows.append({"workflow_path": path, **filters})
    return rows


def _checker_source() -> str:
    """issue_comment and workflow_run reports run the default-branch checker;
    pull_request reports run the PR head copy."""
    event = os.environ.get("GITHUB_EVENT_NAME")
    return "default_branch" if event in ("issue_comment", "workflow_run") else "pr_head"


def _changed_file_rows(raw_files: list[dict]) -> list[str]:
    names: list[str] = []
    for row in raw_files:
        for key in ("filename", "previous_filename"):
            name = row.get(key)
            if name is not None and name not in names:
                names.append(name)
    return names


def collect_snapshot(repo: str, pr: int, sanitize: bool = False, runner=_run_gh) -> dict:
    pr_payload = runner(["gh", "api", "--method", "GET", f"repos/{repo}/pulls/{pr}"])
    if not isinstance(pr_payload, dict):
        raise CollectError("PR payload is not an object")
    head_sha = pr_payload["head"]["sha"]
    base_ref = pr_payload["base"]["ref"]
    raw_comments = gh_api_paginate(f"repos/{repo}/issues/{pr}/comments", runner=runner)
    raw_runs = gh_api_paginate(_runs_endpoint(repo, head_sha),
                               key="workflow_runs", runner=runner)
    raw_checks = gh_api_paginate(f"repos/{repo}/commits/{head_sha}/check-runs?filter=all",
                                 key="check_runs", runner=runner)
    raw_runs = _refresh_workflow_runs(repo, head_sha, raw_runs, raw_checks, runner)
    _attach_run_attempts(repo, raw_runs, raw_checks, head_sha, runner)
    raw_files = gh_api_paginate(f"repos/{repo}/pulls/{pr}/files", runner=runner)
    return {
        "repo": repo,
        "pr": pr,
        "head_sha": head_sha,
        "base_ref": base_ref,
        "checker_source": _checker_source(),
        "comments": _comment_rows(raw_comments, sanitize),
        "check_runs": _check_run_rows(raw_checks),
        "workflow_runs": _workflow_run_rows(raw_runs),
        "changed_files": _changed_file_rows(raw_files),
        "path_filters": _path_filter_rows(repo, raw_runs, head_sha, runner),
    }


def _pr_numbers(rows: object) -> list[int]:
    numbers: list[int] = []
    for row in rows if isinstance(rows, list) else []:
        number = row.get("number") if isinstance(row, dict) else None
        if isinstance(number, int) and number not in numbers:
            numbers.append(number)
    return numbers


def resolve_workflow_run_prs(payload: object, repo: str, runner=_run_gh) -> list[int]:
    """PR numbers for a workflow_run event payload. Reads
    payload["pull_requests"] first; when empty (fork PRs), falls back to open
    PRs at the head_repository owner and head_branch via the read-only API.
    A deleted fork leaves no owner; without one there is no lookup."""
    data = payload if isinstance(payload, dict) else {}
    numbers = _pr_numbers(data.get("pull_requests"))
    if numbers:
        return numbers
    owner = _head_owner(data)
    if owner is None:
        return []
    return _open_pr_numbers(repo, data.get("head_branch"), owner, runner)


def _head_owner(data: dict) -> str | None:
    head_repo = data.get("head_repository")
    owner_obj = head_repo.get("owner") if isinstance(head_repo, dict) else None
    owner = owner_obj.get("login") if isinstance(owner_obj, dict) else None
    return owner if isinstance(owner, str) and owner else None


def _open_pr_numbers(repo: str, head_branch: object, owner: str, runner) -> list[int]:
    if not isinstance(head_branch, str) or not head_branch:
        return []
    head = quote(f"{owner}:{head_branch}", safe=":")
    endpoint = f"repos/{repo}/pulls?state=open&head={head}&per_page=100"
    return _pr_numbers(runner(["gh", "api", "--method", "GET", endpoint]))


def _workflow_run_event_payload() -> object:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data.get("workflow_run") or {}


def _target_prs(args: argparse.Namespace) -> list[int]:
    if args.pr is not None:
        return [args.pr]
    payload = _workflow_run_event_payload()
    if not isinstance(payload, dict) or payload.get("event") != "pull_request":
        return []
    try:
        numbers = resolve_workflow_run_prs(payload, args.repo)
    except CollectError as err:
        print(f"collect_exact_sha_snapshot: PR lookup failed: {err}", file=sys.stderr)
        return []
    if not numbers:
        print("collect_exact_sha_snapshot: no associated open PR for the "
              "workflow_run (fork PR or deleted branch); nothing to report",
              file=sys.stderr)
    return numbers


def _collect_one(repo: str, pr: int, out: Path, sanitize: bool) -> int:
    try:
        snapshot = collect_snapshot(repo, pr, sanitize=sanitize)
    except (CollectError, KeyError, TypeError) as err:
        print(f"collect_exact_sha_snapshot: collection failed: {err}", file=sys.stderr)
        return 1
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as err:
        print(f"collect_exact_sha_snapshot: writing {out} failed: {err}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--pr", type=int,
                        help="PR number; without it, resolve PRs from the "
                             "workflow_run event payload in GITHUB_EVENT_PATH")
    parser.add_argument("--out", required=True, type=Path,
                        help="output path; %%d is replaced by the PR number")
    parser.add_argument("--sanitize", action="store_true",
                        help="keep only verdict first lines and independence lines")
    args = parser.parse_args(argv)
    worst = 0
    for pr in _target_prs(args):
        out = Path(str(args.out).replace("%d", str(pr)))
        worst = max(worst, _collect_one(args.repo, pr, out, args.sanitize))
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
