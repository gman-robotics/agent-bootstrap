---
name: blocker-walkthrough
description: Use when the owner asks to walk through open decisions or manual actions ('walk me through the blockers', 'actions-decisions'), or at a coordinator decision batch; screen by autonomy tier, ask one decision card at a time, and end with a live-checked manual-action list.
metadata:
  short-description: One-at-a-time blocker walkthrough
---

# blocker-walkthrough

Triggers on walk me through the blockers, actions-decisions, or a coordinator decision batch.

## Quick Start

1. Read `references/source.md` before acting.
2. Phase 0: collect the decisions that wait on the owner and keep only the autonomy Tier 3 items.
3. Phase 1: show one decision card at a time, with the answer options at the END of the message. Log each answer to the tracker through the project manager agent, then show the next card in the same turn.
4. Phase 2: list the manual actions that only the owner can do, after a live check.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
