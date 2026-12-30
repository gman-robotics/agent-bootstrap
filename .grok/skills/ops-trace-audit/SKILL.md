---
name: ops-trace-audit
description: Ground-truth sweep of claimed agent actions by an ops auditor. Scatter to gather claims from live systems, gather to score each claim against artifacts, deepen only on misses. Report misses and counts to the coordinator; never assign work, implement, or merge.
metadata:
  short-description: Ground-truth claim audit sweep
---

# ops-trace-audit

Triggers on the agreed audit cadence or an ad-hoc sweep the coordinator wakes; not for product QA fixtures or assigning work.

## Quick Start

1. Read `references/source.md` before acting.
2. Name the rounds - scatter (gather claims yourself), gather (score against live artifacts, one-to-one for gaps), deepen (misses only).
3. Run the durable-record checks (a)-(d) - owner decisions, verdicts at head SHA, approved plans, no scratch-only records.
4. Report findings only to the coordinator with counts; never assign work, blast a group, merge, or treat a pass as permission to ship.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
