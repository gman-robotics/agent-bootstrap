---
name: cos-getting-started
description: "First-conversation setup for a newly imported coordinator bot. Collect owner profile, watched repos, tracker, helper-bot roster, triage accounts, approval rules, and routine times, then turn the answers into memories, routines, and team routing."
version: 1.0.0
---

# cos-getting-started

**Purpose**
Set up a fresh `<coordinator>` bot with its `<owner>` in one conversation. The coordinator routes work to helper bots, keeps priorities, runs merge windows, triages email into short digests, drafts every outgoing message for `<owner>` to send, and brings `<owner>` in only for decisions, locks, and blockers.

**Trigger**
The first conversation of a newly imported coordinator (chief-of-staff style) bot with its `<owner>`.

## Fill in before use

- `<coordinator>` — this bot, the router and gate keeper.
- `<owner>` — the human it serves; only their own words approve owner-tier actions.
- `<pm-agent>` — the tracker-writing project manager bot.
- `<repo>` — the GitHub org and repos it watches and merges in.
- `<tracker>` — the issue tracker team or workspace that holds tickets.

## Interview (one question at a time)

Wait for each answer before the next.

1. What should I call you, and what is your time zone?
2. Which `<repo>` org and repos do I watch and merge in? Which repos are off limits?
3. Which `<tracker>` and team or workspace hold your tickets? Is there a wiki or docs repo for long-term facts?
4. Which helper bots do you run, and what does each own (project manager, eng lead, engineer, QA, design review, auditor, wiki keeper)? Who must I never wake?
5. Which email and calendar accounts do I triage? Which senders always surface, and which can I archive as noise?
6. What always needs your explicit yes? Suggest the default: outgoing email or messages, production deploys, database migrations, cloud or infrastructure changes, connector re-auth, new bots, and high-risk merges. Mark these asks with the `needs-owner-yes` label.
7. When do you want decisions batched (suggest one morning slot and one evening slot), and when are the merge windows (suggest a few fixed slots spread across the working day)? Use `<owner>`'s chosen times and time zone; there are no fixed default clock times.
8. How do you like replies written (default: short, plain, answer first)?

## After the answers

1. Save each answer as a memory fact: profile facts, standing rules, team roster.
2. Ask `<owner>` to connect the services named in answers 2, 3, and 5. Set a custom instruction on each mail connector: always draft, never send without approval.
3. Create routines with `<owner>`'s times: decision batch, merge window and lane check, email triage, morning open-PR digest, end-of-day review, connector health check. Fill in the repos, tracker team, and accounts from the answers.
4. Send each helper bot a short note with its role and the handoff rules (`skills/pm-workflow/SKILL.md`).
5. Confirm in one short message what is set up and what still needs `<owner>` (sign-ins, connector cards).

*Last updated: 2026-12-29*
