"""Tests for scripts/check_skill_sanitization.py.

Every fixture term is clearly fake ("acme_secret_person", "fakebot", "ACME");
no real personal, team, agent, or private repo name appears in this file.

In-process classes call check_skill_sanitization.main(argv) directly so
coverage.py and the mutator symlink overlay trace the executed code; a
subprocess child is invisible to both. Same pattern as
tests/test_skill_export_drift.py.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Put this checkout first so `scripts` (a namespace package) resolves here, not
# to another checkout on PYTHONPATH. The mutator relies on this.
REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import check_skill_sanitization as css  # noqa: E402

SCRIPT = REPO_ROOT / "scripts" / "check_skill_sanitization.py"

FAKE_A = "fake-skill-a"
FAKE_B = "fake-skill-b"

EXPECTED_SYNCED_SKILLS = (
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

CLEAN_BODY = "# fixture\n\nAll content here is generic placeholder prose.\n"
INDEX_BODY = (
    "# Fixture INDEX\n"
    "\n"
    "## Skill Entries\n"
    "\n"
    f"### {FAKE_A}\n"
    "Fake trigger prose for the first fixture skill.\n"
    "\n"
    f"### {FAKE_B}\n"
    "Fake trigger prose for the second fixture skill.\n"
    "\n"
    "## Adding a New Skill\n"
    "Generic section prose.\n"
)
CLEAN_JSON = '{"meta": {"note": "plain prose"}, "tags": ["generic", "words"]}\n'


def run_main(*args: str) -> subprocess.CompletedProcess:
    """Run the CLI in-process so coverage and the mutator see the execution."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = css.main(list(args))
    except SystemExit as exc:
        code = int(exc.code)
    return subprocess.CompletedProcess(list(args), code, out.getvalue(), err.getvalue())


def make_fixture_repo(
    root: Path,
    skills: tuple = (FAKE_A, FAKE_B),
    *,
    grok: bool = True,
    index: bool = True,
) -> None:
    """Tiny clean repo: skills/<name>/ plus optional .grok copies and INDEX.md."""
    for name in skills:
        skill_dir = root / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(CLEAN_BODY, encoding="utf-8")
        if grok:
            grok_dir = root / ".grok" / "skills" / name
            grok_dir.mkdir(parents=True)
            (grok_dir / "SKILL.md").write_text(CLEAN_BODY, encoding="utf-8")
    if index:
        lines = ["# Fixture INDEX", "", "## Skill Entries", ""]
        for name in skills:
            lines += [f"### {name}", f"Fake trigger prose for {name}.", ""]
        lines += ["## Adding a New Skill", "Generic section prose."]
        (root / "skills" / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


class SyncedSkillsTests(unittest.TestCase):
    def test_synced_skills_is_the_exact_thirty_one_name_tuple(self) -> None:
        self.assertEqual(css.SYNCED_SKILLS, EXPECTED_SYNCED_SKILLS)
        self.assertIsInstance(css.SYNCED_SKILLS, tuple)

    def test_index_exempt_skill_is_agent_bootstrap_only(self) -> None:
        self.assertEqual(css.INDEX_EXEMPT_SKILLS, frozenset({"agent-bootstrap"}))


class StructuralRuleScanTests(unittest.TestCase):
    def scan(self, text: str) -> list[str]:
        return [label for label, _line in css.scan_text(text)]

    def test_email_is_flagged(self) -> None:
        self.assertEqual(self.scan("write to fakebot@example.com today"), ["email"])

    def test_plain_words_are_not_an_email(self) -> None:
        self.assertEqual(self.scan("no address here, just prose"), [])

    def test_strict_phone_formats_are_flagged(self) -> None:
        for text in ("+1 (555) 010-9999", "(555) 010-9999", "555-010-9999", "555.010.9999", "555 010 9999"):
            with self.subTest(text=text):
                self.assertEqual(self.scan(f"call {text} now"), ["phone"])

    def test_dates_versions_and_timestamps_are_not_phones(self) -> None:
        for text in (
            "Last updated: 2026-10-03",
            "version 1.2.3 released",
            "2026-12-29T10:00:00Z",
            "1234567890",
            "see 15550109999",
        ):
            with self.subTest(text=text):
                self.assertNotIn("phone", self.scan(text))

    def test_local_path_roots_are_flagged(self) -> None:
        for text in ("/home/box/dev", "/workspace/repo", "/Users/someone/dev", "cd /Users and look"):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), ["local-path"])

    def test_lookalike_path_roots_are_not_flagged(self) -> None:
        for text in ("/workspaces/repo", "/home/boxer/dev", "/tmp/scratch", "my/Users/dir", "a-home/box"):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), [])

    def test_linear_url_is_flagged_case_insensitively(self) -> None:
        self.assertEqual(self.scan("see Linear.app/issue/ABC"), ["linear-url"])
        self.assertEqual(self.scan("see linear.app/team"), ["linear-url"])

    def test_issue_id_is_flagged_including_lowercase(self) -> None:
        self.assertEqual(self.scan("ticket ACME-123 is open"), ["issue-id"])
        self.assertEqual(self.scan("branch zz/acme-123-fix"), ["issue-id"])

    def test_issue_id_boundaries_reject_glued_tokens(self) -> None:
        self.assertEqual(self.scan("x_ACME-123"), [])
        self.assertEqual(self.scan("ACME-123x"), [])
        self.assertEqual(self.scan("1ACME-123"), [])

    def test_technical_tokens_are_excluded_case_insensitively(self) -> None:
        tokens = (
            "SHA-256", "SHA-512", "SHA-1", "UTF-8", "UTF-16", "ISO-8601",
            "HTTP-2", "TLS-1", "TLS-12", "TLS-13", "STE-100", "RFC-2119",
            "RFC-3339", "PEP-8", "PEP-484", "GB-4", "GB-6", "T-0", "T-1",
            "T-2", "T-3",
        )
        for token in tokens:
            with self.subTest(token=token):
                self.assertEqual(self.scan(f"use {token} here"), [])
                self.assertEqual(self.scan(f"use {token.lower()} here"), [])

    def test_technical_prefix_alone_does_not_exclude(self) -> None:
        self.assertEqual(self.scan("RFC-9999 is an issue id"), ["issue-id"])

    def test_uuid_is_flagged(self) -> None:
        self.assertEqual(self.scan("id 12345678-1234-1234-1234-123456789abc here"), ["uuid"])

    def test_uuid_requires_exact_hex_group_lengths(self) -> None:
        self.assertEqual(self.scan("1234567-1234-1234-1234-123456789abc"), [])
        self.assertEqual(self.scan("123456789-1234-1234-1234-123456789abc"), [])
        self.assertEqual(self.scan("g2345678-1234-1234-1234-123456789abc"), [])

    def test_labeled_session_ids_are_flagged(self) -> None:
        for text in (
            "Implementer-Session: abcd1234efgh",
            "Review-Session: abcd1234efgh",
            "session_id: abcd1234efgh",
            "session id: abcd1234efgh",
            "session-id: abcd1234efgh",
            "SESSION_ID: ABCD1234EFGH",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), ["session-id"])

    def test_angle_bracket_placeholder_and_short_values_are_ignored(self) -> None:
        self.assertEqual(self.scan("session_id: <fresh-session-id>"), [])
        self.assertEqual(self.scan("Implementer-Session: <run-id>"), [])
        self.assertEqual(self.scan("session id: short"), [])

    def test_quoted_and_backticked_session_ids_are_flagged(self) -> None:
        for text in (
            '"session_id": "abcd1234efgh"',
            "'session_id': 'abcd1234efgh'",
            "`Review-Session`: `abcd1234efgh`",
            "session_id: `abcd1234efgh`",
            '\\"session_id\\": \\"abcd1234efgh\\"',
        ):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), ["session-id"])

    def test_quoted_placeholder_session_id_is_ignored(self) -> None:
        self.assertEqual(self.scan('"session_id": "<fresh-session-id>"'), [])

    def test_agent_store_path_is_flagged(self) -> None:
        self.assertEqual(self.scan("see /cursor/stores/example"), ["agent-store-path"])

    def test_bridge_config_path_is_flagged(self) -> None:
        for text in ("~/.grok-bridge/example.json", "$HOME/.grok-bridge/plans/x.txt",
                     "read /opt/data/.grok-bridge/config"):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), ["bridge-config-path"])

    def test_card_ids_are_flagged(self) -> None:
        self.assertEqual(self.scan("card t12u"), ["card-id"])
        self.assertEqual(self.scan("card t12s3"), ["card-id"])

    def test_new_rule_lookalikes_are_ignored(self) -> None:
        for text in ("/cursor/storesx", ".grok-bridges", "t12", "xt12u", "t12ux"):
            with self.subTest(text=text):
                self.assertEqual(self.scan(text), [])

    def test_card_id_pattern_matches_pr_body_fields(self) -> None:
        from scripts import pr_body_fields as pf

        card_rule = next(rule for rule in css.STRUCTURAL_RULES if rule[0] == "card-id")
        self.assertEqual(card_rule[1].pattern, pf._CARD_ID.pattern)

    def test_sand_workflow_link_is_flagged_case_insensitively(self) -> None:
        self.assertEqual(self.scan("sand-workflow: some-flow"), ["sand-workflow"])
        self.assertEqual(self.scan("Sand-Workflow: some-flow"), ["sand-workflow"])

    def test_multiple_rules_report_sorted_and_deduplicated(self) -> None:
        text = "acme@example.com then acme@example.com and ACME-123"
        self.assertEqual(self.scan(text), ["email", "issue-id"])

    def test_line_numbers_are_one_based(self) -> None:
        text = "clean first line\nmail acme@example.com here\nthird line\n"
        self.assertEqual(css.scan_text(text), [("email", 2)])


class DenylistPatternTests(unittest.TestCase):
    def scan(self, text: str, *entries: str) -> list[str]:
        return [label for label, _ in css.scan_text(text, css.denylist_patterns(list(entries)))]

    def test_plain_term_matches_case_insensitively(self) -> None:
        self.assertEqual(self.scan("ask ACME_SECRET_PERSON now", "acme_secret_person"), ["denylist"])
        self.assertEqual(self.scan("ask Acme_Secret_Person now", "acme_secret_person"), ["denylist"])

    def test_exact_term_matches_only_the_exact_case(self) -> None:
        self.assertEqual(self.scan("the FakeBot role", "exact:FakeBot"), ["denylist"])
        self.assertEqual(self.scan("the fakebot role", "exact:FakeBot"), [])
        self.assertEqual(self.scan("the FAKEBOT role", "exact:FakeBot"), [])

    def test_exact_flag_value_is_zero_and_plain_flag_is_ignorecase(self) -> None:
        exact = css.denylist_pattern("exact:FakeName")
        plain = css.denylist_pattern("FakeName")
        self.assertEqual(exact.flags & re.IGNORECASE, 0)
        self.assertNotEqual(plain.flags & re.IGNORECASE, 0)
        # re.compile adds re.UNICODE to str patterns, so flags=0 compiles to
        # exactly re.UNICODE. Literal 1 is re.TEMPLATE, which changes no
        # behavior here; only the exact flag value catches that mutant.
        self.assertEqual(exact.flags, re.UNICODE)
        self.assertEqual(plain.flags, re.UNICODE | re.IGNORECASE)
        self.assertIsNone(exact.search("the fakename role"))
        self.assertIsNotNone(exact.search("the FakeName role"))
        self.assertIsNotNone(plain.search("the fakename role"))

    def test_underscore_acts_as_a_separator(self) -> None:
        self.assertEqual(self.scan("see cos_fake here", "cos_fake"), ["denylist"])
        self.assertEqual(self.scan("x_fakebot_y", "fakebot"), ["denylist"])

    def test_alphanumeric_glue_blocks_a_match(self) -> None:
        self.assertEqual(self.scan("fakebot12", "fakebot"), [])
        self.assertEqual(self.scan("9fakebot", "fakebot"), [])

    def test_regex_characters_are_escaped(self) -> None:
        self.assertEqual(self.scan("ping fake.bot now", "fake.bot"), ["denylist"])
        self.assertEqual(self.scan("ping fakexbot now", "fake.bot"), [])

    def test_denylist_line_numbers_are_one_based(self) -> None:
        text = "clean\nask fakebot\n"
        self.assertEqual(css.scan_text(text, css.denylist_patterns(["fakebot"])), [("denylist", 2)])

    def test_blank_lines_and_comments_are_ignored(self) -> None:
        entries = ["", "   ", "# comment", "  # indented comment", "fakebot"]
        self.assertEqual(css.denylist_patterns(entries), css.denylist_patterns(["fakebot"]))


class DenylistLoadingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._patch_env("SKILL_SANITIZE_DENYLIST", "")
        self._patch_env("SKILL_SANITIZE_DENYLIST_FILE", "")

    def _patch_env(self, name: str, value: str) -> None:
        patcher = mock.patch.dict(os.environ, {name: value})
        patcher.start()
        self.addCleanup(patcher.stop)

    def terms(self, *extra: str) -> int:
        args = css.parse_args(["--root", str(self.root), *extra])
        return len(css.load_denylist(args))

    def test_no_sources_means_zero_terms(self) -> None:
        self.assertEqual(self.terms(), 0)

    def test_missing_default_file_is_ok(self) -> None:
        self.assertEqual(self.terms(), 0)

    def test_default_file_terms_are_loaded(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("fakebot\n", encoding="utf-8")
        self.assertEqual(self.terms(), 1)

    def test_no_denylist_flag_skips_the_default_file(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("fakebot\n", encoding="utf-8")
        self.assertEqual(self.terms("--no-denylist"), 0)

    def test_explicit_file_terms_are_loaded(self) -> None:
        extra = self.root / "extra.txt"
        extra.write_text("acme_secret_person\n", encoding="utf-8")
        self.assertEqual(self.terms("--denylist", str(extra)), 1)

    def test_missing_explicit_file_exits_two_without_echoing_terms(self) -> None:
        missing = self.root / "absent.txt"
        result = run_main("--root", str(self.root), "--skill", FAKE_A, "--denylist", str(missing))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("denylist file not found", result.stderr)

    def test_env_file_terms_are_loaded(self) -> None:
        env_file = self.root / "env.txt"
        env_file.write_text("fakebot\n", encoding="utf-8")
        self._patch_env("SKILL_SANITIZE_DENYLIST_FILE", str(env_file))
        self.assertEqual(self.terms(), 1)

    def test_empty_env_file_var_is_unset(self) -> None:
        self._patch_env("SKILL_SANITIZE_DENYLIST_FILE", "")
        self.assertEqual(self.terms(), 0)

    def test_missing_env_file_exits_two(self) -> None:
        self._patch_env("SKILL_SANITIZE_DENYLIST_FILE", str(self.root / "absent.txt"))
        args = css.parse_args(["--root", str(self.root)])
        with self.assertRaises(SystemExit) as caught:
            css.load_denylist(args)
        self.assertEqual(caught.exception.code, 2)

    def test_env_terms_split_on_commas_and_newlines(self) -> None:
        self._patch_env("SKILL_SANITIZE_DENYLIST", "fakebot,acme_secret_person\nexact:FakeBot")
        args = css.parse_args(["--root", str(self.root)])
        patterns = css.load_denylist(args)
        self.assertEqual(len(patterns), 3)

    def test_union_deduplicates_identical_entries(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("fakebot\n", encoding="utf-8")
        extra = self.root / "extra.txt"
        extra.write_text("fakebot\nacme_secret_person\n", encoding="utf-8")
        self._patch_env("SKILL_SANITIZE_DENYLIST", "fakebot")
        self.assertEqual(self.terms("--denylist", str(extra)), 2)

    def test_exact_and_plain_forms_of_one_term_both_count(self) -> None:
        extra = self.root / "extra.txt"
        extra.write_text("fakebot\nexact:fakebot\n", encoding="utf-8")
        self.assertEqual(self.terms("--denylist", str(extra)), 2)

    def test_require_denylist_warns_and_passes_when_env_missing(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            args = css.parse_args(["--root", str(self.root), "--require-denylist"])
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                patterns = css.load_denylist(args)
        self.assertEqual(patterns, ())
        self.assertIn("warning: SKILL_SANITIZE_DENYLIST is not set", err.getvalue())
        self.assertNotIn("no denylist terms loaded", err.getvalue())

    def test_require_denylist_fails_when_env_set_but_empty(self) -> None:
        self._patch_env("SKILL_SANITIZE_DENYLIST", "")
        args = css.parse_args(["--root", str(self.root), "--require-denylist"])
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            css.load_denylist(args)
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("no denylist terms loaded", err.getvalue())
        self.assertNotIn("warning:", err.getvalue())

    def test_require_denylist_fails_with_only_comments(self) -> None:
        self._patch_env("SKILL_SANITIZE_DENYLIST", "")
        extra = self.root / "extra.txt"
        extra.write_text("# note, ,\n", encoding="utf-8")
        args = css.parse_args(
            ["--root", str(self.root), "--require-denylist", "--denylist", str(extra)]
        )
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            css.load_denylist(args)
        self.assertEqual(caught.exception.code, 2)

    def test_require_denylist_empty_env_fails_even_with_file_terms(self) -> None:
        extra = self.root / "extra.txt"
        extra.write_text("fakebot\n", encoding="utf-8")
        self._patch_env("SKILL_SANITIZE_DENYLIST", "")
        args = css.parse_args(
            ["--root", str(self.root), "--require-denylist", "--denylist", str(extra)]
        )
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            css.load_denylist(args)
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("no denylist terms loaded", err.getvalue())
        self.assertNotIn("warning:", err.getvalue())

    def test_require_denylist_uses_file_terms_when_env_missing(self) -> None:
        extra = self.root / "extra.txt"
        extra.write_text("fakebot\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=True):
            args = css.parse_args(
                ["--root", str(self.root), "--require-denylist", "--denylist", str(extra)]
            )
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                patterns = css.load_denylist(args)
        self.assertEqual(len(patterns), 1)
        self.assertEqual(err.getvalue(), "")

    def test_require_denylist_fails_when_env_missing_and_file_empty(self) -> None:
        extra = self.root / "extra.txt"
        extra.write_text("# note only\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=True):
            args = css.parse_args(
                ["--root", str(self.root), "--require-denylist", "--denylist", str(extra)]
            )
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
                css.load_denylist(args)
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("no denylist terms loaded", err.getvalue())

    def test_require_denylist_passes_with_env_term(self) -> None:
        self._patch_env("SKILL_SANITIZE_DENYLIST", "fakebot")
        self.assertEqual(self.terms("--require-denylist"), 1)


class JsonStringTests(unittest.TestCase):
    def test_strings_are_collected_recursively_from_dicts_lists_and_scalars(self) -> None:
        data = {"a": "one", "b": ["two", {"c": "three"}], "n": 4, "z": None}
        self.assertEqual(css.json_strings(data), ["a", "one", "b", "two", "c", "three", "n", "z"])

    def test_non_container_input_yields_its_own_string(self) -> None:
        self.assertEqual(css.json_strings("solo"), ["solo"])
        self.assertEqual(css.json_strings(7), [])

    def test_escapes_are_decoded_before_scanning(self) -> None:
        raw = '{"note": "line one\\nacme_secret_person on line two"}'
        decoded = css.json_strings(json.loads(raw))
        self.assertEqual(
            css.scan_text("\n".join(decoded), css.denylist_patterns(["acme_secret_person"])),
            [("denylist", 3)],
        )

    def test_pairs_join_keys_with_string_values(self) -> None:
        data = {"session_id": "abcd1234efgh", "n": 4, "tags": ["one", "two"]}
        self.assertEqual(
            css.json_pairs(data),
            ["session_id: abcd1234efgh", "tags: one", "tags: two"],
        )
        self.assertEqual(css.json_pairs("solo"), [])
        self.assertEqual(css.json_pairs(7), [])


class JsonPairScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        make_fixture_repo(self.root, skills=(FAKE_A,), grok=False, index=False)
        for name in ("SKILL_SANITIZE_DENYLIST", "SKILL_SANITIZE_DENYLIST_FILE"):
            patcher = mock.patch.dict(os.environ, {name: ""})
            patcher.start()
            self.addCleanup(patcher.stop)

    def check_json(self, raw: str, *extra: str) -> subprocess.CompletedProcess:
        (self.root / "skills" / FAKE_A / "data.json").write_text(raw, encoding="utf-8")
        return run_main("--root", str(self.root), "--skill", FAKE_A, "--skills-only", *extra)

    def test_escaped_json_key_is_flagged(self) -> None:
        escaped = "".join(f"\\u{ord(ch):04x}" for ch in "fakebot")
        deny = self.root / "deny.txt"
        deny.write_text("fakebot\n", encoding="utf-8")
        result = self.check_json('{"' + escaped + '": "note"}\n', "--denylist", str(deny))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/data.json:1: denylist", result.stdout)

    def test_multiline_json_session_id_is_flagged(self) -> None:
        raw = '{"session_id":\n"abcd1234efgh"}\n'
        result = self.check_json(raw)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/data.json:1: session-id", result.stdout)

    def test_json_session_id_list_is_flagged(self) -> None:
        raw = '{"session_id": ["abcd1234efgh"]}\n'
        result = self.check_json(raw)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/data.json:1: session-id", result.stdout)


class IndexSectionTests(unittest.TestCase):
    def test_section_lines_are_bounded_and_one_based(self) -> None:
        lines = INDEX_BODY.splitlines()
        section = css.index_section(lines, FAKE_A)
        self.assertEqual(section, [(5, f"### {FAKE_A}"), (6, "Fake trigger prose for the first fixture skill."), (7, "")])

    def test_section_stops_at_the_next_skill_heading(self) -> None:
        section = css.index_section(INDEX_BODY.splitlines(), FAKE_B)
        self.assertEqual([num for num, _ in section], [8, 9, 10])

    def test_missing_section_returns_none(self) -> None:
        self.assertIsNone(css.index_section(INDEX_BODY.splitlines(), "no-such-skill"))

    def test_heading_requires_exact_name_match(self) -> None:
        lines = ["### fake-skill-a-extra", "prose", "## End"]
        self.assertIsNone(css.index_section(lines, FAKE_A))


class SanitizationFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        make_fixture_repo(self.root)
        self.skill_md = self.root / "skills" / FAKE_A / "SKILL.md"
        self.grok_md = self.root / ".grok" / "skills" / FAKE_A / "SKILL.md"
        self.index_md = self.root / "skills" / "INDEX.md"
        for name in ("SKILL_SANITIZE_DENYLIST", "SKILL_SANITIZE_DENYLIST_FILE"):
            patcher = mock.patch.dict(os.environ, {name: ""})
            patcher.start()
            self.addCleanup(patcher.stop)

    def check(self, *extra: str) -> subprocess.CompletedProcess:
        return run_main("--root", str(self.root), "--skill", FAKE_A, "--skill", FAKE_B, *extra)

    def skills_only(self, *extra: str) -> subprocess.CompletedProcess:
        return self.check("--skills-only", *extra)

    # --- clean paths -------------------------------------------------------

    def test_clean_fixture_passes_with_exact_output(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill sanitization check: OK (2 skills, 0 denylist terms)\n")
        self.assertEqual(result.stderr, "")

    def test_clean_skills_only_passes_without_grok_or_index(self) -> None:
        shutil.rmtree(self.root / ".grok")
        self.index_md.unlink()
        result = self.skills_only()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill sanitization check: OK (2 skills, 0 denylist terms)\n")

    # --- structural findings and locations ---------------------------------

    def test_skill_content_finding_reports_relative_path_and_line(self) -> None:
        self.skill_md.write_text("clean\nmail acme@example.com here\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout,
            f"skills/{FAKE_A}/SKILL.md:2: email\n"
            "skill sanitization check: FAIL (1 findings, 0 denylist terms)\n",
        )

    def test_grok_copy_is_scanned(self) -> None:
        self.grok_md.write_text("mail acme@example.com\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f".grok/skills/{FAKE_A}/SKILL.md:1: email", result.stdout)

    def test_skills_only_skips_the_grok_copy(self) -> None:
        self.grok_md.write_text("mail acme@example.com\n", encoding="utf-8")
        result = self.skills_only()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_index_section_finding_reports_real_index_line_number(self) -> None:
        text = self.index_md.read_text(encoding="utf-8")
        text = text.replace(
            f"Fake trigger prose for {FAKE_A}.",
            "Fake trigger prose. Mail acme@example.com.",
        )
        self.index_md.write_text(text, encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout,
            "skills/INDEX.md:6: email\n"
            "skill sanitization check: FAIL (1 findings, 0 denylist terms)\n",
        )

    def test_index_finding_outside_the_section_is_not_reported(self) -> None:
        text = self.index_md.read_text(encoding="utf-8")
        text = text.replace("Generic section prose.", "Mail acme@example.com in another section.")
        self.index_md.write_text(text, encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_other_skills_index_section_is_not_reported(self) -> None:
        text = self.index_md.read_text(encoding="utf-8")
        text = text.replace(
            f"Fake trigger prose for {FAKE_B}.",
            "Mail acme@example.com.",
        )
        self.index_md.write_text(text, encoding="utf-8")
        result = run_main("--root", str(self.root), "--skill", FAKE_A)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_heading_inside_a_fenced_block_still_bounds_the_section(self) -> None:
        self.index_md.write_text(
            "# Fixture INDEX\n"
            "\n"
            "## Skill Entries\n"
            "\n"
            f"### {FAKE_A}\n"
            "```markdown\n"
            "### example-heading\n"
            "```\n"
            "Tail prose with acme@example.com.\n"
            "\n"
            f"### {FAKE_B}\n"
            "Fake trigger prose.\n",
            encoding="utf-8",
        )
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_skills_only_skips_the_index(self) -> None:
        text = self.index_md.read_text(encoding="utf-8")
        text = text.replace(
            f"Fake trigger prose for {FAKE_A}.",
            "Mail acme@example.com.",
        )
        self.index_md.write_text(text, encoding="utf-8")
        result = self.skills_only()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_filename_is_checked_and_reports_line_zero(self) -> None:
        (self.root / "skills" / FAKE_A / "acme@example.com.md").write_text(CLEAN_BODY, encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/<redacted>:0: email", result.stdout)
        self.assertNotIn("acme@example.com", result.stdout + result.stderr)

    def test_filename_denylist_term_reports_line_zero(self) -> None:
        (self.root / "skills" / FAKE_A / "fakebot-notes.md").write_text(CLEAN_BODY, encoding="utf-8")
        deny = self.root / "deny.txt"
        deny.write_text("fakebot\n", encoding="utf-8")
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/<redacted>:0: denylist", result.stdout)

    def test_redacted_directory_segment(self) -> None:
        bad_dir = self.root / "skills" / FAKE_A / "acme@example.com"
        bad_dir.mkdir()
        (bad_dir / "guide.md").write_text(CLEAN_BODY, encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/<redacted>/guide.md:0: email", result.stdout)
        self.assertNotIn("acme@example.com", result.stdout + result.stderr)

    def test_content_finding_in_redacted_file(self) -> None:
        (self.root / "skills" / FAKE_A / "acme@example.com.md").write_text(
            "mail zzz@example.com here\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/<redacted>:0: email", result.stdout)
        self.assertIn(f"skills/{FAKE_A}/<redacted>:1: email", result.stdout)
        self.assertNotIn("acme@example.com", result.stdout + result.stderr)
        self.assertNotIn("zzz@example.com", result.stdout + result.stderr)

    def test_unreadable_redacted_file(self) -> None:
        bad = self.root / "skills" / FAKE_A / "acme@example.com.bin"
        bad.write_bytes(b"\xff\xfe\x00")
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"unreadable file: skills/{FAKE_A}/<redacted>", result.stderr)
        self.assertNotIn("acme@example.com", result.stdout + result.stderr)

    def test_cross_segment_hit_redacts_whole_path(self) -> None:
        deny = self.root / "deny.txt"
        deny.write_text("fake/bot\n", encoding="utf-8")
        cross_dir = self.root / "skills" / FAKE_A / "fake" / "bot"
        cross_dir.mkdir(parents=True)
        (cross_dir / "guide.md").write_text(CLEAN_BODY, encoding="utf-8")
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("<redacted>:0: denylist", result.stdout)
        self.assertNotIn("fake/bot", result.stdout + result.stderr)

    def test_clean_path_is_unchanged(self) -> None:
        self.assertEqual(css.redact_path(f"skills/{FAKE_A}/SKILL.md", ()),
                         f"skills/{FAKE_A}/SKILL.md")

    def test_nested_reference_files_are_scanned(self) -> None:
        refs = self.root / "skills" / FAKE_A / "references"
        refs.mkdir()
        (refs / "guide.md").write_text("ticket ACME-123\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/references/guide.md:1: issue-id", result.stdout)

    # --- JSON escape decoding ----------------------------------------------

    def test_json_newline_escape_cannot_hide_a_denylist_term(self) -> None:
        (self.root / "skills" / FAKE_A / "data.json").write_text(
            '{"note": "first line\\nacme_secret_person second line"}\n', encoding="utf-8"
        )
        deny = self.root / "deny.txt"
        deny.write_text("acme_secret_person\n", encoding="utf-8")
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/data.json:1: denylist", result.stdout)

    def test_json_unicode_escape_cannot_hide_a_denylist_term(self) -> None:
        escaped = "".join(f"\\u{ord(ch):04x}" for ch in "fakebot")
        (self.root / "skills" / FAKE_A / "data.json").write_text(
            '{"note": "' + escaped + '"}\n', encoding="utf-8"
        )
        deny = self.root / "deny.txt"
        deny.write_text("fakebot\n", encoding="utf-8")
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/data.json:1: denylist", result.stdout)

    def test_invalid_json_still_scans_raw_lines(self) -> None:
        (self.root / "skills" / FAKE_A / "broken.json").write_text(
            "{not json: acme@example.com\n", encoding="utf-8"
        )
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/broken.json:1: email", result.stdout)

    def test_clean_json_passes(self) -> None:
        (self.root / "skills" / FAKE_A / "data.json").write_text(CLEAN_JSON, encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # --- denylist CLI and env wiring ----------------------------------------

    def test_default_denylist_file_is_loaded_and_counted(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("fakebot\nacme_secret_person\n", encoding="utf-8")
        self.skill_md.write_text("ask fakebot now\n", encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(
            result.stdout,
            f"skills/{FAKE_A}/SKILL.md:1: denylist\n"
            "skill sanitization check: FAIL (1 findings, 2 denylist terms)\n",
        )

    def test_no_denylist_flag_ignores_the_default_file(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("fakebot\n", encoding="utf-8")
        self.skill_md.write_text("ask fakebot now\n", encoding="utf-8")
        result = self.check("--no-denylist")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill sanitization check: OK (2 skills, 0 denylist terms)\n")

    def test_env_denylist_terms_are_applied(self) -> None:
        with mock.patch.dict(os.environ, {"SKILL_SANITIZE_DENYLIST": "fakebot,acme_secret_person"}):
            self.skill_md.write_text("ask acme_secret_person now\n", encoding="utf-8")
            result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAIL (1 findings, 2 denylist terms)", result.stdout)

    def test_env_denylist_file_is_applied(self) -> None:
        env_file = self.root / "env-deny.txt"
        env_file.write_text("fakebot\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"SKILL_SANITIZE_DENYLIST_FILE": str(env_file)}):
            self.skill_md.write_text("ask fakebot now\n", encoding="utf-8")
            result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAIL (1 findings, 1 denylist terms)", result.stdout)

    def test_empty_env_denylist_file_var_is_unset(self) -> None:
        with mock.patch.dict(os.environ, {"SKILL_SANITIZE_DENYLIST_FILE": ""}):
            result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_env_denylist_file_exits_two(self) -> None:
        with mock.patch.dict(os.environ, {"SKILL_SANITIZE_DENYLIST_FILE": str(self.root / "absent.txt")}):
            result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("denylist file not found", result.stderr)

    def test_missing_explicit_denylist_file_exits_two(self) -> None:
        result = self.check("--denylist", str(self.root / "absent.txt"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("denylist file not found", result.stderr)

    def test_exact_denylist_term_case_sensitivity_end_to_end(self) -> None:
        deny = self.root / "deny.txt"
        deny.write_text("exact:FakeBot\n", encoding="utf-8")
        self.skill_md.write_text("the FakeBot role\n", encoding="utf-8")
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.skill_md.write_text("the fakebot role\n", encoding="utf-8")
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # --- exit-2 input errors -------------------------------------------------

    def test_missing_skill_dir_exits_two(self) -> None:
        shutil.rmtree(self.root / "skills" / FAKE_A)
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"skill directory not found: skills/{FAKE_A}", result.stderr)

    def test_missing_grok_dir_exits_two(self) -> None:
        shutil.rmtree(self.root / ".grok" / "skills" / FAKE_A)
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"skill directory not found: .grok/skills/{FAKE_A}", result.stderr)

    def test_missing_index_exits_two(self) -> None:
        self.index_md.unlink()
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("INDEX.md not found: skills/INDEX.md", result.stderr)

    def test_missing_index_section_exits_two(self) -> None:
        text = self.index_md.read_text(encoding="utf-8").replace(f"### {FAKE_A}\n", "")
        self.index_md.write_text(text, encoding="utf-8")
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"INDEX.md section not found: ### {FAKE_A}", result.stderr)

    def test_unreadable_skill_file_exits_two(self) -> None:
        bad = self.root / "skills" / FAKE_A / "blob.bin"
        bad.write_bytes(b"\xff\xfe\x00")
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"unreadable file: skills/{FAKE_A}/blob.bin", result.stderr)

    def test_unreadable_grok_file_exits_two(self) -> None:
        bad = self.root / ".grok" / "skills" / FAKE_A / "blob.bin"
        bad.write_bytes(b"\xff\xfe\x00")
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"unreadable file: .grok/skills/{FAKE_A}/blob.bin", result.stderr)

    def test_unreadable_index_exits_two(self) -> None:
        self.index_md.write_bytes(b"\xff\xfe\x00")
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("unreadable file: skills/INDEX.md", result.stderr)

    def test_unreadable_denylist_file_exits_two(self) -> None:
        deny = self.root / "deny.txt"
        deny.write_bytes(b"\xff\xfe\x00")
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("unreadable denylist file:", result.stderr)

    # --- agent-bootstrap exemption -------------------------------------------

    def test_agent_bootstrap_skips_grok_and_index(self) -> None:
        make_fixture_repo(self.root, skills=("agent-bootstrap",), grok=False, index=False)
        result = run_main("--root", str(self.root), "--skill", "agent-bootstrap")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill sanitization check: OK (1 skills, 0 denylist terms)\n")

    # --- output redaction ------------------------------------------------------

    def test_secret_terms_never_appear_in_output(self) -> None:
        deny = self.root / "deny.txt"
        deny.write_text("acme_secret_person\nexact:FakeBot\n", encoding="utf-8")
        self.skill_md.write_text(
            "ask acme_secret_person or FakeBot\nmail zzz@example.com\n"
            "ticket ZZZ-987 uuid 12345678-1234-1234-1234-123456789abc\n",
            encoding="utf-8",
        )
        result = self.check("--denylist", str(deny))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        combined = result.stdout + result.stderr
        for secret in (
            "acme_secret_person", "FakeBot", "zzz@example.com", "ZZZ-987",
            "12345678-1234-1234-1234-123456789abc",
        ):
            self.assertNotIn(secret, combined)
        self.assertIn("denylist", result.stdout)

    def test_error_output_does_not_echo_denylist_terms(self) -> None:
        env_file = self.root / "env-deny.txt"
        env_file.write_text("acme_secret_person\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"SKILL_SANITIZE_DENYLIST_FILE": str(env_file)}):
            result = self.check("--denylist", str(self.root / "absent.txt"))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("acme_secret_person", result.stdout + result.stderr)


class RequireDenylistCliTests(unittest.TestCase):
    """--require-denylist end to end on a synthetic root; env starts absent."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        make_fixture_repo(self.root, skills=(FAKE_A,), grok=False, index=False)
        self.skill_md = self.root / "skills" / FAKE_A / "SKILL.md"
        patcher = mock.patch.dict(os.environ, {}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self, env: dict | None = None, *extra: str) -> subprocess.CompletedProcess:
        env_patch = {"SKILL_SANITIZE_DENYLIST_FILE": ""}
        env_patch.update(env or {})
        with mock.patch.dict(os.environ, env_patch):
            return run_main("--root", str(self.root), "--skill", FAKE_A,
                            "--skills-only", *extra)

    def test_missing_env_warns_and_clean_scan_exits_zero(self) -> None:
        result = self.check(None, "--require-denylist")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning: SKILL_SANITIZE_DENYLIST is not set", result.stderr)
        self.assertIn("only the structural pattern scan runs", result.stderr)
        self.assertIn("OK (1 skills, 0 denylist terms)", result.stdout)

    def test_missing_env_still_runs_structural_scan(self) -> None:
        self.skill_md.write_text("clean\nmail acme@example.com here\n", encoding="utf-8")
        result = self.check(None, "--require-denylist")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("warning: SKILL_SANITIZE_DENYLIST is not set", result.stderr)
        self.assertIn(f"skills/{FAKE_A}/SKILL.md:2: email", result.stdout)

    def test_set_but_empty_env_exits_two(self) -> None:
        for value in ("", "   ", ", ,", "# comment only"):
            with self.subTest(value=value):
                result = self.check({"SKILL_SANITIZE_DENYLIST": value}, "--require-denylist")
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("no denylist terms loaded", result.stderr)
                self.assertNotIn("warning:", result.stderr)

    def test_set_with_terms_flags_term_and_reports_count(self) -> None:
        self.skill_md.write_text("ask fakebot now\n", encoding="utf-8")
        result = self.check({"SKILL_SANITIZE_DENYLIST": "fakebot"}, "--require-denylist")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(f"skills/{FAKE_A}/SKILL.md:1: denylist", result.stdout)
        self.assertIn("FAIL (1 findings, 1 denylist terms)", result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertNotIn("fakebot", result.stdout + result.stderr)

    def test_missing_env_with_default_file_terms_has_no_warning(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("fakebot\n", encoding="utf-8")
        self.skill_md.write_text("ask fakebot now\n", encoding="utf-8")
        result = self.check(None, "--require-denylist")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("FAIL (1 findings, 1 denylist terms)", result.stdout)

    def test_missing_env_with_empty_default_file_exits_two(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("# note only\n", encoding="utf-8")
        result = self.check(None, "--require-denylist")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("no denylist terms loaded", result.stderr)

    def test_empty_env_with_default_file_terms_exits_two(self) -> None:
        (self.root / css.DEFAULT_DENYLIST_NAME).write_text("fakebot\n", encoding="utf-8")
        result = self.check({"SKILL_SANITIZE_DENYLIST": ""}, "--require-denylist")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("no denylist terms loaded", result.stderr)
        self.assertNotIn("warning:", result.stderr)

    def test_without_require_denylist_missing_env_has_no_warning(self) -> None:
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")


class AgentsMdScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        make_fixture_repo(self.root, skills=(FAKE_A,))
        (self.root / "AGENTS.md").write_text(CLEAN_BODY, encoding="utf-8")
        for name in ("SKILL_SANITIZE_DENYLIST", "SKILL_SANITIZE_DENYLIST_FILE"):
            patcher = mock.patch.dict(os.environ, {name: ""})
            patcher.start()
            self.addCleanup(patcher.stop)
        skills_patcher = mock.patch.object(css, "SYNCED_SKILLS", (FAKE_A,))
        skills_patcher.start()
        self.addCleanup(skills_patcher.stop)

    def run_default(self) -> subprocess.CompletedProcess:
        return run_main("--root", str(self.root), "--no-denylist")

    def test_default_run_scans_agents_md(self) -> None:
        (self.root / "AGENTS.md").write_text(
            "clean\nmail acme@example.com here\n", encoding="utf-8")
        result = self.run_default()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("AGENTS.md:2: email", result.stdout)

    def test_default_run_missing_agents_md_exits_two(self) -> None:
        (self.root / "AGENTS.md").unlink()
        result = self.run_default()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("AGENTS.md not found", result.stderr)

    def test_skill_flag_skips_agents_md(self) -> None:
        (self.root / "AGENTS.md").unlink()
        result = run_main("--root", str(self.root), "--no-denylist", "--skill", FAKE_A)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_skills_only_skips_agents_md(self) -> None:
        (self.root / "AGENTS.md").unlink()
        result = run_main("--root", str(self.root), "--no-denylist", "--skills-only")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_checkout_passes_structural_scan(self) -> None:
        # The real checkout needs the real SYNCED_SKILLS; setUp patches the
        # list to the fake fixture skills, so undo that patch for this run.
        with mock.patch.object(css, "SYNCED_SKILLS", EXPECTED_SYNCED_SKILLS), \
                mock.patch.dict(os.environ,
                                {"SKILL_SANITIZE_DENYLIST": "", "SKILL_SANITIZE_DENYLIST_FILE": ""}):
            result = run_main("--root", str(REPO_ROOT), "--no-denylist")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class CiWorkflowTests(unittest.TestCase):
    def step_block(self) -> str:
        text = (REPO_ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
        start = text.index("- name: Skill sanitization check")
        # Skip past this step's own name line; splitting on "- name:" from
        # its start would cut at the step's own marker and yield "".
        return text[text.index("\n", start) + 1:].split("- name:", 1)[0]

    def test_ci_sanitization_step_requires_denylist(self) -> None:
        block = self.step_block()
        self.assertIn("run: |", block)
        self.assertIn("python3 scripts/check_skill_sanitization.py --require-denylist", block)
        self.assertNotIn("continue-on-error", block)

    def test_ci_sanitization_step_unsets_empty_secret(self) -> None:
        block = self.step_block()
        self.assertIn('if [ -z "$SKILL_SANITIZE_DENYLIST" ]; then', block)
        self.assertIn("unset SKILL_SANITIZE_DENYLIST", block)
        self.assertIn("fi", block)
        self.assertIn("SKILL_SANITIZE_DENYLIST: ${{ secrets.SKILL_SANITIZE_DENYLIST }}", block)

    def test_step_shell_logic_unsets_empty_and_keeps_nonempty(self) -> None:
        block = self.step_block()
        lines = block.splitlines()
        run_at = next(idx for idx, line in enumerate(lines) if line.strip() == "run: |")
        indent = len(lines[run_at]) - len(lines[run_at].lstrip()) + 2
        body = [line[indent:] for line in lines[run_at + 1:] if line.strip()]
        marker = "python3 scripts/check_skill_sanitization.py --require-denylist"
        script = "\n".join(line for line in body if line != marker)
        probe = script + '\nif [ -z "${SKILL_SANITIZE_DENYLIST+x}" ]; then echo absent; else echo set; fi\n'
        for value, expected in (("", "absent"), ("   ", "set"), ("fakebot", "set")):
            with self.subTest(value=value):
                result = subprocess.run(
                    ["bash", "-c", probe],
                    env={**os.environ, "SKILL_SANITIZE_DENYLIST": value},
                    capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)


class ParseArgsTests(unittest.TestCase):
    def test_defaults_point_at_this_checkout(self) -> None:
        args = css.parse_args([])
        self.assertEqual(args.root, Path(css.__file__).parent.parent)
        self.assertEqual(args.skill, [])
        self.assertFalse(args.skills_only)
        self.assertIsNone(args.denylist)
        self.assertFalse(args.no_denylist)
        self.assertFalse(args.require_denylist)

    def test_skill_flag_is_repeatable(self) -> None:
        args = css.parse_args(["--skill", FAKE_A, "--skill", FAKE_B])
        self.assertEqual(args.skill, [FAKE_A, FAKE_B])

    def test_root_and_flags_are_parsed(self) -> None:
        args = css.parse_args(
            ["--root", "/tmp/fake-root", "--skills-only", "--denylist", "/tmp/deny.txt", "--no-denylist"]
        )
        self.assertEqual(args.root, Path("/tmp/fake-root"))
        self.assertTrue(args.skills_only)
        self.assertEqual(args.denylist, Path("/tmp/deny.txt"))
        self.assertTrue(args.no_denylist)

    def test_unknown_flag_exits_two(self) -> None:
        result = run_main("--bogus")
        self.assertEqual(result.returncode, 2)


class MainGuardTests(unittest.TestCase):
    def test_dunder_main_guard_exits_zero_on_a_clean_fixture(self) -> None:
        import runpy

        clean_env = {"SKILL_SANITIZE_DENYLIST": "", "SKILL_SANITIZE_DENYLIST_FILE": ""}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture_repo(root, skills=(FAKE_A,))
            argv = [str(SCRIPT), "--root", str(root), "--skill", FAKE_A]
            out = io.StringIO()
            with mock.patch.dict(os.environ, clean_env), \
                    mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                with self.assertRaises(SystemExit) as caught:
                    runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("skill sanitization check: OK", out.getvalue())


class SubprocessSmokeTests(unittest.TestCase):
    def test_cli_runs_from_a_fixture_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture_repo(root, skills=(FAKE_A,))
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(root), "--skill", FAKE_A],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=120,
                env={**os.environ, "SKILL_SANITIZE_DENYLIST": "", "SKILL_SANITIZE_DENYLIST_FILE": ""},
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "skill sanitization check: OK (1 skills, 0 denylist terms)\n")


if __name__ == "__main__":
    unittest.main()
