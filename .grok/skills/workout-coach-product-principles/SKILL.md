---
name: workout-coach-product-principles
description: Product principles for an LLM workout companion grounded in a markdown program and workout engine - tools own counters, overlays are first-class, quiet mid-set UX, safe illness protocol, offline session path, and human-accepted reprogramming.
metadata:
  short-description: Workout companion product principles
---

# workout-coach-product-principles

Triggers when designing or implementing a workout companion product surface, or deciding which requests go to tools versus a model.

## Quick Start

1. Read `references/source.md` before acting.
2. Tools own counters and models narrate; cards, logging, and history go through the workout engine.
3. Non-negotiables - overlays first-class, quiet mid-set UX, easy corrections, fever hard stop, offline path, section-scoped history.
4. Multi-week reprogramming goes to a remote model plus human accept; program-changing decisions need the owner.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
