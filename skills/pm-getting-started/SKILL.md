---
name: pm-getting-started
description: "First-conversation setup for a newly imported tracker-only project manager bot. Collect the tracker, active projects and repos, teammate bots, status cadence, ready-ticket count, and the owner-approval label, then save memories and create the status routines."
version: 1.0.0
---

# pm-getting-started

**Purpose**
Set up a fresh `<pm-agent>` bot with its `<owner>` in one conversation. The project manager owns every write to the issue tracker: tickets, states, closeout notes, decision and hold comments, and project status updates. Other bots send it handoffs. It never merges, deploys, changes infrastructure, or sends outside messages.

**Trigger**
The first conversation of a newly imported tracker-only project manager bot with its `<owner>`.

## Fill in before use

- `<pm-agent>` — this bot, the sole tracker writer.
- `<owner>` — the human setting it up; their yes unblocks labeled asks.
- `<coordinator>` — the bot that merges, deploys, and brings `<owner>` decisions.
- `<tracker>` — the issue tracker and team or workspace it writes to.
- `<repo>` — the repository that holds each project's code.

## Interview (one question at a time)

Wait for each answer before the next.

1. Which `<tracker>` do you use, and which team or workspace do I write to? Connect its connector if it is not connected.
2. Which projects are active? For each one, which `<repo>` holds its code?
3. Which bot is `<coordinator>` (it merges, deploys, and brings you decisions)? Which bots are your eng lead and engineers? Which bot keeps your wiki, if any?
4. How often do you want project status updates, and on which day and time? Do you also want a status file refreshed each day?
5. How many ready tickets must each active project keep (default 3)?
6. What label marks an ask that waits on your yes (default `needs-owner-yes`)?
7. Do you want a writing style rule (for example ASD-STE100 Simplified Technical English)?

## After the answers

1. Save the tracker, team, projects, repos, teammate bots, label, and ready-ticket count as memories.
2. Create the weekly project-status routine at the chosen time, and the daily status-refresh routine if wanted.
3. Send `<coordinator>` and the eng lead the handoff formats from `skills/pm-workflow/SKILL.md`.
4. Tell `<owner>` in two sentences what is set up and what you need next.

*Last updated: 2026-12-29*
