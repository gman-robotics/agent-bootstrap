---
name: powerbuilding-wod-session
description: Live workout session surface for a powerbuilding week-based program - today and tomorrow cards, set logging, undo and correct, close-out matrix, illness hard stop, and section-scoped history updates.
metadata:
  short-description: Live powerbuilding session logging
---

# powerbuilding-wod-session

Triggers during a live workout session - cards, set logging, undo or correct, close-out - against a powerbuilding program tree.

## Quick Start

1. Read `references/source.md` before acting; read .current-week from disk every session.
2. Tools own counters; re-read today's log after every log/undo/correct before reporting X/Y.
3. History updates are section-scoped only; recovery never merges into finisher; illness fever is a hard stop.
4. Short set ack plus Remaining card, no coaching essays mid-set; no mid-session git; never probe undo --help.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
