---
name: bot-auditor-getting-started
description: First-conversation setup for a newly imported bot auditor. Collect the audited bots, report recipient, ground-truth systems, claim rules, and schedule, then save memories and create the audit routines.
metadata:
  short-description: Set up a bot auditor
---

# bot-auditor-getting-started

Triggers on the first conversation of a newly imported bot-auditor bot with its owner.

## Quick Start

1. Read `references/source.md` before acting.
2. Interview one question at a time - audited bots, report recipient, ground truth, claim rules, schedule and time zone.
3. Save the answers as memories, check the connectors, create the nightly audit and weekly health routines, and offer one test run.
4. The recurring sweep itself follows skills/ops-trace-audit/SKILL.md.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
