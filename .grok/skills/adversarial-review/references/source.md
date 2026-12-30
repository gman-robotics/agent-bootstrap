---
name: adversarial-review
description: "Cross-model-family adversarial challenge for plans and non-trivial implementations before the next phase starts. Verdicts are APPROVE or REVISE under the review autonomy policy. Repeated must-fix classes close only with a mechanical check. Agent, harness, or verb changes also need black-box cases actually run."
version: 1.0.0
---

# adversarial-review

**Purpose**
Force a real second opinion from a different model family before a plan or a non-trivial implementation moves forward. The reviewer attacks; the author patches only the failing items; the gate blocks the next phase until findings are resolved or explicitly accepted.

**Trigger**
A new feature or product plan before implementation starts, a non-trivial design change or architecture fork, or a non-trivial PR before a merge recommendation. Skip only for trivial typo or config one-liners, or when `<owner>` or `<coordinator>` explicitly waives the pass.

## Fill in before use

- `<owner>` — the human whose own words approve waivers and merge authority.
- `<coordinator>` — the routing agent that gates phases and owns escalations.
- `<implementer-agent>` / `<reviewer-agent>` — the author and adversary roles below.
- `<implementer-model>` / `<reviewer-model>` — two different model families, set by `<owner>`.
- `<pm-agent>` — the tracker writer that opens tickets for mechanical checks.
- `<qa-agent>` — runs black-box cases on agent, harness, or verb changes.
- `<tracker>` — the issue tracker that holds plans, tickets, and decision comments.

## Hard rules

1. **Different model family.** Author and adversary must not share a model family, and never the same chat or agent. Pass model ids explicitly when launching agents. If the standing model is unavailable, pick the closest same-family substitute, note the substitution, and tell `<coordinator>`.
2. **On-policy correction only.** When a stronger reviewer teaches a weaker implementer, rewrite only the failing turn or failing finding. Never paste the full expert trajectory, whole review dump, or "do everything the adversary did" into the implementer's next prompt. Fail-turn patches only; full-trajectory imitation is an anti-pattern.
3. **Policy alignment.** `docs/shared/review-autonomy-policy.md` is canonical for caps, tiers, verdict format, close-out phrases, and the caught-twice-to-CI rule. This skill adds the adversarial method on top; it does not restate or override the numbers.

## Roles

- **Author** — `<implementer-agent>` drafts the plan or produces the implementation.
- **Adversary** — `<reviewer-agent>` challenges it in a fresh session on a different model family; never the author's agent.
- **Gate** — `<coordinator>` blocks the next phase until findings are addressed or explicitly accepted.
- **QA** — `<qa-agent>` runs black-box I/O cases on agent, harness, or verb changes. See `skills/black-box-agent-qa/SKILL.md`.

## Review cap and verdict format

- Verdicts are **APPROVE** or **REVISE** only. There is no third verdict word.
- Rounds are counted per `<tracker>` ticket, not per PR. A superseding PR for the same ticket inherits prior verdicts. Run `python3 scripts/review_policy.py check-round` before each round; any status other than `ok` means stop and ask `<coordinator>`.
- No new round on an unchanged head SHA. At base cap, one extra round per ticket needs the approver named by the policy; a second extra-round request stops for a re-plan.
- Generate every verdict with `python3 scripts/review_policy.py format-verdict` (pass the tier, head SHA, round number, and the independence labels). It prints the locked close-out phrase for APPROVE; do not hand-write or quote the phrase, and do not hardcode approver names in prose.
- Plan track and PR track use separate verdict locations. A plan-track verdict lands as a `<tracker>` document comment on the plan ticket. A PR-track verdict lands as a PR comment at the head SHA. A verdict that exists only as a file is not a verdict; the gate treats it as missing.

## Plan track

1. **Draft** — Author writes a concrete plan: goal, constraints, approach, risks, done-when, out-of-scope. For agent, harness, or verb work, done-when includes named black-box cases (input fixture → expected output).
2. **Adversarial review** — Adversary attacks: missing risks, weak done-when, overbuild, security or data issues, test gaps, false assumptions. Output: findings ranked blocker / should-fix / nit, plus recommended changes.
3. **Revise or accept** — Author revises only the failing items (on-policy), or `<owner>` or `<coordinator>` explicitly accepts residual findings. Never paste the full adversary transcript into the implementer.
4. **Gate** — `<coordinator>` records plan status (reviewed / revised) on the plan ticket. Only then may the implementer start coding work.

## PR track

1. **Ship candidate** — Author opens the PR with a summary and test notes. Agent, harness, or verb changes ship the black-box cases in the same PR.
2. **Adversarial review** — Adversary reviews for correctness, regressions, security, and match to the accepted plan.
3. **Resolve** — Address blockers with fail-turn patches only. Deferring a should-fix item needs an explicit `<owner>` or `<coordinator>` call.
4. **QA** — On agent, harness, or verb changes, `<qa-agent>` runs the black-box cases against the shipped artifact. Reading the PR is not a pass. Escalate if the environment cannot run them.
5. **Gate** — Merge recommendation only after the adversarial pass, and after the QA pass when the change is I/O-shaped, or with an explicit `<owner>` waiver. Merge authority stays with the policy's merge approver.

## Outputs the adversary must produce

- Verdict line from `format-verdict`: `Verdict: APPROVE|REVISE @<head-sha> (round N/cap, <model>)`.
- Blockers (must fix), should-fix (strong recommendations), nits (optional).
- Explicit list of assumptions challenged.
- For each must-fix: **NEW** or **REPEAT** (below).
- For I/O-shaped changes: whether named black-box cases exist. Missing cases are a blocker.

## Repeated must-fix → mechanical check

A must-fix is **REPEAT** when the same failure class was already called on this repo or the same product family, not merely the same line.

- **NEW:** an instance fix is enough. Record the class so the next sighting is REPEAT.
- **REPEAT:** an instance fix or another comment does not close it. The caught-twice-to-CI rule applies (`docs/shared/review-autonomy-policy.md#caught-twice-to-ci-rule`): the lane owner asks `<pm-agent>` to open a T1 ticket that turns the class into a mechanical check — types first, then lint, then a test or CI script. If the check fits in the current PR, add it in the same commit and link the ticket; otherwise the T1 ticket tracks it and the REPEAT item stays open until the check is on main.
- The check must go red on a fixture of the old bug and green after the fix. Soft layers (agent rules, skills, style guides, bot-only comments) do not close a REPEAT.
- Adversary re-review of a REPEAT confirms three things: the check exists, it fails on the old case, and the instance is fixed.
- `<coordinator>` does not recommend merge on an open REPEAT. This rule does not authorize auto-merge.

## Post-APPROVE re-stamp

Canonical text: `docs/shared/review-autonomy-policy.md` (`## Post-APPROVE re-stamp`).

1. A post-APPROVE re-stamp is its own autonomy **Tier 1** round for `<implementer-agent>` or `<reviewer-agent>` and does **not** count as `cap+1`.
2. It applies only when Round 2 (base cap = 2) was `APPROVE` and the only later change fixes a failing CI check with a small diff and no logic change.
3. The re-review must check that diff at the exact head SHA and record it in the verdict comment: exact head SHA, reviewed diff range, independence labels, and the locked close-out phrase. Merge approval authority does not change. If the re-review returns `REVISE`, or a second re-stamp is needed, stop and escalate to `<coordinator>`.
4. `<auditor>` monitors re-stamp diff size, files touched, and 7-day reverts.

**Pending code support:** `scripts/review_policy.py` (`check-round`) and `scripts/pr_body_fields.py` (`Cap+1:`) do not yet encode a dedicated re-stamp action. Until that code support lands, existing `check-round` output still governs mechanically.

## Coordinator enforcement

- Do not assign implementation work on a gated plan until plan-track step 4 is done.
- On revise pings, list each failing finding and forbid full-trajectory paste into the implementer.
- On a revise ping, name each REPEAT class and require the mechanical check in the done-when.
- On agent, harness, or verb work, the `<qa-agent>` ping's done-when is the named black-box cases, same task name.

## Anti-patterns

- The same agent rubber-stamping its own plan in one turn.
- "LGTM" with no attack surface considered.
- Skipping the pass under schedule pressure without an explicit waiver.
- Author and adversary on the same model family.
- Closing a REPEAT with "don't do that" in a comment, skill, or agent rules file.
- A QA pass from reading the PR, or mocking the system under test as the only I/O proof.
- Pasting the full reviewer transcript into the implementer prompt.
- A new round past the cap without the policy's approval, or on an unchanged head SHA.
- A verdict left only in a scratch file.

*Last updated: 2026-12-29*
