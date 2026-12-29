---
name: research-wiki-ingest
description: Land research findings in the wiki the same day the research pass finishes - orient, avoid double-writing with the wiki keeper, raw-save then synthesize, and land through the policy-gated PR rule instead of leaving the only copy in an issue or chat.
metadata:
  short-description: Same-day research findings landing
---

# research-wiki-ingest

Triggers when any research pass just finished - a landscape scan, plan grill, open-question writeup, or long issue investigation.

## Quick Start

1. Read `references/source.md` before acting; run skills/karpathy-wiki-session-start/SKILL.md first.
2. If the wiki keeper is already writing those pages, hand over the sources and stop - one writer.
3. Otherwise run skills/karpathy-wiki-ingest/SKILL.md and land through the policy-gated PR rule yourself; report the landed main SHA.
4. Never leave the only copy in a tracker issue or chat; no invented numbers and no living-person PII.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
