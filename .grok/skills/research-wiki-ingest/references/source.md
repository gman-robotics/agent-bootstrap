---
name: research-wiki-ingest
description: "Land research findings in the wiki the same day the research pass finishes: orient, avoid double-writing with the wiki keeper, raw-save then synthesize, and land through the policy-gated PR rule instead of leaving the only copy in an issue or chat."
version: 1.0.0
---

# research-wiki-ingest

**Purpose**
Make every research pass durable: findings land in `<wiki-repo>` the same day, not only in tracker issues or chat.

**Trigger**
Any research pass just finished: a landscape scan, an adversarial plan grill, an open-question writeup, a vendor lock-in note, or a long issue investigation.

## Fill in before use

- `<wiki-repo>` — the wiki git repository (`AGENTS.md`, `SCHEMA.md`, `index.md`, `log.md`).
- `<wiki-keeper>` — the agent that owns wiki hygiene, when one exists.
- `<wiki-tooling>` — the repo's own lint and maintenance scripts, when present.
- `<owner>` — the human who can say draft or do not merge.

## Do

1. Run `skills/karpathy-wiki-session-start/SKILL.md`: confirm `<wiki-repo>`, read `AGENTS.md`, `SCHEMA.md`, `index.md`, recent `log.md`.
2. If `<wiki-keeper>` (or another local writer) is already writing those pages, do not also send a second writer. Hand over the sources and stop.
3. Otherwise send `<wiki-keeper>`, or run `skills/karpathy-wiki-ingest/SKILL.md` yourself: raw-save sources first, then synthesize, update index + log, and land through the landing rule below. Report the landed main SHA + pages (and PR number).
4. Do not leave the only copy in a tracker issue or in chat.

## Landing rule (policy-gated)

Every change to `<wiki-repo>` lands through a PR, never a direct push to main. This applies equally to your own ingests and to packs handed over by other agents. The repo's own agent contract may add gates; follow it when present. The default gate is `<wiki-tooling>` lint: fix everything flagged and re-run until clean, then squash-merge the PR yourself and report the landed main SHA and PR number. No separate review stamp is required by default. Skip landing only when `<owner>` explicitly says draft or do not merge. If the scripts cannot run in this environment, run the manual fallback checks in `skills/karpathy-wiki-ingest/SKILL.md`. Do not open a PR and wait for a merge ping — you close the gate yourself.

## Do not

- Invent numbers not in the source.
- Put living-person PII, private client facts, or secrets into wiki pages.

*Last updated: 2026-12-29*
