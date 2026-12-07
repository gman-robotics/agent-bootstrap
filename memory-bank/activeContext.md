## Current Focus
**GMA-676 review cap per ticket** (2026-12-07, branch `dex/gma-676-cap-per-ticket`): `scripts/review_policy.py` counts rounds per Linear ticket; one cap exception per ticket; policy doc updated. PR open; do not self-merge.

## Prior Focus
**T3 plan header** (2026-12-06, branch `dex/t3-plan-header`, PR #61): Hub canonical `docs/shared/t3-plan-template.md`, `scripts/hub_t3_plan_template.py`, tests; repo-standards skills updated. T0 template/skill scope (not docs-only). arm untouched.

## Prior Focus
**GMA-647 training-phase-selection** (2026-11-20, branch `bo/training-phase-selection`): Add a generic hub skill with coaching principles for choosing the next training phase. Docs and skills only. Do not self-merge.

## Prior Focus
**GMA-410 follow-up** (2026-10-26, branch `dex/gma-410-followup`, PR #48): Blair REVISE on #47 — unified `Tier:` PR template copy + grok `source.md` sync test; CI green at `570319f`.

## Prior Focus
**GMA-410 agent harness files** (2026-10-26, PR #47 merged `3c1c78c`): harness sync script + hub PR template + blast-radius in review; advisory PR-body CI.

## Prior Focus
**GMA-410 verify-skill ub follow-up** (2026-10-26, branch `dex/gma-410-verify-ub`, PR #46): ub gates in create/maintain-verification-skill + `tool_error` outcome; #45 companion/outcome fixes.

## Prior Focus
**GMA-410 ub-mode dev flow** (2026-10-26): Pre-PR dryer, crapper and mutator run locally through `bash scripts/ub_gates_container.sh` (`--rm` container, blocking); CI `ub-gates` blocking job; reviewer CI confirmation only at head SHA.

## Prior Focus
**Compound-loop borrow** (2026-10-05, branch `borrow-compound-loop`): Independent rewrites of EveryInc/compound-engineering-plugin (MIT) as `compound`, `compound-refresh`, `ideate`, `strategy`, and `lfg`. Hooks in plan, grill, LEARN, expert-pr-review, arena, and pstack-principles. No plugin tree vendored. Live-gated before INDEX listing.

# Active Context: Multi-Agent Skills Hub

## Current Focus (This Session)
**GMA-86 — three standing-rule skills** (2026-10-03, branch `gma-86-standing-rule-skills-v2`, draft PR #27): The PR adds `project-carry-through`, `blocker-walkthrough` and `asd-ste100-writing`. Docs and skills only. Blair gave REVISE (round 2 of 2) at head `a470f8a4`. This revision changes `a project` to `project documents` in 11 catalog lines, splits one long question in `project-carry-through`, and points this file at PR #27. Piper chose the plain-word parenthesis in `project-carry-through` step 2, and the PR body marks it.

**Open**: Morgan decides: accept the fixes, or allow one text-only line check of the new head.

**Next**: Do not self-merge. A new head needs a review file that names that head.

## Prior Focus
**GMA-56 IMPLEMENT — vendor Cloudflare `security-audit` into agent-bootstrap as opt-in** (2026-09-23, branch `cursor/gma-56-security-audit-vendor-fc11`, draft PR): Implements `docs/projects/agent-bootstrap/gma-56-security-audit-vendor-plan.md` verbatim (blockers 1–6 + SHOULD_FIX). Vendored the full upstream tree at pinned `c1c8a8c1471069fb0e188eeaff69b8e8db6564a8` under `skills/security-audit/references/cloudflare/` (dual-home); house-authored `skills/security-audit/SKILL.md` is the hub entry (narrow allowlist trigger, guidance-mode-by-default, four named Universal execution-safety controls, `needs_validation` fallback). Extended `COMPANION_PAIRS` in `scripts/validate_pstack_skill.py` with `security-audit`↔`expert-pr-review` and `security-audit`↔`blast-radius`; recaptured `blast-radius/black-box-run.json` after its companion-row edit. New `scripts/validate_security_audit_vendor.py` + `tests/test_security_audit_vendor_cjs.py` (execs `node --test` on both vendored `.test.cjs`, fails — never skips — on missing/old Node). Live-gated `security-audit` (`check_skill_live.py security-audit` → 0) **before** touching INDEX/AGENTS/rules/exporter, per plan §7 sequencing. Fixed `install-grok.sh`'s one-level-deep reference-restore loop to recurse (Blocker 2); new `tests/test_install_grok_nested_references.py` proves both the already-recursive exporter preserve and the now-fixed install-grok restore. Rewrote the standalone-audit sentence in `AGENTS.md` §3 (the only real location found — `agents/security-reviewer.md` never actually had that sentence on `main`) plus added a pointer in that agent's Related Skills. Did NOT add `security-audit` to `GRANDFATHERED_SKILLS`. Did NOT full-audit `agent-bootstrap`. GMA-54 untouched.

**Verification**: `python3 -m unittest discover -s tests` — 133/133 pass (123 baseline + 10 new). `check_skill_live.py security-audit` and `blast-radius` both exit 0. `node --test` on both vendored `.test.cjs` files: 65/65 pass. `tests/test_index_live_binding.py` green with `security-audit` listed and live.

**Next**: Blair reviews the implement PR; do not self-merge.

**GMA-56 — revised vendor plan for Cloudflare `security-audit` (opt-in), Blair blockers 1–6** (2026-09-23, `docs/projects/agent-bootstrap/gma-56-security-audit-vendor-plan.md`, merged to `main` `2f57dcb`): Plan-only PR addressing all six Blair blockers with investigated house paths. Superseded by this session's IMPLEMENT above.

**label-adjudication — Blair REVISE** (2026-09-21, [PR #19](https://github.com/gman-robotics/agent-bootstrap/pull/19) tip `95ea36c`): Added `merge-unresolved-disagreement` fixture; fixture I/O tests; grok prompt refs; SKILL defaults/docs; adjudicator id validation; re-captured `black-box-run.json`.

**Next**: Blair re-review PR #19; Blair reviews the GMA-56 implement PR (do not self-merge).
