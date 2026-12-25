#!/usr/bin/env python3
"""ub-gates defaults CI check (GMA-770).

Two rules, stdlib only (YAML is read as text, never parsed):

1. A Python mutator `unittest discover` command must carry -f/--failfast.
   Mutator commands come from `mutator-test-command:` (inline value, |/>
   block scalar, or an action-input `default:`), YAML env
   `UB_GATES_MUTATOR_TEST_CMD:`, shell `UB_GATES_MUTATOR_TEST_CMD=`
   assignments, Python string literals named *MUTATOR* (or dict entries
   keyed UB_GATES_MUTATOR_TEST_CMD), and quoted `--test-command` values.
   Markdown files count only inside fenced code blocks.
2. The rust image default must be rust:1.90 (rust:1.83 fails on aarch64
   when it builds tree-sitter-language-pack). Checked in every
   ub-tools.lock `rust_image=` line, in rust:<tag> tokens on launcher,
   doc, and playbook lines that name rust_image, the default, or
   UB_GATES_IMAGE (a comment line that continues the previous comment
   line inherits its context), and in literal `UB_GATES_IMAGE=` /
   `UB_GATES_IMAGE:` assignments in non-test files.

Known limits: literal commands only (a command built from variables at
runtime is invisible to a text scan), and `unittest` without `discover`
is not checked (the ticket names unittest discover only). An empty
mutator command is not a finding: the tool default applies. Prose that
names a rust image without rust_image/default/UB_GATES_IMAGE context is
not checked.

Exit codes: 0 pass, 1 findings, 2 usage error (bad root, unreadable file,
a missing scripts/ub-tools.lock, or a lock file with no rust_image value).
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

EXPECTED_RUST_IMAGE = "rust:1.90"
CHECK_SCRIPT_RELPATH = "scripts/check_ub_gates_defaults.py"
LAUNCHER_RELPATH = "scripts/ub_gates_container.sh"
PLAYBOOK_RELPATH = "docs/shared/defbits-greenfield-bootstrap-playbook.md"
IMAGE_DOC_RELPATHS = frozenset({"docs/shared/ub-mode-practice.md", PLAYBOOK_RELPATH})
EXCLUDED_PREFIXES = (
    "memory-bank/", "docs/plans/", "docs/projects/", "skills/", ".grok/", ".cursor/", "tests/fixtures/", ".git/",
)
IMAGE_CONTEXT_RE = re.compile(r"rust_image|default|UB_GATES_IMAGE")
RUST_TOKEN_RE = re.compile(r"\brust:([A-Za-z0-9._-]+)")
IMAGE_ASSIGN_RE = re.compile(r"\bUB_GATES_IMAGE\s*[=:]\s*(\S+)")
TEST_COMMAND_RE = re.compile(r"--test-command\s+([\"'])((?:\\.|(?!\1).)*)\1")
SEGMENT_RE = re.compile(r"&&|\|\||[;|]")
FENCE_RE = re.compile(r"^\s*(?P<fence>```(?!`)|~~~(?!~))")
YAML_MUTATOR_RE = re.compile(r"^\s*(?:mutator-test-command|UB_GATES_MUTATOR_TEST_CMD):\s*(.*)$")
YAML_DEFAULT_RE = re.compile(r"^\s*default:\s*(.*)$")
SHELL_MUTATOR_RE = re.compile(r"\bUB_GATES_MUTATOR_TEST_CMD=(\"[^\"]*\"|'[^']*'|.*)")
PY_ASSIGN_RE = re.compile(r"^\s*(?=[A-Za-z_])[A-Za-z0-9_]*MUTATOR[A-Za-z0-9_]*\s*=\s*([\"'])(.*)\1\s*$")
PY_DICT_RE = re.compile(r"[\"']UB_GATES_MUTATOR_TEST_CMD[\"']\s*:\s*([\"'])(.*)\1")
NON_PYTHON_STARTS = frozenset({"cargo", "go", "bun", "npm", "npx", "pnpm", "yarn", "deno", "echo"})


def default_root() -> Path:
    return Path(__file__).parent.parent


def git_listing(root: Path) -> list[str] | None:
    """Tracked and untracked files from git, or None outside a git worktree."""
    if not (root / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-co", "--exclude-standard"],
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.splitlines()


def walk_listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def _walkable_dir(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return (name == ".github" or not name.startswith(".")) and not is_excluded(rel + "/")


def dir_candidates(root: Path) -> list[str]:
    """Directories with a file-like name (a suffix). A scanned file replaced
    by a directory must fail as unreadable, but git and walk listings hold
    only files, so these paths are added to the scan explicitly."""
    found: list[str] = []
    for dirpath, dirnames, _ in os.walk(root):
        base = Path(dirpath).relative_to(root).as_posix()
        prefix = "" if base == "." else base + "/"
        dirnames[:] = [d for d in dirnames if _walkable_dir(prefix + d)]
        found.extend(prefix + d for d in dirnames if Path(d).suffix)
    return found


def scan_listing(root: Path) -> list[str]:
    listing = git_listing(root)
    if listing is None:
        listing = walk_listing(root)
    return sorted(set(listing) | set(dir_candidates(root)))


def is_excluded(rel: str) -> bool:
    return rel == CHECK_SCRIPT_RELPATH or rel.startswith(EXCLUDED_PREFIXES)


def is_yaml_file(rel: str) -> bool:
    if not rel.endswith((".yml", ".yaml")):
        return False
    if rel.startswith(".github/workflows/"):
        return "/" not in rel[len(".github/workflows/"):]
    if rel.startswith(".github/actions/"):
        return Path(rel).name in ("action.yml", "action.yaml")
    return False


def in_mutator_scope(rel: str) -> bool:
    if is_yaml_file(rel):
        return True
    if rel.startswith("scripts/") and rel.endswith((".sh", ".py")):
        return "/" not in rel[len("scripts/"):]
    if rel.startswith("tests/") and rel.endswith(".py"):
        return True
    return rel == PLAYBOOK_RELPATH


def in_image_scope(rel: str) -> bool:
    if rel.rsplit("/", 1)[-1] == "ub-tools.lock":
        return True
    if rel == LAUNCHER_RELPATH:
        return True
    return rel in IMAGE_DOC_RELPATHS


def is_assignment_only(rel: str) -> bool:
    return not rel.startswith("tests/") and not (in_mutator_scope(rel) or in_image_scope(rel))


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _strip_yaml_comment(value: str) -> str:
    return re.split(r"\s+#", value)[0].strip()


def _block_lines(lines: list[str], index: int) -> list[str]:
    key_indent = len(lines[index]) - len(lines[index].lstrip())
    block: list[str] = []
    for line in lines[index + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) == key_indent:
            break
        block.append(line)
    return block


def _yaml_value(lines: list[str], index: int, raw: str) -> str:
    """Inline value, joined |/> block, or an action-input default: value."""
    value = raw.strip()
    if value in ("|", ">"):
        return " ".join(line.strip() for line in _block_lines(lines, index) if line.strip())
    if value == "":
        for line in _block_lines(lines, index):
            match = YAML_DEFAULT_RE.match(line)
            if match is not None:
                return _strip_quotes(_strip_yaml_comment(match.group(1)))
        return ""
    return _strip_quotes(_strip_yaml_comment(value))


def yaml_commands(lines: list[str]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        match = YAML_MUTATOR_RE.match(line)
        if match is None:
            continue
        value = _yaml_value(lines, index, match.group(1))
        if value and not value.startswith("${{"):
            found.append((index + 1, value))
    return found


def shell_commands(lines: list[str]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        for match in SHELL_MUTATOR_RE.finditer(line):
            value = _strip_quotes(match.group(1))
            if value and "${" not in value:
                found.append((index + 1, value))
    return found


def python_commands(lines: list[str]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        for regex in (PY_ASSIGN_RE, PY_DICT_RE):
            match = regex.search(line)
            if match is not None:
                found.append((index + 1, match.group(2)))
    return found


def flag_commands(lines: list[str]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        for match in TEST_COMMAND_RE.finditer(line):
            if "${" not in match.group(2):
                found.append((index + 1, match.group(2)))
    return found


def fenced_lines(lines: list[str]) -> list[str]:
    """Only the lines inside ``` or ~~~ fences, with outside lines blanked."""
    kept: list[str] = []
    fence: str | None = None
    for line in lines:
        marker = FENCE_RE.match(line)
        if fence is None:
            if marker:
                fence = marker.group("fence")
            kept.append("")
        elif marker and marker.group("fence") == fence:
            fence = None
            kept.append("")
        else:
            kept.append(line)
    return kept


def _dedupe_commands(found: list[tuple[int, str]]) -> list[tuple[int, str]]:
    return sorted(set(found))


def mutator_commands(rel: str, lines: list[str]) -> list[tuple[int, str]]:
    if rel.endswith(".md"):
        lines = fenced_lines(lines)
        found = yaml_commands(lines) + shell_commands(lines) + python_commands(lines)
    elif is_yaml_file(rel):
        found = yaml_commands(lines)
    elif rel.endswith(".sh"):
        found = shell_commands(lines)
    elif rel.endswith(".py"):
        found = python_commands(lines)
    else:
        found = []
    found.extend(flag_commands(lines))
    return _dedupe_commands(found)


def _is_python_start(tokens: list[str]) -> bool:
    if not tokens or tokens[0] in NON_PYTHON_STARTS:
        return False
    if tokens[:2] in (["python", "-m"], ["python3", "-m"]):
        return True
    return tokens[0] in ("python", "python3", "coverage")


def _is_unittest_discover(tokens: list[str]) -> bool:
    for position, token in enumerate(tokens):
        if token == "unittest" and "discover" in tokens[position:]:
            return True
    return False


def _has_failfast(tokens: list[str]) -> bool:
    for token in tokens:
        if token in ("-f", "--failfast"):
            return True
        if token.startswith("-") and not token.startswith("--") and "f" in token:
            return True
    return False


def command_missing_failfast(command: str) -> bool:
    """True when any Python unittest discover shell segment lacks failfast."""
    for segment in SEGMENT_RE.split(command):
        try:
            tokens = shlex.split(segment)
        except ValueError:
            continue
        if not _is_python_start(tokens) or not _is_unittest_discover(tokens):
            continue
        if not _has_failfast(tokens):
            return True
    return False


def mutator_rule(rel: str, lines: list[str]) -> tuple[list[str], int]:
    commands = mutator_commands(rel, lines)
    findings: list[str] = []
    for line_no, command in commands:
        if command_missing_failfast(command):
            findings.append(
                f"{rel}:{line_no}: mutator command uses unittest discover without -f/--failfast: {command}"
            )
    return findings, len(commands)


def lock_findings(rel: str, lines: list[str]) -> tuple[list[str], str | None]:
    """Findings plus a usage-error message for one ub-tools.lock file."""
    for index, line in enumerate(lines):
        if line.startswith("rust_image="):
            value = line[len("rust_image="):].strip()
            if not value:
                return [], f"{rel}: missing rust_image"
            if value != EXPECTED_RUST_IMAGE:
                return [f"{rel}:{index + 1}: rust image default is {value}; expected {EXPECTED_RUST_IMAGE}"], None
            return [], None
    return [], f"{rel}: missing rust_image"


def _rust_token_hits(rel: str, line_no: int, line: str) -> list[str]:
    return [
        f"{rel}:{line_no}: rust image default is {token.group(0)}; expected {EXPECTED_RUST_IMAGE}"
        for token in RUST_TOKEN_RE.finditer(line)
        if token.group(0) != EXPECTED_RUST_IMAGE
    ]


def _line_has_context(line: str, previous: str | None) -> bool:
    if IMAGE_CONTEXT_RE.search(line):
        return True
    if line.lstrip().startswith("#") and previous is not None and previous.lstrip().startswith("#"):
        return bool(IMAGE_CONTEXT_RE.search(previous))
    return False


def doc_image_findings(rel: str, lines: list[str]) -> list[str]:
    findings: list[str] = []
    previous: str | None = None
    for index, line in enumerate(lines):
        if _line_has_context(line, previous):
            findings.extend(_rust_token_hits(rel, index + 1, line))
        previous = line
    return findings


def _assignment_hits(rel: str, line_no: int, line: str) -> list[str]:
    findings: list[str] = []
    for match in IMAGE_ASSIGN_RE.finditer(line):
        value = _strip_quotes(match.group(1))
        if RUST_TOKEN_RE.fullmatch(value) and value != EXPECTED_RUST_IMAGE:
            findings.append(
                f"{rel}:{line_no}: rust image default is {value}; expected {EXPECTED_RUST_IMAGE}"
            )
    return findings


def image_assignment_findings(rel: str, lines: list[str]) -> list[str]:
    findings: list[str] = []
    for index, line in enumerate(lines):
        findings.extend(_assignment_hits(rel, index + 1, line))
    return findings


def image_rule(rel: str, lines: list[str]) -> tuple[list[str], str | None, int]:
    if rel.rsplit("/", 1)[-1] == "ub-tools.lock":
        hits, error = lock_findings(rel, lines)
        return hits, error, 1
    if rel == LAUNCHER_RELPATH or rel in IMAGE_DOC_RELPATHS:
        return doc_image_findings(rel, lines), None, 0
    if not rel.startswith("tests/"):
        return image_assignment_findings(rel, lines), None, 0
    return [], None, 0


def read_lines(root: Path, rel: str, lenient: bool) -> list[str] | None:
    """Scoped files must decode as UTF-8; assignment-only files (which may
    be binary assets) are decoded with replacement so only OSError fails."""
    errors = "replace" if lenient else "strict"
    try:
        return (root / rel).read_text(encoding="utf-8", errors=errors).splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def check_file(root: Path, rel: str) -> tuple[list[str], str | None, tuple[int, int] | None]:
    """(findings, usage error, (mutator, image) counts). The counts are None
    when the file is unreadable: check_root adds no counts for an error."""
    lines = read_lines(root, rel, lenient=is_assignment_only(rel))
    if lines is None:
        return [], f"cannot read {rel}: {root / rel}", None
    findings, mutator_count = mutator_rule(rel, lines) if in_mutator_scope(rel) else ([], 0)
    image_hits, image_error, image_count = image_rule(rel, lines)
    return findings + image_hits, image_error, (mutator_count, image_count)


def check_root(root: Path) -> tuple[list[str], list[str], int, int]:
    """(findings, usage errors, mutator command count, image default count)."""
    findings: list[str] = []
    errors: list[str] = []
    mutator_count = 0
    image_count = 0
    listing = scan_listing(root)
    if "scripts/ub-tools.lock" not in listing:
        errors.append("scripts/ub-tools.lock: missing rust_image")
    for rel in listing:
        if is_excluded(rel):
            continue
        if rel.startswith("tests/") and not (in_mutator_scope(rel) or in_image_scope(rel)):
            continue
        hits, error, counts = check_file(root, rel)
        findings.extend(hits)
        if error is not None:
            errors.append(error)
        if counts is not None:
            mutator_count += counts[0]
            image_count += counts[1]
    return findings, errors, mutator_count, image_count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check ub-gates mutator failfast and rust image defaults (GMA-770).")
    parser.add_argument("--root", type=Path, default=default_root(), help="repo root (default: this checkout)")
    args = parser.parse_args(argv)

    if not args.root.is_dir():
        print(f"root is not a directory: {args.root}", file=sys.stderr)
        return 2

    findings, errors, mutator_count, image_count = check_root(args.root)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 2
    if findings:
        for finding in findings:
            print(finding)
        return 1
    print(f"ub-gates defaults: OK ({mutator_count} mutator commands, {image_count} image defaults)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
