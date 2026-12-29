---
name: adversarial-review
description: Cross-model-family adversarial challenge for plans and non-trivial implementations before the next phase starts, with APPROVE or REVISE verdicts under the review autonomy policy and mechanical checks for repeated must-fix classes.
metadata:
  short-description: Cross-model adversarial challenge gate
---

# adversarial-review

Triggers before implementing a new plan, at a non-trivial design fork, or before a merge recommendation on a non-trivial PR; skip only for trivial one-liners or an explicit owner or coordinator waiver.

## Quick Start

1. Read `references/source.md` before acting; `docs/shared/review-autonomy-policy.md` is canonical for caps, tiers, and close-out phrases.
2. Author and adversary must be different model families in fresh sessions; patch only failing findings, never paste the full adversary trajectory.
3. Verdicts are APPROVE or REVISE only, generated with scripts/review_policy.py format-verdict; rounds are counted per ticket, never on an unchanged head SHA.
4. A REPEAT must-fix closes only with a mechanical check (caught-twice-to-CI); agent/harness/verb changes also need black-box cases actually run.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
