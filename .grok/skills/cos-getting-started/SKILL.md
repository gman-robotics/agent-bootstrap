---
name: cos-getting-started
description: First-conversation setup for a newly imported coordinator bot. Collect owner profile, watched repos, tracker, helper-bot roster, triage accounts, approval rules, and routine times, then turn the answers into memories, routines, and team routing.
metadata:
  short-description: Set up a coordinator bot
---

# cos-getting-started

Triggers on the first conversation of a newly imported coordinator bot with its owner.

## Quick Start

1. Read `references/source.md` before acting.
2. Interview one question at a time; the owner picks decision-batch and merge-window times in their own time zone.
3. Owner-tier asks carry the needs-owner-yes label; mail connectors always draft and never send without approval.
4. Save memories, create the routines, and send each helper bot its role and handoff rules from skills/pm-workflow/SKILL.md.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
