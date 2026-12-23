#!/usr/bin/env python3
"""Blocking PR body local-runtime check (GMA-760).

Requires `Local test runtime:` and `Local build runtime:` lines inside
`## Verification evidence`, flags regressions over the policy percentage or a
repo budget. Numbers are self-reported; CI verifies the proof, not the clock.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BUDGET_FILE = REPO_ROOT / "docs" / "shared" / "policy" / "runtime-budget.json"
DEFAULT_POLICY = {
    "version": 1,
    "default": {"regression_pct": 25, "test_budget_s": None, "build_budget_s": None},
}

_HEADING = "## verification evidence"
_COMMENT_CLOSED = re.compile(r"<!--[\s\S]*?-->")
_COMMENT_UNCLOSED = re.compile(r"<!--[\s\S]*$")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_RUNTIME_LINE = re.compile(r"^\s*(?:[-*]\s+)?Local (test|build) runtime:\s*(.+)$", re.IGNORECASE)
_VALUE = re.compile(
    r"^(\d+(?:\.\d+)?)s\s*\(baseline\s*(\d+(?:\.\d+)?)s\s*on\s+main\s+([0-9a-f]{7,40})\)$"
)
_NA = {"test": {"docs-only"}, "build": {"docs-only", "no build step"}}
_NA_VALUE = re.compile(r"^N/A \((docs-only|no build step)\)$")
_KINDS = ("test", "build")


def _mask_html_comments(raw: str) -> str:
    """Blank out HTML comments, keeping newlines so line numbers stay aligned.

    An unclosed <!-- hides through end of string.
    """

    def blank(match: re.Match[str]) -> str:
        return "".join("\n" if ch == "\n" else " " for ch in match.group(0))

    without_closed = _COMMENT_CLOSED.sub(blank, raw)
    return _COMMENT_UNCLOSED.sub(blank, without_closed)


def _is_indented_code_line(line: str) -> bool:
    """Markdown indented code block (4+ spaces after optional blockquote markers)."""
    rest = line
    while rest.lstrip().startswith(">"):
        rest = rest.lstrip()[1:]
        if rest.startswith(" "):
            rest = rest[1:]
    return bool(rest.startswith("    ") and rest.strip())


def _visible_lines(body: str) -> list[tuple[int, str]]:
    """Index each line outside fences and HTML comments, with comment text removed."""
    visible: list[tuple[int, str]] = []
    fence: str | None = None
    for index, shown in enumerate(_mask_html_comments(body).splitlines()):
        marker = _FENCE.match(shown)
        if fence is None:
            if marker:
                fence = marker.group(1)[0]
                continue
            visible.append((index, shown))
        elif marker and marker.group(1)[0] == fence:
            fence = None
    return visible


def section_text(body: str) -> list[tuple[int, str]] | None:
    """Visible lines of the first `## Verification evidence` section, or None if absent.

    Comment and fence state comes from the full-body parse in `_visible_lines`,
    so a `<!--` on the heading line itself still hides the lines after it.
    """
    visible = _visible_lines(body)
    start: int | None = None
    for index, shown in visible:
        if shown.strip().lower() == _HEADING:
            start = index
            break
    if start is None:
        return None
    end = len(body.splitlines())
    for index, shown in visible:
        if index > start and (shown.startswith("## ") or shown.startswith("# ")):
            end = index
            break
    return [(index, shown) for index, shown in visible if start < index < end]


def countable_lines(visible: list[tuple[int, str]]) -> list[str]:
    """Drop indented code blocks from already-masked, fence-filtered lines."""
    return [shown for _, shown in visible if not _is_indented_code_line(shown)]


def runtime_values(visible: list[tuple[int, str]]) -> dict[str, list[str]]:
    """Map each kind to its runtime values in section order (backticks stripped)."""
    found: dict[str, list[str]] = {kind: [] for kind in _KINDS}
    for line in countable_lines(visible):
        match = _RUNTIME_LINE.match(line.replace("`", ""))
        if match:
            found[match.group(1).lower()].append(match.group(2).strip())
    return found


def format_seconds(value: float) -> str:
    return f"{value:g}"


def percent_over(current_ms: int, baseline_ms: int) -> float:
    return (current_ms - baseline_ms) * 100 / baseline_ms


def format_percent(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def repo_rules(policy: dict, repo: str) -> dict:
    """Merge default rules with the repo object; repo values win, null stays null."""
    rules = dict(DEFAULT_POLICY["default"])
    rules.update(policy.get("default") or {})
    rules.update((policy.get("repos") or {}).get(repo) or {})
    return rules


def check_value(kind: str, value: str, rules: dict, repo: str) -> list[str]:
    label = f"Local {kind} runtime"
    na = _NA_VALUE.match(value)
    if na:
        if na.group(1) in _NA[kind]:
            return []
        return [format_error(label)]
    match = _VALUE.match(value)
    if match is None:
        return [format_error(label)]
    current_s, baseline_s = match.group(1), match.group(2)
    current_ms, baseline_ms = round(float(current_s) * 1000), round(float(baseline_s) * 1000)
    if baseline_ms <= 0:
        return [f"{label} baseline must be greater than 0"]
    findings: list[str] = []
    pct = rules["regression_pct"]
    if current_ms > baseline_ms * (100 + pct) / 100:
        findings.append(
            f"{label} regression: {current_s}s is {format_percent(percent_over(current_ms, baseline_ms))}% "
            f"over baseline {baseline_s}s (limit {format_percent(pct)}%)"
        )
    budget = rules.get(f"{kind}_budget_s")
    if budget is not None and float(current_s) > budget:
        findings.append(
            f"{label} {current_s}s is over the {repo} budget {format_seconds(budget)}s"
        )
    return findings


def format_error(label: str) -> str:
    return (
        f"{label} must be seconds with a baseline, "
        "for example `12.4s (baseline 11.6s on main 46d23a0)`"
    )


def check_body(body: str, policy: dict | None = None, repo: str = "agent-bootstrap") -> list[str]:
    policy = DEFAULT_POLICY if policy is None else policy
    section = section_text(body)
    values = runtime_values(section) if section is not None else {kind: [] for kind in _KINDS}
    rules = repo_rules(policy, repo)
    findings: list[str] = []
    for kind in _KINDS:
        label = f"Local {kind} runtime"
        lines = values[kind]
        if not lines:
            findings.append(f"Missing `{label}:` line in ## Verification evidence (GMA-760)")
            continue
        if len(lines) > 1:
            findings.append(f"Duplicate `{label}:` line")
        findings.extend(check_value(kind, lines[0], rules, repo))
    return findings


def load_policy(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        policy = json.load(handle)
    if not isinstance(policy, dict):
        raise ValueError("budget file must contain a JSON object")
    return policy


def default_repo() -> str:
    github_repository = os.environ.get("GITHUB_REPOSITORY", "")
    if github_repository:
        return github_repository.rsplit("/", 1)[-1]
    # Git top-level directory name; a worktree's toplevel is its own directory.
    return REPO_ROOT.name


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--budget-file",
        type=Path,
        default=DEFAULT_BUDGET_FILE,
        help="runtime budget policy JSON (default: docs/shared/policy/runtime-budget.json)",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="repo name (default: basename of GITHUB_REPOSITORY, else git top-level name)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # argparse falls back to sys.argv when given None; programmatic callers get no args.
    args = parse_args([] if argv is None else argv)
    try:
        policy = load_policy(args.budget_file)
    except (OSError, ValueError) as err:
        print(f"::error title=PR body runtime::Cannot read budget file {args.budget_file}: {err}")
        return 2
    repo = args.repo if args.repo is not None else default_repo()
    if repo in (policy.get("exempt_repos") or []):
        print(f"PR body runtime: {repo} is exempt (runtime-budget.json)")
        return 0
    body = os.environ.get("PR_BODY", "")
    if not body and not sys.stdin.isatty():
        body = sys.stdin.read()
    errors = check_body(body, policy=policy, repo=repo)
    for msg in errors:
        print(f"::error title=PR body runtime::{msg}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
