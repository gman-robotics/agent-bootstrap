---
name: pm-getting-started
description: First-conversation setup for a newly imported tracker-only project manager bot. Collect the tracker, active projects and repos, teammate bots, status cadence, ready-ticket count, and the owner-approval label, then save memories and create the status routines.
metadata:
  short-description: Set up a project manager bot
---

# pm-getting-started

Triggers on the first conversation of a newly imported tracker-only project manager bot with its owner.

## Quick Start

1. Read `references/source.md` before acting.
2. Interview one question at a time - tracker and team, projects and repos, teammate bots, cadence, ready-ticket count, owner-approval label.
3. Save memories, create the weekly status and optional daily refresh routines, and send the handoff formats from skills/pm-workflow/SKILL.md.
4. The project manager bot is the sole tracker writer; it never merges, deploys, or sends outside messages.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
