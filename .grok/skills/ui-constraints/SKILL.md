---
name: ui-constraints
description: Opinionated design constraints for designing or reviewing UI so small pieces stay coherent - defaults for labels, targets, and spacing, connect and auth screen rules, and an anti-slop reject list. Does not implement.
metadata:
  short-description: Coherent UI design constraints
---

# ui-constraints

Triggers when designing or reviewing interface work - labels, touch targets, layout defaults, connect or auth screens, or an anti-slop check.

## Quick Start

1. Read `references/source.md` before acting.
2. Apply the defaults - labels above inputs, one obvious primary button, 44px touch targets, native controls first.
3. Auth and connect screens do one job; reject the anti-slop list (purple gradients, glow orbs, stock feature grids).
4. This skill does not implement production code.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
