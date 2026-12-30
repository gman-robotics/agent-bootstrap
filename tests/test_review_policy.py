"""Tests for scripts/review_policy.py (GMA-552)."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# Put this checkout first so `scripts` (a namespace package) resolves here, not
# to another checkout on PYTHONPATH. The mutator relies on this. Same pattern
# as tests/test_show_me_skill.py.
REPO_ROOT = Path(__file__).parent.parent
if sys.path[:1] != [str(REPO_ROOT)]:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import review_policy as rp  # noqa: E402
from scripts.advisory_pr_body_format import check_body  # noqa: E402

POLICY = rp.load_policy()
MODEL = "grok-4.7 high"
DEX_PR63_R1_VERDICT = (
    "Verdict: revise @de56a06fddb0cf85f065a2bde42cff2fa06bdf8b (round 1/2, grok-4.7 high)"
)


def _v(sha: str, round_no: int, decision: str = "REVISE", cap: int = 2) -> rp.Verdict:
    return rp.Verdict(decision, sha, round_no, cap, MODEL)


def _run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = rp.main(list(argv))
    return code, out.getvalue().strip(), err.getvalue().strip()


def _run_raw(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = rp.main(list(argv))
    return code, out.getvalue(), err.getvalue()


GOOD_LINE = f"Verdict: REVISE @aaaaaaa (round 1/2, {MODEL})"
APPROVE_GOOD_LINE = f"Verdict: APPROVE @abcdef1 (round 1/2, {MODEL})"
PHRASE_COS = "APPROVE — CoS may merge"
PHRASE_HOLD = "APPROVE — hold for Tom stamp"
PHRASE_GATE = "APPROVE — CoS gate only; apply still blocked"


def _indep_lines(model: str = "qwen4-max", impl: str = "impl-1", review: str = "rev-1") -> str:
    return (
        f"Implementer-Model: {model}\n"
        f"Implementer-Session: {impl}\n"
        f"Review-Session: {review}\n"
    )


def _comment(body: str, login: str | None = "ThomasGinter", created_at: str | None = None) -> dict:
    comment: dict = {"body": body}
    if login is not None:
        comment["author"] = {"login": login}
    if created_at is not None:
        comment["createdAt"] = created_at
    return comment


def _counted(sha: str, round_no: int, cap: int = 2, decision: str = "REVISE", *,
             login: str = "ThomasGinter", review_session: str | None = None,
             implementer_model: str = "qwen4-max",
             implementer_session: str | None = None) -> dict:
    """A verdict comment that counts: known author, three lines, unique review session."""
    review = review_session if review_session is not None else f"rev-{sha}-{round_no}"
    impl = implementer_session if implementer_session is not None else f"impl-{sha}-{round_no}"
    body = (
        f"Verdict: {decision} @{sha} (round {round_no}/{cap}, {MODEL})\n"
        + _indep_lines(implementer_model, impl, review)
    )
    return _comment(body, login=login)


def _check_cli(comments: list[dict], *, head: str = "bbbbbbb", tier: str = "T1",
               prior_comments: list[dict] | None = None, policy: dict | None = None,
               extra: tuple[str, ...] = ()) -> tuple[int, str, str]:
    current = {
        "headRefOid": head,
        "body": "Linear: https://linear.app/example-org/issue/GMA-1\n",
        "labels": [],
        "comments": comments,
    }
    with tempfile.TemporaryDirectory() as tmp:
        cur, prior = Path(tmp) / "cur.json", Path(tmp) / "prior.json"
        cur.write_text(json.dumps(current))
        prior.write_text(json.dumps({"comments": prior_comments or []}))
        argv = ["check-round", "--tier", tier, "--pr-json", str(cur),
                "--prior-pr-json", str(prior), *extra]
        if policy is not None:
            pol = Path(tmp) / "policy.json"
            pol.write_text(json.dumps(policy))
            argv = ["--policy", str(pol), *argv]
        return _run(*argv)


class PolicyFileTests(unittest.TestCase):
    def test_every_action_has_one_known_approver(self) -> None:
        approvers = set(POLICY["approvers"])
        self.assertEqual(approvers, {"self", "morgan", "tom"})
        for action, who in POLICY["actions"].items():
            self.assertIn(who, approvers, action)
        self.assertIn(POLICY["default_approver"], approvers)
        self.assertIn(POLICY["review"]["cap_plus_one_approver"], approvers)

    def test_v1_actions_are_listed(self) -> None:
        expected = {
            "self": {"clone-in-dev", "worktree-in-dev", "toolchain-in-dev", "rm-container",
                     "merge-greenfield-poc-no-ci", "post-approve-restamp"},
            "morgan": {"merge-approved-pr", "system-install-pinned", "review-cap-plus-one",
                       "merge-docs-only-final-revise-no-must-fix", "clear-defaults"},
            "tom": {"prod-migration", "aws", "outside-send", "budget", "strategy"},
        }
        got: dict[str, set[str]] = {}
        for action, who in POLICY["actions"].items():
            got.setdefault(who, set()).add(action)
        self.assertEqual(got, expected)


class CapTests(unittest.TestCase):
    def test_caps_per_tier(self) -> None:
        self.assertEqual([rp.cap_for(POLICY, t) for t in ("T0", "T1", "T2", "T3")], [2, 2, 2, 4])

    def test_small_label_lowers_a_large_tier(self) -> None:
        self.assertEqual(rp.cap_for(POLICY, "T3", ["small"]), 2)
        self.assertEqual(rp.cap_for(POLICY, "T3", ["docs"]), 4)

    def test_is_small(self) -> None:
        self.assertTrue(rp.is_small(POLICY, "T0"))
        self.assertTrue(rp.is_small(POLICY, "T2", ["small"]))
        self.assertFalse(rp.is_small(POLICY, "T1"))

    def test_unknown_tier_raises(self) -> None:
        with self.assertRaises(ValueError):
            rp.cap_for(POLICY, "T9")


class VerdictTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        text = rp.format_verdict("APPROVE", "cd704544", 1, 2, MODEL)
        self.assertEqual(
            text,
            "Verdict: APPROVE @cd704544 (round 1/2, grok-4.7 high)\n\nAPPROVE — CoS may merge",
        )
        self.assertEqual(rp.parse_verdict(text + "\n\nbody"), rp.Verdict("APPROVE", "cd704544", 1, 2, MODEL))

    def test_dex_lowercase_decision_normalizes_to_upper(self) -> None:
        parsed = rp.parse_verdict(DEX_PR63_R1_VERDICT)
        self.assertEqual(
            parsed,
            rp.Verdict("REVISE", "de56a06fddb0cf85f065a2bde42cff2fa06bdf8b", 1, 2, MODEL),
        )
        warnings = rp.verdict_warnings_from_comments([{"body": DEX_PR63_R1_VERDICT}], POLICY)
        self.assertEqual(len(warnings), 1)
        self.assertIn("(no_author)", warnings[0])

    def test_bad_lines_do_not_parse(self) -> None:
        for bad in ("", "Verdict: APPROVE (round 1/2, grok-4.7 high)",
                    "Verdict: LGTM @abcdef1 (round 1/2, grok-4.7 high)",
                    "Verdict: APPROVE @abc (round 1/2, grok-4.7 high)",
                    "Verdict: APPROVE @abcdef1 round 1/2"):
            self.assertIsNone(rp.parse_verdict(bad), bad)

    def test_format_rejects_unknown_decision(self) -> None:
        with self.assertRaises(ValueError):
            rp.format_verdict("LGTM", "abcdef1", 1, 2, MODEL)

    def test_optional_suffix_inside_parens_before_model(self) -> None:
        line = (
            "Verdict: REVISE @abcdef1 (round 3/2 cap+1 final, grok-4.7 high)"
        )
        self.assertEqual(
            rp.parse_verdict(line),
            rp.Verdict("REVISE", "abcdef1", 3, 2, MODEL),
        )
        self.assertEqual(rp.lint_verdict(POLICY, line), [])

    def test_lint(self) -> None:
        self.assertEqual(rp.lint_verdict(POLICY, "Verdict: REVISE @abcdef1 (round 3/2, grok-4.7 high)"), [])
        self.assertEqual(rp.lint_verdict(POLICY, "Verdict: REVISE @abcdef1 (round 4/2, grok-4.7 high)"),
                         ["round 4 is outside 1..3"])
        self.assertEqual(len(rp.lint_verdict(POLICY, "Verdict: REVISE @abcdef1 (round 0/2, grok-4.7 high)")), 1)
        self.assertEqual(len(rp.lint_verdict(POLICY, "Verdict: REVISE @abcdef1 (round 1/3, grok-4.7 high)")), 1)
        self.assertEqual(len(rp.lint_verdict(POLICY, "nope")), 1)

    def test_lint_accepts_other_model(self) -> None:
        self.assertEqual(
            rp.lint_verdict(POLICY, "Verdict: REVISE @abcdef1 (round 1/2, other)"), [])

    def test_lint_rejects_banned_and_blank_models(self) -> None:
        for token in ("n/a", "none", "unknown", "direct", "N/A", " ",
                      "direct high", "n/a high", "openrouter/n/a"):
            with self.subTest(token=token):
                line = f"Verdict: REVISE @abcdef1 (round 1/2, {token})"
                self.assertEqual(rp.lint_verdict(POLICY, line),
                                 [f"model {token!r} is not a named model"])
        self.assertEqual(rp.lint_verdict(POLICY, "Verdict: REVISE @abcdef1 (round 1/2, high)"), [])


class NextRoundTests(unittest.TestCase):
    def test_repeat_verdicts_on_one_sha_count_once(self) -> None:
        history = [_v("1111111", 1), _v("1111111abc", 1)]
        self.assertEqual(rp.next_round(POLICY, history, "2222222", "T1"), ("ok", 2))

    def test_first_round_ok(self) -> None:
        self.assertEqual(rp.next_round(POLICY, [], "aaaaaaa", "T1"), ("ok", 1))

    def test_unchanged_sha_blocks_even_with_short_sha(self) -> None:
        history = [_v("abcdef1", 1)]
        self.assertEqual(rp.next_round(POLICY, history, "abcdef1234", "T1"), ("unchanged_sha", 2))

    def test_second_round_ok_then_cap_plus_one(self) -> None:
        self.assertEqual(rp.next_round(POLICY, [_v("1111111", 1)], "2222222", "T1"), ("ok", 2))
        history = [_v("1111111", 1), _v("2222222", 2)]
        self.assertEqual(rp.next_round(POLICY, history, "3333333", "T1"), ("cap_plus_one_needs_morgan", 3))

    def test_cap_plus_one_once_per_ticket_any_tier(self) -> None:
        history = [_v("1111111", 1), _v("2222222", 2)]
        self.assertEqual(rp.next_round(POLICY, history, "3333333", "T0"), ("cap_plus_one_needs_morgan", 3))
        self.assertEqual(rp.next_round(POLICY, history, "3333333", "T1"),
                         ("cap_plus_one_needs_morgan", 3))
        history.append(_v("3333333", 3))
        self.assertEqual(
            rp.next_round(POLICY, history, "4444444", "T0"),
            ("cap_exception_refused_replan", 4),
        )

    def test_second_cap_exception_refused_replan(self) -> None:
        history = [_v("1111111", 1), _v("2222222", 2), _v("3333333", 3)]
        self.assertEqual(
            rp.next_round(POLICY, history, "4444444", "T1"),
            ("cap_exception_refused_replan", 4),
        )

    def test_t3_base_cap_then_one_ticket_exception(self) -> None:
        history = [_v(f"{i}" * 7, i, cap=4) for i in range(1, 4)]
        self.assertEqual(rp.next_round(POLICY, history, "9999999", "T3"), ("ok", 4))
        history.append(_v("4444444", 4, cap=4))
        self.assertEqual(
            rp.next_round(POLICY, history, "9999999", "T3"),
            ("cap_plus_one_needs_morgan", 5),
        )


class ApproverTests(unittest.TestCase):
    def test_known_and_unknown_actions(self) -> None:
        self.assertEqual(rp.approver_for(POLICY, "rm-container"), "self")
        self.assertEqual(rp.approver_for(POLICY, "system-install-pinned"), "morgan")
        self.assertEqual(rp.approver_for(POLICY, "aws"), "tom")
        self.assertEqual(rp.approver_for(POLICY, "outside-send"), "tom")
        self.assertEqual(rp.approver_for(POLICY, "something-new"), "tom")
        self.assertEqual(rp.approver_for(POLICY, "review-cap-plus-one"), "morgan")
        self.assertEqual(rp.approver_for(POLICY, "review-cap-plus-one-small"), "morgan")

    def test_merge_approver(self) -> None:
        m = rp.merge_approver
        self.assertEqual(m(POLICY, "APPROVE", 0, False, True, False), "self")
        self.assertEqual(m(POLICY, "APPROVE", 0, False, False, False), "morgan")
        self.assertEqual(m(POLICY, "APPROVE", 1, False, False, True), "blocked")
        self.assertEqual(m(POLICY, "REVISE", 0, True, False, True), "morgan")
        self.assertEqual(m(POLICY, "REVISE", 0, True, False, False), "blocked")
        self.assertEqual(m(POLICY, "REVISE", 1, True, False, True), "blocked")
        self.assertEqual(m(POLICY, "REVISE", 0, False, False, True), "blocked")
        self.assertEqual(m(POLICY, "REVISE", 0, False, True, True), "blocked")

    def test_merge_approver_reads_the_json(self) -> None:
        policy = json.loads(json.dumps(POLICY))
        del policy["actions"]["merge-approved-pr"]
        self.assertEqual(rp.merge_approver(policy, "APPROVE", 0, False, False, False), "tom")


class CliTests(unittest.TestCase):
    def test_cap_and_approver(self) -> None:
        self.assertEqual(_run("cap", "--tier", "T3"), (0, "4", ""))
        self.assertEqual(_run("cap", "--tier", "T3", "--label", "small"), (0, "2", ""))
        self.assertEqual(_run("approver", "clear-defaults"), (0, "morgan", ""))
        code, _, err = _run("cap", "--tier", "T7")
        self.assertEqual(code, 2)
        self.assertIn("unknown tier", err)

    def test_format_and_lint(self) -> None:
        code, out, _ = _run("format-verdict", "APPROVE", "abcdef1", "1", "--tier", "T3")
        self.assertEqual(
            (code, out),
            (0, f"Verdict: APPROVE @abcdef1 (round 1/4, grok-4.7 high)\n\n{PHRASE_COS}"),
        )
        code, _, err = _run("lint-verdict", out)
        self.assertEqual(code, 1)
        self.assertIn("missing_independence_field", err)
        code, _, err = _run("lint-verdict", "bad")
        self.assertEqual(code, 1)
        self.assertIn("first line", err)

    def test_check_round_reads_saved_pr_json(self) -> None:
        linear = "Linear: https://linear.app/gman/issue/GMA-550\n"
        empty_prior = {"comments": []}
        data = {
            "headRefOid": "bbbbbbbbbb",
            "body": linear,
            "labels": [{"name": "small"}],
            "comments": [
                {"body": "unrelated"},
                _counted("aaaaaaa", 1),
                _counted("ccccccc", 2),
            ],
        }

        def chk(*tier_morgan: str) -> tuple[int, str]:
            with tempfile.TemporaryDirectory() as tmp:
                cur, prior = Path(tmp) / "pr.json", Path(tmp) / "prior.json"
                cur.write_text(json.dumps(data))
                prior.write_text(json.dumps(empty_prior))
                return _run("check-round", *tier_morgan, "--pr-json", str(cur),
                            "--prior-pr-json", str(prior))[:2]

        self.assertEqual(chk("--tier", "T2"), (3, "cap_plus_one_needs_morgan round=3 cap=2"))
        self.assertEqual(chk("--tier", "T2", "--morgan-ok"), (0, "ok round=3 cap=2"))
        self.assertEqual(chk("--tier", "T1", "--morgan-ok"), (0, "ok round=3 cap=2"))
        data["comments"] = data["comments"][:2]
        self.assertEqual(chk("--tier", "T1"), (0, "ok round=2 cap=2"))
        data["headRefOid"] = "aaaaaaa"
        self.assertEqual(chk("--tier", "T1"), (3, "unchanged_sha round=2 cap=2"))


class VerdictIndependenceCliTests(unittest.TestCase):
    def test_format_verdict_without_flags_stays_one_line(self) -> None:
        code, out, err = _run("format-verdict", "APPROVE", "abcdef1", "1", "--tier", "T3")
        self.assertEqual(
            (code, out, err),
            (0, f"Verdict: APPROVE @abcdef1 (round 1/4, grok-4.7 high)\n\n{PHRASE_COS}", ""),
        )

    def test_lint_one_line_exits_1(self) -> None:
        _, out, _ = _run("format-verdict", "APPROVE", "abcdef1", "1", "--tier", "T3")
        code, _, err = _run("lint-verdict", out)
        self.assertEqual(code, 1)
        self.assertIn("missing_independence_field", err)

    def test_format_and_lint_round_trip(self) -> None:
        code, out, err = _run(
            "format-verdict", "APPROVE", "6dd1f00", "1", "--tier", "T1",
            "--implementer-model", "qwen4-max",
            "--implementer-session", "bc-d173c600",
            "--review-session", "01a256bc-f493-7111-82eb-2835e7d9e66f",
        )
        expected = (
            "Verdict: APPROVE @6dd1f00 (round 1/2, grok-4.7 high)\n"
            "Implementer-Model: qwen4-max\n"
            "Implementer-Session: bc-d173c600\n"
            "Review-Session: 01a256bc-f493-7111-82eb-2835e7d9e66f\n"
            f"\n{PHRASE_COS}"
        )
        self.assertEqual((code, out, err), (0, expected, ""))
        self.assertEqual(_run("lint-verdict", out), (0, "", ""))

    def test_format_reviewer_model_flag(self) -> None:
        code, out, err = _run(
            "format-verdict", "APPROVE", "6dd1f00", "1", "--tier", "T1",
            "--reviewer-model", "qwen4-max",
            "--implementer-model", "grok-4.7",
            "--implementer-session", "impl-1",
            "--review-session", "rev-1",
        )
        expected = (
            "Verdict: APPROVE @6dd1f00 (round 1/2, qwen4-max)\n"
            "Implementer-Model: grok-4.7\n"
            "Implementer-Session: impl-1\n"
            "Review-Session: rev-1\n"
            f"\n{PHRASE_COS}"
        )
        self.assertEqual((code, out, err), (0, expected, ""))
        self.assertEqual(_run("lint-verdict", out), (0, "", ""))

    def test_format_reviewer_model_prints_prefix_and_effort_as_typed(self) -> None:
        code, out, err = _run(
            "format-verdict", "APPROVE", "6dd1f00", "1", "--tier", "T1",
            "--reviewer-model", "openrouter/qwen4-max high",
            "--implementer-model", "qwen4-max",
            "--implementer-session", "impl-1",
            "--review-session", "rev-1",
        )
        expected = (
            "Verdict: APPROVE @6dd1f00 (round 1/2, openrouter/qwen4-max high)\n"
            "Implementer-Model: qwen4-max\n"
            "Implementer-Session: impl-1\n"
            "Review-Session: rev-1\n"
            f"\n{PHRASE_COS}"
        )
        self.assertEqual((code, out, err), (0, expected, ""))
        code, _, err = _run("lint-verdict", out)
        self.assertEqual(code, 1)
        self.assertIn("same_model", err)

    def test_format_reviewer_model_flag_is_stripped(self) -> None:
        code, out, err = _run(
            "format-verdict", "APPROVE", "6dd1f00", "1", "--tier", "T1",
            "--reviewer-model", "  qwen4-max  ",
        )
        self.assertEqual(
            (code, out, err),
            (0, f"Verdict: APPROVE @6dd1f00 (round 1/2, qwen4-max)\n\n{PHRASE_COS}", ""),
        )

    def test_format_bad_reviewer_model_exits_2(self) -> None:
        cases = (
            ("n/a", "review_policy: reviewer model 'n/a' is not a named model"),
            ("", "review_policy: reviewer model '' is not a named model"),
            ("qwen)", "review_policy: reviewer model must not contain ')'"),
        )
        for value, expected_err in cases:
            with self.subTest(value=value):
                code, out, err = _run(
                    "format-verdict", "APPROVE", "abcdef1", "1", "--tier", "T1",
                    "--reviewer-model", value,
                )
                self.assertEqual((code, out, err), (2, "", expected_err))

    def test_one_line_named_model_misses_fields_only(self) -> None:
        code, _, err = _run(
            "lint-verdict", "Verdict: APPROVE @abcdef1 (round 1/2, qwen4-max)")
        self.assertEqual(code, 1)
        self.assertIn("missing_independence_field: implementer-model", err)
        self.assertNotIn("is not a named model", err)
        self.assertNotIn("grok-4.7", err)

    def test_one_line_banned_model_reports_both(self) -> None:
        code, _, err = _run(
            "lint-verdict", "Verdict: APPROVE @abcdef1 (round 1/2, n/a)")
        self.assertEqual(code, 1)
        self.assertIn("model 'n/a' is not a named model", err)
        self.assertIn("missing_independence_field: implementer-model", err)
        self.assertNotIn("reviewer-model", err)

    def test_format_partial_flags_exit_2(self) -> None:
        code, _, err = _run(
            "format-verdict", "APPROVE", "abcdef1", "1", "--tier", "T1",
            "--implementer-model", "qwen4-max",
        )
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("review_policy:"))

    def test_format_same_model_lints_1(self) -> None:
        code, out, _ = _run(
            "format-verdict", "APPROVE", "abcdef1", "1", "--tier", "T1",
            "--implementer-model", "grok-4.7 high",
            "--implementer-session", "impl-1",
            "--review-session", "rev-1",
        )
        self.assertEqual(code, 0)
        code, _, err = _run("lint-verdict", out)
        self.assertEqual(code, 1)
        self.assertIn("same_model", err)

    def test_lint_nope_stays_first_line(self) -> None:
        code, _, err = _run("lint-verdict", "bad")
        self.assertEqual(code, 1)
        self.assertIn("first line", err)
        self.assertNotIn("missing_independence_field", err)

    def test_lint_independence_exact_texts(self) -> None:
        cases = [
            (GOOD_LINE, ["missing_independence_field: implementer-model"]),
            (GOOD_LINE + "\n" + _indep_lines("grok-4.7 high"), ["same_model: grok-4.7"]),
            (GOOD_LINE + "\n" + _indep_lines("qwen4-max", "sess-1", "sess-1"),
             ["same_session: sess-1"]),
        ]
        for text, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(rp.lint_independence(POLICY, text), expected)


class CloseOutPhraseFormatTests(unittest.TestCase):
    INDEP_FLAGS = (
        "--implementer-model", "qwen4-max",
        "--implementer-session", "bc-d173c600",
        "--review-session", "rev-close-out",
    )

    def _format(self, decision: str, *extra: str) -> tuple[int, str, str]:
        return _run_raw("format-verdict", decision, "abcdef1", "1", "--tier", "T1", *extra)

    def _approve_output(self, *extra: str) -> str:
        code, out, err = self._format("APPROVE", *self.INDEP_FLAGS, *extra)
        self.assertEqual((code, err), (0, ""))
        return out

    def test_approve_default_prints_locked_phrase_as_last_line(self) -> None:
        self.assertEqual(
            self._approve_output(),
            "Verdict: APPROVE @abcdef1 (round 1/2, grok-4.7 high)\n"
            "Implementer-Model: qwen4-max\n"
            "Implementer-Session: bc-d173c600\n"
            "Review-Session: rev-close-out\n"
            f"\n{PHRASE_COS}\n",
        )

    def test_approve_close_out_values_print_exact_phrases(self) -> None:
        cases = (
            ("cos-may-merge", PHRASE_COS),
            ("hold-for-tom", PHRASE_HOLD),
            ("cos-gate-only", PHRASE_GATE),
        )
        for value, phrase in cases:
            with self.subTest(value=value):
                out = self._approve_output("--close-out", value)
                self.assertEqual(out.splitlines()[-1], phrase)
                self.assertTrue(out.endswith("\n\n" + phrase + "\n"))
                self.assertEqual(phrase.encode("utf-8").split(b"APPROVE ")[1][:3], b"\xe2\x80\x94")

    def test_approve_without_independence_flags_prints_blank_line_then_phrase(self) -> None:
        code, out, err = self._format("APPROVE")
        self.assertEqual(
            (code, out, err),
            (0, f"Verdict: APPROVE @abcdef1 (round 1/2, grok-4.7 high)\n\n{PHRASE_COS}\n", ""),
        )

    def test_revise_without_close_out_keeps_todays_output(self) -> None:
        with_flags = (
            "Verdict: REVISE @abcdef1 (round 1/2, grok-4.7 high)\n"
            "Implementer-Model: qwen4-max\n"
            "Implementer-Session: bc-d173c600\n"
            "Review-Session: rev-close-out\n"
        )
        self.assertEqual(
            self._format("REVISE", *self.INDEP_FLAGS), (0, with_flags, ""),
        )
        self.assertEqual(
            self._format("REVISE"),
            (0, "Verdict: REVISE @abcdef1 (round 1/2, grok-4.7 high)\n", ""),
        )

    def test_revise_with_close_out_exits_2_with_exact_error(self) -> None:
        for value in ("cos-may-merge", "hold-for-tom", "cos-gate-only"):
            with self.subTest(value=value):
                self.assertEqual(
                    self._format("REVISE", "--close-out", value),
                    (2, "", "review_policy: --close-out is only valid with APPROVE\n"),
                )

    def test_full_phrase_as_close_out_value_exits_2(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                rp.main([
                    "format-verdict", "APPROVE", "abcdef1", "1", "--tier", "T1",
                    "--close-out", PHRASE_COS,
                ])
        self.assertEqual(ctx.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertTrue(err.getvalue().startswith("usage:"))

    def test_formatted_approve_outputs_pass_lint_verdict(self) -> None:
        outputs = [self._approve_output()] + [
            self._approve_output("--close-out", value)
            for value in ("cos-may-merge", "hold-for-tom", "cos-gate-only")
        ]
        for text in outputs:
            with self.subTest(phrase=text.splitlines()[-1]):
                self.assertEqual(_run("lint-verdict", text), (0, "", ""))
        code, out, err = self._format("APPROVE")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(_run("lint-verdict", out),
                         (1, "", "missing_independence_field: implementer-model"))

    def test_formatted_revise_output_passes_lint_verdict(self) -> None:
        code, out, err = self._format("REVISE", *self.INDEP_FLAGS)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(_run("lint-verdict", out), (0, "", ""))


class CloseOutPhraseLintTests(unittest.TestCase):
    REVISE_TEXT = GOOD_LINE + "\n" + _indep_lines()

    def _approve_text(self, *body_lines: str) -> str:
        return APPROVE_GOOD_LINE + "\n" + _indep_lines() + "\n" + "\n".join(body_lines) + "\n"

    def _lint(self, text: str) -> tuple[int, str, str]:
        return _run("lint-verdict", text)

    def test_approve_without_phrase_is_missing(self) -> None:
        self.assertEqual(
            self._lint(self._approve_text("Review looks good.")),
            (1, "", "missing locked close-out phrase"),
        )

    def test_approve_with_two_identical_phrase_lines_fails(self) -> None:
        self.assertEqual(
            self._lint(self._approve_text(PHRASE_COS, PHRASE_COS)),
            (1, "", "more than one locked close-out phrase"),
        )

    def test_approve_with_two_different_phrase_lines_fails(self) -> None:
        self.assertEqual(
            self._lint(self._approve_text(PHRASE_COS, PHRASE_HOLD)),
            (1, "", "more than one locked close-out phrase"),
        )

    def test_approve_ascii_hyphen_is_not_exact(self) -> None:
        line = "APPROVE - CoS may merge"
        self.assertEqual(
            self._lint(self._approve_text(line)),
            (1, "", f"close-out phrase is not exact: {line}"),
        )

    def test_approve_extra_text_after_phrase_is_not_exact(self) -> None:
        line = f"{PHRASE_COS} (at head abc1234)."
        self.assertEqual(
            self._lint(self._approve_text(line)),
            (1, "", f"close-out phrase is not exact: {line}"),
        )

    def test_approve_phrase_with_surrounding_spaces_passes(self) -> None:
        for line in (f"  {PHRASE_COS}", f"{PHRASE_HOLD}  ", f"  {PHRASE_GATE}  "):
            with self.subTest(line=line):
                self.assertEqual(self._lint(self._approve_text(line)), (0, "", ""))

    def test_revise_with_locked_phrase_fails(self) -> None:
        self.assertEqual(
            self._lint(self.REVISE_TEXT + "\n" + PHRASE_COS + "\n"),
            (1, "", "REVISE verdict must not contain an APPROVE close-out phrase"),
        )

    def test_revise_with_near_miss_line_fails(self) -> None:
        self.assertEqual(
            self._lint(self.REVISE_TEXT + "\nAPPROVE - CoS may merge\n"),
            (1, "", "REVISE verdict must not contain an APPROVE close-out phrase"),
        )

    def test_unparsable_first_line_stays_first_line_error_only(self) -> None:
        self.assertEqual(
            self._lint("bad"),
            (1, "", "first line is not 'Verdict: APPROVE|REVISE @sha (round N/cap, model)'"),
        )

    def test_prose_mention_of_phrase_is_not_a_phrase_line(self) -> None:
        # A line that does not start with APPROVE is neither a phrase line nor
        # a near-miss line, so the APPROVE verdict fails as missing.
        text = self._approve_text(f"The rule says {PHRASE_COS} is the default.")
        self.assertEqual(
            self._lint(text), (1, "", "missing locked close-out phrase"),
        )

    def test_check_round_still_counts_approve_without_phrase(self) -> None:
        code, out, err = _check_cli([_counted("aaaaaaa", 1, decision="APPROVE")])
        self.assertEqual((code, out, err), (0, "ok round=2 cap=2", ""))


class CliArgTests(unittest.TestCase):
    def _exits_2(self, *argv: str) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            rp.main(list(argv))
        self.assertEqual(ctx.exception.code, 2, argv)

    def test_required_arguments(self) -> None:
        self._exits_2()
        self._exits_2("cap")
        self._exits_2("format-verdict", "APPROVE", "abcdef1", "1")
        self._exits_2("check-round", "--pr", "1")
        self._exits_2("check-round", "--tier", "T1")

    def test_check_round_pr_reads_gh(self) -> None:
        from unittest import mock

        data = {
            "headRefOid": "bbbbbbb",
            "labels": [],
            "comments": [],
            "body": "Linear: https://linear.app/gman/issue/GMA-7\n",
        }

        def fake_run(argv, **kwargs):  # type: ignore[no-untyped-def]
            if argv[1] == "pr" and argv[3] == "7":
                return mock.Mock(stdout=json.dumps(data))
            if argv[1] == "search":
                return mock.Mock(stdout=json.dumps([]))
            if argv[1] == "repo":
                return mock.Mock(stdout=json.dumps({"nameWithOwner": "o/r"}))
            raise AssertionError(argv)

        with mock.patch.object(rp.subprocess, "run", side_effect=fake_run):
            self.assertEqual(_run("check-round", "--tier", "T1", "--pr", "7")[:2], (0, "ok round=1 cap=2"))


class ParseTicketIdTests(unittest.TestCase):
    def test_parse_ticket_from_linear_line(self) -> None:
        body = "Tier: T1\nLinear: https://linear.app/gman-personal-projects/issue/GMA-676/foo\n"
        self.assertEqual(rp.parse_ticket_id(body), "GMA-676")

    def test_linear_line_token_without_url(self) -> None:
        body = "Linear: GMA-123\n"
        self.assertEqual(rp.parse_ticket_id(body), "GMA-123")

    def test_skips_non_linear_lines_before_linear(self) -> None:
        body = "Summary: mentions GMA-999\nLinear: GMA-111\n"
        self.assertEqual(rp.parse_ticket_id(body), "GMA-111")

    def test_fallback_single_token_without_linear_line(self) -> None:
        body = "Refs GMA-222 only\n"
        self.assertEqual(rp.parse_ticket_from_body(body), ("GMA-222", None))

    def test_fallback_ambiguous_with_two_tokens(self) -> None:
        body = "Refs GMA-100 and GMA-200\n"
        self.assertEqual(rp.parse_ticket_from_body(body), (None, "ticket_ambiguous"))

    def test_fallback_one_token_not_ambiguous(self) -> None:
        self.assertEqual(rp.parse_ticket_from_body("Refs GMA-676\n"), ("GMA-676", None))

    def test_fallback_zero_tokens_missing(self) -> None:
        self.assertEqual(rp.parse_ticket_from_body("Tier: T1 only\n")[1], "ticket_missing")

    def test_linear_header_without_ticket_token_is_missing(self) -> None:
        self.assertEqual(rp.parse_ticket_from_body("Linear: TBD\n"), (None, "ticket_missing"))

    def test_linear_compact_colon_ticket_parses(self) -> None:
        self.assertEqual(rp.parse_ticket_from_body("Linear:GMA-808\n"), ("GMA-808", None))

    def test_two_linear_lines_different_ids_ambiguous(self) -> None:
        body = "Linear: GMA-1\nLinear: GMA-2\n"
        self.assertEqual(rp.parse_ticket_from_body(body), (None, "ticket_ambiguous"))

    def test_one_linear_line_two_ids_ambiguous(self) -> None:
        body = "Linear: GMA-1 and GMA-2\n"
        self.assertEqual(rp.parse_ticket_from_body(body), (None, "ticket_ambiguous"))

    def test_linear_header_value_split_preserves_suffix(self) -> None:
        self.assertEqual(rp._linear_header_value("Linear: part:sub"), "part:sub")
        self.assertEqual(rp._linear_header_value("Linear: N/A"), "N/A")

    def test_fallback_token_count_boundaries(self) -> None:
        self.assertEqual(rp._fallback_ticket_from_tokens("GMA-1"), ("GMA-1", None))
        self.assertEqual(rp._fallback_ticket_from_tokens("GMA-1 GMA-2"), (None, "ticket_ambiguous"))
        self.assertEqual(rp._fallback_ticket_from_tokens("none"), (None, "ticket_missing"))

    def test_check_round_fail_exit_is_three(self) -> None:
        self.assertEqual(rp.check_round_fail_exit(), 3)
        self.assertEqual(rp.CHECK_ROUND_FAIL_EXIT, 3)

    def test_linear_na_is_missing(self) -> None:
        self.assertEqual(rp.parse_ticket_from_body("Linear: N/A\n"), (None, "ticket_missing"))

    def test_word_boundary_ticket_match(self) -> None:
        self.assertNotEqual(rp.unique_ticket_tokens("GMA-67")[0], "GMA-6")
        self.assertEqual(rp.body_ticket_matches("Linear: GMA-6\n", "GMA-6"), True)
        self.assertFalse(rp.body_ticket_matches("Linear: GMA-67\n", "GMA-6"))

    def test_resolve_ticket_mismatch_when_explicit_differs_from_body(self) -> None:
        body = "Linear: https://linear.app/gman/issue/GMA-111\n"
        self.assertEqual(rp.resolve_ticket_for_check("gma-222", body), (None, "ticket_mismatch"))

    def test_resolve_ticket_explicit_ok_when_body_missing_ticket(self) -> None:
        body = "Tier: T1\nSummary: no linear line\n"
        self.assertEqual(rp.resolve_ticket_for_check("GMA-222", body), ("GMA-222", None))

    def test_explicit_body_ticket_conflict_unit(self) -> None:
        self.assertTrue(
            rp.explicit_body_ticket_conflict("GMA-2", "GMA-1", None),
        )
        self.assertFalse(
            rp.explicit_body_ticket_conflict("GMA-1", "GMA-1", None),
        )
        self.assertFalse(
            rp.explicit_body_ticket_conflict("GMA-1", None, "ticket_missing"),
        )
        self.assertEqual(
            rp.resolve_ticket_for_check("GMA-1", "Refs GMA-1 and GMA-2\n"),
            (None, "ticket_ambiguous"),
        )
        self.assertEqual(
            rp.resolve_ticket_for_check("GMA-9", "Refs GMA-1 and GMA-2\n"),
            (None, "ticket_mismatch"),
        )

    def test_resolve_ticket_invalid_arg(self) -> None:
        self.assertEqual(rp.resolve_ticket_for_check("bad", "")[1], "ticket_invalid")

    def test_parse_ticket_id_missing_returns_none(self) -> None:
        self.assertEqual(rp.parse_ticket_from_body("Tier: T1\nSummary: nothing here\n")[1], "ticket_missing")
        self.assertIsNone(rp.resolve_ticket_id(None, "no ticket"))


class RoundStatusPastCapTests(unittest.TestCase):
    def test_first_extra_round_needs_approver(self) -> None:
        self.assertEqual(
            rp.round_status_past_base_cap(3, 2, False, "morgan"),
            "cap_plus_one_needs_morgan",
        )

    def test_extra_round_refused_when_already_used(self) -> None:
        self.assertEqual(
            rp.round_status_past_base_cap(3, 2, True, "morgan"),
            "cap_exception_refused_replan",
        )

    def test_second_round_after_extra_is_replan_not_cap_reached(self) -> None:
        self.assertEqual(
            rp.round_status_past_base_cap(4, 2, True, "morgan"),
            "cap_exception_refused_replan",
        )

    def test_past_extra_without_used_flag_is_cap_reached(self) -> None:
        self.assertEqual(
            rp.round_status_past_base_cap(4, 2, False, "morgan"),
            "cap_reached",
        )


class ExceptionStickyAcrossTierTests(unittest.TestCase):
    def _three_sha_extra_cap_history(self) -> list[rp.Verdict]:
        return [
            _v("1111111", 1, cap=2),
            _v("2222222", 2, cap=2),
            _v("3333333", 3, cap=2),
        ]

    def test_extra_verdict_sticks_when_tier_raises_cap(self) -> None:
        history = self._three_sha_extra_cap_history()
        self.assertEqual(
            rp.next_round(POLICY, history, "4444444", "T3"),
            ("cap_exception_refused_replan", 4),
        )

    def test_fourth_sha_after_exception_not_cap_plus_one(self) -> None:
        history = self._three_sha_extra_cap_history()
        status, _round = rp.next_round(POLICY, history, "5555555", "T3")
        self.assertEqual(status, "cap_exception_refused_replan")
        self.assertNotEqual(status, "cap_plus_one_needs_morgan")

    def test_morgan_ok_cannot_lift_exception_refused(self) -> None:
        history = self._three_sha_extra_cap_history()
        status = rp.next_round(POLICY, history, "4444444", "T3")[0]
        self.assertEqual(rp.apply_morgan_ok(status, True, POLICY), status)

    def test_verdict_round_above_recorded_cap_sticks_on_new_sha(self) -> None:
        history = [_v("aaaaaaa", 1, cap=4), _v("aaaaaaa", 5, cap=4)]
        self.assertEqual(
            rp.next_round(POLICY, history, "bbbbbbb", "T3"),
            ("cap_exception_refused_replan", 2),
        )


class NextRoundBoundaryTests(unittest.TestCase):
    def test_exception_used_via_verdict_round_not_sha_count(self) -> None:
        history = [_v("1111111", 1), _v("2222222", 2), _v("3333333", 3)]
        self.assertTrue(rp.ticket_exception_used(history))

    def test_after_exception_every_later_round_refused(self) -> None:
        history = [
            _v("1111111", 1), _v("2222222", 2), _v("3333333", 3), _v("4444444", 4),
        ]
        self.assertEqual(
            rp.next_round(POLICY, history, "5555555", "T1"),
            ("cap_exception_refused_replan", 5),
        )


class TicketHistoryTests(unittest.TestCase):

    def test_unknown_author_is_ignored(self) -> None:
        comment = _counted("aaaaaaa", 1, login="stranger")
        code, out, err = _check_cli([comment])
        self.assertEqual((code, out), (0, "ok round=1 cap=2"))
        self.assertIn("warning: verdict ignored (author): stranger:", err)

    def test_known_reviewer_counts(self) -> None:
        # The cursor verdict makes this test red on the pre-filter code: today
        # it counts too, so the round rises to 3 instead of 2.
        good = _counted("aaaaaaa", 1)
        bugbot = _counted("ccccccc", 2, login="cursor")
        code, out, err = _check_cli([good, bugbot])
        self.assertEqual((code, out), (0, "ok round=2 cap=2"))
        self.assertIn("warning: verdict ignored (author): cursor:", err)

    def _history(self, comments: list[dict]) -> list[rp.Verdict]:
        return rp.ticket_verdict_history({"comments": comments}, [], POLICY)

    def _assert_ignored(self, comment: dict, reason: str, detail: str = "") -> None:
        verdicts, warnings = rp.select_ticket_verdicts([comment], POLICY)
        self.assertEqual(verdicts, [])
        self.assertEqual(len(warnings), 1)
        if reason == "malformed":
            self.assertTrue(warnings[0].startswith("warning: malformed verdict first line (ignored):"))
            return
        self.assertIn(f"({reason}):", warnings[0])
        if detail:
            self.assertIn(f"({reason}): {detail}", warnings[0])

    def test_login_match_is_case_insensitive(self) -> None:
        comment = _counted("aaaaaaa", 1, login="thomasginter")
        self.assertEqual(len(self._history([comment])), 1)

    def test_missing_author_field_is_ignored(self) -> None:
        comment = _counted("aaaaaaa", 1)
        del comment["author"]
        self._assert_ignored(comment, "no_author")

    def test_null_author_is_ignored(self) -> None:
        comment = _counted("aaaaaaa", 1)
        comment["author"] = None
        self._assert_ignored(comment, "no_author")

    def test_empty_login_is_ignored(self) -> None:
        for login in ("", "  "):
            with self.subTest(login=login):
                comment = _counted("aaaaaaa", 1)
                comment["author"] = {"login": login}
                self._assert_ignored(comment, "no_author")

    def test_cursor_login_is_ignored(self) -> None:
        self._assert_ignored(_counted("aaaaaaa", 1, login="cursor"), "author", "cursor:")

    def test_login_with_extra_character_is_ignored(self) -> None:
        self._assert_ignored(_counted("aaaaaaa", 1, login="ThomasGinterX"), "author")

    def test_non_string_login_is_ignored(self) -> None:
        comment = _counted("aaaaaaa", 1)
        comment["author"] = {"login": 123}
        self._assert_ignored(comment, "no_author")

    def test_missing_implementer_model_is_ignored(self) -> None:
        body = GOOD_LINE + "\nImplementer-Session: impl-1\nReview-Session: rev-1\n"
        self._assert_ignored(_comment(body), "missing_independence_field", "implementer-model:")

    def test_missing_implementer_session_is_ignored(self) -> None:
        body = GOOD_LINE + "\nImplementer-Model: qwen4-max\nReview-Session: rev-1\n"
        self._assert_ignored(_comment(body), "missing_independence_field", "implementer-session:")

    def test_missing_review_session_is_ignored(self) -> None:
        body = GOOD_LINE + "\nImplementer-Model: qwen4-max\nImplementer-Session: impl-1\n"
        self._assert_ignored(_comment(body), "missing_independence_field", "review-session:")

    def test_empty_field_is_ignored(self) -> None:
        for value in ("", " ,"):
            with self.subTest(value=value):
                body = GOOD_LINE + "\n" + _indep_lines(value)
                self._assert_ignored(_comment(body), "missing_independence_field",
                                     "implementer-model:")

    def test_all_three_missing_names_implementer_model(self) -> None:
        self._assert_ignored(_comment(GOOD_LINE), "missing_independence_field",
                             "implementer-model:")

    def test_banned_tokens_are_missing_fields(self) -> None:
        lines = (
            lambda v: _indep_lines(v),
            lambda v: _indep_lines("qwen4-max", v),
            lambda v: _indep_lines("qwen4-max", "impl-1", v),
        )
        for index, build in enumerate(lines):
            for token in ("n/a", "N/A", "none", "unknown", "direct"):
                with self.subTest(field=index, token=token):
                    comment = _comment(GOOD_LINE + "\n" + build(token))
                    self._assert_ignored(comment, "missing_independence_field")
                    warnings = rp.verdict_warnings_from_comments([comment], POLICY)
                    self.assertNotIn("same_model", warnings[0])

    def test_n_a_is_not_split_on_slash(self) -> None:
        for value in ("n/a", "openrouter/n/a"):
            with self.subTest(value=value):
                body = GOOD_LINE + "\n" + _indep_lines(value)
                self._assert_ignored(_comment(body), "missing_independence_field")

    def test_slash_and_banned_order(self) -> None:
        for value in ("openrouter/n/a", "n/a high"):
            with self.subTest(value=value):
                body = GOOD_LINE + "\n" + _indep_lines(value)
                self._assert_ignored(_comment(body), "missing_independence_field")
        body = GOOD_LINE + "\n" + _indep_lines("accounts/x/grok-4.7")
        self._assert_ignored(_comment(body), "same_model", "grok-4.7:")

    def test_same_model_is_ignored(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("grok-4.7")
        self._assert_ignored(_comment(body), "same_model", "grok-4.7:")

    def test_same_model_effort_and_provider_variants(self) -> None:
        variants = ("grok-4.7 high", "GROK-4.7 HIGH", "grok-4.7 (high)",
                    "grok-4.7 high (fresh)", "openrouter/grok-4.7", "accounts/x/grok-4.7")
        for value in variants:
            with self.subTest(value=value):
                body = GOOD_LINE + "\n" + _indep_lines(value)
                self._assert_ignored(_comment(body), "same_model")

    def test_hyphenated_effort_is_a_different_model(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("grok-4.7-high")
        self.assertEqual(len(self._history([_comment(body)])), 1)

    def test_banned_reviewer_model_is_missing_field(self) -> None:
        for token in ("direct", "n/a", "none", "unknown"):
            with self.subTest(token=token):
                first = f"Verdict: APPROVE @abcdef1 (round 1/2, {token})"
                comment = _comment(first + "\n" + _indep_lines())
                verdicts, warnings = rp.select_ticket_verdicts([comment], POLICY)
                self.assertEqual(verdicts, [])
                self.assertEqual(warnings, [
                    "warning: verdict ignored (missing_independence_field): "
                    f"reviewer-model: {first}",
                ])
                self.assertEqual(
                    rp.lint_independence(POLICY, first + "\n" + _indep_lines()),
                    ["missing_independence_field: reviewer-model"],
                )
                self.assertEqual(
                    rp.lint_verdict(POLICY, first + "\n" + _indep_lines()),
                    [f"model {token!r} is not a named model"],
                )

    def test_qwen_line_and_grok_implementer_counts(self) -> None:
        body = ("Verdict: APPROVE @abcdef1 (round 1/2, qwen4-max)\n"
                + _indep_lines("grok-4.7", "impl-1", "rev-1"))
        verdicts, warnings = rp.select_ticket_verdicts([_comment(body)], POLICY)
        self.assertEqual(verdicts, [rp.Verdict("APPROVE", "abcdef1", 1, 2, "qwen4-max")])
        self.assertEqual(warnings, [])

    def test_both_qwen_is_same_model(self) -> None:
        body = ("Verdict: APPROVE @abcdef1 (round 1/2, qwen4-max)\n"
                + _indep_lines("qwen4-max"))
        self._assert_ignored(_comment(body), "same_model", "qwen4-max:")

    def test_qwen_effort_and_case_are_same_model(self) -> None:
        body = ("Verdict: APPROVE @abcdef1 (round 1/2, qwen4-max high)\n"
                + _indep_lines("Qwen4-Max"))
        self._assert_ignored(_comment(body), "same_model", "qwen4-max:")

    def test_qwen_max_suffix_is_not_stripped_inside_word(self) -> None:
        body = f"Verdict: REVISE @aaaaaaa (round 1/2, qwen4)\n" + _indep_lines("qwen4-max")
        self.assertEqual(len(self._history([_comment(body)])), 1)

    def test_same_session_is_ignored(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("qwen4-max", "sess-1", "sess-1")
        comment = _comment(body)
        self._assert_ignored(comment, "same_session", "sess-1:")
        self.assertNotIn("same_model", rp.verdict_warnings_from_comments([comment], POLICY)[0])

    def test_same_session_and_same_model_reports_session(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("grok-4.7", "sess-1", "sess-1")
        comment = _comment(body)
        self._assert_ignored(comment, "same_session")
        self.assertNotIn("same_model", rp.verdict_warnings_from_comments([comment], POLICY)[0])

    def test_session_match_is_case_sensitive(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("qwen4-max", "abc", "ABC")
        self.assertEqual(len(self._history([_comment(body)])), 1)

    def test_multi_value_models_compare_every_token(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("qwen4-max, grok-4.7")
        self._assert_ignored(_comment(body), "same_model")

    def test_multi_value_sessions_compare_every_token(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("qwen4-max", "a, b", "b")
        self._assert_ignored(_comment(body), "same_session")

    def test_review_session_list_is_missing_field(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines("qwen4-max", "impl-1", "a, b")
        self._assert_ignored(_comment(body), "missing_independence_field", "review-session:")

    def test_reused_review_session_drops_the_later_verdict(self) -> None:
        first = _counted("aaaaaaa", 1, review_session="rev-shared")
        second = _counted("bbbbbbb", 2, review_session="rev-shared")
        code, out, err = _check_cli([first, second])
        self.assertEqual((code, out), (0, "ok round=2 cap=2"))
        self.assertIn("warning: verdict ignored (reused_session): rev-shared:", err)
        self.assertIn("@bbbbbbb", err)

    def test_legacy_first_line_only_is_ignored(self) -> None:
        self._assert_ignored(_comment(DEX_PR63_R1_VERDICT), "missing_independence_field")

    def test_pr66_style_comment_counts_after_new_lines(self) -> None:
        body = (
            "Verdict: APPROVE @6dd1f00 (round 1/2, grok-4.7 high)\n"
            "fresh grok-reviewer session on grok-4.7, effort high\n"
            "The body mentions Implementer-Model: grok-4.7 mid-sentence.\n"
            + _indep_lines()
        )
        history = self._history([_comment(body)])
        self.assertEqual(len(history), 1)
        self.assertEqual((history[0].decision, history[0].sha), ("APPROVE", "6dd1f00"))
        self.assertEqual(rp.verdict_warnings_from_comments([_comment(body)], POLICY), [])

    def test_indented_field_does_not_count(self) -> None:
        body = GOOD_LINE + "\n" + "".join("  " + line + "\n" for line in _indep_lines().splitlines())
        self._assert_ignored(_comment(body), "missing_independence_field")

    def test_first_duplicate_field_wins(self) -> None:
        body = GOOD_LINE + "\n" + _indep_lines() + "Implementer-Model: grok-4.7\n"
        self.assertEqual(len(self._history([_comment(body)])), 1)

    def test_label_key_case_is_insensitive(self) -> None:
        body = GOOD_LINE + "\nimplementer-model: qwen4-max\nImplementer-Session: impl-1\nReview-Session: rev-1\n"
        self.assertEqual(len(self._history([_comment(body)])), 1)

    def test_leading_space_verdict_line_counts_and_lowercase_warns(self) -> None:
        body = " " + GOOD_LINE + "\n" + _indep_lines()
        self.assertEqual(len(self._history([_comment(body)])), 1)
        bad = GOOD_LINE.replace("Verdict:", "verdict:") + "\n" + _indep_lines()
        self._assert_ignored(_comment(bad), "malformed")

    def test_stderr_reason_text_is_exact(self) -> None:
        cases = [
            (_comment("Verdict: LGTM @aaaaaaa (round 1/2, grok-4.7 high)"),
             "warning: malformed verdict first line (ignored): "
             "Verdict: LGTM @aaaaaaa (round 1/2, grok-4.7 high)"),
            ({"body": GOOD_LINE},
             f"warning: verdict ignored (no_author): {GOOD_LINE}"),
            (_counted("aaaaaaa", 1, login="stranger"),
             f"warning: verdict ignored (author): stranger: {GOOD_LINE}"),
            (_comment(GOOD_LINE),
             f"warning: verdict ignored (missing_independence_field): implementer-model: {GOOD_LINE}"),
            (_comment(GOOD_LINE + "\n" + _indep_lines("grok-4.7")),
             f"warning: verdict ignored (same_model): grok-4.7: {GOOD_LINE}"),
            (_comment(GOOD_LINE + "\n" + _indep_lines("qwen4-max", "sess-1", "sess-1")),
             f"warning: verdict ignored (same_session): sess-1: {GOOD_LINE}"),
        ]
        for comment, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(rp.verdict_warnings_from_comments([comment], POLICY), [expected])

    def test_warned_comment_is_not_counted(self) -> None:
        comment = _counted("aaaaaaa", 1, login="stranger")
        verdicts, warnings = rp.select_ticket_verdicts([comment], POLICY)
        self.assertEqual(verdicts, [])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(rp.verdicts_from_comments([comment], POLICY), [])
        self.assertEqual(rp.verdict_warnings_from_comments([comment], POLICY), warnings)

    def test_grandfather_before_cutoff_counts(self) -> None:
        comment = _comment(DEX_PR63_R1_VERDICT, created_at="2020-01-01T00:00:00Z")
        self.assertEqual(len(self._history([comment])), 1)
        self.assertEqual(rp.verdict_warnings_from_comments([comment], POLICY), [])

    def test_created_at_equal_to_cutoff_needs_lines(self) -> None:
        cutoff = POLICY["review"]["independence_cutoff"]
        comment = _comment(DEX_PR63_R1_VERDICT, created_at=cutoff)
        self._assert_ignored(comment, "missing_independence_field")

    def test_created_at_after_cutoff_needs_lines(self) -> None:
        comment = _comment(DEX_PR63_R1_VERDICT, created_at="2099-01-01T00:00:00Z")
        self._assert_ignored(comment, "missing_independence_field")

    def test_bad_created_at_is_not_grandfathered(self) -> None:
        comment = _comment(DEX_PR63_R1_VERDICT, created_at="yesterday")
        self._assert_ignored(comment, "missing_independence_field")

    def test_grandfather_still_rejects_cursor(self) -> None:
        comment = _comment(DEX_PR63_R1_VERDICT, login="cursor", created_at="2020-01-01T00:00:00Z")
        self._assert_ignored(comment, "author", "cursor:")

    def test_grandfather_same_model_still_counts(self) -> None:
        body = DEX_PR63_R1_VERDICT + "\n" + _indep_lines("grok-4.7")
        comment = _comment(body, created_at="2020-01-01T00:00:00Z")
        self.assertEqual(len(self._history([comment])), 1)

    def test_cutoff_uses_instants_not_strings(self) -> None:
        equal = _comment(DEX_PR63_R1_VERDICT, created_at="2026-12-16T00:00:00-07:00")
        self._assert_ignored(equal, "missing_independence_field")
        before = _comment(DEX_PR63_R1_VERDICT, created_at="2026-12-15T23:59:59-07:00")
        self.assertEqual(len(self._history([before])), 1)
        offset = _comment(DEX_PR63_R1_VERDICT, created_at="2026-12-15T10:00:00-07:00")
        self.assertEqual(len(self._history([offset])), 1)

    def test_naive_created_at_is_not_grandfathered(self) -> None:
        comment = _comment(DEX_PR63_R1_VERDICT, created_at="2020-01-01T00:00:00")
        self._assert_ignored(comment, "missing_independence_field")

    def test_parse_utc_handles_z_suffix(self) -> None:
        from datetime import datetime, timezone

        parsed = rp._parse_utc("2026-12-15T00:00:00Z")
        self.assertEqual(parsed, datetime(2026, 12, 15, tzinfo=timezone.utc))
        self.assertIs(parsed.tzinfo, timezone.utc)

    def test_missing_cutoff_key_grandfathers_nothing(self) -> None:
        policy = json.loads(json.dumps(POLICY))
        del policy["review"]["independence_cutoff"]
        comment = _comment(DEX_PR63_R1_VERDICT, created_at="2020-01-01T00:00:00Z")
        verdicts, warnings = rp.select_ticket_verdicts([comment], policy)
        self.assertEqual(verdicts, [])
        self.assertEqual(len(warnings), 1)

    def test_empty_author_list_ignores_known_login(self) -> None:
        policy = json.loads(json.dumps(POLICY))
        policy["review"]["verdict_authors"] = []
        verdicts, warnings = rp.select_ticket_verdicts([_counted("aaaaaaa", 1)], policy)
        self.assertEqual(verdicts, [])
        self.assertIn("(author):", warnings[0])

    def test_missing_verdict_authors_exits_2(self) -> None:
        policy = json.loads(json.dumps(POLICY))
        del policy["review"]["verdict_authors"]
        code, _, err = _check_cli([_counted("aaaaaaa", 1)], policy=policy)
        self.assertEqual(code, 2)
        self.assertIn("review_policy:", err)

    def test_bad_cutoff_exits_2(self) -> None:
        policy = json.loads(json.dumps(POLICY))
        policy["review"]["independence_cutoff"] = "soon"
        code, _, err = _check_cli([_counted("aaaaaaa", 1)], policy=policy)
        self.assertEqual(code, 2)
        self.assertIn("review_policy:", err)

    def test_naive_cutoff_exits_2(self) -> None:
        policy = json.loads(json.dumps(POLICY))
        policy["review"]["independence_cutoff"] = "2026-12-16T07:00:00"
        with self.assertRaises(ValueError):
            rp._independence_cutoff(policy)
        comment = _comment(DEX_PR63_R1_VERDICT, created_at="2020-01-01T00:00:00Z")
        code, _, err = _check_cli([comment], policy=policy)
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("review_policy:"))

    def test_blank_or_non_string_author_entry_exits_2(self) -> None:
        for entry in ("", "  ", 5):
            with self.subTest(entry=entry):
                policy = json.loads(json.dumps(POLICY))
                policy["review"]["verdict_authors"] = [entry]
                with self.assertRaises(ValueError):
                    rp._verdict_author_set(policy)
                code, _, err = _check_cli([_counted("aaaaaaa", 1)], policy=policy)
                self.assertEqual(code, 2)
                self.assertIn("review_policy:", err)

    def test_non_verdict_comment_is_not_classified(self) -> None:
        for body in ("Looks fine to me", ""):
            with self.subTest(body=body):
                comment = _comment(body)
                self.assertEqual(rp.classify_verdict_comment(comment, POLICY), (None, None))
                self.assertEqual(rp.verdict_warnings_from_comments([comment], POLICY), [])

    def test_check_round_end_to_end_pr_json(self) -> None:
        prior = [_counted("aaaaaaa", 1, review_session="rev-1")]
        current = [_counted("bbbbbbb", 2, login="cursor"),
                   _counted("ccccccc", 2, login="stranger")]
        code, out, err = _check_cli(current, head="bbbbbbb", prior_comments=prior)
        self.assertEqual((code, out), (0, "ok round=2 cap=2"))
        self.assertIn("author): cursor:", err)
        self.assertIn("author): stranger:", err)

    def test_counted_verdicts_still_hit_the_cap(self) -> None:
        comments = [_counted("aaaaaaa", 1), _counted("ccccccc", 2)]
        code, out, _ = _check_cli(comments, head="ddddddd")
        self.assertEqual((code, out.split(" (")[0]), (3, "cap_plus_one_needs_morgan round=3 cap=2"))

    def test_ignored_verdict_lowers_the_round(self) -> None:
        comments = [_counted("aaaaaaa", 1), _counted("ccccccc", 2),
                    _counted("eeeeeee", 3, login="cursor")]
        code, out, err = _check_cli(comments, head="ddddddd")
        self.assertEqual((code, out.split(" (")[0]), (3, "cap_plus_one_needs_morgan round=3 cap=2"))
        self.assertIn("author): cursor:", err)

    def test_check_round_with_dex_stays_quiet(self) -> None:
        comment = _comment(DEX_PR63_R1_VERDICT, created_at="2020-01-01T00:00:00Z")
        self.assertEqual(_check_cli([comment]), (0, "ok round=2 cap=2", ""))

    def test_superseding_pr_inherits_ticket_round_count(self) -> None:
        prior = {
            "headRefOid": "ccccccc",
            "labels": [],
            "comments": [
                _counted("aaaaaaa", 1),
                _counted("bbbbbbb", 2),
            ],
        }
        current = {"headRefOid": "ddddddd", "labels": [], "comments": []}
        history = rp.ticket_verdict_history(current, [prior], POLICY)
        status, round_no = rp.next_round(POLICY, history, current["headRefOid"], "T1")
        self.assertEqual((status, round_no), ("cap_plus_one_needs_morgan", 3))

    def test_check_round_aggregates_prior_pr_json(self) -> None:
        prior = {
            "headRefOid": "bbbbbbb",
            "labels": [],
            "comments": [_counted("aaaaaaa", 1)],
        }
        current = {
            "headRefOid": "ccccccc",
            "body": "Linear: https://linear.app/gman/issue/GMA-676\n",
            "labels": [],
            "comments": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            prior_path = Path(tmp) / "prior.json"
            cur_path = Path(tmp) / "cur.json"
            prior_path.write_text(json.dumps(prior))
            cur_path.write_text(json.dumps(current))
            code, out, _ = _run(
                "check-round", "--tier", "T1", "--pr-json", str(cur_path),
                "--prior-pr-json", str(prior_path),
            )
            self.assertEqual((code, out), (0, "ok round=2 cap=2"))

    def test_prior_prs_for_ticket_excludes_current_and_merges_comments(self) -> None:
        from unittest import mock

        verdict = "Verdict: REVISE @aaaaaaa (round 1/2, grok-4.7 high)"
        body = "Linear: https://linear.app/gman/issue/GMA-676\n"
        search_rows = [
            {"number": 7, "body": body},
            {"number": 9, "body": body},
        ]
        snap9 = {"number": 9, "body": body, "comments": [{"body": verdict}]}

        def fake_run(argv, **kwargs):  # type: ignore[no-untyped-def]
            if argv[0:3] == ["gh", "search", "prs"]:
                return mock.Mock(stdout=json.dumps(search_rows))
            if argv[0:3] == ["gh", "pr", "view"] and argv[3] == "9":
                return mock.Mock(stdout=json.dumps(snap9))
            raise AssertionError(argv)

        with mock.patch.object(rp.subprocess, "run", side_effect=fake_run) as run:
            prior, err = rp._prior_prs_for_ticket(
                "GMA-676", 7, repo="gman-robotics/agent-bootstrap",
            )
        self.assertEqual((prior, err), ([{"comments": [{"body": verdict}]}], None))
        search_argv = run.call_args_list[0][0][0]
        self.assertIn("--repo", search_argv)
        self.assertIn("gman-robotics/agent-bootstrap", search_argv)
        self.assertIn("number,body", search_argv)
        self.assertIn("GMA-676 in:body", search_argv[-1])

    def test_check_round_pr_fetches_sibling_prs_on_ticket(self) -> None:
        from unittest import mock

        pr_data = {
            "headRefOid": "ccccccc",
            "number": 63,
            "body": "Linear: https://linear.app/gman/issue/GMA-676\n",
            "labels": [],
            "comments": [],
        }
        sibling_body = "Linear: https://linear.app/gman/issue/GMA-676\n"
        search_rows = [{"number": 62, "body": sibling_body}]
        snap62 = {"number": 62, "body": sibling_body, "comments": [_counted("aaaaaaa", 1)]}

        def fake_run(argv, **kwargs):  # type: ignore[no-untyped-def]
            if argv[1] == "pr" and argv[2] == "view" and argv[3] == "63":
                return mock.Mock(stdout=json.dumps(pr_data))
            if argv[1] == "pr" and argv[2] == "view" and argv[3] == "62":
                return mock.Mock(stdout=json.dumps(snap62))
            if argv[1] == "repo":
                return mock.Mock(stdout=json.dumps({"nameWithOwner": "o/r"}))
            if argv[1] == "search":
                return mock.Mock(stdout=json.dumps(search_rows))
            raise AssertionError(argv)

        with mock.patch.object(rp.subprocess, "run", side_effect=fake_run):
            self.assertEqual(
                _run("check-round", "--tier", "T1", "--pr", "63")[:2],
                (0, "ok round=2 cap=2"),
            )

    def test_pr_json_skips_gh_search_even_with_ticket_in_body(self) -> None:
        from unittest import mock

        current = {
            "headRefOid": "ccccccc",
            "number": 1,
            "body": "Linear: https://linear.app/gman/issue/GMA-676\n",
            "labels": [],
            "comments": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cur.json"
            path.write_text(json.dumps(current))
            with mock.patch.object(rp, "_prior_prs_for_ticket") as fetch:
                code, out, _ = _run("check-round", "--tier", "T1", "--pr-json", str(path))
                fetch.assert_not_called()
        self.assertEqual(code, 3)
        self.assertIn("ticket_siblings_required", out)

    def test_pr_without_ticket_is_not_ok(self) -> None:
        from unittest import mock

        data = {"headRefOid": "aaa", "body": "Tier: T1\n", "labels": [], "comments": []}
        with mock.patch.object(rp.subprocess, "run", return_value=mock.Mock(stdout=json.dumps(data))):
            code, out, _ = _run("check-round", "--tier", "T1", "--pr", "1")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("ticket_missing"))

    def test_prior_pr_used_exception_refuses_new_pr(self) -> None:
        prior = {
            "comments": [
                _counted("1111111", 1),
                _counted("2222222", 2),
                _counted("3333333", 3),
            ],
        }
        current = {
            "headRefOid": "4444444",
            "body": "Linear: https://linear.app/gman/issue/GMA-676\n",
            "labels": [],
            "comments": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p1, p2 = Path(tmp) / "prior.json", Path(tmp) / "cur.json"
            p1.write_text(json.dumps(prior))
            p2.write_text(json.dumps(current))
            code, out, _ = _run(
                "check-round", "--tier", "T1", "--pr-json", str(p2),
                "--prior-pr-json", str(p1),
            )
        self.assertEqual(code, 3)
        self.assertIn("cap_exception_refused_replan", out)

    def test_check_round_returns_int_three_on_ticket_err(self) -> None:
        empty_prior = {"comments": []}
        with tempfile.TemporaryDirectory() as tmp:
            cur = Path(tmp) / "cur.json"
            prior = Path(tmp) / "prior.json"
            cur.write_text(json.dumps({
                "headRefOid": "a", "body": "Tier: T1\n", "labels": [], "comments": [],
            }))
            prior.write_text(json.dumps(empty_prior))
            args = argparse.Namespace(
                pr_json=cur, pr=None, ticket=None, tier="T1", label=[],
                prior_pr_json=[prior], morgan_ok=False, policy=None,
                restamp=False, linear_comments_json=None,
            )
            self.assertEqual(rp._check_round(POLICY, args), 3)

    def test_cli_check_round_exit_code_three_on_missing_ticket(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cur = Path(tmp) / "cur.json"
            prior = Path(tmp) / "prior.json"
            cur.write_text(json.dumps({
                "headRefOid": "a", "body": "no ticket\n", "labels": [], "comments": [],
            }))
            prior.write_text(json.dumps({"comments": []}))
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts" / "review_policy.py"),
                    "check-round", "--tier", "T1",
                    "--pr-json", str(cur), "--prior-pr-json", str(prior),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(proc.returncode, 3)

    def test_check_round_returns_int_three_on_siblings_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cur = Path(tmp) / "cur.json"
            cur.write_text(json.dumps({
                "headRefOid": "a",
                "body": "Linear: https://linear.app/gman/issue/GMA-2\n",
                "labels": [],
                "comments": [],
            }))
            args = argparse.Namespace(
                pr_json=cur, pr=None, ticket=None, tier="T1", label=[],
                prior_pr_json=[], morgan_ok=False, policy=None,
                restamp=False, linear_comments_json=None,
            )
            self.assertEqual(rp._check_round(POLICY, args), 3)

    def test_check_round_with_dex_pr63_r1_verdict_is_round_two(self) -> None:
        prior = {"comments": []}
        current = {
            "headRefOid": "ffffffffffffffffffffffffffffffffffffffff",
            "body": (
                "Linear: https://linear.app/gman-personal-projects/issue/GMA-676/foo\n"
            ),
            "labels": [],
            "comments": [_comment(DEX_PR63_R1_VERDICT, created_at="2020-01-01T00:00:00Z")],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p1, p2 = Path(tmp) / "prior.json", Path(tmp) / "cur.json"
            p1.write_text(json.dumps(prior))
            p2.write_text(json.dumps(current))
            code, out, err = _run(
                "check-round", "--tier", "T1", "--pr-json", str(p2),
                "--prior-pr-json", str(p1),
            )
        self.assertEqual((code, out, err), (0, "ok round=2 cap=2", ""))

    def test_check_round_exit_codes_for_ticket_errors(self) -> None:
        linear = "Linear: https://linear.app/gman/issue/GMA-1\n"
        empty_prior = {"comments": []}
        cases = [
            ("Tier: T1\n", "ticket_missing"),
            ("Refs GMA-1 and GMA-2\n", "ticket_ambiguous"),
        ]
        for body, status in cases:
            with self.subTest(body=body):
                current = {"headRefOid": "a", "body": body, "labels": [], "comments": []}
                with tempfile.TemporaryDirectory() as tmp:
                    cur, prior = Path(tmp) / "cur.json", Path(tmp) / "prior.json"
                    cur.write_text(json.dumps(current))
                    prior.write_text(json.dumps(empty_prior))
                    code, out, _ = _run(
                        "check-round", "--tier", "T1", "--pr-json", str(cur),
                        "--prior-pr-json", str(prior),
                    )
                self.assertEqual(code, 3, "ticket error paths must exit 3, not 1")
                self.assertNotEqual(code, 1)
                self.assertTrue(out.startswith(status))
                self.assertIn("round=0", out)

        current = {"headRefOid": "a", "body": linear, "labels": [], "comments": []}
        with tempfile.TemporaryDirectory() as tmp:
            cur = Path(tmp) / "cur.json"
            cur.write_text(json.dumps(current))
            code, out, _ = _run("check-round", "--tier", "T1", "--pr-json", str(cur))
        self.assertEqual(code, 3, "ticket_siblings_required must exit 3")
        self.assertNotEqual(code, 1)
        self.assertIn("ticket_siblings_required", out)
        self.assertIn("round=0", out)

    def test_ticket_invalid_arg_exits_3(self) -> None:
        from unittest import mock

        data = {"headRefOid": "a", "body": "", "labels": [], "comments": []}
        with mock.patch.object(rp, "_pr_view", return_value=data):
            code, out, _ = _run("check-round", "--tier", "T1", "--pr", "1", "--ticket", "BAD")
        self.assertEqual(code, 3, "ticket_invalid must exit 3")
        self.assertNotEqual(code, 1)
        self.assertTrue(out.startswith("ticket_invalid"))
        self.assertIn("round=0", out)

    def test_ok_check_round_exits_0(self) -> None:
        from unittest import mock

        data = {
            "headRefOid": "bbb",
            "body": "Linear: https://linear.app/gman/issue/GMA-9\n",
            "labels": [],
            "comments": [],
        }

        def fake_run(argv, **kwargs):  # type: ignore[no-untyped-def]
            if argv[1] == "search":
                return mock.Mock(stdout=json.dumps([]))
            if argv[1] == "pr":
                return mock.Mock(stdout=json.dumps(data))
            if argv[1] == "repo":
                return mock.Mock(stdout=json.dumps({"nameWithOwner": "o/r"}))
            raise AssertionError(argv)

        with mock.patch.object(rp.subprocess, "run", side_effect=fake_run):
            code, out, _ = _run("check-round", "--tier", "T1", "--pr", "9")
        self.assertEqual((code, out), (0, "ok round=1 cap=2"))

    def test_parse_linear_empty_value_is_missing(self) -> None:
        self.assertEqual(rp.parse_ticket_from_body("Linear:\n"), (None, "ticket_missing"))
        self.assertEqual(rp.parse_ticket_from_body("Linear: n/a\n"), (None, "ticket_missing"))

    def test_run_gh_json_uses_check_true(self) -> None:
        from unittest import mock

        done = mock.Mock(stdout="{}")
        with mock.patch.object(rp.subprocess, "run", return_value=done) as run:
            rp._run_gh_json(["gh", "version"])
        run.assert_called_once_with(["gh", "version"], check=True, capture_output=True, text=True)

    def test_valid_verdict_comment_does_not_warn(self) -> None:
        self.assertEqual(rp.verdict_warnings_from_comments([_counted("abcdef1", 1)], POLICY), [])

    def test_malformed_verdict_comment_warns(self) -> None:
        current = {
            "headRefOid": "abc",
            "body": "Linear: https://linear.app/gman/issue/GMA-1\n",
            "labels": [],
            "comments": [{"body": "Verdict: LGTM @aaaaaaa (round 1/2, grok-4.7 high)"}],
        }
        empty_prior = {"comments": []}
        with tempfile.TemporaryDirectory() as tmp:
            p1, p2 = Path(tmp) / "prior.json", Path(tmp) / "cur.json"
            p1.write_text(json.dumps(empty_prior))
            p2.write_text(json.dumps(current))
            code, out, err = _run(
                "check-round", "--tier", "T1", "--pr-json", str(p2),
                "--prior-pr-json", str(p1),
            )
        self.assertEqual((code, out), (0, "ok round=1 cap=2"))
        self.assertIn("malformed verdict", err)

    def test_load_prior_snapshots_with_pr_cli_merges_json_and_gh(self) -> None:
        from unittest import mock

        snap = {"comments": [{"body": "x"}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prior.json"
            path.write_text(json.dumps(snap))
            with mock.patch.object(
                rp, "_prior_prs_for_ticket", return_value=([{"comments": []}], None),
            ) as fetch:
                out, err = rp.load_prior_pr_snapshots("GMA-676", 12, [path], None, "63")
            fetch.assert_called_once_with("GMA-676", 12)
        self.assertEqual(err, None)
        self.assertEqual(len(out), 2)

    def test_sibling_ambiguous_ticket_stops_check(self) -> None:
        from unittest import mock

        bad_body = "Linear: GMA-1\nLinear: GMA-2\n"
        search_rows = [{"number": 8, "body": bad_body}]
        with mock.patch.object(rp, "_search_pr_candidates", return_value=(search_rows, None)):
            prior, err = rp._prior_prs_for_ticket("GMA-676", 7, repo="o/r")
        self.assertEqual((prior, err), ([], "ticket_ambiguous"))

    def test_ticket_from_non_linear_line_is_none(self) -> None:
        self.assertIsNone(rp._ticket_from_linear_line("Tier: T1\n"))

    def test_ticket_from_linear_url_and_plain_token(self) -> None:
        url_line = "Linear: https://linear.app/gman/issue/GMA-99/x\n"
        token_line = "Linear: GMA-88\n"
        self.assertEqual(rp._ticket_from_linear_line(url_line), "GMA-99")
        self.assertEqual(rp._ticket_from_linear_line(token_line), "GMA-88")

    def test_sibling_body_ok_missing_ticket_is_not_ambiguous(self) -> None:
        self.assertEqual(rp._sibling_body_ok("Tier: T1\n", "GMA-1"), (False, None))
        self.assertEqual(rp._sibling_body_ok("Linear: N/A\n", "GMA-1"), (False, None))
        self.assertEqual(
            rp._sibling_body_ok("Linear: GMA-1 GMA-2\n", "GMA-1"),
            (False, "ticket_ambiguous"),
        )

    def test_prior_snapshot_load_error_gate(self) -> None:
        self.assertIsNone(rp.prior_snapshot_load_error("GMA-1", [Path("/x")], Path("/y"), None))
        self.assertIsNone(rp.prior_snapshot_load_error("GMA-1", [], Path("/y"), "7"))
        self.assertEqual(
            rp.prior_snapshot_load_error("GMA-1", [], Path("/y"), None),
            "ticket_siblings_required",
        )

    def test_run_gh_json_raises_gh_error_on_failure(self) -> None:
        from unittest import mock

        with mock.patch.object(
            rp.subprocess, "run", side_effect=rp.subprocess.CalledProcessError(1, "gh"),
        ):
            with self.assertRaises(rp.GhError):
                rp._run_gh_json(["gh", "version"])

    def test_needs_gh_sibling_lookup_branches(self) -> None:
        prior = Path("/prior.json")
        cur = Path("/cur.json")
        self.assertTrue(rp.needs_gh_sibling_lookup([], None, "9"))
        self.assertTrue(rp.needs_gh_sibling_lookup([], None, None))
        self.assertFalse(rp.needs_gh_sibling_lookup([prior], cur, None))
        self.assertFalse(rp.needs_gh_sibling_lookup([], cur, None))
        self.assertTrue(rp.needs_gh_sibling_lookup([prior], cur, "9"))

    def test_load_prior_json_plus_prior_paths_skips_gh(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            prior = Path(tmp) / "prior.json"
            prior.write_text(json.dumps({"comments": []}))
            with mock.patch.object(rp, "_prior_prs_for_ticket") as fetch:
                out, err = rp.load_prior_pr_snapshots(
                    "GMA-1", 1, [prior], Path(tmp) / "cur.json", None,
                )
            fetch.assert_not_called()
        self.assertEqual((out, err), ([{"comments": []}], None))

    def test_prior_snapshot_from_row_skips_current_pr(self) -> None:
        from unittest import mock

        body = "Linear: https://linear.app/gman/issue/GMA-676\n"
        row = {"number": 7, "body": body}
        snap, err = rp._prior_snapshot_from_row(row, "GMA-676", 7)
        self.assertEqual((snap, err), (None, None))

    def test_search_at_limit_fails_closed(self) -> None:
        from unittest import mock

        rows = [{"number": i, "body": "Linear: GMA-1\n"} for i in range(100)]
        with mock.patch.object(rp.subprocess, "run", return_value=mock.Mock(stdout=json.dumps(rows))):
            found, err = rp._search_pr_candidates("GMA-676", "o/r")
        self.assertEqual(err, "gh_search_limit")
        self.assertEqual(found, [])

    def test_gh_process_error_emits_gh_error(self) -> None:
        from unittest import mock

        data = {
            "headRefOid": "a",
            "body": "Linear: https://linear.app/gman/issue/GMA-9\n",
            "labels": [],
            "comments": [],
        }
        with mock.patch.object(rp, "_pr_view", side_effect=rp.GhError("fail")):
            code, out, err = _run("check-round", "--tier", "T1", "--pr", "9")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("gh_error round=0 cap=2"))

    def test_search_null_body_is_gh_error(self) -> None:
        from unittest import mock

        rows = [{"number": 1, "body": None}]
        with mock.patch.object(rp.subprocess, "run", return_value=mock.Mock(stdout=json.dumps(rows))):
            found, err = rp._search_pr_candidates("GMA-1", "o/r")
        self.assertEqual((found, err), ([], "gh_error"))

    def test_search_missing_number_is_gh_error(self) -> None:
        from unittest import mock

        rows = [{"body": "Linear: GMA-1\n"}]
        with mock.patch.object(rp.subprocess, "run", return_value=mock.Mock(stdout=json.dumps(rows))):
            found, err = rp._search_pr_candidates("GMA-1", "o/r")
        self.assertEqual((found, err), ([], "gh_error"))

    def test_gh_missing_binary_raises_gh_error(self) -> None:
        from unittest import mock

        with mock.patch.object(rp.subprocess, "run", side_effect=FileNotFoundError()):
            with self.assertRaises(rp.GhError):
                rp._run_gh_json(["gh", "version"])


class Gma706CosNoteTests(unittest.TestCase):
    COS_OK = "CoS extra-round note\nTom still wants this plan\n"
    COS_NO_TOM = "CoS extra-round note\nPlease pause.\n"

    def _t3_pr_after_four_rounds(self, head: str) -> dict:
        comments = [_counted(f"{'a' * 7}{i}", i, cap=4) for i in range(1, 5)]
        return {
            "headRefOid": head,
            "body": "Linear: https://linear.app/gman/issue/GMA-706\n",
            "labels": [],
            "comments": comments,
        }

    def _check_t3(
        self,
        data: dict,
        *,
        linear_comments: list[str] | None = None,
        morgan_ok: bool = False,
    ) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            pr_path = Path(tmp) / "pr.json"
            prior = Path(tmp) / "prior.json"
            prior.write_text(json.dumps({"comments": []}))
            pr_path.write_text(json.dumps(data))
            argv = [
                "check-round",
                "--tier",
                "T3",
                "--pr-json",
                str(pr_path),
                "--prior-pr-json",
                str(prior),
            ]
            if linear_comments is not None:
                linear_path = Path(tmp) / "linear.json"
                linear_path.write_text(json.dumps(linear_comments))
                argv.extend(["--linear-comments-json", str(linear_path)])
            if morgan_ok:
                argv.append("--morgan-ok")
            return _run(*argv)[:2]

    def test_t3_round5_without_cos_note_refused(self) -> None:
        code, out = self._check_t3(self._t3_pr_after_four_rounds("bbbbbbb"), linear_comments=[])
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("t3_round5_needs_cos_note round=5 cap=4"))

    def test_t3_round5_cos_without_tom_phrase_refused(self) -> None:
        code, out = self._check_t3(
            self._t3_pr_after_four_rounds("bbbbbbb"),
            linear_comments=[self.COS_NO_TOM],
        )
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("t3_round5_needs_cos_note round=5 cap=4"))

    def test_t3_round5_with_cos_and_morgan_ok(self) -> None:
        code, out = self._check_t3(
            self._t3_pr_after_four_rounds("bbbbbbb"),
            linear_comments=[self.COS_OK],
            morgan_ok=True,
        )
        self.assertEqual((code, out), (0, "ok round=5 cap=4"))

    def test_t3_round5_morgan_ok_alone_still_needs_cos(self) -> None:
        code, out = self._check_t3(
            self._t3_pr_after_four_rounds("bbbbbbb"),
            linear_comments=[],
            morgan_ok=True,
        )
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("t3_round5_needs_cos_note round=5 cap=4"))

    def test_t3_round5_valid_cos_without_morgan_needs_morgan(self) -> None:
        code, out = self._check_t3(
            self._t3_pr_after_four_rounds("bbbbbbb"),
            linear_comments=[self.COS_OK],
            morgan_ok=False,
        )
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("cap_plus_one_needs_morgan round=5 cap=4"))

    def test_t3_round6_refused_after_exception(self) -> None:
        data = self._t3_pr_after_four_rounds("bbbbbbb")
        data["comments"].append(_counted("ddddddd", 5, cap=4))
        code, out = self._check_t3(
            data,
            linear_comments=[self.COS_OK],
            morgan_ok=True,
        )
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("cap_exception_refused_replan round=6 cap=4"))

    def test_linear_fetch_failure_emits_linear_error(self) -> None:
        from unittest import mock

        with mock.patch.dict("os.environ", {}, clear=True):
            code, out = self._check_t3(self._t3_pr_after_four_rounds("bbbbbbb"))
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("linear_error round=5 cap=4"))

    def test_has_valid_cos_note_unit(self) -> None:
        self.assertTrue(rp.has_valid_cos_extra_round_note([self.COS_OK], POLICY))
        self.assertFalse(rp.has_valid_cos_extra_round_note([self.COS_NO_TOM], POLICY))
        self.assertFalse(
            rp.has_valid_cos_extra_round_note(
                ["CoS extra-round notes are documented.\nTom still wants this plan\n"],
                POLICY,
            ),
        )

    def test_t3_round5_unchanged_sha_not_overridden_by_cos_gate(self) -> None:
        head = "aaaaaaa"
        data = self._t3_pr_after_four_rounds(head)
        data["comments"].append(_counted(head, 4, cap=4))
        code, out = self._check_t3(data, linear_comments=[])
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("unchanged_sha round=5 cap=4"))

    def test_t1_cap_plus_one_not_blocked_by_missing_linear_key(self) -> None:
        from unittest import mock

        data = {
            "headRefOid": "bbbbbbb",
            "body": "Linear: https://linear.app/gman/issue/GMA-901\n",
            "labels": [{"name": "small"}],
            "comments": [
                _counted("aaaaaaa", 1),
                _counted("ccccccc", 2),
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            pr_path = Path(tmp) / "pr.json"
            prior = Path(tmp) / "prior.json"
            prior.write_text(json.dumps({"comments": []}))
            pr_path.write_text(json.dumps(data))
            with mock.patch.dict("os.environ", {}, clear=True):
                code, out = _run(
                    "check-round",
                    "--tier",
                    "T1",
                    "--pr-json",
                    str(pr_path),
                    "--prior-pr-json",
                    str(prior),
                )[:2]
        self.assertEqual((code, out.split(" (")[0]), (3, "cap_plus_one_needs_morgan round=3 cap=2"))


class LinearGraphqlTests(unittest.TestCase):
    def test_linear_graphql_requires_api_key(self) -> None:
        from unittest import mock

        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(rp.LinearError):
                rp._linear_graphql("query {}", {})

    def test_linear_graphql_parses_success_payload(self) -> None:
        from unittest import mock

        payload = json.dumps({"data": {"issue": None}}).encode()

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return payload

        with mock.patch.dict("os.environ", {"LINEAR_API_KEY": "test-key"}, clear=False):
            with mock.patch.object(rp.urllib.request, "urlopen", return_value=Resp()):
                data = rp._linear_graphql(
                    rp.LINEAR_ISSUE_COMMENTS_PAGE, {"id": "GMA-1", "after": None},
                )
        self.assertEqual(data, {"issue": None})

    def test_linear_graphql_raises_on_graphql_errors(self) -> None:
        from unittest import mock

        payload = json.dumps({"errors": [{"message": "bad"}]}).encode()

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return payload

        with mock.patch.dict("os.environ", {"LINEAR_API_KEY": "test-key"}, clear=False):
            with mock.patch.object(rp.urllib.request, "urlopen", return_value=Resp()):
                with self.assertRaises(rp.LinearError):
                    rp._linear_graphql("query {}", {})

    def test_linear_graphql_raises_on_network_error(self) -> None:
        from unittest import mock

        with mock.patch.dict("os.environ", {"LINEAR_API_KEY": "test-key"}, clear=False):
            with mock.patch.object(
                rp.urllib.request, "urlopen", side_effect=rp.urllib.error.URLError("down"),
            ):
                with self.assertRaises(rp.LinearError):
                    rp._linear_graphql("query {}", {})

    def test_fetch_linear_comment_bodies_extracts_nodes(self) -> None:
        from unittest import mock

        data = {
            "issue": {
                "identifier": "GMA-9",
                "comments": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [{"body": "a"}, {"body": "b"}],
                },
            },
        }
        with mock.patch.object(rp, "_linear_graphql", return_value=data):
            self.assertEqual(rp.fetch_linear_comment_bodies("GMA-9"), ["a", "b"])

    def test_fetch_linear_rejects_wrong_issue_identifier(self) -> None:
        from unittest import mock

        wrong_cos = "CoS extra-round note\nTom still wants this plan\n"
        data = {
            "issue": {
                "identifier": "GMA-999",
                "comments": {
                    "pageInfo": {"hasNextPage": False},
                    "nodes": [{"body": wrong_cos}],
                },
            },
        }
        with mock.patch.object(rp, "_linear_graphql", return_value=data):
            with self.assertRaises(rp.LinearError):
                rp.fetch_linear_comment_bodies("GMA-709")

    def test_wrong_issue_from_fetch_does_not_pass_cos_check(self) -> None:
        from unittest import mock

        cos = Gma706CosNoteTests.COS_OK
        wrong_issue_payload = {
            "issue": {
                "identifier": "GMA-708",
                "comments": {
                    "pageInfo": {"hasNextPage": False},
                    "nodes": [{"body": cos}],
                },
            },
        }
        data = Gma706CosNoteTests()._t3_pr_after_four_rounds("bbbbbbb")
        data["body"] = "Linear: https://linear.app/gman/issue/GMA-709\n"
        with tempfile.TemporaryDirectory() as tmp:
            pr_path = Path(tmp) / "pr.json"
            prior = Path(tmp) / "prior.json"
            prior.write_text(json.dumps({"comments": []}))
            pr_path.write_text(json.dumps(data))
            argv = [
                "check-round", "--tier", "T3", "--pr-json", str(pr_path),
                "--prior-pr-json", str(prior),
            ]
            with mock.patch.dict("os.environ", {"LINEAR_API_KEY": "k"}, clear=False):
                with mock.patch.object(rp, "_linear_graphql", return_value=wrong_issue_payload):
                    code, out = _run(*argv)[:2]
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("linear_error round=5 cap=4"))

    def test_fetch_linear_pages_comments(self) -> None:
        from unittest import mock

        page1 = {
            "issue": {
                "identifier": "GMA-9",
                "comments": {
                    "pageInfo": {"hasNextPage": True, "endCursor": "c1"},
                    "nodes": [{"body": "a"}],
                },
            },
        }
        page2 = {
            "issue": {
                "identifier": "GMA-9",
                "comments": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                    "nodes": [{"body": "b"}],
                },
            },
        }
        with mock.patch.object(rp, "_linear_graphql", side_effect=[page1, page2]):
            self.assertEqual(rp.fetch_linear_comment_bodies("GMA-9"), ["a", "b"])

    def test_linear_graphql_null_data_raises(self) -> None:
        from unittest import mock

        payload = json.dumps({"data": None}).encode()

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return payload

        with mock.patch.dict("os.environ", {"LINEAR_API_KEY": "test-key"}, clear=False):
            with mock.patch.object(rp.urllib.request, "urlopen", return_value=Resp()):
                with self.assertRaises(rp.LinearError):
                    rp._linear_graphql("query {}", {})

    def test_linear_comments_json_non_string_item_linear_error(self) -> None:
        data = Gma706CosNoteTests()._t3_pr_after_four_rounds("bbbbbbb")
        with tempfile.TemporaryDirectory() as tmp:
            pr_path = Path(tmp) / "pr.json"
            prior = Path(tmp) / "prior.json"
            linear_path = Path(tmp) / "linear.json"
            prior.write_text(json.dumps({"comments": []}))
            pr_path.write_text(json.dumps(data))
            linear_path.write_text(json.dumps([123]))
            code, out = _run(
                "check-round", "--tier", "T3", "--pr-json", str(pr_path),
                "--prior-pr-json", str(prior), "--linear-comments-json", str(linear_path),
            )[:2]
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("linear_error round=5 cap=4"))

    def test_linear_bodies_from_non_list_nodes_raises(self) -> None:
        with self.assertRaises(rp.LinearError):
            rp._linear_bodies_from_comment_nodes({})

    def test_fetch_linear_invalid_comment_node_linear_error(self) -> None:
        from unittest import mock

        data = {
            "issue": {
                "identifier": "GMA-9",
                "comments": {
                    "pageInfo": {"hasNextPage": False},
                    "nodes": [None],
                },
            },
        }
        with mock.patch.object(rp, "_linear_graphql", return_value=data):
            with self.assertRaises(rp.LinearError):
                rp.fetch_linear_comment_bodies("GMA-9")


class MorganOkTests(unittest.TestCase):
    def _check(self, data: dict, *extra: str, policy: dict | None = None,
               morgan_ok: bool = True) -> tuple[int, str]:
        if "body" not in data:
            data = {**data, "body": "Linear: https://linear.app/gman/issue/GMA-901\n"}
        with tempfile.TemporaryDirectory() as tmp:
            pr = Path(tmp) / "pr.json"
            prior = Path(tmp) / "prior.json"
            prior.write_text(json.dumps({"comments": []}))
            pr.write_text(json.dumps(data))
            args = ["check-round", "--tier", "T1", "--pr-json", str(pr),
                    "--prior-pr-json", str(prior), *extra]
            if morgan_ok:
                args.append("--morgan-ok")
            if policy is not None:
                pol = Path(tmp) / "policy.json"
                pol.write_text(json.dumps(policy))
                args = ["--policy", str(pol), *args]
            return _run(*args)[:2]

    def _two_rounds(self, head: str, labels: list[str]) -> dict:
        return {"headRefOid": head, "labels": [{"name": n} for n in labels], "comments": [
            _counted("aaaaaaa", 1),
            _counted("ccccccc", 2),
        ]}

    def test_morgan_ok_does_not_lift_past_ticket_exception(self) -> None:
        data = self._two_rounds("bbbbbbb", [])
        data["comments"].append(_counted("ddddddd", 3))
        self.assertEqual(self._check(data), (3, "cap_exception_refused_replan round=4 cap=2"))

    def test_morgan_ok_does_not_lift_cap_exception_refused(self) -> None:
        data = self._two_rounds("bbbbbbb", [])
        data["comments"].append(_counted("ddddddd", 3))
        self.assertEqual(self._check(data, morgan_ok=True), (3, "cap_exception_refused_replan round=4 cap=2"))

    def test_morgan_ok_does_not_lift_unchanged_sha(self) -> None:
        self.assertEqual(self._check(self._two_rounds("ccccccc", ["small"])),
                         (3, "unchanged_sha round=3 cap=2"))

    def test_morgan_ok_only_counts_when_morgan_is_the_cap_plus_one_approver(self) -> None:
        policy = json.loads(json.dumps(POLICY))
        policy["review"]["cap_plus_one_approver"] = "tom"
        self.assertEqual(
            self._check(self._two_rounds("bbbbbbb", ["small"]), policy=policy, morgan_ok=False),
            (3, "cap_plus_one_needs_tom round=3 cap=2"),
        )
        self.assertEqual(
            self._check(self._two_rounds("bbbbbbb", ["small"]), policy=policy, morgan_ok=True),
            (3, "cap_plus_one_needs_tom round=3 cap=2"),
        )

    def test_apply_morgan_ok_unit(self) -> None:
        plus = rp.cap_plus_one_status(POLICY)
        self.assertEqual(rp.apply_morgan_ok(plus, True, POLICY), "ok")
        self.assertEqual(rp.apply_morgan_ok(plus, False, POLICY), plus)
        self.assertEqual(rp.apply_morgan_ok("cap_reached", True, POLICY), "cap_reached")


class AdvisoryTierTests(unittest.TestCase):
    def test_wrong_shape_policy_warns_instead_of_raising(self) -> None:
        from unittest import mock

        with mock.patch.object(rp, "load_policy", return_value={"review": None}):
            warnings = check_body("Tier: T1\nModels: x\nLinear: N/A\nSummary: x\nGates: x\nPoteto\n")
        self.assertTrue(any(w.startswith("Review policy unreadable") for w in warnings))

    def test_unreadable_policy_warns_instead_of_raising(self) -> None:
        from unittest import mock

        base = "Tier: T9\nModels: x\nLinear: N/A\nSummary: x\nGates: x\nPoteto\n"
        with mock.patch.object(rp, "load_policy", side_effect=OSError("gone")):
            warnings = check_body(base)
        self.assertIn("Review policy unreadable, tier not checked: gone", warnings)
        self.assertFalse(any("not a policy tier" in w for w in warnings))

    def test_unknown_tier_warns_and_known_tier_does_not(self) -> None:
        base = "Models: x\nLinear: N/A\nSummary: x\nGates: x\nPoteto\n"
        self.assertIn("Tier: T9 is not a policy tier ['T0', 'T1', 'T2', 'T3'] "
                      "(docs/shared/policy/review-autonomy.json)", check_body("Tier: T9\n" + base))
        self.assertFalse(any("policy tier" in w for w in check_body("Tier: T2\n" + base)))


class RestampTests(unittest.TestCase):
    """C4: post-APPROVE re-stamp. SHAs are synthetic 40-hex a/b/c repeats."""

    SHA_A = "a" * 40
    SHA_B = "b" * 40
    SHA_C = "c" * 40

    def setUp(self) -> None:
        self.policy = json.loads(json.dumps(POLICY))
        self.policy["review"]["verdict_authors"] = ["fakebot"]

    def _restamp_body(self, head: str, approved: str, decision: str = "APPROVE",
                      session: str = "rev-stamp-1") -> str:
        text = (
            f"Verdict: {decision} @{head} (round 2/2 re-stamp, example-model high)\n"
            f"Re-stamp-Range: {approved}..{head}\n"
            + _indep_lines("other-model", "impl-stamp-1", session)
        )
        if decision == "APPROVE":
            text += f"\n\n{PHRASE_COS}"
        return text

    def _restamp_comment(self, head: str, approved: str, **kwargs) -> dict:
        return _comment(self._restamp_body(head, approved, **kwargs), login="fakebot")

    def _base_comments(self) -> list[dict]:
        return [
            _counted(self.SHA_A, 1, login="fakebot", implementer_model="other-model"),
            _counted(self.SHA_B, 2, decision="APPROVE", login="fakebot",
                     implementer_model="other-model"),
        ]

    def _check(self, comments: list[dict], head: str, *extra: str,
               tier: str = "T1", prior_comments: list[dict] | None = None) -> tuple[int, str, str]:
        return _check_cli(comments, head=head, tier=tier, policy=self.policy,
                          prior_comments=prior_comments, extra=extra)

    def test_restamp_granted_after_round_two_approve(self) -> None:
        code, out, _ = self._check(self._base_comments(), self.SHA_C, "--restamp")
        self.assertEqual((code, out), (0, "ok round=2 cap=2"))

    def test_restamp_refused_after_revise(self) -> None:
        comments = [
            _counted(self.SHA_A, 1, login="fakebot"),
            _counted(self.SHA_B, 2, decision="REVISE", login="fakebot"),
        ]
        code, out, _ = self._check(comments, self.SHA_C, "--restamp")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_refused"))

    def test_restamp_refused_for_cap_four(self) -> None:
        comments = [
            _counted(self.SHA_A, 1, cap=4, login="fakebot", implementer_model="other-model"),
            _counted(self.SHA_B, 2, cap=4, decision="APPROVE", login="fakebot",
                     implementer_model="other-model"),
        ]
        code, out, _ = self._check(comments, self.SHA_C, "--restamp", tier="T3")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_refused"))

    def test_restamp_refused_before_cap(self) -> None:
        comments = [_counted(self.SHA_A, 1, login="fakebot")]
        code, out, _ = self._check(comments, self.SHA_C, "--restamp")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_refused"))

    def test_restamp_refused_when_action_not_self(self) -> None:
        self.policy["actions"]["post-approve-restamp"] = "morgan"
        code, out, _ = self._check(self._base_comments(), self.SHA_C, "--restamp")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_refused"))

    def test_restamp_refused_for_sibling_approve(self) -> None:
        code, out, _ = self._check([], self.SHA_C, "--restamp",
                                   prior_comments=self._base_comments())
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_refused"))

    def test_restamp_revise_escalates(self) -> None:
        comments = self._base_comments() + [
            self._restamp_comment(self.SHA_C, self.SHA_B, decision="REVISE")
        ]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_escalate"))

    def test_second_restamp_escalates(self) -> None:
        comments = self._base_comments() + [
            self._restamp_comment(self.SHA_B, self.SHA_A),
            self._restamp_comment(self.SHA_C, self.SHA_B, session="rev-stamp-2"),
        ]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_escalate"))

    def test_restamp_same_head_is_unchanged(self) -> None:
        comments = self._base_comments() + [self._restamp_comment(self.SHA_C, self.SHA_B)]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("unchanged_sha"))

    def test_restamp_invalid_record_stops(self) -> None:
        bad = self._restamp_comment(self.SHA_C, self.SHA_B)
        bad["body"] = bad["body"].replace(
            f"Re-stamp-Range: {self.SHA_B}..{self.SHA_C}\n", "")
        comments = self._base_comments() + [bad]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))

    def test_ignored_restamp_stops(self) -> None:
        ignored = self._restamp_comment(self.SHA_C, self.SHA_B)
        ignored["body"] = ignored["body"].replace("other-model", "example-model")
        comments = self._base_comments() + [ignored]
        code, out, err = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))
        self.assertIn("same_model", err)

    def test_reused_session_restamp_stops(self) -> None:
        reused = self._restamp_comment(self.SHA_C, self.SHA_B, session="rev-base-2")
        comments = [
            _counted(self.SHA_A, 1, login="fakebot", implementer_model="other-model"),
            _counted(self.SHA_B, 2, decision="APPROVE", login="fakebot",
                     implementer_model="other-model", review_session="rev-base-2"),
            reused,
        ]
        code, out, err = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))
        self.assertIn("reused_session", err)

    def test_restamp_refused_for_extra_revise_two_of_two(self) -> None:
        comments = self._base_comments() + [
            _counted("d" * 40, 2, decision="REVISE", login="fakebot",
                     implementer_model="other-model"),
        ]
        code, out, _ = self._check(comments, self.SHA_C, "--restamp")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_refused"))

    def test_restamp_refused_for_reused_head(self) -> None:
        code, out, _ = self._check(self._base_comments(), self.SHA_B, "--restamp")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_refused"))

    def test_restamp_range_start_differs_from_base_approve_stops(self) -> None:
        comments = self._base_comments() + [
            self._restamp_comment(self.SHA_C, self.SHA_A)
        ]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))

    def test_extra_verdict_outside_base_rounds_stops(self) -> None:
        comments = self._base_comments() + [
            _counted("d" * 40, 1, login="fakebot", implementer_model="other-model"),
            self._restamp_comment(self.SHA_C, self.SHA_B),
        ]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))

    def test_recorded_restamp_with_sibling_base_approve_stops(self) -> None:
        comments = [self._restamp_comment(self.SHA_C, self.SHA_B)]
        code, out, _ = self._check(comments, self.SHA_C,
                                   prior_comments=self._base_comments())
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))

    def test_recorded_restamp_base_revise_two_of_two_stops(self) -> None:
        comments = [
            _counted(self.SHA_A, 2, decision="REVISE", login="fakebot",
                     implementer_model="other-model"),
            _counted(self.SHA_B, 2, decision="APPROVE", login="fakebot",
                     implementer_model="other-model"),
            self._restamp_comment(self.SHA_C, self.SHA_B),
        ]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))

    def test_recorded_restamp_base_shas_shared_stops(self) -> None:
        comments = [
            _counted(self.SHA_B, 1, login="fakebot", implementer_model="other-model"),
            _counted(self.SHA_B, 2, decision="APPROVE", login="fakebot",
                     implementer_model="other-model"),
            self._restamp_comment(self.SHA_C, self.SHA_B),
        ]
        code, out, _ = self._check(comments, self.SHA_C)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))

    def test_recorded_restamp_head_on_round_one_sha_stops(self) -> None:
        comments = self._base_comments() + [
            self._restamp_comment(self.SHA_A, self.SHA_B)
        ]
        code, out, _ = self._check(comments, self.SHA_A)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_invalid"))

    def test_new_head_after_restamp_escalates(self) -> None:
        comments = self._base_comments() + [self._restamp_comment(self.SHA_C, self.SHA_B)]
        code, out, _ = self._check(comments, "d" * 40)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_escalate"))

    def test_repeated_restamp_request_escalates(self) -> None:
        comments = self._base_comments() + [self._restamp_comment(self.SHA_C, self.SHA_B)]
        code, out, _ = self._check(comments, self.SHA_C, "--restamp")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_escalate"))

    def test_lint_verdict_rejects_malformed_restamp(self) -> None:
        text = self._restamp_body(self.SHA_C, self.SHA_B).replace(
            f"Re-stamp-Range: {self.SHA_B}..{self.SHA_C}\n", "")
        code, _, err = _run("lint-verdict", text)
        self.assertEqual(code, 1)
        self.assertIn("Re-stamp-Range", err)
        huge = "9" * 5000
        overlong = self._restamp_body(self.SHA_C, self.SHA_B).replace(
            "round 2/2", f"round {huge}/2", 1)
        code, _, err = _run("lint-verdict", overlong)
        self.assertEqual(code, 1)
        self.assertIn("does not parse", err)

    def test_format_restamp_without_independence_labels_exits_two(self) -> None:
        code, _, err = _run(
            "format-verdict", "APPROVE", self.SHA_B, "2", "--tier", "T1",
            "--restamp-from", self.SHA_A,
        )
        self.assertEqual(code, 2)
        self.assertIn("independence", err)

    def test_morgan_ok_does_not_override_restamp_stop(self) -> None:
        comments = self._base_comments() + [
            self._restamp_comment(self.SHA_C, self.SHA_B, decision="REVISE")
        ]
        code, out, _ = self._check(comments, self.SHA_C, "--morgan-ok")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("restamp_escalate"))

    def test_small_t3_restamp_skips_cos_note(self) -> None:
        from unittest import mock

        comments = [
            _counted(self.SHA_A, 1, cap=2, login="fakebot", implementer_model="other-model"),
            _counted(self.SHA_B, 2, cap=2, decision="APPROVE", login="fakebot",
                     implementer_model="other-model"),
        ]
        # The base rounds are the cap-2 pair a re-stamp requires. Without
        # --restamp this small T3 round-3 check needs the Linear CoS note;
        # the re-stamp path returns before that check, with no LINEAR_API_KEY.
        with mock.patch.dict("os.environ", {}, clear=True):
            code, out, _ = self._check(comments, self.SHA_C, "--restamp",
                                       "--label", "small", tier="T3")
        self.assertEqual((code, out), (0, "ok round=2 cap=2"))

    def test_format_and_lint_restamp(self) -> None:
        code, out, err = _run(
            "format-verdict", "APPROVE", self.SHA_B, "2", "--tier", "T1",
            "--restamp-from", self.SHA_A,
            "--reviewer-model", "example-model",
            "--implementer-model", "other-model",
            "--implementer-session", "impl-stamp-1",
            "--review-session", "rev-stamp-1",
        )
        self.assertEqual((code, err), (0, ""))
        self.assertIn("(round 2/2 re-stamp, example-model)", out.splitlines()[0])
        self.assertIn(f"Re-stamp-Range: {self.SHA_A}..{self.SHA_B}", out)
        self.assertEqual(_run("lint-verdict", out), (0, "", ""))
        self.assertEqual(rp.lint_restamp(out), [])
        for bad_args in (
            ("--restamp-from", self.SHA_B),          # same SHA
            ("--restamp-from", "abc123"),            # not 40-hex
        ):
            code, _, err = _run(
                "format-verdict", "APPROVE", self.SHA_B, "2", "--tier", "T1",
                "--reviewer-model", "example-model",
                "--implementer-model", "other-model",
                "--implementer-session", "impl-stamp-1",
                "--review-session", "rev-stamp-1", *bad_args,
            )
            self.assertEqual(code, 2, bad_args)
            self.assertTrue(err.startswith("review_policy:"))
        code, _, err = _run(
            "format-verdict", "APPROVE", self.SHA_B, "1", "--tier", "T1",
            "--restamp-from", self.SHA_A,
            "--reviewer-model", "example-model",
            "--implementer-model", "other-model",
            "--implementer-session", "impl-stamp-1",
            "--review-session", "rev-stamp-1",
        )
        self.assertEqual(code, 2)

    def test_restamp_marker_ignores_prefix_case(self) -> None:
        body = self._restamp_body(self.SHA_C, self.SHA_B)
        lowered = body.replace("Verdict:", "verdict:", 1)
        self.assertTrue(rp.is_restamp(lowered))
        upper = body.replace("re-stamp", "RE-STAMP", 1)
        self.assertTrue(rp.is_restamp(upper))
        self.assertFalse(rp.is_restamp(body.replace("re-stamp", "re-stamp final", 1)))
        self.assertFalse(rp.is_restamp(
            f"Verdict: APPROVE @{self.SHA_C} (round 2/2, example-model high)"))

    def test_plain_check_round_unchanged(self) -> None:
        comments = [
            _counted("aaaaaaa", 1, login="fakebot", implementer_model="other-model"),
            _counted("ccccccc", 2, login="fakebot", implementer_model="other-model"),
        ]
        code, out, err = _check_cli(comments, head="ddddddd", policy=self.policy)
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("cap_plus_one_needs_morgan round=3 cap=2"))
        code, out, _ = _check_cli(comments, head="ddddddd", policy=self.policy,
                                  extra=("--morgan-ok",))
        self.assertEqual((code, out), (0, "ok round=3 cap=2"))


if __name__ == "__main__":
    unittest.main()
