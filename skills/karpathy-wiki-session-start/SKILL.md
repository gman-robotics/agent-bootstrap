---
name: karpathy-wiki-session-start
description: "Orientation gate at the start of any Karpathy-style LLM wiki task. Confirm the wiki repo, read the agent contract, schema, index, and log, internalize the hard rules, and decide ingest-only versus act before touching pages."
version: 1.0.0
---

# karpathy-wiki-session-start

**Purpose**
Orient before any wiki work on `<wiki-repo>`: a Karpathy-style compiled markdown knowledge base with `SCHEMA.md`, `index.md`, and `log.md`. One orientation pass prevents duplicate pages, schema drift, and lost history.

**Trigger**
The start of any Karpathy-style LLM wiki task, before reading or writing pages.

## Fill in before use

- `<wiki-repo>` — the wiki git repository and its remote; confirm the exact root before any write.
- `<wiki-tooling>` — the repo's own lint and maintenance scripts, when present.
- `<wiki-keeper>` — the agent that owns wiki hygiene, when one exists.
- `<owner>` — the human who can change intent from ingest to act.

## Before any wiki work

1. Confirm the target `<wiki-repo>` git root and remote repository.
2. Read, in order:
   - `AGENTS.md` (agent contract, if present)
   - `SCHEMA.md` (types, tags, thresholds, frontmatter)
   - `index.md` (catalog; scan for duplicates before creating pages)
   - Recent entries in `log.md` (what just happened)
3. For project or status work, also read `projects/active-projects.md` and `tracking/standup.md` when they exist.
4. Internalize the hard rules:
   - `raw/` is append-only for new sources; never rewrite existing raw files
   - Every page: YAML frontmatter, at least 2 `[[wikilinks]]`, listed in `index.md`
   - Bump `updated` on every touched page
   - Append every meaningful action to `log.md`
   - Tags must exist in the SCHEMA taxonomy; add to SCHEMA first if needed
   - Page thresholds: create when 2+ sources or central to one; do not page passing mentions; split pages around 200+ lines; archive superseded pages to `_archive/`
5. Decide intent: **ingest** (add information only) vs **act** (do something the content describes). Default to ingest-only unless explicitly asked to act.
6. Report a one-line ready note: wiki identity, last log date skimmed, and any blockers (missing files, auth).

## Landing rule (policy-gated)

Every change to `<wiki-repo>` lands through a PR, never a direct push to main. This applies equally to your own edits and to packs handed over by other agents. The repo's own agent contract may add gates; follow it when present. The default gate is `<wiki-tooling>` lint: fix everything flagged and re-run until clean, then squash-merge the PR yourself and report the landed main SHA and PR number. No separate review stamp is required by default. Skip landing only when `<owner>` explicitly says draft or do not merge. See `skills/karpathy-wiki-ingest/SKILL.md` and `skills/karpathy-wiki-lint-and-sync/SKILL.md` for the full landing steps and the manual fallback checks when scripts cannot run.

## Do not

- Skip SCHEMA, index, or log on "quick" edits
- Create pages without checking `index.md` for an existing entity or concept
- Treat project board noise as research entities without placing them under `projects/`

*Last updated: 2026-12-29*
