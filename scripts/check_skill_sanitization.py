#!/usr/bin/env python3
"""Sanitization lint for synced skills.

Scans every file under skills/<name>/ (file names and contents), the exported
.grok/skills/<name>/ copies, each skill's `### <name>` section in
skills/INDEX.md, and (on the default full run) <root>/AGENTS.md for structural
PII patterns (emails, phones, local paths, tracker URLs/IDs, UUIDs, labeled
session IDs, workflow links, agent-store/bridge paths, card ids) plus an
optional never-committed denylist of personal/team terms. JSON dict keys and
string values are decoded before scanning so escape sequences cannot hide a
term. Findings print `path:line: rule` only -- matched text and denylist terms
are never echoed, and flagged path segments print as <redacted>.

Denylist sources (union): <root>/.skill-sanitize-denylist.txt (unless
--no-denylist), --denylist FILE, env SKILL_SANITIZE_DENYLIST_FILE (empty string
means unset), and env SKILL_SANITIZE_DENYLIST (comma/newline separated). One
entry per line; blank lines and # comments are ignored; an `exact:` prefix
makes the term case-sensitive, otherwise matching is case-insensitive.

With --require-denylist, a defined SKILL_SANITIZE_DENYLIST that parses to
zero terms exits 2 ("no denylist terms loaded") even when a file source
supplies terms, as does a configured file source that loads no terms while
the env variable is missing. A missing env variable with no other configured
source prints a "warning: " line on stderr and still runs the structural
pattern-only scan.

Stdlib only. Exit codes: 0 clean, 1 findings, 2 usage/input error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SYNCED_SKILLS = (
    "adversarial-review",
    "agent-bootstrap",
    "asd-ste100-writing",
    "blocker-walkthrough",
    "bot-auditor-getting-started",
    "compound",
    "compound-refresh",
    "correct",
    "cos-getting-started",
    "design-critic",
    "ideate",
    "karpathy-wiki-ingest",
    "karpathy-wiki-lint-and-sync",
    "karpathy-wiki-session-start",
    "lean-context",
    "lfg",
    "ops-trace-audit",
    "pm-getting-started",
    "pm-workflow",
    "powerbuilding-wod-ops",
    "powerbuilding-wod-session",
    "project-carry-through",
    "research-wiki-ingest",
    "route-choice",
    "strategy",
    "triage-review-feedback",
    "ub-mode",
    "ui-constraints",
    "visual-reference-board",
    "workout-coach-product-principles",
    "writing-revision",
)

# The exporter skips agent-bootstrap, so it has no .grok copy or INDEX entry.
INDEX_EXEMPT_SKILLS = frozenset({"agent-bootstrap"})

DEFAULT_DENYLIST_NAME = ".skill-sanitize-denylist.txt"
DENYLIST_LABEL = "denylist"

# Technical tokens that look like issue IDs but never are (compared uppercase).
ISSUE_ID_EXCLUSIONS = frozenset({
    "SHA-256", "SHA-512", "SHA-1", "UTF-8", "UTF-16", "ISO-8601",
    "HTTP-2", "TLS-1", "TLS-12", "TLS-13", "STE-100", "RFC-2119",
    "RFC-3339", "PEP-8", "PEP-484", "GB-1", "GB-3", "GB-4", "GB-6",
    "T-0", "T-1", "T-2", "T-3", "LOOP-7",
})

STRUCTURAL_RULES = (
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), None),
    ("phone", re.compile(r"(?<!\d)(?:\+\d[\d ().-]{8,}\d|\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4})(?!\d)"), None),
    ("local-path", re.compile(r"(?<![A-Za-z0-9_.-])(?:/home/box|/workspace|/Users)(?:/|\b)"), None),
    ("linear-url", re.compile(r"linear\.app/", re.IGNORECASE), None),
    ("issue-id", re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]{2,5}-\d+(?![A-Za-z0-9_])"), ISSUE_ID_EXCLUSIONS),
    (
        "uuid",
        re.compile(
            r"(?<![A-Fa-f0-9])[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}"
            r"-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?![A-Fa-f0-9])"
        ),
        None,
    ),
    (
        "session-id",
        re.compile(
            r"(?:Implementer-Session|Review-Session|session[_ -]?id)"
            r"(?:\\?[\"'`])?\s*:\s*(?:\\?[\"'`])?\s*(?!<)[A-Za-z0-9_-]{8,}",
            re.IGNORECASE,
        ),
        None,
    ),
    ("sand-workflow", re.compile(r"sand-workflow:", re.IGNORECASE), None),
    ("agent-store-path", re.compile(r"(?<![A-Za-z0-9_.-])/cursor/stores(?:/|\b)"), None),
    ("bridge-config-path", re.compile(r"(?<![A-Za-z0-9_])\.grok-bridge(?![A-Za-z0-9_-])"), None),
    # Local copy of pr_body_fields._CARD_ID so the sanitizer stays standalone.
    ("card-id", re.compile(r"(?<![A-Za-z0-9_])t[0-9]+(?:u|s[0-9]+)(?![A-Za-z0-9_])"), None),
)


def rule_hits(text: str, rule: tuple) -> bool:
    """True when one structural rule fires and its match is not an excluded token."""
    _label, pattern, exclusions = rule
    for match in pattern.finditer(text):
        if exclusions is None or match.group(0).upper() not in exclusions:
            return True
    return False


def scan_line(line: str, denylist: tuple) -> list:
    """Sorted unique rule labels firing on one line."""
    labels = {rule[0] for rule in STRUCTURAL_RULES if rule_hits(line, rule)}
    if any(pattern.search(line) for pattern in denylist):
        labels.add(DENYLIST_LABEL)
    return sorted(labels)


def scan_text(text: str, denylist: tuple = ()) -> list[tuple]:
    """Sorted unique (rule label, 1-based line number) findings for one text."""
    findings = []
    for lineno, line in enumerate(text.splitlines(), 1):
        findings += [(label, lineno) for label in scan_line(line, denylist)]
    return sorted(findings)


def _dict_strings(value: dict) -> list[str]:
    """Each dict key before its value's decoded strings, in insertion order."""
    strings = []
    for key, child in value.items():
        strings.append(key)
        strings.extend(json_strings(child))
    return strings


def json_strings(value: object) -> list[str]:
    """Every decoded dict key and string leaf in a parsed JSON value."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return _dict_strings(value)
    if isinstance(value, list):
        strings = []
        for child in value:
            strings.extend(json_strings(child))
        return strings
    return []


def json_pairs(value: object, key: str | None = None) -> list[str]:
    """"key: value" for each dict entry with a string value and for each
    string item of a list value, keeping that value's key. Nested dicts
    and lists recurse with their own keys."""
    if isinstance(value, dict):
        pairs = []
        for child_key, child in value.items():
            pairs.extend(json_pairs(child, child_key))
        return pairs
    if isinstance(value, list):
        pairs = []
        for child in value:
            pairs.extend(json_pairs(child, key))
        return pairs
    if isinstance(value, str) and key is not None:
        return [f"{key}: {value}"]
    return []


def denylist_pattern(entry: str) -> re.Pattern:
    """Identifier-aware boundary regex; `exact:` opts into case-sensitive matching."""
    exact = entry.startswith("exact:")
    term = entry[len("exact:"):] if exact else entry
    flags = 0 if exact else re.IGNORECASE
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", flags)


def denylist_patterns(entries: list) -> tuple:
    """Deduplicated compiled patterns; blank lines and # comments are dropped."""
    terms = []
    for entry in entries:
        stripped = entry.strip()
        if stripped and not stripped.startswith("#"):
            terms.append(stripped)
    return tuple(denylist_pattern(term) for term in dict.fromkeys(terms))


def read_text_or_exit(path: Path, label: str) -> str:
    """File text, or a redaction-safe stderr message and exit 2."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        print(f"unreadable file: {label}", file=sys.stderr)
        raise SystemExit(2)


def denylist_file_entries(path: Path, required: bool) -> list:
    """Entries from one denylist file; missing is OK unless required."""
    if not path.is_file():
        if required:
            print(f"denylist file not found: {path}", file=sys.stderr)
            raise SystemExit(2)
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        print(f"unreadable denylist file: {path}", file=sys.stderr)
        raise SystemExit(2)
    return text.splitlines()


def _missing_denylist_warning(env_missing: bool, source_configured: bool) -> bool:
    """True when a missing env variable leaves only the structural scan."""
    if not env_missing:
        return False
    if source_configured:
        print("no denylist terms loaded", file=sys.stderr)
        raise SystemExit(2)
    print("warning: SKILL_SANITIZE_DENYLIST is not set; "
          "only the structural pattern scan runs", file=sys.stderr)
    return True


def _denylist_source_configured(args: argparse.Namespace) -> bool:
    """True when any file-based denylist source was explicitly provided."""
    return (args.denylist is not None
            or bool(os.environ.get("SKILL_SANITIZE_DENYLIST_FILE", ""))
            or (not args.no_denylist
                and (args.root / DEFAULT_DENYLIST_NAME).is_file()))


def load_denylist(args: argparse.Namespace) -> tuple:
    """Union of default file, --denylist, env file, and env terms, compiled."""
    env_missing = "SKILL_SANITIZE_DENYLIST" not in os.environ
    default_path = args.root / DEFAULT_DENYLIST_NAME
    source_configured = _denylist_source_configured(args)
    entries = []
    if not args.no_denylist:
        entries += denylist_file_entries(default_path, required=False)
    if args.denylist is not None:
        entries += denylist_file_entries(args.denylist, required=True)
    env_file = os.environ.get("SKILL_SANITIZE_DENYLIST_FILE", "")
    if env_file:
        entries += denylist_file_entries(Path(env_file), required=True)
    env_entries = re.split(r"[,\n]", os.environ.get("SKILL_SANITIZE_DENYLIST", ""))
    patterns = denylist_patterns(entries + env_entries)
    if args.require_denylist:
        _require_denylist_guard(env_missing, env_entries, patterns, source_configured)
    return patterns


def _require_denylist_guard(
    env_missing: bool, env_entries: list, patterns: tuple, source_configured: bool,
) -> None:
    """A set-but-empty env variable fails even when a file source has
    terms: the operator set the secret and it parsed to nothing."""
    if not env_missing and not denylist_patterns(env_entries):
        print("no denylist terms loaded", file=sys.stderr)
        raise SystemExit(2)
    if not patterns and not _missing_denylist_warning(env_missing, source_configured):
        print("no denylist terms loaded", file=sys.stderr)
        raise SystemExit(2)


def index_section(lines: list, name: str) -> list | None:
    """(1-based line number, text) pairs for `### name` up to the next ##/### heading."""
    start = None
    for idx, line in enumerate(lines):
        if line.strip() == f"### {name}":
            start = idx
            break
    if start is None:
        return None
    section = [(start + 1, lines[start])]
    for idx in range(start + 1, len(lines)):
        if lines[idx].startswith("##"):
            break
        section.append((idx + 1, lines[idx]))
    return section


def check_index(root: Path, skills: tuple, denylist: tuple) -> list:
    """Findings for each non-exempt skill's INDEX.md section, with real line numbers."""
    wanted = tuple(name for name in skills if name not in INDEX_EXEMPT_SKILLS)
    if not wanted:
        return []
    label = "skills/INDEX.md"
    index_path = root / "skills" / "INDEX.md"
    if not index_path.is_file():
        print(f"INDEX.md not found: {label}", file=sys.stderr)
        raise SystemExit(2)
    lines = read_text_or_exit(index_path, label).splitlines()
    findings = []
    for name in wanted:
        section = index_section(lines, name)
        if section is None:
            shown = redact_path(name, denylist)
            print(f"INDEX.md section not found: ### {shown}", file=sys.stderr)
            raise SystemExit(2)
        for lineno, line in section:
            findings += [f"{label}:{lineno}: {rule}" for rule in scan_line(line, denylist)]
    return findings


def json_findings(path: Path, relpath: str, text: str, denylist: tuple) -> list:
    """Findings in decoded JSON strings; raw lines already cover the literal text."""
    if path.suffix != ".json":
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return []
    findings = set()
    for leaf in json_strings(data) + json_pairs(data):
        # A JSON string starts on the file's line 1; escapes like \n add
        # decoded lines, never raw-file lines.
        findings.update(f"{relpath}:1: {rule}" for rule, _lineno in scan_text(leaf, denylist))
    return sorted(findings)


def redact_path(relpath: str, denylist: tuple) -> str:
    """Each flagged path segment becomes <redacted>; a hit that spans
    segments redacts the whole path."""
    parts = relpath.split("/")
    redacted = "/".join("<redacted>" if scan_line(part, denylist) else part
                        for part in parts)
    if scan_line(redacted, denylist):
        return "<redacted>"
    return redacted


def scan_file(path: Path, relpath: str, denylist: tuple) -> list:
    """`relpath:line: rule` findings for one file's name, lines, and JSON
    strings. Name hits come from the raw path; every printed path is
    redacted, including unreadable-file errors."""
    name_rules = scan_line(relpath, denylist)
    shown = redact_path(relpath, denylist)
    findings = [f"{shown}:0: {rule}" for rule in name_rules]
    text = read_text_or_exit(path, shown)
    findings += [f"{shown}:{lineno}: {rule}" for rule, lineno in scan_text(text, denylist)]
    findings += json_findings(path, shown, text, denylist)
    return findings


def check_tree(root: Path, reldir: str, denylist: tuple) -> list:
    """Findings for every file under one required skill directory."""
    tree = root / reldir
    if not tree.is_dir():
        print(f"skill directory not found: {redact_path(reldir, denylist)}", file=sys.stderr)
        raise SystemExit(2)
    findings = []
    for path in sorted(tree.rglob("*")):
        if path.is_file():
            findings += scan_file(path, path.relative_to(root).as_posix(), denylist)
    return findings


def skill_findings(root: Path, name: str, skills_only: bool, denylist: tuple) -> list:
    """All findings for one skill: source tree, export copy, and INDEX section."""
    findings = check_tree(root, f"skills/{name}", denylist)
    if not skills_only and name not in INDEX_EXEMPT_SKILLS:
        findings += check_tree(root, f".grok/skills/{name}", denylist)
        findings += check_index(root, (name,), denylist)
    return findings


def parse_args(argv: list | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sanitization lint for synced skills.")
    # No .resolve(): the mutator's symlink overlay must see the executed copy.
    parser.add_argument("--root", type=Path, default=Path(__file__).parent.parent,
                        help="repo root (default: this checkout)")
    parser.add_argument("--skill", action="append", default=[], metavar="NAME",
                        help="scan this skill instead of SYNCED_SKILLS (repeatable)")
    parser.add_argument("--skills-only", action="store_true",
                        help="scan only skills/<name>/; skip .grok copies and INDEX.md")
    parser.add_argument("--denylist", type=Path, default=None, metavar="FILE",
                        help="extra denylist file (missing file is an error)")
    parser.add_argument("--no-denylist", action="store_true",
                        help=f"skip the default <root>/{DEFAULT_DENYLIST_NAME}")
    parser.add_argument("--require-denylist", action="store_true",
                        help="CI guard: exit 2 when a set denylist source loads "
                             "no terms; a missing SKILL_SANITIZE_DENYLIST warns "
                             "and runs the pattern-only scan")
    return parser.parse_args(argv)


def check_agents_md(root: Path, denylist: tuple) -> list:
    """Findings for <root>/AGENTS.md; a missing file exits 2."""
    path = root / "AGENTS.md"
    if not path.is_file():
        print("AGENTS.md not found: AGENTS.md", file=sys.stderr)
        raise SystemExit(2)
    return scan_file(path, "AGENTS.md", denylist)


def main(argv: list | None = None) -> int:
    args = parse_args(argv)
    skills = tuple(args.skill) if args.skill else SYNCED_SKILLS
    denylist = load_denylist(args)
    findings = []
    for name in skills:
        findings += skill_findings(args.root, name, args.skills_only, denylist)
    if not args.skill and not args.skills_only:
        findings += check_agents_md(args.root, denylist)
    term_count = len(denylist)
    if findings:
        for finding in findings:
            print(finding)
        print(f"skill sanitization check: FAIL ({len(findings)} findings, {term_count} denylist terms)")
        return 1
    print(f"skill sanitization check: OK ({len(skills)} skills, {term_count} denylist terms)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
