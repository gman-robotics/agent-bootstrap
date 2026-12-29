---
name: karpathy-wiki-session-start
description: Orientation gate at the start of any Karpathy-style LLM wiki task. Confirm the wiki repo, read the agent contract, schema, index, and log, internalize the hard rules, and decide ingest-only versus act before touching pages.
metadata:
  short-description: Orient before any wiki work
---

# karpathy-wiki-session-start

Triggers at the start of any Karpathy-style LLM wiki task, before reading or writing pages.

## Quick Start

1. Read `references/source.md` before acting.
2. Confirm the wiki repo root and remote; read AGENTS.md, SCHEMA.md, index.md, and recent log.md in order.
3. Internalize the hard rules - append-only raw/, frontmatter plus two wikilinks per page, index listing, updated bumps, log entries, SCHEMA tags.
4. Default to ingest-only unless explicitly asked to act; report a one-line ready note.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
