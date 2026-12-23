# Review cap and autonomy tiers (v1)

The numbers and action names live in one file:
`docs/shared/policy/review-autonomy.json`. This page explains them and does
not repeat them. `scripts/review_policy.py` is the only code that reads the
file. Change the JSON, not this page, when a tier number or cap changes.
The caught-twice-to-CI rule below is prose review guidance. It is not a JSON
tier or cap, and `scripts/review_policy.py` does not read it.

## Review cap

- Each review round is a fresh session. Line 1 names that session's reviewer
  model. With no `--reviewer-model` flag, `format-verdict` prints `review.model`
  from the JSON.
- The cap comes from the PR `Tier:` (T0–T3, see **Tier scale** in
  `docs/shared/repo-standards-practice.md`). A PR is "small" when it is a
  small tier or carries a small label; a small PR uses the small cap.
- **Rounds are counted per Linear ticket** (`GMA-123` from the PR `Linear:`
  line), not per PR. A superseding PR for the same ticket inherits prior
  verdicts from other PRs on that ticket (`check-round --pr` searches with
  `gh search prs` in the repo, then loads each candidate with `gh pr view`).
  Repeatable `--prior-pr-json` snapshots merge with live `--pr` sibling
  lookup (they do not replace it).
- `check-round` requires a ticket: one id on `Linear:` (multiple ids on one
  line or multiple `Linear:` lines with different ids → `ticket_ambiguous`).
  With no `Linear:` line, a single `GMA-###` token in the body may be used.
- No new round on an unchanged head SHA.
- **One extra round per ticket** (any tier): at base cap, Morgan may approve
  one cap+1 round per ticket (`review-cap-plus-one` in the JSON). The extra
  round is recorded when a verdict has `round` greater than that verdict's
  recorded `cap` (for example round 3/2). That sticks across tier changes: a
  later tier with a higher base cap still returns
  `cap_exception_refused_replan` for every new SHA. A second extra-round
  request on the same ticket stops the same way (re-plan needed).
  **T3 round 5** (the cap+1 round when cap is 4): Morgan's `--morgan-ok` is not
  enough alone. The Linear issue must also carry a **CoS extra-round note**
  comment. The comment's first non-empty line must start with
  `CoS extra-round note` (see `t3_round5_cos_note` in the JSON), and the body
  must include the phrase `Tom still wants this plan`. A valid CoS note without
  `--morgan-ok` returns `cap_plus_one_needs_morgan`; a missing or invalid note
  returns `t3_round5_needs_cos_note`. Comments
  come from `--linear-comments-json` (tests/offline) or a live Linear GraphQL
  fetch when `LINEAR_API_KEY` is set (never commit or log the key). If comments
  cannot be loaded, the status is `linear_error`.
- The verdict comment's first line is
  `Verdict: APPROVE|REVISE @sha (round N/cap[, optional suffix], model)`
  (decision is case-insensitive; stored as uppercase).
- The model is a named reviewer model. A banned placeholder is `n/a`, `none`,
  `unknown`, or `direct`.
- A verdict counts when the author login is listed in `review.verdict_authors`
  and the body has the three labels `Implementer-Model:`,
  `Implementer-Session:`, and `Review-Session:` at line start.
- An independent review is a fresh local session on a different model than the
  implementer. This check accepts only that review.
- The review session differs from every implementer session. One review
  session counts once per ticket.
- A comment whose `createdAt` is before `review.independence_cutoff` needs only
  the author check.
- An ignored verdict is out of the round count. `check-round` prints one
  stderr warning. The exit code stays the same. A verdict that is ignored is
  not a stamp. It cannot approve a merge.

```bash
python3 scripts/review_policy.py cap --tier T1 [--label small]
python3 scripts/review_policy.py check-round --tier T1 --pr 123   # exit 0 ok, 3 stop
python3 scripts/review_policy.py format-verdict APPROVE <sha> 1 --tier T1
python3 scripts/review_policy.py format-verdict APPROVE <sha> 1 --tier T1 \
  --implementer-model <implementer model id> \
  --implementer-session <implementer session id> \
  --review-session <fresh review session id>
python3 scripts/review_policy.py format-verdict APPROVE <sha> 1 --tier T1 \
  --reviewer-model qwen4-max \
  --implementer-model <implementer model id> \
  --implementer-session <implementer session id> \
  --review-session <fresh review session id>
python3 scripts/review_policy.py lint-verdict "Verdict: ..."
```

`check-round` prints `ok`, `unchanged_sha`,
`cap_exception_refused_replan`, `cap_plus_one_needs_<approver>`,
`cap_reached` (only when the ticket is past cap+1 without a recorded
exception),
`ticket_missing`, `ticket_ambiguous`, `ticket_invalid`, `ticket_mismatch`,
`ticket_siblings_required`, `gh_error`, `gh_search_limit`, `linear_error`, or
`t3_round5_needs_cos_note`. Anything but `ok` means stop and ask. Malformed
`Verdict:` first lines are warned on stderr and ignored. After the approver
OKs the extra round, rerun with `--morgan-ok` (and the CoS note for T3 round
5). Offline: pass repeatable `--prior-pr-json` sibling snapshots (required
with `--pr-json` alone when a ticket is present) and `--linear-comments-json`
when testing T3 round 5.

Merges: `merge_approver` reads the JSON. A must-fix blocks every merge. An
APPROVE merges by `merge-approved-pr` (or `merge-greenfield-poc-no-ci`). A
REVISE merges only when the PR is docs-only and the verdict used the last
allowed round.

## Caught-twice-to-CI rule

### Terms

- **Cold review**: an independent review by a reviewer who wrote none of the
  code under review, in a fresh session (the hub independent-review rule).
- **Mistake class**: the underlying failure, not the file or symbol. Same
  meaning as REPEAT in `triage-review-feedback`, including the same product
  family.
- **Caught twice**: the same mistake class is a confirmed FIX in a cold
  review, and the same class was already a confirmed FIX in an earlier cold
  review or triage on this repo or the same product family.
- **Mechanical check**: a type check, lint rule, test, or CI script that fails
  on a fixture that reproduces the old mistake and passes after the fix.

### The rule

> **Caught-twice-to-CI rule.** When a cold review catches the same mistake class twice, do not add prose to a skill, AGENTS.md, or a style guide as the fix for the class. The lane owner (Rook or Bo) asks Piper to open a T1 ticket to turn the class into a mechanical check: a type check, a lint rule, or a CI script. If the mechanical check fits in the current PR, add it in the same commit and link the ticket. If it does not fit, the T1 ticket tracks it, and the REPEAT item stays open until the check is on main. Use the strongest check that fits: types first, then lint, then a test or CI script. `tmg-wiki` is exempt (linter only). `arm` is out of scope (Defbits team).

### What the T1 ticket must contain

- The mistake class in one sentence.
- The two sightings (PR and review comment links).
- The proposed check level (type, lint, or CI script).
- The fixture that must fail before the fix.
- The repo.

## Autonomy tiers

Each action name in the JSON maps to one approver:

| Approver | Meaning |
| --- | --- |
| `self` | Tier 1. The agent acts, then tells the coordinator. |
| `morgan` | Tier 2. The coordinator (chief-of-staff agent) approves first. |
| `tom` | The owner keeps it. Only the owner's own words approve it. |

An action that is not in the JSON goes to the owner. The legacy action name
`review-cap-plus-one-small` is accepted as an alias for `review-cap-plus-one`.

```bash
python3 scripts/review_policy.py approver review-cap-plus-one
```

## CI

Advisory only. `scripts/advisory_pr_body_format.py` warns when the PR
`Tier:` value is not a policy tier. It never fails the job.
