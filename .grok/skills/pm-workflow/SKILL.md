---
name: pm-workflow
description: Tracker-write ownership and handoff contracts for a tracked project - the project manager agent is the sole tracker writer, closeout and decision handoffs arrive the same turn, roadmaps stay current, and a nightly audit checks the tracker against ground truth.
metadata:
  short-description: Single-writer tracker workflow
---

# pm-workflow

Triggers on a merge, deploy, new ticket, blocker, or scope change on a tracked project, or when the project manager agent keeps the tracker and roadmaps current.

## Quick Start

1. Read `references/source.md` before acting.
2. Only the project manager agent writes to the tracker; everyone else sends a handoff, priority for closeouts and owner decisions.
3. Copy SHAs and times from the host after the fact; every record names a durable link (tracker, PR comment, or wiki path), never a scratch path.
4. Owner asks carry needs-owner-yes; the nightly audit checks closeouts, decision comments, and verdicts at head SHA.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
