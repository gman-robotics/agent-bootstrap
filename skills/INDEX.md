# skills/INDEX.md — Skill Catalog

Agent-readable index of every skill in this hub. Read this file at session start to know what is available and when to apply each skill. When a skill is triggered, **read the full skill file before executing any steps** — do not rely on session memory of its contents.

Grok users automatically receive all skills as slash commands (`/<skill-kebab-name>`) thanks to the `.grok/skills/` packaging in v0.5.0.

New cross-skill invariants (spec-gate/clarify cards, stable task names, the optional envelope stanza, no-vendoring-from-unlicensed-repos) are recorded as short numbered articles in `docs/shared/constitution.md` — read it once; this INDEX and `AGENTS.md` remain the entry points. Article 1 (spec gate) binds only the skills/personas it names under "Enforced by" (`reply-contract`, `grill-with-docs`, `agents/software-architect.md`, `AGENTS.md` §4 PLAN) — it is not a claim that every gate in the hub already uses the card; `skills/plan-code-review-workflow/SKILL.md`'s own literal PLAN-step wording is explicitly out of that article's scope.

---

## Skill Entries

### agent-orchestration-roles
**File**: `skills/agent-orchestration-roles/SKILL.md`  
**Trigger**: Orienting a new harness, or clarifying the division of labor when two or more agent harnesses (e.g. a planner/reviewer harness and an implementer harness) collaborate across manifest.yaml projects.  
**What it does**: Defines the standard planner/reviewer vs. implementer role split, the shared coordination workspace, and the plan → implement → review collaboration loop. Overlaps conceptually with `multi-harness-coordination`; use whichever framing fits your team's terminology.

---

### adversarial-coordination-workflow
**File**: `skills/adversarial-coordination-workflow/SKILL.md`  
**Trigger**: An Orchestrator (human or automated) needs to run a planner harness and an implementer harness as adversarial peers through a full plan → implement → adversarial-review → PR loop.  
**What it does**: Step A–E workflow — full-context planning gate (no production code), TDD implementation on an isolated branch, cumulative `git diff main...HEAD` adversarial review loop (capped by `docs/shared/review-autonomy-policy.md`), then PR submission. Same underlying pattern as `multi-harness-coordination`, framed around an explicit human Orchestrator role. Includes an optional four-field envelope markdown stanza (`type`/`to`/`priority`/`task`) for handoff headers.

---

### close-out
**File**: `skills/close-out/SKILL.md`  
**Trigger**: "Close this out", "wrap this up", or after completing a multi-step implementation session. Task-scoped (contrast with `end-of-day-review`, which is day-scoped).  
**What it does**: Two-phase protocol — Phase 1 verifies memory-bank/shared-memory continuity so a fresh agent can pick up cold; Phase 2 scans the session for friction and skill gaps and proposes concrete, filed improvements (new skill / skill update / AGENTS.md rule / feedback memory / docs entry). Step 8 proposals for a new/updated skill must name a concrete `case.json`; Step 9 requires `scripts/run_black_box_fixture.py` to capture a pass and `scripts/check_skill_live.py <name>` to exit `0` before the skill is treated as live — user approval to write it is not a ship, and re-editing the file invalidates the record (stale `skill_sha256`) until re-run. `tests/test_index_live_binding.py` binds this to the real `skills/INDEX.md` listing on every test run, not just at write time.

---

### plan-code-review-workflow
**File**: `skills/plan-code-review-workflow/SKILL.md`  
**Trigger**: Any non-trivial task touching more than one file or with user-facing impact. Default workflow for all significant work.  
**What it does**: Plan → Code → Review → Iterate cycle with role switching (Architect → Engineer → QA Reviewer). Enforces TDD and expert review before finalizing.

---

### expert-pr-review
**File**: `skills/expert-pr-review/SKILL.md`  
**Trigger**: Any GitHub PR review request ("review PR #N", "look at this PR", "check this diff").  
**What it does**: 8-step review flow — gather context in parallel, resolve prior threads, checkout and build/test, security checklist, summarize findings, post review (with user approval required before posting APPROVE or REQUEST_CHANGES).

---

### triage-review-feedback
**File**: `skills/triage-review-feedback/SKILL.md`  
**Trigger**: A PR **we authored** received review feedback — human reviewer, AI reviewer, or automated scanner (Amazon Inspector, CodeQL, etc.). "Address the review on PR #N."  
**What it does**: Inventory every claim → verify each against the actual code/environment before classifying → FIX / DISMISS-with-evidence / JUDGMENT → TDD fix batch → QA pass before posting → reply to every thread, resolve, re-request review. The inverse of expert-pr-review. Every FIX also gets tagged NEW or REPEAT (same failure class already called on this repo or product family); REPEAT closes only when a mechanical check (lint, compiler diagnostic, failing-then-green test, or CI rule) is on main — added in the same fix commit when it fits, or tracked by a T1 ticket while the REPEAT item stays open until the check is on main (caught-twice-to-CI rule) — never with an instance fix or another comment/AGENTS.md/style-guide line. Worked example in-tree: `fixtures/repeat-exporter-dropped-references/`.

---

### pr-shepherd
**File**: `skills/pr-shepherd/SKILL.md`  
**Trigger**: Start of every working day; after opening/un-drafting/pushing fixes to a PR; "what's blocked?", "PR status"; or as a recurring check on merge-heavy days.  
**What it does**: Enumerates open PRs across manifest repos, classifies each (human-blocked / us-blocked / stacked / unassigned / ready), front-loads ALL reviewer-dependent asks in the first hour, proposes reviewer-free work to fill the wait, reacts fast to reviewer responses.

---

### reply-contract
**File**: `skills/reply-contract/SKILL.md`  
**Trigger**: Status after another agent finished; "your turn"; smoke / tap-through; anything the human must do or decide.  
**What it does**: Write as if they just switched projects. Loads `skills/show-me/SKILL.md` for the one visual (tree/stack/diff) — never reimplements those recipes here. Gloss or replace jargon. Leftover vs bug. Who is waiting. Photon: no mermaid/HTML unless asked. Voice is ASD-STE100 unless the fact cannot be said any other way (`references/style-sources.md`). Defines the spec-gate card (held artifact, binary Approve/Reject, named Documents) and the clarify card (question + Submit, never a gate), plus the stable per-thread task Name shared with `grill-with-docs` and `close-out`.

---

### show-me
**File**: `skills/show-me/SKILL.md`  
**Trigger**: "Show the shape" / "show-me" before writing code; auto-loaded by `reply-contract` for a status/your-turn reply that needs more than a one-line answer.  
**What it does**: Owns the visual recipes only — call tree, file/screen tree, stack, and a diff of those shapes, plus an opt-in mermaid recipe. One primary visual per reply; Photon/iMessage default is fenced `text` (mermaid or HTML only if the user asked); never a `Bash(open ...html)`-style command to launch a generated visual. Distinct from `diagram-design` (persisted spec diagrams), `scroll-craft` (prose craft), a Hermes-style humanizer (tone rewrite), and `grill-with-docs` (question rounds before code). Credits the idea behind HumanLayer/Dex Horthy's `show-me` (MIT-licensed concept) — independent rewrite, no copied plugin tree or HTML-open guidance.

---

### codebase-simplification-audit
**File**: `skills/codebase-simplification-audit/SKILL.md`  
**Trigger**: Whole-repo audit for simpler data structures / state / ownership; "codebase simplification audit"; paste of the Aaron Francis audit gist.  
**What it does**: Read-only coordinator + bounded workers. Inventory every subsystem, ≤2 material recs or skip, verify, audit the audit, ranked report. **Hard rule:** no edits, tests, implement skills, commits, or pushes until the user accepts a recommendation. Ownership-boundary rows may frame findings with the Architectural Review Phases checklist names (UI/Core Separation, Dependency Rule, Information Hiding And Encapsulation, Local Code Quality — see `agents/software-architect.md`).

---

### grill-with-docs
**File**: `skills/grill-with-docs/SKILL.md`  
**Trigger**: “Grill this”, align on a plan/design before code, build or update CONTEXT.md.  
**What it does**: Round-based interview (facts vs decisions). Writes glossary-only `CONTEXT.md` as terms resolve; offers ADRs only for hard-to-reverse trade-offs. **Hard rule:** no implement skills until the user confirms shared understanding. Final confirm uses `reply-contract`'s spec-gate card; a single blocking fact-question mid-round uses its clarify card instead.

---

### end-of-day-review
**File**: `skills/end-of-day-review/SKILL.md`  
**Trigger**: End of every working day ("wrap up the day", "EOD", "plan tomorrow") or before an extended break.  
**What it does**: Evidence-based review of the day's outcomes (live gh state, not session memory) → capture learnings → memory-bank update + compaction → write tomorrow's plan with reviewer-dependent asks queued first → optional mem0 sync.

---

### multi-harness-coordination
**File**: `skills/multi-harness-coordination/SKILL.md`  
**Trigger**: Coordinating a task across two or more agent harnesses; "run the multi-harness workflow"; parent agent routing between planner and implementer harnesses.  
**What it does**: Abstract role map (planner/reviewer vs implementer vs orchestrator) + Steps A–E workflow — full-context planning gate, TDD implementation on isolated branch, adversarial review loop with cumulative `git diff`, optional mem0 handoffs, PR submission. Includes an optional four-field envelope markdown stanza (`type`/`to`/`priority`/`task`) for handoff headers.

---

### task-loop-7-phase
**File**: `skills/task-loop-7-phase/SKILL.md`
**Trigger**: User invokes the 7-Phase Algorithm, TaskLoopState, or an OBSERVE → THINK → PLAN → BUILD → EXECUTE → VERIFY → LEARN workflow.
**What it does**: Strict seven-phase loop with phase transitions, mem0 TaskLoopState updates, measurable success criteria, automated/live verification, and structured lesson capture with optional company-wiki curation.

---

### write-tests
**File**: `skills/write-tests/SKILL.md`  
**Trigger**: Writing any new feature, fixing a bug, or refactoring existing code — invoke *before* writing production code. Also invoke when a PR review flags missing tests.  
**What it does**: Step-by-step Red/Green/Refactor TDD playbook with framework commands for Jest, Bun test, and pytest. Includes mocking decision guide, retrofitting guide for legacy code, extraction-refactor characterization guide, and common mistake table. Implements `docs/shared/tdd-standard.md`.

---

### debug-investigation
**File**: `skills/debug-investigation/SKILL.md`  
**Trigger**: User reports a bug, unexpected behavior, or asks to "fix" something without a clear diagnosis. Also invoke for flaky test investigation.  
**What it does**: Reproduce → Isolate (git bisect / binary call-stack search) → Write failing test → Fix → Verify. Stack-specific tips for Node.js inspector, queue debugging, database `EXPLAIN ANALYZE`, pytest `--pdb`, and React DevTools.

---

### performance-profiling
**File**: `skills/performance-profiling/SKILL.md`  
**Trigger**: User says "slow", "latency", "timeout", "optimize", "taking too long", or complains about response time. Also invoke when monitoring shows p95/p99 spikes.  
**What it does**: Define target metric → Measure baseline (clinic.js, EXPLAIN ANALYZE, queue job timing, React DevTools Profiler, py-spy, CloudWatch) → Identify bottleneck type → Fix one thing → Measure again. Includes bottleneck classification table.

---

### feature-flag-lifecycle
**File**: `skills/feature-flag-lifecycle/SKILL.md`  
**Trigger**: Creating a feature flag, enabling a flag for rollout, or cleaning up / graduating a flag. Also invoke during any PR review that introduces a conditional code path labeled as a flag.  
**What it does**: Create (naming convention, default-off, cleanup date required) → Roll out (staged: internal → beta → gradual → GA) → Graduate (remove flag and dead code path). Includes open-flag tracking table in `memory-bank/progress.md`.

---

### cherry-pick-to-release-branch
**File**: `skills/cherry-pick-to-release-branch/SKILL.md`  
**Trigger**: User needs to hotfix or backport a merged PR to a release branch (`releases/YYYY.MM.DD`).  
**What it does**: Fetch and checkout release branch → identify PR commits → cherry-pick in order → bump RC version suffix → push. Parameters: RELEASE_BRANCH, PR_NUMBER, VERSION_FILES.

---

### memory-bank-protocol
**File**: `skills/memory-bank-protocol/SKILL.md`  
**Trigger**: Session start (always), switching projects via manifest.yaml, onboarding a new project, or any significant task completion (to update the bank).  
**What it does**: Lean tiered read protocol — hot files (activeContext + progress) every session; foundation files conditionally. Optional mem0 integration, end-of-task update rules, evidence rule (status claims must cite SHA/PR/log), and compaction rule (activeContext ≤ ~150 lines, archive superseded sections).

---

### docs-protocol
**File**: `skills/docs-protocol/SKILL.md`  
**Trigger**: Creating or updating technical documentation, adding an ADR, or updating `docs/projects/<name>/` or `docs/shared/`.  
**What it does**: Full playbook for the two-layer docs model (`docs/shared/` vs `docs/projects/<name>/`), how to create and update ADRs, and how agents reference docs via the `docs_path` field in manifest.yaml.

---

### subagent-routing
**File**: `skills/subagent-routing/SKILL.md`  
**Trigger**: Before any task with independent subtasks, parallelizable work, or when selecting a model for a spawned agent. Always consult when deciding whether to delegate or run inline.  
**What it does**: Mandates subagent delegation for parallelizable/isolatable work. Defines model selection table: Haiku for non-logic tasks (reads, searches, formatting, summarization), Sonnet for code, analysis, and judgment. Includes worktree isolation Rule 3, decomposition checklist, parallel spawn examples, and common mistakes.

---

### delegation-patterns
**File**: `skills/delegation-patterns/SKILL.md`  
**Trigger**: Planning how to delegate work across subagents in Claude Code or Grok, selecting the right model, or designing parallel execution with worktree isolation.  
**What it does**: Three canonical delegation patterns (parallel analysis, isolated parallel edits, two-tier pipeline) with mandatory worktree isolation for editing agents on shared checkouts.

---

### black-box-agent-qa
**File**: `skills/black-box-agent-qa/SKILL.md`  
**Trigger**: Before treating any change to an agent persona, harness config/wiring, verb/command, or skill file as tested, passing, or ready to ship. Required by `close-out` Step 9 before a new or edited skill goes live.  
**What it does**: Name a literal input fixture as `fixtures/<case-name>/case.json` (schema: `SCHEMA.md`; a generic subprocess argv/exit-code/stdout contract, with a non-`unittest` worked example in `fixtures/check-skill-live-cli/`), actually run it with `scripts/run_black_box_fixture.py`, and write a captured run record (`skills/<name>/black-box-run.json`). Reading the PR or the skill Markdown is not a pass; a suite that only mocks the system under test is not sufficient proof on its own. An environment-blocked run escalates (`"verdict": "blocked"`) — it never counts as a pass. `scripts/check_skill_live.py` reads the run record's `skill_sha256` to detect a stale record (the skill edited since capture, including a silent trajectory refine) and refuses to call it live until re-run; never authorizes auto-merge.

---

### evidence-packet-protocol
**File**: `skills/evidence-packet-protocol/SKILL.md`  
**Trigger**: After an implementer/QA-Tester turn needing checkable evidence of what actually works; before a planner starts the next iteration and must read the prior evidence packet.  
**What it does**: Defines `E_t.json` — a claim-bound evidence packet with a required `head_sha` freeze binding (GB-4), `qa_status`/record `status` restricted to `verified | gap` only at both levels (GB-1/GB-6, never partial/blocked/"looks good"), non-empty typed `execution_records` (`screenshot | runtime_trace | fixture`, GB-1), structural gap-repair-and-new-capability rules (GB-3), a forbidden living-PII check, and the `evidence/E_t.json` (current) vs. `evidence/E_<n>.json` (priors) path convention the next planner must read (H-1), never a full-dump `evidence/INDEX.md` (H-5). Real validators: `scripts/validate_evidence_packet.py`, `scripts/check_planner_reads_et.py`, `scripts/check_evidence_index_is_progressive.py` (schema: `SCHEMA.md`).

---

### preservation-gate
**File**: `skills/preservation-gate/SKILL.md`  
**Trigger**: Writing or reviewing a `Dt` (plan/development document) for iteration 2 or later of a warm-started, evidence-driven workflow.  
**What it does**: Defines the exact `## Preservation Gate` heading — a required section listing the previous iteration's verified claims the Developer must not regress. Explicitly distinct from REPEAT (positive/never-closes vs. negative/mechanically-closed — see the skill's comparison table). Real validator: `scripts/validate_preservation_gate.py`. One-line pointer lives in `skills/multi-harness-coordination/SKILL.md`; `skills/reply-contract/SKILL.md` is not touched.

---

### architect
**File**: `skills/architect/SKILL.md`  
**Trigger**: "Architect this", "design this", or non-trivial work where jumping to code would lock in the wrong shape.  
**What it does**: Ground with `how`/`why`, run `arena` for ≥2 structurally distinct design candidates, synthesize, implement against sketch, scrap and re-arena on pattern friction. References: `references/runner-prompt.md`, `design-red-flags.md`, `rationale-template.md`. Ported from pstack (GMA-48). 2026-10-03: agent-friendly shape (one owner, one supported way, wrong import fails).

---

### arena
**File**: `skills/arena/SKILL.md`  
**Trigger**: "Arena this", "throw it in the arena", or when one attempt at a non-trivial artifact would lock in the wrong shape.  
**What it does**: Frame artifact + rubric, fan out N parallel candidates with isolated outputs, cross-judge, pick base, graft best ideas from losers, verify. Ported from pstack (GMA-48).

---

### automate-me
**File**: `skills/automate-me/SKILL.md`  
**Trigger**: "Automate me", build a personal mode skill from recurring session preferences.  
**What it does**: Mine harness transcripts in parallel slices, cluster preferences, confirm via `reply-contract`, draft a mode skill via hub skill authoring. Ported from pstack (GMA-48).

---

### blast-radius
**File**: `skills/blast-radius/SKILL.md`  
**Trigger**: "Blast radius of X", "what could this break", or reviewing a small diff you do not trust.  
**What it does**: Find the one safety fact, look where grep stops, prove with real code (certainty ladder), optionally run `arena` for wide changes; write through `unslop`. Companion to `how` and `why`. Ported from pstack (GMA-48).

---

### security-audit
**File**: `skills/security-audit/SKILL.md`  
**Trigger** (allowlist only): The literal phrase "security audit"/"security-audit", "run the Cloudflare security audit", or an explicit full/comprehensive/end-to-end/pen-test request against a codebase. **Not** for generic "security review", "review this PR", "what could this break", or unscoped find-vulnerabilities requests — those route to `expert-pr-review` / `blast-radius`.  
**What it does**: Opt-in vendor of Cloudflare's `security-audit-skill` (MIT, pinned `c1c8a8c1471069fb0e188eeaff69b8e8db6564a8`, GMA-56). Guidance-mode by default — loading it never auto-runs the six-phase audit, creates an output directory, or writes artifacts. Full audit mode requires an explicit ask **and** a capability check against the four named Universal execution-safety controls (no external network, allowlisted environment, scratch-only writes, explicit resource limits) before any target-controlled execution; missing any control keeps the result `needs_validation`, never a silent pass. Full attribution trail (LICENSE, house `NOTICE.md`, vendored upstream tree including its own `SKILL.md` as a companion reference, never the hub entry) lives under `references/cloudflare/`. Companions: `expert-pr-review`, `blast-radius` — neither is a substitute for the other.

---

### create-verification-skill
**File**: `skills/create-verification-skill/SKILL.md`  
**Trigger**: Creating a new `verify-<app>` skill for end-to-end product verification.  
**What it does**: Interview repo surface/run/drive/observe/isolate; generate verify skill + feature map; prove once end-to-end. Ported from pstack (GMA-48).

---

### create-repo-standards
**File**: `skills/create-repo-standards/SKILL.md`  
**Trigger**: `/create-repo-standards`, bootstrap repo standards for a manifest-owned project.  
**What it does**: Interview repo (templates, CI, AGENTS.md, PRs/issues, verify skill); generate `standards-<repo>` in harness skill folders plus GitHub PR/issue templates; prove skill has no placeholders. See `docs/shared/repo-standards-practice.md`.

---

### figure-it-out
**File**: `skills/figure-it-out/SKILL.md`  
**Trigger**: "Figure it out", large migration, ambitious multi-part change, or no narrower playbook fits.  
**What it does**: Design an auditable workflow with scaled rigor, hypothesis loop, `show-me-your-work` TSV trail, and real-product verification. Ported from pstack (GMA-48).

---

### how
**File**: `skills/how/SKILL.md`  
**Trigger**: "How does X work", trace this flow, explain runtime behavior (not design rationale — use `why`).  
**What it does**: Parallel readonly explorers or direct explain path; synthesize Overview, Key Concepts, How It Works, Where Things Live, Gotchas. Ported from pstack (GMA-48).

---

### interrogate
**File**: `skills/interrogate/SKILL.md`  
**Trigger**: "Interrogate", adversarial review, stress test this code, find blind spots.  
**What it does**: Multi-model parallel reviewers with shared rubric; lead judgment buckets (Act On / Consider / Noted / Dismissed); **do not auto-apply**. Distinct from `expert-pr-review`. Ported from pstack (GMA-48).

---

### label-adjudication
**File**: `skills/label-adjudication/SKILL.md`  
**Trigger**: "Adjudicate labels", "label adjudication", "two-model label", or curating labeled JSONL with multi-model agreement.  
**What it does**: Two independent upper-frontier labelers on JSONL, accept exact-match agreements, run a third adjudicator only on disagreements, merge via `scripts/adjudicate_labels.py`, emit provenance-rich `adjudication.jsonl` / `final.jsonl` / `summary.md` for human stamp. **Not** PR review (`interrogate` / `expert-pr-review`) or design arenas (`arena`).

---

### lean-context
**File**: `skills/lean-context/SKILL.md`  
**Trigger**: Large logs, docs, HTML/PDF, or JSON blobs where full dumps would crowd the transcript.  
**What it does**: Use `rg`, `jq`, `markitdown`, and `trafilatura` (via `scripts/box-tools.sh`) to extract only needed text; prefer targeted reads and file-backed summaries over pasting whole artifacts. Merged box operational rules: big connector/API results go to a file and get filtered with `jq`; ask narrowly with server-side filters first; search with `rg` instead of opening files; convert documents to text once; cap noisy command output; no polling; reuse this run's fetches; never filter away evidence fields (SHA, state, timestamp, URL). Pilots measure tool calls and bytes read against a baseline.

---

### maintain-verification-skill
**File**: `skills/maintain-verification-skill/SKILL.md`  
**Trigger**: Hygiene, reconciliation, or live pass for an existing `verify-<app>` skill.  
**What it does**: Index hygiene, readonly source wave per feature, reconcile recipes, coordinator live-pass, triage doc vs harness vs product gaps. Ported from pstack (GMA-48).

---

### maintain-repo-standards
**File**: `skills/maintain-repo-standards/SKILL.md`  
**Trigger**: `/maintain-repo-standards`, audit repo standards drift.  
**What it does**: Re-interview CI/templates vs `standards-<repo>`; at most one PR touching standards dirs and `.github` templates only; outcome **clean** | **changed** | **blocked**.

---

### pstack-principles
**File**: `skills/pstack-principles/SKILL.md`  
**Trigger**: Any workflow cites a pstack principle, or you need a decision lens before designing/implementing/verifying.  
**What it does**: Combined reference for prove-it-works, encode-lessons-in-structure, test-behavior-not-implementation, separate-before-serializing-shared-state, sequence-verifiable-units, guard-the-context-window, subtract-before-you-add, laziness-protocol, and related rules. **Hard carve-out:** `never-block-on-the-human` does not override literal Approve/Reject spec-gate cards. Ported from pstack (GMA-48).

---

### reflect
**File**: `skills/reflect/SKILL.md`  
**Trigger**: Reflect on a harness session; propose skill improvements from transcript evidence.  
**What it does**: Parallel Judgment/Tooling/Divergent reviewers, synthesize Accepted/Rejected/Backlog; **wait for user approval** before applying. Ported from pstack (GMA-48).

---

### show-me-your-work
**File**: `skills/show-me-your-work/SKILL.md`  
**Trigger**: Ambitious work needing an append-only decision audit trail (often via `figure-it-out`).  
**What it does**: TSV log (`ts`, `phase`, `decision`, `why`, `evidence`, `result`); distinct from `show-me` (per-reply visual recipes). Ported from pstack (GMA-48).

---

### swarm
**File**: `skills/swarm/SKILL.md`  
**Trigger**: "Swarm this", parallel coverage, races, gauntlets, exploration.  
**What it does**: Fan out N cloud workers (partition/race/mix), aggregate compact table, return one PASS/ISSUES/BLOCKED report. Ported from pstack (GMA-48).

---

### teach
**File**: `skills/teach/SKILL.md`  
**Trigger**: "Teach me this", help me understand X, explain this change or subsystem.  
**What it does**: Run `how` + `why` in parallel; weave one plain explanation; write through `unslop`. Ported from pstack (GMA-48).

---

### technical-writing
**File**: `skills/technical-writing/SKILL.md`  
**Trigger**: Writing or reviewing docs, RFCs, readmes, PR descriptions, commit messages.  
**What it does**: Diátaxis mode + Google dev style + STE + Global English + `unslop`. Ported from pstack (GMA-48).

---

### ub-mode
**File**: `skills/ub-mode/SKILL.md`  
**Trigger**: `/ub-mode`, "ub mode", or before APPROVE in `plan-code-review-workflow`, `expert-pr-review`, or `lfg` when changing supported application code.  
**What it does**: Make it Work → Make it Right → Practice loop citing **pstack-principles** by name. Dryer, crapper, and mutator are blocking by default (`scripts/run_ub_gates_ci.sh`, `UB_GATES_ADVISORY=0`). Advisory mode is only `run_ub_gates_report.sh` or `UB_GATES_ADVISORY=1`. Scope is changed functions (crapper: changed functions at CRAP ≤ 10 are clean; other functions are crapper_debt, reported only) and changed lines (dryer: candidates ≥ 0.8 that overlap changed lines block, others are dryer_debt, reported only; fresh `.metrics/dry.edn`; mutator on changed lines, exit `3` = survivors) for Clojure, Java, Go, TypeScript, Rust, or Python. A blocking mutator skip is `skipped_mutator` and fails. A 20-minute mutator timeout is reported and does not block. Adapted from [unclebob/ub-mode](https://github.com/unclebob/ub-mode). See `docs/shared/ub-mode-practice.md`.

---

### unslop
**File**: `skills/unslop/SKILL.md`  
**Trigger**: Cut AI tells from prose; referenced by teach, blast-radius, technical-writing, show-me-your-work.  
**What it does**: Scan numbered pattern rules, rewrite preserving meaning, self-audit. Ported from pstack (GMA-48).

---

### why
**File**: `skills/why/SKILL.md`  
**Trigger**: "Why does X work this way", design rationale, regressions, postmortems (not runtime behavior — use `how`).  
**What it does**: Code anchor via git/gh; parallel MCP category investigators; synthesizer with confidence tiers from `references/epistemics.md`. Ported from pstack (GMA-48).

---

### correct
**File**: `skills/correct/SKILL.md`  
**Trigger**: "/correct", or the second time agents are corrected for the same mistake class.  
**What it does**: Mines commits, reverts, and review comments; fixes each class at architecture, then types, then a lint whose error names the fix, then a test; docs last. Rule table lives in `AGENTS.md` or `docs/shared/constitution.md`. Adapted from pstack 0.15.9 `/correct`.

---

### recall
**File**: `skills/recall/SKILL.md`  
**Trigger**: "/recall", "catch me up", "where did I leave off", before resuming a named topic.  
**What it does**: Builds a tagged current-state brief from memory-bank, a `why` shared-record sweep, live `gh` checks, and optional local transcripts. Adapted from pstack `/recall`.

---

### benchmark-checklist
**File**: `skills/benchmark-checklist/SKILL.md`  
**Trigger**: "/benchmark-checklist", or any speedup, regression, or implementation-choice claim based on a measurement.  
**What it does**: Vets the number (limiter, tuning, limits, errors, alternating runs, end-to-end share, proof the work ran) before `performance-profiling` acts on it. Adapted from pstack `/benchmark-checklist` and Brendan Gregg's checklist.

---

### no-comments
**File**: `skills/no-comments/SKILL.md`  
**Trigger**: "/no-comments" or a review pass that should strip comments which restate the code.  
**What it does**: Accept or reject comment findings in the diff, encode real constraints in types/tests/lint, delete the rest. Adapted from pstack `/no-comments`.

---

### split-branch-for-pr
**File**: `skills/split-branch-for-pr/SKILL.md`  
**Trigger**: "split this work into its own branch/PR", "this branch has unrelated stuff mixed in".  
**What it does**: Cherry-picks the relevant commits onto a fresh branch off the target, strips swept-in files in a follow-up commit, and force-pushes the old branch only after an explicit confirm. Pulled from EstateGuruRepo/agent-bootstrap with no product wording.

---

### wayfinder
**File**: `skills/wayfinder/SKILL.md`  
**Trigger**: "wayfinder", "chart the map", "work through the map".  
**What it does**: Charts a decision map on the issue tracker and resolves one ticket per session. Adapted from mattpocock/skills (MIT). Pulled from EstateGuruRepo/agent-bootstrap.

---

### screen-record-feature
**File**: `skills/screen-record-feature/SKILL.md`  
**Trigger**: "Record a video of <feature>", "screen-record <flow>", "make a demo video".  
**What it does**: Playwright demo overlay, frozen-tab cuts, full and short MP4. EstateGuru examples and the dev runbook were not copied.

---

### shared-memory-coordination
**File**: `skills/shared-memory-coordination/SKILL.md`  
**Trigger**: Session start, task state change, or end-of-day reconciliation across harnesses.  
**What it does**: Mem0 day bus `coord-YYYYMMDD` plus optional ticket thread. User id and standup path come from the project memory-bank, not a hard-coded home path.

---

### agent-council-adversarial-run
**File**: `skills/agent-council-adversarial-run/SKILL.md`  
**Trigger**: "Run adversarial" when a council runner is installed, or recover an implement timeout.  
**What it does**: One repo per payload, 1800s implement floor, keep the worktree on error, do not call an open PR shipped. Named-seat failover and home paths removed.

---

### project-carry-through
**File**: `skills/project-carry-through/SKILL.md`  
**Trigger**: A project or plan is agreed with the owner, and you must decide whether to ask a question or keep working.  
**What it does**: Carry agreed projects to completion without the owner. Ask only for a new decision or a manual action. Choose safe, reversible options and log them. Write blockers in the blocker list. Keep every safety gate.

---

### blocker-walkthrough
**File**: `skills/blocker-walkthrough/SKILL.md`  
**Trigger**: "Walk me through the blockers" (or the same request in other words); "actions-decisions"; the owner asks about open decisions; a coordinator decision batch.  
**What it does**: Collect the decisions that wait on the owner and keep only the autonomy Tier 3 items. Bundle only uniform items. Show one decision card at a time (live facts, tradeoff, no-answer outcome, recommendation, then the options at the END). Log each answer to the tracker through the project manager agent in the same turn, then show the next decision. End with a live-checked list of the manual actions that only the owner can do.

---

### asd-ste100-writing
**File**: `skills/asd-ste100-writing/SKILL.md`  
**Trigger**: Any reply, report, ticket, or document written for the owner or for project documents.  
**What it does**: Write in ASD-STE100 Simplified Technical English: short active sentences (steps 20 words or fewer, others 25 or fewer), one term per thing, "must" for a rule, answer first. Keep exact technical terms when no simple word is correct.

---


### compound
**File**: `skills/compound/SKILL.md`  
**Trigger**: "Compound this", "capture the learning", end of `lfg`, or Phase LEARN when the lesson is non-obvious.  
**What it does**: Writes one verified, non-obvious learning to `docs/solutions/` so the next plan can read it. Skips routine fixes. Adapted from EveryInc/compound-engineering-plugin (MIT) — independent rewrite.

---

### compound-refresh
**File**: `skills/compound-refresh/SKILL.md`  
**Trigger**: "Refresh solutions", "compound-refresh".  
**What it does**: Classifies `docs/solutions/` notes Keep / Update / Consolidate / Replace / Delete. Autofix must not delete. Adapted from EveryInc/compound-engineering-plugin (MIT) — independent rewrite.

---

### ideate
**File**: `skills/ideate/SKILL.md`  
**Trigger**: "Ideate", "what is worth exploring", direction not chosen.  
**What it does**: Six frames, tagged basis, adversarial cut, ranked `docs/ideation/` artifact. Hands off to `grill-with-docs`. Adapted from EveryInc/compound-engineering-plugin (MIT) — independent rewrite.

---

### strategy
**File**: `skills/strategy/SKILL.md`  
**Trigger**: "Write the strategy", "update STRATEGY.md".  
**What it does**: Writes purpose, positioning, users, boundaries, 3–5 metrics, and 2–4 tracks to `STRATEGY.md`. Does not replace the memory bank. Adapted from EveryInc/compound-engineering-plugin (MIT) — independent rewrite.

---

### lfg
**File**: `skills/lfg/SKILL.md`  
**Trigger**: "lfg", "run the loop", "ship this hands-off".  
**What it does**: Composes existing skills: route, implement, simplify the fresh diff, review against the plan, `compound`, push a PR, watch CI. Does not merge unless granted. Adapted from EveryInc/compound-engineering-plugin (MIT) — independent rewrite.

---

### training-phase-selection
**File**: `skills/training-phase-selection/SKILL.md`  
**Trigger**: Choosing the next training phase or program family.  
**What it does**: Coaching principles for picking the next training phase: choose the priority before the program, answer five fit questions, judge progress on the right timescale, keep the dose sustainable, allow substitutions, and treat preference as a legitimate variable.

---

### adversarial-review
**File**: `skills/adversarial-review/SKILL.md`  
**Trigger**: A new feature or product plan before implementation, a non-trivial design change or architecture fork, or a non-trivial PR before a merge recommendation. Skip only for trivial one-liners or an explicit `<owner>`/`<coordinator>` waiver.  
**What it does**: Cross-model-family adversarial challenge — the adversary attacks in a fresh session on a different model family; the author patches only failing findings (never full-trajectory paste). Verdicts are APPROVE or REVISE only, generated by `scripts/review_policy.py format-verdict`; rounds count per ticket under `docs/shared/review-autonomy-policy.md`. REPEAT must-fixes close only with a mechanical check (caught-twice-to-CI, T1 ticket path); agent/harness/verb changes also need black-box cases actually run. Includes the Tier 1 post-APPROVE re-stamp rule.

---

### bot-auditor-getting-started
**File**: `skills/bot-auditor-getting-started/SKILL.md`  
**Trigger**: The first conversation of a newly imported bot-auditor bot with its `<owner>`.  
**What it does**: One-question-at-a-time setup interview — audited bots, report recipient, ground-truth tracker/repos, claim rules, schedule and time zone — then saves memories, checks connectors, and creates the nightly ops audit and weekly bot health routines. The recurring sweep follows `skills/ops-trace-audit/SKILL.md`. Fill-in template with `<auditor>`/`<coordinator>`/`<tracker>`/`<repo>` placeholders.

---

### cos-getting-started
**File**: `skills/cos-getting-started/SKILL.md`  
**Trigger**: The first conversation of a newly imported coordinator (chief-of-staff style) bot with its `<owner>`.  
**What it does**: Setup interview — owner profile and time zone, watched repos, tracker, helper-bot roster, triage accounts, approval rules (`needs-owner-yes`), decision-batch and merge-window times chosen by the owner — then memories, routines, and team routing notes per `skills/pm-workflow/SKILL.md`. Mail connectors always draft, never send without approval. Fill-in template with `<coordinator>`/`<owner>`/`<pm-agent>` placeholders.

---

### design-critic
**File**: `skills/design-critic/SKILL.md`  
**Trigger**: Reviewing UI, a screenshot, a mock, or a generated page; a coding agent asks whether the design is good enough.  
**What it does**: Screenshot-only critique with fresh context — named modes (screen, compare, flow, accessibility, copy, hand-off), a 1–10 studio-bar score, user-cost severity ranking, and per-screen open fix lists read before each re-pass. Stops at an independent 9/10 or two loops. Critique only: never implements, edits design files, or posts outside the thread without an explicit yes. Generic `<critic-agent>`/`<implementer-agent>`/`<coordinator>` roles.

---

### karpathy-wiki-ingest
**File**: `skills/karpathy-wiki-ingest/SKILL.md`  
**Trigger**: Adding a URL, PDF, transcript, bookmark, or pasted text into `<wiki-repo>` (a Karpathy-style LLM wiki).  
**What it does**: Two phases — immutable raw save under `raw/`, then synthesis pages with frontmatter, ≥2 wikilinks, index and log updates. Lands through the policy-gated PR rule: lint gate (or manual fallback checks), squash-merge, report the landed main SHA. Information-only by default; no living-person PII or secrets in pages. Fill-in template with `<wiki-repo>`/`<wiki-tooling>`/`<wiki-keeper>` placeholders.

---

### karpathy-wiki-lint-and-sync
**File**: `skills/karpathy-wiki-lint-and-sync/SKILL.md`  
**Trigger**: After wiki edits, or on a maintenance pass owned by `<wiki-keeper>` or assigned by `<coordinator>`.  
**What it does**: Runs the repo autofix wrapper, authoritative lint, and gate check (manual checks when scripts cannot run); repairs broken or orphan wikilinks; verifies index integrity with targeted patches only; restores accidental truncations from git; lands the clean tree through the policy-gated PR rule and reports lint counts plus the landed main SHA.

---

### karpathy-wiki-session-start
**File**: `skills/karpathy-wiki-session-start/SKILL.md`  
**Trigger**: The start of any Karpathy-style LLM wiki task, before reading or writing pages.  
**What it does**: Orientation gate — confirm the wiki repo root and remote; read AGENTS.md, SCHEMA.md, index.md, and recent log.md; internalize the hard rules (append-only raw, frontmatter plus wikilinks, index listing, `updated` bumps, log entries, SCHEMA tags, page thresholds); decide ingest-only vs act (default ingest-only); report a one-line ready note.

---

### ops-trace-audit
**File**: `skills/ops-trace-audit/SKILL.md`  
**Trigger**: A regular ground-truth sweep on the agreed cadence, or an ad-hoc sweep `<coordinator>` wakes. Not for product QA fixtures or assigning work.  
**What it does**: Scatter–gather–deepen claim audit — gather claims from live systems, score each against artifacts (pass/miss/unverifiable), one-to-one only for gaps. Durable-record checks (a)–(d): owner decisions have tracker comments, cited verdicts have PR comments at head SHA, approved plans have a tracker document or wiki path, no scratch-only records. Reports misses and counts only to `<coordinator>`; never assigns work, blasts a group, implements, or merges. Distinct from `black-box-agent-qa`.

---

### pm-getting-started
**File**: `skills/pm-getting-started/SKILL.md`  
**Trigger**: The first conversation of a newly imported tracker-only project manager bot with its `<owner>`.  
**What it does**: Setup interview — tracker and team, active projects and repos, teammate bots, status cadence, ready-ticket count, owner-approval label (`needs-owner-yes`), writing rule — then saves memories, creates the status routines, and sends the handoff formats from `skills/pm-workflow/SKILL.md`. The `<pm-agent>` is the sole tracker writer; it never merges, deploys, or sends outside messages.

---

### pm-workflow
**File**: `skills/pm-workflow/SKILL.md`  
**Trigger**: A merge, deploy, new ticket, blocker, or scope change on a tracked project; `<pm-agent>` keeping the tracker and roadmaps current.  
**What it does**: Single-writer tracker contracts — `<pm-agent>` owns every tracker write; merger/deployer sends priority closeout handoffs (ticket ids, SHAs, verdict PR-comment URL); owner decisions and holds land as tracker comments in the same turn; open asks carry `needs-owner-yes`; weekly status updates; nightly audit against ground truth. Durable state lives in the tracker, code host, and wiki only — a scratch path is never a record. Pilot carve-outs need explicit `<owner>` approval.

---

### powerbuilding-wod-ops
**File**: `skills/powerbuilding-wod-ops/SKILL.md`  
**Trigger**: Wiring or repairing the program parse, week or overlay state, the sync watcher, log corrections, or card generation for a powerbuilding program.  
**What it does**: Production ops for a week-based program plus workout engine — `program.md` parse contract (no stubs, no fallback), overlay order (travel first, then week pointer, then history), return-to-training and travel state machine, single-writer log rule, sync watcher git policy, log-correction steps (never probe `undo --help`), and a smoke block. Fill-in template with `<program-dir>`/`<week-count>`/`<wod-engine>`/`<schedule-rules>`/`<excluded-movements>` placeholders.

---

### powerbuilding-wod-session
**File**: `skills/powerbuilding-wod-session/SKILL.md`  
**Trigger**: A live workout session — today or tomorrow cards, set logging, undo or correct, close-out — against a powerbuilding program tree.  
**What it does**: Session UX where tools own counters and models narrate — re-read the log after every log/undo/correct, section-scoped history updates only, recovery never merges into finisher, illness fever hard stop, short set ack plus Remaining card (no mid-set essays), no mid-session git, engine-rejected run/excluded-movement lines are never written, close-out matrix instead of an empty remaining card.

---

### research-wiki-ingest
**File**: `skills/research-wiki-ingest/SKILL.md`  
**Trigger**: Any research pass just finished — a landscape scan, an adversarial plan grill, an open-question writeup, or a long issue investigation.  
**What it does**: Makes research durable the same day: orient via `karpathy-wiki-session-start`, avoid double-writing when `<wiki-keeper>` is already on those pages (hand over sources and stop), otherwise run `karpathy-wiki-ingest` and land through the policy-gated PR rule yourself. Never leave the only copy in a tracker issue or chat; no invented numbers; no living-person PII.

---

### route-choice
**File**: `skills/route-choice/SKILL.md`  
**Trigger**: `<coordinator>` hands work to a specialist, or decides where a status update, decision, or blocker goes.  
**What it does**: Judgment-based routing across `<specialist-roster>` — nothing scores, gates, delays, or blocks handoffs or incoming agent messages; routine status goes to `<pm-agent>`; decisions, blockers, and rule breaks wake `<coordinator>` directly. No archived shadow-routing tools or route traces; never log client PII or living-person family names.

---

### ui-constraints
**File**: `skills/ui-constraints/SKILL.md`  
**Trigger**: Designing or reviewing interface work — labels, touch targets, layout defaults, connect or auth screens, or an anti-slop check.  
**What it does**: Opinionated coherence defaults (labels above inputs, one obvious primary button, ≥44px touch targets, native controls first), one-job auth/connect screens with specific recoverable error copy, and an anti-slop reject list (purple gradients, glow orbs, stock feature grids). Does not implement. Stance from `ibelick/ui-skills` (MIT); recipe original.

---

### visual-reference-board
**File**: `skills/visual-reference-board/SKILL.md`  
**Trigger**: A public page looks generic or dated, or before restyling a brochure, marketing page, or product surface.  
**What it does**: Style-source pass — name the job in one sentence, shop six live sites that do the same job (one steal, one refuse each; no template shops or invented sites), write a one-page visual system drawn only from those six, critique the current surface against the board via `skills/design-critic/SKILL.md`, and lock the system before anyone implements.

---

### workout-coach-product-principles
**File**: `skills/workout-coach-product-principles/SKILL.md`  
**Trigger**: Designing or implementing a workout companion product surface, or deciding which requests go to tools versus a model.  
**What it does**: Product principles for an LLM workout companion grounded in a markdown program plus engine — tools own counters, overlays first-class, quiet mid-set UX, easy corrections, fever hard stop, offline session path, section-scoped history, engine-enforced `<schedule-rules>`/`<excluded-movements>`. Multi-week reprogramming goes to a remote model plus human accept; open product decisions need `<owner>`.

---

### writing-revision
**File**: `skills/writing-revision/SKILL.md`  
**Trigger**: Drafting or revising prose in any format — essays, emails, memos, articles, narratives, speeches, social posts, marketing copy, personal writing, documentation, technical writing, reports, proposals.  
**What it does**: Full revision method — name format/audience/goal/tone/fixed facts, rewrite structure before sentences, preserve facts, voice, and exact technical identifiers, Orwell diagnostic pass, no em dashes or stock idioms. Technical writing extension applies after the base pass: precision, executable examples, and exact UI labels outrank smoothness.

---

## Adding a New Skill

1. Create `skills/<name>/SKILL.md` following the style of existing skills: YAML frontmatter (`name`, `description`, `version`; quote the description or avoid inner `: ` — unquoted YAML breaks on colon+space), then purpose, trigger, when to use, numbered steps, stack-specific tips, last updated footer.
2. **Gate before any listing below**: write a `fixtures/<case-name>/case.json` for the skill (schema: `skills/black-box-agent-qa/SCHEMA.md`), run `python3 scripts/run_black_box_fixture.py --fixture <dir> --skill <name> --out skills/<name>/black-box-run.json`, then confirm `python3 scripts/check_skill_live.py <name>` exits `0`. A skill with no passing, current run record is not discoverable yet — do not proceed to step 3 until this gate is green. See `skills/close-out/SKILL.md` Step 9 for the same sequence when the skill came from a close-out proposal.
3. Add an entry to this INDEX.md. **This is enforced, not just instructed**: `tests/test_index_live_binding.py::test_every_non_grandfathered_index_entry_is_live` re-checks every `###` entry here against `scripts/check_skill_live.py` on every test run — listing a skill here with no current pass fails that test (see `scripts/index_skills.py`). Do not add the new skill's name to `GRANDFATHERED_SKILLS` to route around a failure; that allowlist is only for the 20 skills that predate this gate (2026-08-26) and a new skill must gate at write time via step 2.
4. Add a one-line entry to AGENTS.md §4 "Other Key Skills" with trigger.
5. Update `.clinerules`, `.kilocoderules`, `.cursorrules`, `.openhands_instructions`, and `.cursor/rules/agent-bootstrap.mdc` to include the new skill in the skill-trigger lists.
6. Add a `SkillConfig` entry in `scripts/export_codex_skills.py` (the exporter hard-fails on missing configs), run `python3 -m unittest tests.test_export_codex_skills`, then re-export: `python3 scripts/export_codex_skills.py --output-dir .grok/skills --force`.
7. If any later edit changes `SKILL.md`, re-run step 2 before the edit ships — `check_skill_live.py` (and therefore `tests/test_index_live_binding.py`) will fail on the stale `skill_sha256` until you do.

*Last updated: 2026-10-26 | Hub version: 0.14.0*
