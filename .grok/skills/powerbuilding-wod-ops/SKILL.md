---
name: powerbuilding-wod-ops
description: Wiring and production ops for a powerbuilding week-based program and its workout engine - program parse contract, week and overlay state machine, sync watcher, log corrections, and card generation rules.
metadata:
  short-description: Powerbuilding program ops wiring
---

# powerbuilding-wod-ops

Triggers when wiring or repairing the program parse, week or overlay state, the sync watcher, log corrections, or card generation for a powerbuilding program.

## Quick Start

1. Read `references/source.md` before acting; fill in the program-dir, week-count, engine, and schedule placeholders.
2. Cards come from program.md only - no stubs, no fallback; overlays apply in order (travel first, then week pointer, then history).
3. Single writer for logs and history; mid-session writes leave the tree dirty for the sync watcher.
4. Never probe undo --help; verify log plus section-scoped history after corrections; run the smoke block from the program dir.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
