#!/usr/bin/env python3
"""Collect a read-only exact-SHA verdict snapshot for one PR (GMA-784).

Uses `gh api` GET with pagination, joins check runs to workflow runs, and
parses pull_request path filters from workflow YAML with a small line parser
(no PyYAML). --sanitize strips comment text down to the verdict first line
and the first independence lines so the snapshot carries no extra prose.
Exit codes: 0 collected, 1 collection failed, 2 writing the output failed.
The CI wrapper treats every non-zero exit as a warning, never a failed job.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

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
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        indent = _indent(lines[i])
        if indent <= on_indent:
            break
        key = stripped.split(":", 1)[0].strip()
        if key == "pull_request" and indent == on_indent + 2:
            return _pull_request_filters(lines, i, indent)
        i += 1
    return {"paths": [], "paths_ignore": []}


def parse_path_filters(text: str) -> dict:
    """pull_request paths / paths-ignore from a workflow YAML, stdlib only."""
    lines = text.splitlines()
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
    if first.startswith("Verdict:"):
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
            "body": "\n".join(kept)}


def _comment_rows(raw_comments: list[dict], sanitize: bool) -> list[dict]:
    rows = []
    for comment in raw_comments:
        if sanitize:
            rows.append(sanitize_comment(comment))
        else:
            rows.append({"id": comment.get("id"),
                         "created_at": comment.get("created_at"),
                         "body": comment.get("body", "")})
    return rows


def _check_run_rows(raw_checks: list[dict]) -> list[dict]:
    rows = []
    for check in raw_checks:
        app = check.get("app") or {}
        rows.append({
            "name": check.get("name"),
            "head_sha": check.get("head_sha"),
            "status": check.get("status"),
            "conclusion": check.get("conclusion"),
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
            "status": run.get("status"),
            "conclusion": run.get("conclusion"),
        })
    return rows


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


def collect_snapshot(repo: str, pr: int, sanitize: bool = False, runner=_run_gh) -> dict:
    pr_payload = runner(["gh", "api", "--method", "GET", f"repos/{repo}/pulls/{pr}"])
    if not isinstance(pr_payload, dict):
        raise CollectError("PR payload is not an object")
    head_sha = pr_payload["head"]["sha"]
    base_ref = pr_payload["base"]["ref"]
    raw_comments = gh_api_paginate(f"repos/{repo}/issues/{pr}/comments", runner=runner)
    raw_checks = gh_api_paginate(f"repos/{repo}/commits/{head_sha}/check-runs?filter=all",
                                 key="check_runs", runner=runner)
    raw_runs = gh_api_paginate(f"repos/{repo}/actions/runs?head_sha={head_sha}",
                               key="workflow_runs", runner=runner)
    raw_files = gh_api_paginate(f"repos/{repo}/pulls/{pr}/files", runner=runner)
    return {
        "repo": repo,
        "pr": pr,
        "head_sha": head_sha,
        "base_ref": base_ref,
        "comments": _comment_rows(raw_comments, sanitize),
        "check_runs": _check_run_rows(raw_checks),
        "workflow_runs": _workflow_run_rows(raw_runs),
        "changed_files": [f.get("filename") for f in raw_files],
        "path_filters": _path_filter_rows(repo, raw_runs, head_sha, runner),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sanitize", action="store_true",
                        help="keep only verdict first lines and independence lines")
    args = parser.parse_args(argv)
    try:
        snapshot = collect_snapshot(args.repo, args.pr, sanitize=args.sanitize)
    except (CollectError, KeyError, TypeError) as err:
        print(f"collect_exact_sha_snapshot: collection failed: {err}", file=sys.stderr)
        return 1
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as err:
        print(f"collect_exact_sha_snapshot: writing {args.out} failed: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
