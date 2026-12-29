---
name: route-choice
description: Judgment-based routing for a coordinator handing work to specialists - no scoring or gating layer on handoffs or incoming messages, routine status goes to the project manager agent, and decisions or blockers wake the coordinator directly.
metadata:
  short-description: Judgment-based work routing
---

# route-choice

Triggers when the coordinator hands work to a specialist or decides where a status update, decision, or blocker goes.

## Quick Start

1. Read `references/source.md` before acting.
2. Route by judgment across the specialist roster; nothing scores, gates, delays, or blocks handoffs or incoming agent messages.
3. Routine status goes to the project manager agent; decisions, blockers, and rule breaks wake the coordinator directly.
4. No archived shadow-routing tools or route traces; never log client PII or living-person family names.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
