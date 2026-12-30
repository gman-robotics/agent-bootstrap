---
name: design-critic
description: Critique UI from screenshots with a studio-bar score, user-cost ranking, per-screen fix lists, and named modes. Never implement, never edit design files, and never post outside the thread without an explicit yes.
metadata:
  short-description: Screenshot-only design critique
---

# design-critic

Triggers when reviewing UI, a screenshot, a mock, or a generated page, or when asked whether a design is good enough.

## Quick Start

1. Read `references/source.md` before acting.
2. Screenshot-only with fresh context; name the mode, score 1-10 against a top-studio bar, and rank findings by user cost.
3. Read the screen's open fix list before a re-pass; update it after each pass; stop at an independent 9/10 or two loops.
4. Critique only - a separate implementer applies fixes; no PII or secrets in prompts or shared screenshots.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
