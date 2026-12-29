# Hub pull request body template (canonical)

Edit this file first. The GitHub template body starts at **`Tier:`** (not this H1). Header order is fixed (GMA-412 / arm rule): **Tier → Models → Linear → Summary → Gates**, then pstack (Poteto) principles, then evidence.

Install and verify `.github/PULL_REQUEST_TEMPLATE.md` in each repo (same commands in `create-verification-skill`, `maintain-verification-skill`, `create-repo-standards`, and `maintain-repo-standards`):

```bash
mkdir -p .github
python3 /path/to/agent-bootstrap/scripts/hub_pull_request_template.py copy --out .github/PULL_REQUEST_TEMPLATE.md
```

```bash
python3 /path/to/agent-bootstrap/scripts/hub_pull_request_template.py check --file .github/PULL_REQUEST_TEMPLATE.md
```

On agent-bootstrap itself, keep `.github/PULL_REQUEST_TEMPLATE.md` in sync with the `Tier:` body here (optional footer comment pointing at this file is allowed; `check` strips that footer).

---

Tier: T1
<!-- T0 small/docs/check-only; T1 module fix/feature; T2 cross-cutting; T3 infra/migration. Full table: docs/shared/repo-standards-practice.md -->

Models: qwen4-max implementer (OpenRouter), grok-4.7 planner, grok-reviewer (grok-4.7 high) review
<!-- Planner/reviewer/implementer models used on this PR -->

Linear: https://linear.app/gman-personal-projects/issue/GMA-000
<!-- Must be https://linear.app/... issue URL or `N/A` — never a Cursor store/box/sketch path -->

Summary:
<!-- One short paragraph: what changed and why -->

Gates:
<!-- Blocking ub-gates by default (UB_GATES_ADVISORY=0): real crapper/dryer/mutator results, or `N/A (hub Markdown)`; cite CI `ub-gates` at head SHA. Advisory only via run_ub_gates_report.sh. -->

## pstack (Poteto) principles cited

<!-- Name headings from skills/pstack-principles/SKILL.md (example: prove-it-works, sequence-verifiable-units). At least one for non-trivial PRs. -->

- prove-it-works:

## Verification evidence

<!-- Commands + exit codes; link heavy logs instead of pasting -->
<!-- GMA-760 runtime lines: replace each empty value with `<seconds>s (baseline <seconds>s on main <short-sha>)`, measured on this machine in this session; the baseline is the same command on origin/main. Allowed: `N/A (no build step)` on the build line; `N/A (docs-only)` on both lines. Blocking: scripts/check_pr_body_runtime.py fails on missing lines, regressions over 25%, or a repo budget in docs/shared/policy/runtime-budget.json. -->

- `python3 -m unittest discover -s tests` — exit 0
- Local test runtime:
- Local build runtime:

## Blast radius

<!-- What could this change break, and who depends on it? See skills/blast-radius/SKILL.md. Docs-only PRs: write `N/A (docs-only)`. Required: ub-gates fails if this section is missing or empty. -->

- [ ] Blast radius considered (`skills/blast-radius/SKILL.md`) for non-docs diffs

## Checklist

- [ ] Tests or verify skill run recorded above
- [ ] PR body matches `standards-<repo>` when that skill exists in this repo

## Process fields

<!-- GMA-783 advisory process fields (scripts/pr_body_fields.py). Report-only: warnings never fail the job. Fill Plan-doc and Lesson on every new PR. -->

Plan-doc:
<!-- Linear document URL: https://linear.app/<org>/document/<slug> — the plan must exist before the first commit -->

Lesson:
<!-- A lesson link (https URL with a path) or `none: <reason>` with a real reason -->

<!-- Round and decision fields. Each example line below holds only the value. To use a line, copy it outside this comment and replace the placeholders: N/cap with the current review round and the tier cap; <org>, <KEY-N>, and <id> with your Linear values.
Review-round: N/cap
Cap+1: https://linear.app/<org>/issue/<KEY-N>#comment-<id>
Tom-decision: https://linear.app/<org>/issue/<KEY-N>#comment-<id>
Review-round tells CI when to check Cap+1. Cap+1 is required when the round is over the cap; the Linear CoS note must be on this PR's Linear ticket. Tom-decision needs one distinct Linear comment link for each distinct card id cited in the body; it may be on another ticket. -->
