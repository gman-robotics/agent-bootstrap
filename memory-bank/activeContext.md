## Current Focus
**GMA-760 local runtime in PR proof** (2026-12-22, branch `bo/gma-760-runtime-proof`, plan Rev 3 approved): implementer added blocking `scripts/check_pr_body_runtime.py` + `docs/shared/policy/runtime-budget.json` (null budgets, tmg-wiki exempt) + unittest suite; runtime bullets and format comment in both PR templates; blocking step "PR body runtime (GMA-760)" in `ub-gates`; "Local runtime in PR proof" section in repo-standards-practice.md. Local checks pass: suite 613 OK (skipped=4), template check, verify-hub-ci, crapper, dryer, mutator 47/47 killed. Next: independent review, then PR per plan §6 rollout.

## Prior focus (recent)
- **GMA-759 caught-twice-to-CI rule** (2026-12-22, branch `rook/gma-759-caught-twice-ci`): rule added to `docs/shared/review-autonomy-policy.md` (prose guidance, no JSON tier) and aligned in `triage-review-feedback` 1.3.0, `correct` 1.0.1, `preservation-gate`, `skills/INDEX.md`, and exporter quick starts; T1-ticket path for REPEAT checks that do not fit the PR. All three black-box records pass (triage-review-feedback, correct, preservation-gate).
- **GMA-709 check-round Linear fetch** (2026-12-07, `dex/gma-709-check-round-linear-fetch`): exact-issue Linear GraphQL fetch, CoS header token match, malformed payloads → `linear_error`; PR #65 at `8b7773bc`.
- **GMA-676 review cap per ticket** (2026-12-07): PR #63 approved at `bcef1a54`; per-ticket rounds, Morgan cap+1, gh siblings — do not push `dex/gma-676-cap-per-ticket`.
- **T3 plan header** (2026-12-06, `dex/t3-plan-header`, PR #61): hub `t3-plan-template.md` + install script.
- **GMA-647 training-phase-selection** (2026-11-20): hub skill for training phase choice.
