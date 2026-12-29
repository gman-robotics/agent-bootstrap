---
name: karpathy-wiki-lint-and-sync
description: Maintenance pass for a Karpathy-style LLM wiki after edits or on a hygiene run. Run the repo lint and autofix tooling, repair broken or orphan wikilinks, verify index integrity, and land the clean tree through the policy-gated PR rule.
metadata:
  short-description: Lint and sync the LLM wiki
---

# karpathy-wiki-lint-and-sync

Triggers after wiki edits or on a maintenance pass owned by the wiki keeper.

## Quick Start

1. Read `references/source.md` before acting; run skills/karpathy-wiki-session-start/SKILL.md first.
2. Prefer the repo tooling - autofix wrapper, authoritative lint, gate check; use the manual checks when scripts cannot run.
3. Patch index.md and log.md with targeted edits only; restore accidental truncations from git before continuing.
4. Land through the policy-gated PR rule and report lint counts, files changed, and the landed main SHA.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
