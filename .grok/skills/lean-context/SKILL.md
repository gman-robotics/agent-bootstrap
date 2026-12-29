---
name: lean-context
description: Keep agent context small with rg, jq, markitdown, and trafilatura slices plus the box operational rules - file-backed large results, narrow server-side filters first, capped noisy output, no polling, reused fetches, and evidence fields never filtered away.
metadata:
  short-description: Lean context extraction
---

# lean-context

Triggers on large logs, docs, HTML/PDF, or JSON blobs where full dumps would crowd the transcript.

## Quick Start

1. Read `references/source.md` before extracting.
2. Run `bash scripts/box-tools.sh --check` to see which CLI helpers are present.
3. Use rg/jq/markitdown/trafilatura for slices; write long extracts to files, not chat.
4. Ask narrowly with the API's own filters first; write big results to a file and filter with jq; cap noisy output; no polling; reuse this run's fetches; keep evidence fields (SHA, state, timestamp, URL).

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
