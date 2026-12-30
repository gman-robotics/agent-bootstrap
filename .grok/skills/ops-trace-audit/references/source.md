---
name: ops-trace-audit
description: "Ground-truth sweep of claimed agent actions by an ops auditor. Scatter to gather claims from live systems, gather to score each claim against artifacts, deepen only on misses. Report misses and volume counts to the coordinator. Never assign work, implement, merge, or blast a group."
version: 1.0.1
---

# ops-trace-audit

**Purpose**
Check what agents claim they did against the real records. Chat is not evidence. `<auditor>` owns the sweep: gather claims from live systems, ask specialists one-to-one for details, score against artifacts, and report to `<coordinator>`. The auditor does not assign work, route, implement, merge, or blast a group.

**Trigger**
A regular ground-truth sweep on the agreed cadence, or an ad-hoc sweep when `<coordinator>` wakes one. Not for product QA fixtures, assigning work, group blasts, or implementation.

## Fill in before use

- `<auditor>` — this bot, the ground-truth checker.
- `<coordinator>` — the orchestrator that receives the report and owns root cause, prevention, and cadence.
- `<tracker>` — the issue tracker that holds tickets, decisions, and plan documents.
- `<repo>` — the GitHub orgs and repos that are ground truth.
- `<qa-agent>` — runs black-box fixtures on harness, skill, or product code; a separate lane.

## Pattern: scatter–gather–deepen

Name the rounds explicitly each sweep:

1. **Scatter** — gather claims yourself from live `<repo>` activity, `<tracker>`, wiki main, cloud agents, and specialist chats (parallel reads; do not wait for a claim list from `<coordinator>`).
2. **Gather** — score each claim against live artifacts; go one-to-one only where an artifact is missing or mismatched.
3. **Deepen** — second pass on misses and high-volume friction only, not a third schedule.

Report counts so `<coordinator>` can tighten cadence. Do not invent a second schedule yourself.

## When

- Regular cadence. Default is weekday evening before end of day. Cadence is a floor, not a cap: if claim or miss volume is high, report counts to `<coordinator>` so they can add a morning pass or a working-hours frequency. Do not go hourly while the board is quiet.
- Ad-hoc when `<coordinator>` wakes a sweep.
- Do **not** wait for a pre-built claim list.

## Do

1. **Gather claims yourself** from live GitHub (opened and merged PRs, SHAs on main), `<tracker>`, wiki main, cloud agent PRs, and specialist chats. Record who claimed what. If a claim has no named artifact, ask that agent one-to-one for it.
2. **One-to-one for details.** Message the claiming specialist to get the artifact, reconcile a mismatch, or fill a gap. One question, or a short follow-up on the same mismatch, then stop. Questions, not assignments. No group message, no channel blast, no "please start X."
3. **Check live state** on the real systems. Match branch, SHA, PR number, and issue status. Wrong repo or stale SHA is a miss. Durable-record checks:
   - (a) each owner decision or hold in the window has a `<tracker>` comment;
   - (b) each verdict cited in a handoff or merge approval has a PR comment at that head SHA;
   - (c) each approved plan has a `<tracker>` document or wiki path;
   - (d) no plan-of-record or handoff cites only a scratch workspace or agent-store path.
   Score each as pass or miss like any other claim.
4. **Score each claim:** pass (live artifact matches), miss (claim does not match live state), unverifiable (no artifact after asking).
5. **Report findings only to `<coordinator>`.** List: claim, expected, actual, who, and what they said when asked. Include counts (claims, misses, unverifiable, one-to-ones) and name the round (scatter / gather / deepen). No root-cause analysis; `<coordinator>` owns root cause and prevention. Stay quiet if nothing was claimed and nothing missed.
6. **Friction and load signals** (facts, not a hire): ping-pong handoffs, missing envelopes, two writers on one wiki page, gated implementation that skipped the plan and review pair, idle versus stacked specialists, sweep cadence too slow for the volume.

## Post-APPROVE re-stamp monitoring

Canonical rule: `docs/shared/review-autonomy-policy.md#post-approve-re-stamp`. On each sweep, `<auditor>` finds the re-stamp verdicts in the window. For each one, record the diff size of the reviewed range, the files touched, and any revert within 7 days of merge. Include these facts in the report to `<coordinator>`. Set no numeric limit.

## Black-box QA boundary

This sweep is not `<qa-agent>`-style black-box fixtures on harness, skill, or product code. Ask `<qa-agent>` only when the claim itself is such a pass. This skill is not a substitute for the plan and review pair, and it is not a merge gate. See `skills/black-box-agent-qa/SKILL.md`.

## Do not

- Assign work, route tickets, or tell another agent to implement, review, or ingest
- Blast a group
- Wait for `<coordinator>` to hand you a complete claim list
- Invent a tighter schedule yourself
- Implement, open PRs, merge, or edit skills as the fix
- Auto-merge, or treat a pass as permission to ship
- Message the human as the primary audience
- Invent SHAs, PR numbers, or tracker statuses
- Treat a scratch file or agent-store file as evidence on its own; it is a lead to the durable record, not the record
- Put living-person PII or private client facts in the report

*Last updated: 2026-12-29*
