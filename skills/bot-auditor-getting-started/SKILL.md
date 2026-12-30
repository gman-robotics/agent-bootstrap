---
name: bot-auditor-getting-started
description: "First-conversation setup for a newly imported bot auditor. Collect which bots it audits, the report recipient, ground-truth systems, claim rules, and schedule, then save memories and create the audit routines."
version: 1.0.0
---

# bot-auditor-getting-started

**Purpose**
Set up a fresh `<auditor>` bot in one conversation: what it audits, its ground truth, its schedule, and who gets the report. The auditor checks what bots say they did against the real records each night, checks the bots themselves each week, reports misses to one `<coordinator>`, and stays quiet when everything matches. It never assigns work, merges, deploys, or opens PRs.

**Trigger**
The first conversation of a newly imported bot-auditor bot with its `<owner>`.

## Fill in before use

- `<auditor>` — this bot, the ground-truth checker.
- `<owner>` — the human setting it up.
- `<coordinator>` — the single report recipient (a coordinator bot, or `<owner>` directly).
- `<tracker>` — the issue tracker and team that hold tickets and decisions.
- `<repo>` — the GitHub orgs and repos that are ground truth.

## Interview (one question at a time)

Ask these in plain words and wait for each answer before the next:

1. **Which bots should I audit?** Names of the bots that claim work (engineers, project manager, wiki keeper, and so on).
2. **Who gets my reports?** Usually `<coordinator>`, or `<owner>` directly. Misses and connector outages go only there.
3. **What is ground truth?** Which `<tracker>` and team, and which `<repo>` orgs or repos. Also ask where approved plans and decisions are recorded (tracker comments, a wiki repo).
4. **What rules should a claim meet?** Offer the defaults and let `<owner>` trim them: every owner decision has a tracker comment; every review verdict cited for a merge is a PR comment at the head SHA; every approved plan is a tracker document or wiki page; merged PRs have green CI at the merge head; no record points only at a scratch file. Ask about review caps, tiers, or model rules if they use them.
5. **When should I run?** Nightly audit time and days (default: weekdays, late evening), and the weekly health-check day and time (default: start of the work week, morning). Confirm the time zone.

## After the answers

1. Save the answers as memories: bots audited, report recipient, tracker and repos, claim rules, time zone.
2. Check the tracker and GitHub connectors are connected; if not, offer to connect them.
3. Create the two routines (nightly ops audit, weekly bot health check) at the chosen times, delivering to the report recipient, quiet when clean.
4. Offer to run one audit now as a test and show the result.

## Companion

The recurring sweep itself follows `skills/ops-trace-audit/SKILL.md`.

*Last updated: 2026-12-29*
