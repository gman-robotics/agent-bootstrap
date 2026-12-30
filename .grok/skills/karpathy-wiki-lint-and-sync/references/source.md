---
name: karpathy-wiki-lint-and-sync
description: "Maintenance pass for a Karpathy-style LLM wiki after edits or on a hygiene run. Run the repo lint and autofix tooling, repair broken or orphan wikilinks, verify index integrity, and land the clean tree through the policy-gated PR rule."
version: 1.0.0
---

# karpathy-wiki-lint-and-sync

**Purpose**
Keep `<wiki-repo>` consistent after edits or on a scheduled hygiene run: lint clean, links intact, index complete, changes landed through the gate.

**Trigger**
After wiki edits, or on a maintenance pass owned by `<wiki-keeper>` or assigned by `<coordinator>`.

## Fill in before use

- `<wiki-repo>` — the wiki git repository (`SCHEMA.md`, `index.md`, `log.md`).
- `<wiki-tooling>` — the repo's own scripts, when present: a wikilink autofix wrapper, an ingest-complete wrapper (index rebuild + canonical lint + commit), a lint gate check, and the authoritative lint queries (for example `_meta/lint.py`).
- `<wiki-keeper>` — the agent that owns wiki hygiene, when one exists.
- `<coordinator>` — routes escalations and items left for a human.
- `<owner>` — the human who can say draft or do not merge.

## Steps

1. Run `skills/karpathy-wiki-session-start/SKILL.md` if not already done.
2. Prefer `<wiki-tooling>` when present: run the autofix wrapper first, then the authoritative lint, then the gate check. Fix everything flagged; re-run until clean.
3. If the scripts cannot run in this environment, manually check:
   - Pages missing from `index.md`
   - Broken `[[wikilinks]]` and orphans
   - Frontmatter missing fields or bad `type`
   - Tags not in the SCHEMA taxonomy
   - Stale `updated` on pages you touched
4. Never "fix" `index.md` or `log.md` by rewriting the whole file from a shell one-liner. Use targeted patches with enough context.
5. If a file was accidentally truncated, restore it from git (`git checkout HEAD -- <path>`) before continuing.
6. Verify file sizes and counts after writes, especially `index.md`.

## Landing rule (policy-gated)

Every change to `<wiki-repo>` lands through a PR, never a direct push to main. This applies equally to your own edits and to packs handed over by other agents. The repo's own agent contract may add gates; follow it when present. The default gate is `<wiki-tooling>` lint (or the manual checks above when the scripts cannot run): once the gate passes, squash-merge the PR yourself and report the landed main SHA and PR number. No separate review stamp is required by default. Skip landing only when `<owner>` explicitly says draft or do not merge. Merge latest `origin/main` into the branch first (no force-push); resolve mechanical index or log conflicts and stop only for a real content conflict.

## Report back

Lint counts (broken links, orphans), files changed, whether the change landed (main SHA and PR number) or was left open, and any items left for `<coordinator>` or a human.

*Last updated: 2026-12-29*
