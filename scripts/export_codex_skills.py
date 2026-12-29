#!/usr/bin/env python3
"""Export agent-bootstrap skills into Codex global-skill folders.

--check compares committed copies against a fresh export without writing to
the repository (GMA-771). Exit codes: 0 pass, 1 drift findings, 2 usage or
input error.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SkillConfig:
    description: str
    short_description: str
    trigger_summary: str
    quick_start: tuple[str, ...]


SKILL_CONFIGS: dict[str, SkillConfig] = {
    "plan-code-review-workflow": SkillConfig(
        description=(
            "Use when work is non-trivial and should follow the team workflow of "
            "planning with the user, implementing cleanly, critically reviewing, "
            "and iterating before finalizing."
        ),
        short_description="Plan, code, review workflow",
        trigger_summary=(
            "Triggers on requests to follow the main team workflow, co-create a "
            "plan for substantial work, or run a full plan-to-review delivery loop."
        ),
        quick_start=(
            "Read `references/source.md` before acting; it is the authoritative workflow.",
            "Run the phases in order: PLAN, CODE, REVIEW, ITERATE, FINALIZE.",
            "Preserve all user-approval gates before posting reviews, committing, or pushing.",
        ),
    ),
    "expert-pr-review": SkillConfig(
        description=(
            "Use for GitHub pull request reviews that need a deep, critical pass "
            "covering context gathering, build and test verification, security review, "
            "and a user-approved final review decision."
        ),
        short_description="Critical PR review workflow",
        trigger_summary=(
            "Triggers on requests to review a PR, inspect a diff, or provide an "
            "approve/request-changes recommendation."
        ),
        quick_start=(
            "Read `references/source.md` fully before starting the review.",
            "Treat this as review-only work: do not edit the PR branch.",
            "Present findings and wait for explicit user approval before posting APPROVE or REQUEST_CHANGES.",
        ),
    ),
    "write-tests": SkillConfig(
        description=(
            "Use when implementing features, fixing bugs, or refactoring code that "
            "requires strict red-green-refactor TDD with the project's existing test framework."
        ),
        short_description="TDD execution playbook",
        trigger_summary=(
            "Triggers on requests to add behavior, fix a bug, improve coverage, or "
            "retrofit tests around existing code."
        ),
        quick_start=(
            "Read `references/source.md` before changing production code.",
            "Write one failing test for the next behavior, then make it pass with the minimum change.",
            "Run the focused test and then the relevant full suite after each meaningful step.",
        ),
    ),
    "debug-investigation": SkillConfig(
        description=(
            "Use for bug reports, flaky tests, or unexplained regressions that need "
            "systematic reproduction, isolation, a failing test, and a verified fix."
        ),
        short_description="Systematic debugging workflow",
        trigger_summary=(
            "Triggers on requests to diagnose a bug, investigate flaky behavior, or "
            "root-cause an incident before fixing it."
        ),
        quick_start=(
            "Read `references/source.md` before attempting a fix.",
            "Do not fix anything until you can reproduce it reliably.",
            "Write a failing test that captures the reproduction before changing production code.",
        ),
    ),
    "performance-profiling": SkillConfig(
        description=(
            "Use for slow requests, latency spikes, backlog growth, heavy renders, or "
            "other performance issues that need measurement-first profiling and before/after validation."
        ),
        short_description="Performance bottleneck workflow",
        trigger_summary=(
            "Triggers on requests about slowness, timeouts, latency, throughput, or optimization."
        ),
        quick_start=(
            "Read `references/source.md` before changing code.",
            "Define the exact slow path and record a baseline measurement first.",
            "Change one thing at a time and re-measure using the same method.",
        ),
    ),
    "feature-flag-lifecycle": SkillConfig(
        description=(
            "Use when adding, rolling out, auditing, or removing feature flags so "
            "flags stay default-off, tested on both paths, and removed on schedule."
        ),
        short_description="Feature flag lifecycle",
        trigger_summary=(
            "Triggers on requests to create a flag, stage a rollout, or clean up a retired flag."
        ),
        quick_start=(
            "Read `references/source.md` before implementing the flag.",
            "Create default-off flags with an explicit cleanup date and tracking entry.",
            "Test both flag-off and flag-on behavior, then remove the flag promptly after rollout.",
        ),
    ),
    "cherry-pick-to-release-branch": SkillConfig(
        description=(
            "Use when backporting a merged pull request onto an existing release branch "
            "and incrementing the release-candidate version suffix safely."
        ),
        short_description="Release-branch cherry-pick",
        trigger_summary=(
            "Triggers on requests to hotfix or backport a merged PR onto a release branch."
        ),
        quick_start=(
            "Read `references/source.md` before touching git state.",
            "Fetch the release branch and the PR head, identify the exact PR commits, then cherry-pick them oldest first.",
            "Update all configured version files consistently and verify the branch state before pushing.",
        ),
    ),
    "memory-bank-protocol": SkillConfig(
        description=(
            "Use whenever a project needs the six-file memory-bank structure, when "
            "starting a session, switching projects, or updating persistent project state."
        ),
        short_description="Memory-bank protocol",
        trigger_summary=(
            "Triggers on project initialization, session startup, project switching, "
            "or requests to update long-lived project context."
        ),
        quick_start=(
            "Read `references/source.md` before initializing or updating a memory bank.",
            "Every session: read hot files (activeContext + progress); foundation files conditionally.",
            "Apply evidence and compaction rules at task end; use mem0 only when configured.",
        ),
    ),
    "docs-protocol": SkillConfig(
        description=(
            "Use when creating or updating project or shared technical documentation "
            "so docs stay separate from operational memory-bank state."
        ),
        short_description="Technical docs protocol",
        trigger_summary=(
            "Triggers on requests to create or update API docs, data models, pipeline docs, or ADRs."
        ),
        quick_start=(
            "Read `references/source.md` before editing technical docs.",
            "Choose the correct target under `docs/shared/` or `docs/projects/<name>/`.",
            "Keep `docs/` for technical reference and `memory-bank/` for operational state.",
        ),
    ),
    "delegation-patterns": SkillConfig(
        description=(
            "Use when spawning subagents in Claude Code or Grok: two-tier model selection, "
            "parallel dispatch patterns, and mandatory worktree isolation for editing agents."
        ),
        short_description="Subagent delegation patterns",
        trigger_summary=(
            "Triggers when setting up multi-agent delegation, choosing agent tiers, or "
            "running parallel analysis or isolated parallel edits."
        ),
        quick_start=(
            "Read `references/source.md` for the three canonical patterns.",
            "Use worktree isolation for ANY editing agent when the checkout may be shared.",
            "Emit independent agent calls in a single message so they run in parallel.",
        ),
    ),
    "subagent-routing": SkillConfig(
        description=(
            "Use before any task with independent subtasks to decide what to delegate "
            "and which model tier each subagent should use."
        ),
        short_description="Subagent and model routing",
        trigger_summary=(
            "Triggers before tasks with parallelizable or isolatable subtasks, or when "
            "selecting a model for a spawned agent."
        ),
        quick_start=(
            "Read `references/source.md` for the decomposition checklist and model table.",
            "Use the cheap tier for retrieval tasks and the full tier for code and judgment.",
            "Editing agents must run in worktree isolation when the checkout may be shared.",
        ),
    ),
    "triage-review-feedback": SkillConfig(
        description=(
            "Use when a PR we authored receives review feedback from humans, AI reviewers, "
            "or scanners: verify every claim against the code, then fix or dismiss with evidence."
        ),
        short_description="Respond to PR review feedback",
        trigger_summary=(
            "Triggers when our PR gets a review, inline comments, or scanner findings, or "
            "the user asks to address review feedback on a PR."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Inventory all claims first; verify each at the cited code location before classifying.",
            "Fix TDD-first, QA-pass before posting, reply to every thread, then re-request review.",
            "Tag every FIX NEW or REPEAT; REPEAT closes only with a mechanical check (lint/diagnostic/test/CI rule), never an instance fix or a comment — worked example: fixtures/repeat-exporter-dropped-references/.",
            "A class caught twice in cold review gets a T1 ticket for the mechanical check.",
        ),
    ),
    "pr-shepherd": SkillConfig(
        description=(
            "Use to keep open PRs moving: classify blockers, front-load all reviewer-dependent "
            "asks in the first hour, and fill reviewer-wait time with reviewer-free work."
        ),
        short_description="PR pipeline shepherding",
        trigger_summary=(
            "Triggers at the start of the working day, after opening or un-drafting a PR, or "
            "when asked what is blocked or for PR status."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Enumerate open PRs across manifest repos and classify each blocker.",
            "Batch every review request and ping in the first hour, then pick disjoint fill work.",
        ),
    ),
    "end-of-day-review": SkillConfig(
        description=(
            "Use at the end of each working day to verify outcomes against evidence, capture "
            "learnings, compact the memory bank, and write tomorrow's plan."
        ),
        short_description="Daily wrap-up and planning",
        trigger_summary=(
            "Triggers on end-of-day wrap-up requests, EOD, plan-tomorrow requests, or before "
            "an extended break."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Verify the day's outcomes from live git/GitHub state, never session memory.",
            "Write tomorrow's plan with reviewer-dependent asks queued for the first hour.",
        ),
    ),
    "multi-harness-coordination": SkillConfig(
        description=(
            "Use when coordinating work across two or more agent harnesses with separated "
            "planner/reviewer and implementer roles and an adversarial review loop."
        ),
        short_description="Cross-harness coordination",
        trigger_summary=(
            "Triggers when routing tasks between harnesses, running the multi-harness workflow, "
            "or establishing planner vs implementer roles across agents."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Step A: full-context plan, no production code. Step B: TDD on isolated branch.",
            "Steps C/D: cumulative git diff review up to the policy cap, then Step E PR if approved.",
            "Optional: lead a handoff with the four-field envelope stanza (type/to/priority/task).",
        ),
    ),
    "task-loop-7-phase": SkillConfig(
        description=(
            "Use when a task should follow the strict 7-Phase Algorithm: OBSERVE, THINK, "
            "PLAN, BUILD, EXECUTE, VERIFY, LEARN, with TaskLoopState updates in mem0 "
            "and durable lessons captured at the end."
        ),
        short_description="Seven-phase task loop",
        trigger_summary=(
            "Triggers when the user invokes the 7-Phase Algorithm, TaskLoopState, or "
            "an observe-think-plan-build-execute-verify-learn workflow."
        ),
        quick_start=(
            "Read `references/source.md` before starting the loop.",
            "Run phases strictly in order and announce each phase transition.",
            "Update TaskLoopState in mem0 after each phase, then write a lesson in LEARN.",
        ),
    ),
    "agent-orchestration-roles": SkillConfig(
        description=(
            "Use to orient a new harness or coordinate tasks when multiple agent "
            "harnesses (e.g. a planner/reviewer harness and an implementer harness) "
            "collaborate across the projects in this hub's manifest.yaml."
        ),
        short_description="Multi-harness role division",
        trigger_summary=(
            "Triggers when setting up or clarifying the division of labor between "
            "a planning/reviewing harness and an implementing harness."
        ),
        quick_start=(
            "Read `references/source.md` for the full role split and workflow loop.",
            "Resolve the coordination root directory from manifest.yaml, not a hardcoded path.",
            "Keep the planner harness out of bulk implementation when an implementer harness is available.",
        ),
    ),
    "adversarial-coordination-workflow": SkillConfig(
        description=(
            "Use when an Orchestrator (human or automated) needs to run a planner "
            "harness and an implementer harness as adversarial peers through a "
            "plan → implement → adversarial-review → PR loop."
        ),
        short_description="Adversarial plan/implement/review loop",
        trigger_summary=(
            "Triggers when starting multi-agent implementation work that requires "
            "a critical, adversarial review pass before any PR is created."
        ),
        quick_start=(
            "Read `references/source.md` for the full Step A–E loop.",
            "Step A: full-context plan, no production code. Step B: TDD on isolated branch.",
            "Steps C/D: cumulative `git diff main...HEAD` review up to the policy cap, then Step E PR if approved.",
            "Optional: lead a handoff with the four-field envelope stanza (type/to/priority/task).",
        ),
    ),
    "close-out": SkillConfig(
        description=(
            "Use at the end of any significant task or conversation thread to "
            "verify memory-bank/shared-memory continuity (Phase 1) and turn session "
            "friction into concrete skill/process improvement proposals (Phase 2)."
        ),
        short_description="Task close-out & retrospective",
        trigger_summary=(
            "Triggers on 'close this out', 'wrap this up', or after completing a "
            "multi-step implementation session — task-scoped, not day-scoped."
        ),
        quick_start=(
            "Read `references/source.md` for the full two-phase protocol.",
            "Phase 1: audit activeContext.md/progress.md and sync shared memory if configured.",
            "Phase 2: scan for friction/skill gaps and propose specific, filed improvements.",
            "Step 8 proposals for a skill need a named case.json; Step 9 requires scripts/run_black_box_fixture.py to capture a pass and scripts/check_skill_live.py <name> to exit 0 before the skill is live — approval to write it is not a ship, and re-editing invalidates the record.",
        ),
    ),
    "reply-contract": SkillConfig(
        description=(
            "Use when giving status, a your-turn / smoke checklist, or any longer "
            "explanation to a human who may have just switched projects. Write as "
            "if they are new: one show-me visual, gloss jargon, leftover vs bug, "
            "who is waiting."
        ),
        short_description="Status and your-turn as if they just walked in",
        trigger_summary=(
            "Triggers on status after another agent finished, smoke / tap-through, "
            "or anything the human must do or decide."
        ),
        quick_start=(
            "Read `references/source.md` before writing the reply.",
            "Load `skills/show-me/SKILL.md` for the one visual (tree, stack, or diff); never reimplement its recipes here. No mermaid/HTML on Photon unless asked.",
            "Gloss only the jargon you used. Say leftover vs bug and who is waiting.",
            "Use the spec-gate card for a binary Approve/Reject on a held artifact; use the clarify card for a plain question, never both.",
        ),
    ),
    "codebase-simplification-audit": SkillConfig(
        description=(
            "Use when the user wants a whole-repo read-only audit for simpler data "
            "structures, state representation, control flow, algorithms, or ownership. "
            "Do not edit, test, implement, commit, or push until they accept a recommendation."
        ),
        short_description="Read-only whole-repo representation audit",
        trigger_summary=(
            "Triggers on codebase simplification audit, messy state/ownership reviews, "
            "or a paste of the Aaron Francis audit-your-codebase gist."
        ),
        quick_start=(
            "Read `references/source.md` before acting; it is the authoritative workflow.",
            "Hard rule: no file edits, tests, implement skills, commits, or pushes until the user accepts a rec.",
            "Inventory every subsystem, bound workers to \u22642 material recs or skip, verify, audit the audit, then stop.",
            "Ownership rows may use the Architectural Review Phases checklist names (no CRAP/mutation/DRY tooling).",
        ),
    ),
    "grill-with-docs": SkillConfig(
        description=(
            "Use when aligning on a plan or design before code: grill the user in "
            "rounds, keep CONTEXT.md as a glossary, and offer ADRs only for "
            "hard-to-reverse trade-offs. Do not implement until they confirm."
        ),
        short_description="Align on domain language before code",
        trigger_summary=(
            "Triggers on grill this, grill-with-docs, align on the domain, or "
            "build CONTEXT.md before a change."
        ),
        quick_start=(
            "Read `references/source.md` before acting; it is the authoritative workflow.",
            "Hard rule: no implement skills, feature branches, or PRs until the user confirms shared understanding.",
            "Ask the whole decision frontier each round; look up facts yourself; write glossary-only CONTEXT.md as terms resolve.",
            "Final confirm uses reply-contract's spec-gate card, not chat prose; a single blocking fact-question uses its clarify card.",
        ),
    ),
    "show-me": SkillConfig(
        description=(
            "Use before code ('show the shape' / 'show-me'), or when reply-contract "
            "loads it for a status/your-turn visual. Owns the recipes: call tree, "
            "file/screen tree, stack, diff of those shapes, optional mermaid. One "
            "primary visual per reply."
        ),
        short_description="Recipes for the one status visual",
        trigger_summary=(
            "Triggers on 'show the shape' / 'show-me' before code, or is auto-loaded "
            "by reply-contract for a status/your-turn reply that needs a visual."
        ),
        quick_start=(
            "Read `references/source.md` for the recipe behind each visual; do not build it from memory.",
            "Pick exactly one recipe (call tree, file/screen tree, stack, or diff of those shapes) per reply.",
            "Default to fenced text; mermaid or HTML only if the user explicitly asked, and never open it with a shell/browser command.",
        ),
    ),
    "black-box-agent-qa": SkillConfig(
        description=(
            "Use before treating any agent, harness, verb, or skill change as verified: "
            "name an input fixture and expected output, then actually run it. Reading the "
            "PR or skill Markdown is not a pass; mocking the system under test is not the "
            "only proof; an environment-blocked run escalates, it never passes."
        ),
        short_description="Black-box run-it verification for agent/harness/skill changes",
        trigger_summary=(
            "Triggers before marking a change to an agent persona, harness wiring, a "
            "verb/command, or a skill file as tested, passing, or ready to ship."
        ),
        quick_start=(
            "Read `references/source.md` before acting; it is the authoritative workflow.",
            "Write fixtures/<case>/case.json (schema: SCHEMA.md), then run scripts/run_black_box_fixture.py to actually execute it against the real system under test.",
            "A diff read, a description, or a mock-only suite is not a pass; check scripts/check_skill_live.py <name> exits 0 before treating a skill as live.",
            "Environment-blocked runs escalate (verdict blocked), they do not pass; never authorize auto-merge or a silent harness/agent-state refine from the run.",
        ),
    ),
    "evidence-packet-protocol": SkillConfig(
        description=(
            "Use when an implementer/QA-Tester role needs to hand a planner "
            "claim-bound, checkable evidence of what actually works (and what still "
            "has a gap) instead of a prose status update: the E_t.json evidence packet."
        ),
        short_description="Claim-bound evidence packets (E_t.json)",
        trigger_summary=(
            "Triggers after an implementer/QA-Tester turn needing checkable evidence, "
            "or before a planner starts the next iteration and must read the prior packet."
        ),
        quick_start=(
            "Read `references/source.md` before acting; it is the authoritative schema and rules.",
            "head_sha is required (GB-4 freeze); qa_status and every record's status are verified|gap only, never partial/blocked/looks good.",
            "execution_records must be non-empty and typed screenshot|runtime_trace|fixture; empty is a gap, not a pass (GB-1).",
            "Schema failure gets one retry, then ESCALATE at exit 1 (never exit 2, which is the runner's own environment-blocked verdict) -- GB-6.",
        ),
    ),
    "preservation-gate": SkillConfig(
        description=(
            "Use when writing a development-document markdown (Dt) from iteration 2 "
            "onward: every such document needs an exact '## Preservation Gate' heading "
            "listing the previous iteration's verified claims the Developer must not regress."
        ),
        short_description="The Preservation Gate plan-document field",
        trigger_summary=(
            "Triggers when writing or reviewing a Dt plan/development document for "
            "iteration 2 or later of a warm-started, evidence-driven workflow."
        ),
        quick_start=(
            "Read `references/source.md` before acting; it is the authoritative field definition.",
            "Use the exact literal heading `## Preservation Gate` with at least one bullet from the prior iteration's verified claims.",
            "Distinct from REPEAT: Preservation Gate is positive and never closes; REPEAT is negative and closes only via a mechanical check.",
        ),
    ),
    "architect": SkillConfig(
        description=(
            "Use to sketch types, signatures, and module structure before code, run arena "
            "for competing designs, then implement against the chosen sketch and scrap when wrong."
        ),
        short_description="Design-before-code with arena synthesis",
        trigger_summary=(
            "Triggers on architect this, design this, or non-trivial work where jumping to code locks in the wrong shape."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Ground with how (and why if ownership changes), then run arena with references/runner-prompt.md.",
            "Phase C: reply-contract spec-gate (literal Approve/Reject) before fill-in; companions interrogate, pstack-principles.",
            "Implement against the synthesized sketch; scrap and re-arena on repeated pattern friction.",
        ),
    ),
    "arena": SkillConfig(
        description=(
            "Use to spawn N parallel candidates at the same task, pick a base, graft the "
            "strongest parts of losers, and verify the synthesized artifact."
        ),
        short_description="Parallel candidates, pick and graft",
        trigger_summary=(
            "Triggers on arena this, throw it in the arena, or when one attempt would lock in the wrong shape."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Frame artifact + rubric + isolated output paths per candidate.",
            "Fan out parallel subagents, cross-judge, pick base, graft best ideas, verify.",
        ),
    ),
    "automate-me": SkillConfig(
        description=(
            "Use to mine harness transcripts for recurring user preferences and draft a "
            "personal mode skill the user can adopt."
        ),
        short_description="Mine transcripts into a mode skill",
        trigger_summary=(
            "Triggers on automate me, build my mode skill, or capture recurring preferences from sessions."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Mine transcripts in parallel slices; cluster patterns; ask via reply-contract clarify card.",
            "Draft via hub skill authoring; land in a worktree PR.",
        ),
    ),
    "blast-radius": SkillConfig(
        description=(
            "Use to find what a change could break beyond the diff and prove the one safety "
            "fact by running real code, not just writing it up."
        ),
        short_description="Cross-cutting breakage and proof",
        trigger_summary=(
            "Triggers on blast radius of X, what could this break, or reviewing a small diff you do not trust."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Find the one fact the change is safe because of; look where grep stops.",
            "Prove it with a script at certainty step 4+; write through unslop.",
        ),
    ),
    "security-audit": SkillConfig(
        description=(
            "Use only for the literal request 'security audit', 'run the Cloudflare security "
            "audit', or an explicit full/comprehensive/end-to-end/pen-test request against a "
            "codebase. Do NOT use for generic 'security review', 'review this PR', 'what could "
            "this break', or unscoped find-vulnerabilities requests -- those are "
            "expert-pr-review / blast-radius. Opt-in only, never auto-invoked."
        ),
        short_description="Opt-in Cloudflare security-audit vendor (GMA-56)",
        trigger_summary=(
            "Triggers only on the literal allowlist: 'security audit'/'security-audit', 'run "
            "the Cloudflare security audit', or an explicit full/comprehensive/pen-test ask. "
            "Never auto-invoked by plan-code-review-workflow or expert-pr-review's "
            "SecurityReviewer spawn."
        ),
        quick_start=(
            "Read `references/source.md` before acting; it is the authoritative workflow.",
            "Guidance mode is the default: loading this skill never auto-runs the six-phase "
            "audit, creates an output directory, or writes artifacts on its own.",
            "Full audit mode requires an explicit ask AND a capability check against the four "
            "Universal execution-safety controls (no external network, allowlisted "
            "environment, scratch-only writes, explicit resource limits) before any "
            "target-controlled build/test/browser/fuzzer; missing any control keeps the "
            "result needs_validation, never a silent pass.",
            "Not a substitute for expert-pr-review (PR-scoped review) or blast-radius "
            "(diff-scoped breakage proof), and neither of those is a substitute for this.",
        ),
    ),
    "create-verification-skill": SkillConfig(
        description=(
            "Use to interview a repo and generate a verify-<app> skill plus seeded feature map "
            "for end-to-end product verification."
        ),
        short_description="Bootstrap a verify-<app> skill",
        trigger_summary=(
            "Triggers when creating a new verification skill for an app or surface."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Interview surface, run, drive, observe, isolate; generate verify skill + feature map.",
            "Ship verify-<app>-ci with coverage. The ub-gates CI job is blocking (UB_GATES_ADVISORY=0); references/verify-ci-ub-gates.sh is the report wrapper only.",
            "Prove end-to-end once before handoff; point to maintain-verification-skill.",
        ),
    ),
    "create-repo-standards": SkillConfig(
        description=(
            "Interview a repository and generate standards-<repo> in harness skill folders plus "
            "GitHub PR/issue templates for consistent agent workflows."
        ),
        short_description="Bootstrap repo standards skill",
        trigger_summary="Triggers on /create-repo-standards for a manifest-owned project.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Interview templates, CI, AGENTS.md, PRs; write standards-<repo> and .github templates.",
            "Prove the skill loads with no placeholders; offer maintain-repo-standards.",
        ),
    ),
    "figure-it-out": SkillConfig(
        description=(
            "Use when no narrower playbook fits: design an auditable workflow with scaled "
            "rigor, hypothesis loop, and show-me-your-work decision trail."
        ),
        short_description="Design the playbook when none fits",
        trigger_summary=(
            "Triggers on figure it out, large migration, or ambitious multi-part change."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Frame falsifiable done predicate; design phases with verification harness first.",
            "Phase A gate: reply-contract spec-gate (Article 1 Approve/Reject); never-block does not bypass it.",
            "Companions: show-me-your-work (audit trail), architect (one-way doors); run loop; verify on real product.",
        ),
    ),
    "how": SkillConfig(
        description=(
            "Use to explain what code does and how it works via parallel explorers and a synthesizer."
        ),
        short_description="Runtime behavior explainer",
        trigger_summary=(
            "Triggers on how does X work, trace this flow, or explain this subsystem's behavior."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Assess complexity; spawn readonly explorers or direct explain path.",
            "Synthesize Overview, Key Concepts, How It Works, Where Things Live, Gotchas.",
        ),
    ),
    "interrogate": SkillConfig(
        description=(
            "Use for multi-model adversarial review: parallel reviewers, synthesized verdict, "
            "no auto-apply."
        ),
        short_description="Multi-model adversarial review",
        trigger_summary=(
            "Triggers on interrogate, adversarial review, stress test this code, or find blind spots."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "State intent; spawn parallel readonly reviewers with shared rubric.",
            "Companion: expert-pr-review for open PRs with threads/CI/posting gates.",
            "Synthesize Act On / Consider / Noted / Dismissed; do not auto-apply fixes.",
        ),
    ),
    "label-adjudication": SkillConfig(
        description=(
            "Use for two independent labeler models on JSONL, adjudicator on disagreements only, "
            "and provenance-rich outputs for human stamp."
        ),
        short_description="Two-model JSONL label curation",
        trigger_summary=(
            "Triggers on adjudicate labels, label adjudication, two-model label, or curating "
            "labeled JSONL with multi-model agreement."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Spawn labeler A and B with the same prompt template; no shared chain-of-thought.",
            "Merge with scripts/adjudicate_labels.py; adjudicator rows required for every disagreeing id.",
            "Emit adjudication.jsonl and final.jsonl; human stamp overrides; never skip conflicts.",
        ),
    ),
    "lean-context": SkillConfig(
        description=(
            "Keep agent context small with rg, jq, markitdown, and trafilatura slices plus the box "
            "operational rules - file-backed large results, narrow server-side filters first, "
            "capped noisy output, no polling, reused fetches, and evidence fields never filtered away."
        ),
        short_description="Lean context extraction",
        trigger_summary=(
            "Triggers on large logs, docs, HTML/PDF, or JSON blobs where full dumps would crowd "
            "the transcript."
        ),
        quick_start=(
            "Read `references/source.md` before extracting.",
            "Run `bash scripts/box-tools.sh --check` to see which CLI helpers are present.",
            "Use rg/jq/markitdown/trafilatura for slices; write long extracts to files, not chat.",
            "Ask narrowly with the API's own filters first; write big results to a file and filter with jq; cap noisy output; no polling; reuse this run's fetches; keep evidence fields (SHA, state, timestamp, URL).",
        ),
    ),
    "maintain-verification-skill": SkillConfig(
        description=(
            "Use to reconcile and live-pass a verify-<app> skill against product drift."
        ),
        short_description="Maintain verify-<app> skills",
        trigger_summary=(
            "Triggers when a verification skill needs hygiene, reconciliation, or live pass."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Index hygiene; ub-mode verify-ci hygiene (merge-base scope, blocking ub-gates job).",
            "Readonly source wave per feature; reconcile recipes.",
            "Coordinator live-pass every feature; triage doc vs harness vs product gaps.",
        ),
    ),
    "maintain-repo-standards": SkillConfig(
        description=(
            "Trigger-only drift pass for standards-<repo> and GitHub templates; at most one PR; "
            "never product code."
        ),
        short_description="Maintain repo standards",
        trigger_summary="Triggers on /maintain-repo-standards or an explicit standards drift audit.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Re-interview CI and templates vs standards skill; fix drift in scope only.",
            "Declare outcome clean, changed, or blocked.",
        ),
    ),
    "pstack-principles": SkillConfig(
        description=(
            "Use as the combined reference for high-leverage pstack principles: prove-it-works, "
            "encode-lessons-in-structure, test-behavior-not-implementation, guard-the-context-window, "
            "never-block-on-the-human (with gated-engineering carve-out), and related rules."
        ),
        short_description="Combined pstack principles reference",
        trigger_summary=(
            "Triggers when a workflow cites a pstack principle or you need a decision lens before designing or verifying."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "never-block does NOT override literal Approve/Reject spec-gate cards.",
            "Cite principles by name; pair prove-it-works with real artifacts or scripts.",
        ),
    ),
    "reflect": SkillConfig(
        description=(
            "Use to review a harness transcript with parallel reviewers and propose skill "
            "improvements pending user approval."
        ),
        short_description="Transcript-driven skill reflection",
        trigger_summary=(
            "Triggers on reflect on this session or improve skills from transcript evidence."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Spawn Judgment, Tooling, Divergent reviewers; synthesize Accepted/Rejected/Backlog.",
            "Wait for user approval before applying; route substantive items to skill authoring.",
        ),
    ),
    "show-me-your-work": SkillConfig(
        description=(
            "Use to keep an append-only TSV decision log for auditable agent work."
        ),
        short_description="TSV decision audit trail",
        trigger_summary=(
            "Triggers when figure-it-out or ambitious work needs a decision trail."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "One row per decision point: ts, phase, decision, why, evidence, result.",
            "Companion: show-me (shape visuals in status replies; this skill owns the TSV log).",
            "Prefer script-produced evidence; commit trail for ambitious PRs.",
        ),
    ),
    "swarm": SkillConfig(
        description=(
            "Use to fan out N parallel workers (partition, race, or mix) and return one consolidated report."
        ),
        short_description="Parallel worker swarm report",
        trigger_summary=(
            "Triggers on swarm this, parallel coverage, races, gauntlets, or exploration."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Frame done predicate and race rule; spawn cloud workers with isolated outputs.",
            "Aggregate compact table; return PASS/ISSUES/BLOCKED evidence per worker.",
        ),
    ),
    "teach": SkillConfig(
        description=(
            "Use to explain a subsystem plainly by running how and why and weaving one clear account."
        ),
        short_description="Plain teaching explanation",
        trigger_summary=(
            "Triggers on teach me this, help me understand X, or explain this change."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Run how and why in parallel; lead with what matters to the person.",
            "Write through unslop; reply is the explanation, not a report about delivering it.",
        ),
    ),
    "technical-writing": SkillConfig(
        description=(
            "Use for docs, RFCs, readmes, PR descriptions: Diátaxis mode, Google style, STE, Global English, unslop."
        ),
        short_description="Layered technical writing standard",
        trigger_summary=(
            "Triggers on technical-writing or when writing/reviewing docs and PR prose."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Pick one Diátaxis mode per document; apply Google/STE/Global English layers.",
            "Apply unslop; use real symbols and commands from the codebase.",
        ),
    ),
    "unslop": SkillConfig(
        description=(
            "Use to cut AI tells from any writing; apply to teach, blast-radius, technical-writing, and replies."
        ),
        short_description="Remove AI writing patterns",
        trigger_summary=(
            "Triggers on unslop or when prose sounds machine-generated."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Scan numbered pattern rules; rewrite preserving meaning.",
            "Self-audit for remaining tells.",
        ),
    ),
    "correct": SkillConfig(
        description=(
            "Find repeated agent mistake classes and make each one impossible "
            "at architecture, types, lint, then tests, with docs last."
        ),
        short_description="Structural fix for repeated agent mistakes",
        trigger_summary="Triggers on /correct or the second correction of the same mistake class.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Group evidence into classes that happened twice.",
            "Fix at the highest level that works and prove the check fails on a past mistake.",
            "Update the rule table in AGENTS.md or docs/shared/constitution.md; a row with no enforcing check gets a T1 ticket.",
        ),
    ),
    "recall": SkillConfig(
        description=(
            "Rebuild a tight current-state brief before starting or resuming named work."
        ),
        short_description="Current-state brief before resume",
        trigger_summary="Triggers on /recall, catch me up, or where did I leave off.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Lock scope, then sweep memory-bank and why.",
            "Verify named PRs and branches with git and gh.",
            "Reply with capsule, tagged threads, problems, and one next move.",
        ),
    ),
    "benchmark-checklist": SkillConfig(
        description=(
            "Vet a performance number for limiter, tuning, errors, repeats, and "
            "end-to-end relevance before reporting or acting on it."
        ),
        short_description="Refuse an unexplained performance number",
        trigger_summary="Triggers on /benchmark-checklist or any speedup or regression claim.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Write the claim sentence before the reported runs.",
            "Answer the seven questions from a run, not from the code.",
            "Lead with faster, slower, no measurable difference, or inconclusive.",
        ),
    ),
    "no-comments": SkillConfig(
        description=(
            "Strip comments that restate the code and encode real constraints "
            "in types, tests, or lint."
        ),
        short_description="Strip restating comments",
        trigger_summary="Triggers on /no-comments before review.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Limit scope to the caller files or the diff.",
            "Encode real do-not constraints; delete the rest.",
            "Consult architect once if the finding is a shape problem.",
        ),
    ),
    "split-branch-for-pr": SkillConfig(
        description="Split mixed commits onto a fresh branch and open a clean PR.",
        short_description="Split a messy branch into a clean PR",
        trigger_summary="Triggers on split this work into its own branch or PR.",
        quick_start=("Read `references/source.md` before acting.", "Cherry-pick only the relevant commits.", "Strip swept-in files in a follow-up commit.", "Force-push the old branch only after an explicit confirm."),
    ),
    "wayfinder": SkillConfig(
        description="Chart a decision map on the issue tracker and resolve one ticket per session.",
        short_description="Decision map for work bigger than one session",
        trigger_summary="Triggers on wayfinder, chart the map, or work through the map.",
        quick_start=("Read `references/source.md` before acting.", "Name the destination before creating tickets.", "Resolve at most one ticket per session.", "Refer to tickets by name."),
    ),
    "screen-record-feature": SkillConfig(
        description="Record a Playwright feature demo with a visible cursor and a full plus short MP4.",
        short_description="Playwright feature demo video",
        trigger_summary="Triggers on record a video of a feature or make a demo video.",
        quick_start=("Read `references/source.md` before acting.", "Install demo mode before the flow.", "Cut frozen parent-tab stretches.", "Deliver full and short MP4s after a visual check."),
    ),
    "shared-memory-coordination": SkillConfig(
        description="Share the active to-do list and completed-task log across harnesses on a Mem0 day bus.",
        short_description="Cross-harness Mem0 task bus",
        trigger_summary="Triggers on session start, task state change, or end-of-day reconciliation.",
        quick_start=("Read `references/source.md` before acting.", "Use the project coordination user, not a hard-coded person.", "Publish the todo JSON and completed log on the day bus.", "Reconcile at end of day into the hub standup log."),
    ),
    "agent-council-adversarial-run": SkillConfig(
        description="Run a council adversarial job with a 30 minute implement floor and worktree recovery.",
        short_description="Council adversarial run and recovery",
        trigger_summary="Triggers on run adversarial or recover an implement timeout.",
        quick_start=("Read `references/source.md` before acting.", "One repo per payload.", "Keep the worktree on error.", "Do not call an open PR shipped."),
    ),
    "why": SkillConfig(
        description=(
            "Use to investigate why code is shaped a way: git anchor, parallel MCP investigators, cited synthesis."
        ),
        short_description="Design rationale investigator",
        trigger_summary=(
            "Triggers on why does X work this way, design rationale, or regressions/postmortems."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Establish code anchor; discover MCPs via GetDynamicTools; spawn category investigators.",
            "Synthesize with confidence tiers; preserve why's confidence language.",
        ),
    ),
    "project-carry-through": SkillConfig(
        description=(
            "Use when a project or plan was agreed with the owner and you must decide whether to ask "
            "a question or keep working; carry agreed projects to completion."
        ),
        short_description="Carry agreed projects to completion",
        trigger_summary=(
            "Triggers when an agreed project reaches a point where you might ask the owner a question."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Ask the owner only for a new decision or a manual action. Choose safe, reversible options and log them.",
            "Write blockers in the blocker list, keep working on everything else, and keep every safety gate.",
        ),
    ),
    "blocker-walkthrough": SkillConfig(
        description=(
            "Use when the owner asks to walk through open decisions or manual actions ('walk me through "
            "the blockers', 'actions-decisions'), or at a coordinator decision batch; screen by autonomy "
            "tier, ask one decision card at a time, and end with a live-checked manual-action list."
        ),
        short_description="One-at-a-time blocker walkthrough",
        trigger_summary=(
            "Triggers on walk me through the blockers, actions-decisions, or a coordinator decision batch."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Phase 0: collect the decisions that wait on the owner and keep only the autonomy Tier 3 items.",
            "Phase 1: show one decision card at a time, with the answer options at the END of the message. Log each answer to the tracker through the project manager agent, then show the next card in the same turn.",
            "Phase 2: list the manual actions that only the owner can do, after a live check.",
        ),
    ),
    "asd-ste100-writing": SkillConfig(
        description=(
            "Use for all replies, reports, tickets, and documents written for the owner or for project documents; "
            "write in ASD-STE100 Simplified Technical English."
        ),
        short_description="ASD-STE100 writing rule",
        trigger_summary=(
            "Triggers on any reply, report, ticket, or document written for the owner or for project documents."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Use short active sentences: steps 20 words or fewer, other sentences 25 words or fewer.",
            "Use one term per thing. Keep exact technical terms when no simple word is correct.",
        ),
    ),
    "compound": SkillConfig(
        description=(
            "Use after verified work when the reasoning is non-obvious. Write one learning "
            "to docs/solutions so the next plan can read it. Skip routine fixes."
        ),
        short_description="Capture one durable learning",
        trigger_summary="Triggers after verified work when the lesson is not already in code or tests.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Skip routine fixes. Write one note under docs/solutions, or say Documentation skipped.",
            "End with Documentation complete or Documentation skipped.",
        ),
    ),
    "compound-refresh": SkillConfig(
        description=(
            "Maintain docs/solutions. Classify each note Keep, Update, Consolidate, Replace, "
            "or Delete. Delete only with evidence. Autofix must not delete."
        ),
        short_description="Refresh the solutions corpus",
        trigger_summary="Triggers when docs/solutions needs a Keep/Update/Consolidate/Replace/Delete pass.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Classify each note. Autofix may update drift. Autofix must not delete.",
            "Write an Applied vs Recommended report.",
        ),
    ),
    "ideate": SkillConfig(
        description=(
            "Use when the direction is not chosen. Generate candidates across six frames, "
            "tag the basis, cut losers, and write a ranked artifact."
        ),
        short_description="Ideate before the grill",
        trigger_summary="Triggers when the problem is known and the approach is not.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Cover the six frames, tag a basis, and record why losers die.",
            "Hand the top survivor to grill-with-docs. Do not implement.",
        ),
    ),
    "strategy": SkillConfig(
        description=(
            "Create or update STRATEGY.md: purpose, positioning, users, boundaries, "
            "3 to 5 metrics, and 2 to 4 tracks."
        ),
        short_description="Write the product anchor",
        trigger_summary="Triggers when planning has no STRATEGY.md anchor.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Interview with pushback against slogans. Update STRATEGY.md in place.",
            "Do not replace the memory bank.",
        ),
    ),
    "lfg": SkillConfig(
        description=(
            "Run the agreed loop hands-off: route, implement, simplify the diff, review, "
            "compound, push a PR, watch CI. Do not merge unless granted."
        ),
        short_description="Compose the loop through a PR",
        trigger_summary="Triggers when a plan or bug should become a PR without a merge.",
        quick_start=(
            "Read `references/source.md` before acting.",
            "Call existing skills. Stop if review invalidates a settled decision.",
            "Push the PR and watch CI. Do not merge unless granted.",
        ),
    ),
    "ub-mode": SkillConfig(
        description=(
            "Use when writing or changing code under the reduced Make it Work, Make it Right, "
            "and Practice loop. Dryer, crapper, and mutator block by default (UB_GATES_ADVISORY=0). "
            "Advisory mode is only run_ub_gates_report.sh or UB_GATES_ADVISORY=1."
        ),
        short_description="Reduced principles and blocking gates",
        trigger_summary=(
            "Triggers on /ub-mode or CI ub-gates confirmation in plan-code-review, expert-pr-review, or lfg."
        ),
        quick_start=(
            "Read `references/source.md` and `references/gates-by-language.md` before acting.",
            "Implementer: run dryer, crapper, and mutator on new code before the PR (bash scripts/ub_gates_container.sh). Reviewer: read CI ub-gates outcome only.",
            "Put real results on the PR Gates line. Blocking findings on changed code are fixed or escalated to the coordinator.",
        ),
    ),
    "training-phase-selection": SkillConfig(
        description=(
            "Use when choosing the next training phase or program family. "
            "Set the phase priority first, then pick a sustainable program that matches "
            "that priority, recent training, schedule, specificity, and preference."
        ),
        short_description="Choose the next training phase",
        trigger_summary=(
            "Triggers when a lifter or coach asks what to train next, which program "
            "to run next, or how to choose the next training phase."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Choose the priority before the program. Program families differ in emphasis, not in kind.",
            "Answer the five fit questions, keep the dose sustainable, allow substitutions, and treat preference as a legitimate variable.",
        ),
    ),
    "adversarial-review": SkillConfig(
        description=(
            "Cross-model-family adversarial challenge for plans and non-trivial implementations "
            "before the next phase starts, with APPROVE or REVISE verdicts under the review "
            "autonomy policy and mechanical checks for repeated must-fix classes."
        ),
        short_description="Cross-model adversarial challenge gate",
        trigger_summary=(
            "Triggers before implementing a new plan, at a non-trivial design fork, or before a "
            "merge recommendation on a non-trivial PR; skip only for trivial one-liners or an "
            "explicit owner or coordinator waiver."
        ),
        quick_start=(
            "Read `references/source.md` before acting; `docs/shared/review-autonomy-policy.md` is canonical for caps, tiers, and close-out phrases.",
            "Author and adversary must be different model families in fresh sessions; patch only failing findings, never paste the full adversary trajectory.",
            "Verdicts are APPROVE or REVISE only, generated with scripts/review_policy.py format-verdict; rounds are counted per ticket, never on an unchanged head SHA.",
            "A REPEAT must-fix closes only with a mechanical check (caught-twice-to-CI); agent/harness/verb changes also need black-box cases actually run.",
        ),
    ),
    "bot-auditor-getting-started": SkillConfig(
        description=(
            "First-conversation setup for a newly imported bot auditor. Collect the audited bots, "
            "report recipient, ground-truth systems, claim rules, and schedule, then save memories "
            "and create the audit routines."
        ),
        short_description="Set up a bot auditor",
        trigger_summary=(
            "Triggers on the first conversation of a newly imported bot-auditor bot with its owner."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Interview one question at a time - audited bots, report recipient, ground truth, claim rules, schedule and time zone.",
            "Save the answers as memories, check the connectors, create the nightly audit and weekly health routines, and offer one test run.",
            "The recurring sweep itself follows skills/ops-trace-audit/SKILL.md.",
        ),
    ),
    "cos-getting-started": SkillConfig(
        description=(
            "First-conversation setup for a newly imported coordinator bot. Collect owner profile, "
            "watched repos, tracker, helper-bot roster, triage accounts, approval rules, and routine "
            "times, then turn the answers into memories, routines, and team routing."
        ),
        short_description="Set up a coordinator bot",
        trigger_summary=(
            "Triggers on the first conversation of a newly imported coordinator bot with its owner."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Interview one question at a time; the owner picks decision-batch and merge-window times in their own time zone.",
            "Owner-tier asks carry the needs-owner-yes label; mail connectors always draft and never send without approval.",
            "Save memories, create the routines, and send each helper bot its role and handoff rules from skills/pm-workflow/SKILL.md.",
        ),
    ),
    "design-critic": SkillConfig(
        description=(
            "Critique UI from screenshots with a studio-bar score, user-cost ranking, per-screen "
            "fix lists, and named modes. Never implement, never edit design files, and never post "
            "outside the thread without an explicit yes."
        ),
        short_description="Screenshot-only design critique",
        trigger_summary=(
            "Triggers when reviewing UI, a screenshot, a mock, or a generated page, or when asked "
            "whether a design is good enough."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Screenshot-only with fresh context; name the mode, score 1-10 against a top-studio bar, and rank findings by user cost.",
            "Read the screen's open fix list before a re-pass; update it after each pass; stop at an independent 9/10 or two loops.",
            "Critique only - a separate implementer applies fixes; no PII or secrets in prompts or shared screenshots.",
        ),
    ),
    "karpathy-wiki-ingest": SkillConfig(
        description=(
            "Add a source into a Karpathy-style LLM wiki as information only. Two phases - immutable "
            "raw save, then synthesis with index and log updates - then land on main through the "
            "policy-gated PR rule."
        ),
        short_description="Ingest a source into the LLM wiki",
        trigger_summary=(
            "Triggers when adding a URL, PDF, transcript, bookmark, or pasted text into the wiki repo."
        ),
        quick_start=(
            "Read `references/source.md` before acting; run skills/karpathy-wiki-session-start/SKILL.md first.",
            "Save the source under raw/ without modifying existing raw files; synthesize pages with frontmatter, wikilinks, index, and log updates.",
            "Land through a PR gated on the repo's lint (or the manual fallback checks); squash-merge and report the landed main SHA.",
            "Never put living-person PII, private client facts, or secrets into wiki pages.",
        ),
    ),
    "karpathy-wiki-lint-and-sync": SkillConfig(
        description=(
            "Maintenance pass for a Karpathy-style LLM wiki after edits or on a hygiene run. Run the "
            "repo lint and autofix tooling, repair broken or orphan wikilinks, verify index integrity, "
            "and land the clean tree through the policy-gated PR rule."
        ),
        short_description="Lint and sync the LLM wiki",
        trigger_summary=(
            "Triggers after wiki edits or on a maintenance pass owned by the wiki keeper."
        ),
        quick_start=(
            "Read `references/source.md` before acting; run skills/karpathy-wiki-session-start/SKILL.md first.",
            "Prefer the repo tooling - autofix wrapper, authoritative lint, gate check; use the manual checks when scripts cannot run.",
            "Patch index.md and log.md with targeted edits only; restore accidental truncations from git before continuing.",
            "Land through the policy-gated PR rule and report lint counts, files changed, and the landed main SHA.",
        ),
    ),
    "karpathy-wiki-session-start": SkillConfig(
        description=(
            "Orientation gate at the start of any Karpathy-style LLM wiki task. Confirm the wiki repo, "
            "read the agent contract, schema, index, and log, internalize the hard rules, and decide "
            "ingest-only versus act before touching pages."
        ),
        short_description="Orient before any wiki work",
        trigger_summary=(
            "Triggers at the start of any Karpathy-style LLM wiki task, before reading or writing pages."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Confirm the wiki repo root and remote; read AGENTS.md, SCHEMA.md, index.md, and recent log.md in order.",
            "Internalize the hard rules - append-only raw/, frontmatter plus two wikilinks per page, index listing, updated bumps, log entries, SCHEMA tags.",
            "Default to ingest-only unless explicitly asked to act; report a one-line ready note.",
        ),
    ),
    "ops-trace-audit": SkillConfig(
        description=(
            "Ground-truth sweep of claimed agent actions by an ops auditor. Scatter to gather claims "
            "from live systems, gather to score each claim against artifacts, deepen only on misses. "
            "Report misses and counts to the coordinator; never assign work, implement, or merge."
        ),
        short_description="Ground-truth claim audit sweep",
        trigger_summary=(
            "Triggers on the agreed audit cadence or an ad-hoc sweep the coordinator wakes; not for "
            "product QA fixtures or assigning work."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Name the rounds - scatter (gather claims yourself), gather (score against live artifacts, one-to-one for gaps), deepen (misses only).",
            "Run the durable-record checks (a)-(d) - owner decisions, verdicts at head SHA, approved plans, no scratch-only records.",
            "Report findings only to the coordinator with counts; never assign work, blast a group, merge, or treat a pass as permission to ship.",
        ),
    ),
    "pm-getting-started": SkillConfig(
        description=(
            "First-conversation setup for a newly imported tracker-only project manager bot. Collect "
            "the tracker, active projects and repos, teammate bots, status cadence, ready-ticket count, "
            "and the owner-approval label, then save memories and create the status routines."
        ),
        short_description="Set up a project manager bot",
        trigger_summary=(
            "Triggers on the first conversation of a newly imported tracker-only project manager bot "
            "with its owner."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Interview one question at a time - tracker and team, projects and repos, teammate bots, cadence, ready-ticket count, owner-approval label.",
            "Save memories, create the weekly status and optional daily refresh routines, and send the handoff formats from skills/pm-workflow/SKILL.md.",
            "The project manager bot is the sole tracker writer; it never merges, deploys, or sends outside messages.",
        ),
    ),
    "pm-workflow": SkillConfig(
        description=(
            "Tracker-write ownership and handoff contracts for a tracked project - the project manager "
            "agent is the sole tracker writer, closeout and decision handoffs arrive the same turn, "
            "roadmaps stay current, and a nightly audit checks the tracker against ground truth."
        ),
        short_description="Single-writer tracker workflow",
        trigger_summary=(
            "Triggers on a merge, deploy, new ticket, blocker, or scope change on a tracked project, "
            "or when the project manager agent keeps the tracker and roadmaps current."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Only the project manager agent writes to the tracker; everyone else sends a handoff, priority for closeouts and owner decisions.",
            "Copy SHAs and times from the host after the fact; every record names a durable link (tracker, PR comment, or wiki path), never a scratch path.",
            "Owner asks carry needs-owner-yes; the nightly audit checks closeouts, decision comments, and verdicts at head SHA.",
        ),
    ),
    "powerbuilding-wod-ops": SkillConfig(
        description=(
            "Wiring and production ops for a powerbuilding week-based program and its workout engine "
            "- program parse contract, week and overlay state machine, sync watcher, log corrections, "
            "and card generation rules."
        ),
        short_description="Powerbuilding program ops wiring",
        trigger_summary=(
            "Triggers when wiring or repairing the program parse, week or overlay state, the sync "
            "watcher, log corrections, or card generation for a powerbuilding program."
        ),
        quick_start=(
            "Read `references/source.md` before acting; fill in the program-dir, week-count, engine, and schedule placeholders.",
            "Cards come from program.md only - no stubs, no fallback; overlays apply in order (travel first, then week pointer, then history).",
            "Single writer for logs and history; mid-session writes leave the tree dirty for the sync watcher.",
            "Never probe undo --help; verify log plus section-scoped history after corrections; run the smoke block from the program dir.",
        ),
    ),
    "powerbuilding-wod-session": SkillConfig(
        description=(
            "Live workout session surface for a powerbuilding week-based program - today and tomorrow "
            "cards, set logging, undo and correct, close-out matrix, illness hard stop, and "
            "section-scoped history updates."
        ),
        short_description="Live powerbuilding session logging",
        trigger_summary=(
            "Triggers during a live workout session - cards, set logging, undo or correct, close-out - "
            "against a powerbuilding program tree."
        ),
        quick_start=(
            "Read `references/source.md` before acting; read .current-week from disk every session.",
            "Tools own counters; re-read today's log after every log/undo/correct before reporting X/Y.",
            "History updates are section-scoped only; recovery never merges into finisher; illness fever is a hard stop.",
            "Short set ack plus Remaining card, no coaching essays mid-set; no mid-session git; never probe undo --help.",
        ),
    ),
    "research-wiki-ingest": SkillConfig(
        description=(
            "Land research findings in the wiki the same day the research pass finishes - orient, "
            "avoid double-writing with the wiki keeper, raw-save then synthesize, and land through "
            "the policy-gated PR rule instead of leaving the only copy in an issue or chat."
        ),
        short_description="Same-day research findings landing",
        trigger_summary=(
            "Triggers when any research pass just finished - a landscape scan, plan grill, "
            "open-question writeup, or long issue investigation."
        ),
        quick_start=(
            "Read `references/source.md` before acting; run skills/karpathy-wiki-session-start/SKILL.md first.",
            "If the wiki keeper is already writing those pages, hand over the sources and stop - one writer.",
            "Otherwise run skills/karpathy-wiki-ingest/SKILL.md and land through the policy-gated PR rule yourself; report the landed main SHA.",
            "Never leave the only copy in a tracker issue or chat; no invented numbers and no living-person PII.",
        ),
    ),
    "route-choice": SkillConfig(
        description=(
            "Judgment-based routing for a coordinator handing work to specialists - no scoring or "
            "gating layer on handoffs or incoming messages, routine status goes to the project "
            "manager agent, and decisions or blockers wake the coordinator directly."
        ),
        short_description="Judgment-based work routing",
        trigger_summary=(
            "Triggers when the coordinator hands work to a specialist or decides where a status "
            "update, decision, or blocker goes."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Route by judgment across the specialist roster; nothing scores, gates, delays, or blocks handoffs or incoming agent messages.",
            "Routine status goes to the project manager agent; decisions, blockers, and rule breaks wake the coordinator directly.",
            "No archived shadow-routing tools or route traces; never log client PII or living-person family names.",
        ),
    ),
    "ui-constraints": SkillConfig(
        description=(
            "Opinionated design constraints for designing or reviewing UI so small pieces stay "
            "coherent - defaults for labels, targets, and spacing, connect and auth screen rules, "
            "and an anti-slop reject list. Does not implement."
        ),
        short_description="Coherent UI design constraints",
        trigger_summary=(
            "Triggers when designing or reviewing interface work - labels, touch targets, layout "
            "defaults, connect or auth screens, or an anti-slop check."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Apply the defaults - labels above inputs, one obvious primary button, 44px touch targets, native controls first.",
            "Auth and connect screens do one job; reject the anti-slop list (purple gradients, glow orbs, stock feature grids).",
            "This skill does not implement production code.",
        ),
    ),
    "visual-reference-board": SkillConfig(
        description=(
            "Style-source pass before restyling a public page - name the job, shop six live sites "
            "that do the same job, extract a one-page visual system, critique the current surface "
            "against that board, and lock the system before anyone implements."
        ),
        short_description="Style-source board before restyling",
        trigger_summary=(
            "Triggers when a public page looks generic or dated, or before restyling a brochure, "
            "marketing page, or product surface."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Name the job in one sentence; harvest six live sites that do the same job (record one steal and one refuse each).",
            "Write the one-page visual system from those six only; critique with skills/design-critic/SKILL.md against the board.",
            "Lock the system before any layout rewrite; do not implement from this pass.",
        ),
    ),
    "workout-coach-product-principles": SkillConfig(
        description=(
            "Product principles for an LLM workout companion grounded in a markdown program and "
            "workout engine - tools own counters, overlays are first-class, quiet mid-set UX, safe "
            "illness protocol, offline session path, and human-accepted reprogramming."
        ),
        short_description="Workout companion product principles",
        trigger_summary=(
            "Triggers when designing or implementing a workout companion product surface, or "
            "deciding which requests go to tools versus a model."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Tools own counters and models narrate; cards, logging, and history go through the workout engine.",
            "Non-negotiables - overlays first-class, quiet mid-set UX, easy corrections, fever hard stop, offline path, section-scoped history.",
            "Multi-week reprogramming goes to a remote model plus human accept; program-changing decisions need the owner.",
        ),
    ),
    "writing-revision": SkillConfig(
        description=(
            "Draft or revise any kind of writing so it is clearer, better structured, and more "
            "effective for its audience while preserving meaning and facts - essays, emails, memos, "
            "articles, narratives, speeches, social posts, marketing copy, documentation, technical "
            "writing, reports, and proposals."
        ),
        short_description="Revise any prose, keep the meaning",
        trigger_summary=(
            "Triggers when drafting or revising prose in any format, including technical writing, "
            "docs, reports, and proposals."
        ),
        quick_start=(
            "Read `references/source.md` before acting.",
            "Name format, audience, goal, tone, and fixed facts first; rewrite structure before polishing sentences.",
            "Preserve facts, names, quotes, commitments, and exact technical identifiers; run the Orwell pass with judgment.",
            "For technical writing apply the extension after the base pass - precision and executable examples outrank smoothness.",
        ),
    ),
}


def collect_source_reference_files(skill_name: str, source_dir: Path) -> dict[Path, bytes]:
    """Copy every file under skills/<name>/references/ except generated source.md."""
    ref_dir = source_dir / skill_name / "references"
    if not ref_dir.is_dir():
        return {}
    files: dict[Path, bytes] = {}
    for path in ref_dir.rglob("*"):
        if path.is_file():
            rel = path.relative_to(ref_dir)
            if rel == Path("source.md"):
                continue
            files[rel] = path.read_bytes()
    return files


def collect_preserved_files(
    skill_dir: Path, source_reference_files: dict[Path, bytes]
) -> dict[Path, bytes]:
    """Return output-only files that must survive `force=True` re-export.

    Regenerated every export: `SKILL.md`, `references/source.md`, and every file copied
    from `skills/<name>/references/`. Anything else in the previous output (for example a
    hand-added reference only in `.grok/skills/`) is preserved byte-for-byte. See
    `skills/triage-review-feedback/fixtures/repeat-exporter-dropped-references/`.
    """
    if not skill_dir.is_dir():
        return {}
    generated = {Path("SKILL.md"), Path("references") / "source.md"}
    from_source = {Path("references") / rel for rel in source_reference_files}
    preserved: dict[Path, bytes] = {}
    for path in skill_dir.rglob("*"):
        if path.is_file():
            rel = path.relative_to(skill_dir)
            if rel in generated or rel in from_source:
                continue
            preserved[rel] = path.read_bytes()
    return preserved


def load_source_skills(source_dir: Path) -> dict[str, str]:
    skills: dict[str, str] = {}
    for path in sorted(source_dir.glob("*/SKILL.md")):
        if path.parent.name == "agent-bootstrap":
            continue
        skills[path.parent.name] = path.read_text(encoding="utf-8")
    return skills


def strip_trailing_footer(text: str) -> str:
    lines = text.rstrip().splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].lower().startswith("last updated:"):
        lines.pop()
    return "\n".join(lines).rstrip() + "\n"


def build_skill_markdown(skill_name: str, config: SkillConfig) -> str:
    quick_start = "\n".join(f"{index}. {step}" for index, step in enumerate(config.quick_start, start=1))
    return f"""---
name: {skill_name}
description: {config.description}
metadata:
  short-description: {config.short_description}
---

# {skill_name}

{config.trigger_summary}

## Quick Start

{quick_start}

## Compatibility Notes

- The detailed workflow lives in `references/source.md`; treat that file as the authoritative procedure.
- Translate harness-specific tool names from the source into Grok (or Codex) equivalents while preserving the workflow intent.
- Keep all safety rules from the source, especially approval gates, review-only constraints, and absolute-path requirements.
"""


def export_skills(source_dir: Path, output_dir: Path, force: bool = False) -> list[Path]:
    source_skills = load_source_skills(source_dir)
    missing_configs = sorted(set(source_skills) - set(SKILL_CONFIGS))
    if missing_configs:
        raise ValueError(f"Missing exporter configs for skills: {', '.join(missing_configs)}")

    output_dir.mkdir(parents=True, exist_ok=True)
    exported_paths: list[Path] = []

    for skill_name, source_text in source_skills.items():
        config = SKILL_CONFIGS[skill_name]
        skill_dir = output_dir / skill_name
        source_reference_files = collect_source_reference_files(skill_name, source_dir)
        preserved_files: dict[Path, bytes] = {}
        if skill_dir.exists():
            if not force:
                raise FileExistsError(f"{skill_dir} already exists; rerun with --force")
            preserved_files = collect_preserved_files(skill_dir, source_reference_files)
            shutil.rmtree(skill_dir)
        (skill_dir / "references").mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text(
            build_skill_markdown(skill_name, config),
            encoding="utf-8",
        )
        (skill_dir / "references" / "source.md").write_text(
            strip_trailing_footer(source_text),
            encoding="utf-8",
        )
        for rel_path, content in source_reference_files.items():
            target = skill_dir / "references" / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        for rel_path, content in preserved_files.items():
            target = skill_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        exported_paths.append(skill_dir)

    return exported_paths


CHECK_FIX_COMMAND = "python3 scripts/export_codex_skills.py --output-dir .grok/skills --force"
DEFAULT_CHECK_COPIES = (Path(".grok/skills"), Path("packages/grok"))
OPTIONAL_CHECK_COPIES = frozenset({Path("packages/grok")})


def tree_files(root: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(root): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def copy_drift_findings(expected: dict[Path, bytes], copy_dir: Path) -> list[str]:
    """Label every difference between the fresh export and one committed copy."""
    actual = tree_files(copy_dir)
    findings: list[str] = []
    for rel in sorted(expected.keys() | actual.keys()):
        if rel not in actual:
            findings.append(f"missing: {copy_dir / rel}")
        elif rel not in expected:
            findings.append(f"extra: {copy_dir / rel}")
        elif expected[rel] != actual[rel]:
            findings.append(f"changed: {copy_dir / rel}")
    return findings


def check_copies(source_dir: Path, copies: list[Path]) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        export_skills(source_dir, Path(tmp))
        expected = tree_files(Path(tmp))
        findings: list[str] = []
        checked = 0
        for copy_dir in copies:
            if not copy_dir.is_dir():
                if copy_dir in OPTIONAL_CHECK_COPIES:
                    print(f"{copy_dir}: not present, skipped")
                    continue
                print(f"copy directory not found: {copy_dir}", file=sys.stderr)
                return 2
            findings.extend(copy_drift_findings(expected, copy_dir))
            checked += 1
    if findings:
        for finding in findings:
            print(finding)
        print(f"fix: {CHECK_FIX_COMMAND}")
        return 1
    print(f"skill export check: OK ({checked} copies)")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=Path(__file__).parent.parent / "skills",
        help="Directory containing the source skill markdown files.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory where Codex skill folders should be written (required unless --check).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing generated skill folders in the output directory.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Compare committed copies (.grok/skills, packages/grok if present, or --output-dir) "
        "against a fresh export without writing. Exit 0 match, 1 drift, 2 usage/input error.",
    )
    args = parser.parse_args(argv)
    if args.check and args.force:
        parser.error("--check cannot be combined with --force")
    if not args.check and args.output_dir is None:
        parser.error("the following arguments are required: --output-dir")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.check:
        if not args.source_dir.is_dir():
            print(f"source directory not found: {args.source_dir}", file=sys.stderr)
            return 2
        copies = [args.output_dir] if args.output_dir is not None else list(DEFAULT_CHECK_COPIES)
        try:
            return check_copies(args.source_dir, copies)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    exported_paths = export_skills(args.source_dir, args.output_dir, force=args.force)
    for path in exported_paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
