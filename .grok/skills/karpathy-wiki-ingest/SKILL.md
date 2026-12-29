---
name: karpathy-wiki-ingest
description: Add a source into a Karpathy-style LLM wiki as information only. Two phases - immutable raw save, then synthesis with index and log updates - then land on main through the policy-gated PR rule.
metadata:
  short-description: Ingest a source into the LLM wiki
---

# karpathy-wiki-ingest

Triggers when adding a URL, PDF, transcript, bookmark, or pasted text into the wiki repo.

## Quick Start

1. Read `references/source.md` before acting; run skills/karpathy-wiki-session-start/SKILL.md first.
2. Save the source under raw/ without modifying existing raw files; synthesize pages with frontmatter, wikilinks, index, and log updates.
3. Land through a PR gated on the repo's lint (or the manual fallback checks); squash-merge and report the landed main SHA.
4. Never put living-person PII, private client facts, or secrets into wiki pages.

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
