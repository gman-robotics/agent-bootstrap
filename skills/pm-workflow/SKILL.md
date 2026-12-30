---
name: pm-workflow
description: "Tracker-write ownership and handoff contracts for a tracked project: the project manager agent is the sole tracker writer, closeout and decision handoffs arrive the same turn, roadmaps stay current, and a nightly audit checks the tracker against ground truth."
version: 1.0.0
---

# pm-workflow

**Purpose**
Keep the issue tracker true with one writer. `<pm-agent>` owns every write to `<tracker>` (tickets, state changes, closeout notes, project status updates, roadmap files). Other agents never write to the tracker. They send `<pm-agent>` a handoff.

**Trigger**
A merge, deploy, new ticket, blocker, or scope change on a tracked project, or when `<pm-agent>` keeps the tracker and roadmaps current.

## Fill in before use

- `<pm-agent>` — the sole tracker writer; closes tickets, keeps roadmaps current, posts status updates.
- `<owner>` — the human whose own words approve decisions, holds, and asks.
- `<coordinator>` — the merger/deployer role: merges and deploys, then sends the closeout handoff.
- `<tracker>` — the issue tracker that holds tickets, decision comments, and project status updates.
- `<repo>` — the repository that holds each project's code.
- `<wiki-repo>` / `<wiki-keeper>` — the durable wiki and the agent that writes to it.

## Roles

- **`<pm-agent>`:** the only tracker writer. It closes tickets, keeps roadmaps current, and posts status updates.
- **Merger/deployer (`<coordinator>`):** merges and deploys, then sends `<pm-agent>` a closeout handoff.
- **Eng lead:** sends ticket events to `<pm-agent>` and a batched digest to `<coordinator>`.
- **Auditor:** checks the tracker against ground truth each night.
- **`<wiki-keeper>`:** ingests approved plans and long-term facts into `<wiki-repo>`.

## 1. Closeout handoff (after every merge or deploy)

Send it right after the merge, or after the live check when there is a deploy. Send it as priority/urgent so it wakes `<pm-agent>` now. A low-priority message waits for the next turn and causes the closeout to be missed.

Contents, one message per batch:

- ticket id(s)
- `<repo>` and PR number
- merged head SHA and squash SHA, with the merge time copied from the host (local time zone)
- verdict PR-comment URL (and the design-pass PR-comment URL, if it is a UI change). A scratch-machine file path alone is not accepted; `<pm-agent>` replies with a blocker.
- deploy id and live-check result, or "no deploy"
- the target state (usually Done; say why if it is not)

`<pm-agent>` posts one closeout note per ticket with these facts and sets the state in the same turn. It replies only with a blocker.

## 2. Ticket events (from the eng lead)

Send these to `<pm-agent>` when they happen: a new ticket is needed, a blocker is found or cleared, a scope change (with the decision-maker's exact words and time), or a PR is opened for a ticket. `<pm-agent>` writes them to the tracker. `<coordinator>` gets the digest, not copies.

## 2a. Decisions, holds and asks (same turn)

- Every decision by `<owner>` (approve, reject, hold, scope change, deploy yes/no) goes to `<pm-agent>` in the same turn it is heard, as a priority handoff: ticket id(s), `<owner>`'s exact words, time copied from the host, and who relayed it. `<pm-agent>` posts it as a tracker comment on each affected ticket in the same turn. If no ticket fits, `<pm-agent>` files one.
- Merge holds and OK lines are tracker comments on the ticket, in this form: `HOLD|OK <repo>#<PR> @<head sha> — <condition> — <who, time>`. A spent OK gets a `DONE` comment after the merge.
- Open asks to `<owner>` carry the `needs-owner-yes` label and a one-line ask comment. The label comes off with the answer comment.
- An approved plan gets a tracker document (or attachment) on the ticket or project before work starts, and `<pm-agent>` asks `<wiki-keeper>` to ingest it. "Plan of record" lines link the tracker document or the wiki path, never a scratch-machine path.
- A repo-specific pilot carve-out (for example a lighter plan-of-record rule for small tickets) applies only with explicit `<owner>` approval recorded on the ticket. No implicit carve-outs.

## 3. Roadmaps and status (`<pm-agent>`, on a schedule)

- Weekly: post one project status update per active project in the tracker: what shipped, what is in progress, blockers, and decisions waiting on `<owner>`.
- Refresh the roadmap/status views after each closeout batch. Local status files are scratch copies; the tracker project status update is the record.
- Use tracker and source-control data as ground truth, not chat memory.

## 4. Audit check (nightly)

The auditor lists every PR merged in the window and checks that its ticket has a closeout note and the correct state within a few hours of the merge. A miss names the step that failed: the handoff was not sent, it was not sent as priority, or `<pm-agent>` did not act.

The auditor also lists every `<owner>` decision and hold seen in chat or handoffs in the window and checks for a matching tracker comment, and lists every verdict claimed in a handoff and checks for a matching PR comment at that head SHA.

## Durable state

The agent computer (scratch machine, agent stores) is scratch. It can roll back or lose mounts on any reboot. Durable state lives in three places only: `<tracker>` (decisions, plan status, holds, asks, ticket state; written by `<pm-agent>`), the code host (code, PRs, review verdicts as PR comments, CI), and `<wiki-repo>` (long-term facts, approved plans, lessons; written by `<wiki-keeper>`). A file path on the scratch machine is never a record. Every handoff names the durable link (tracker URL, PR comment URL, or wiki path at a main SHA). A scratch path may appear only as a convenience copy after the durable link.

## Rules

- The scratch machine and agent stores are scratch. Never cite a scratch path as the only record.
- Never let a non-PM agent write to the tracker to "save time". Send the handoff instead.
- Copy times and SHAs from the host after the fact. Never type them from memory.
- Write in plain, short sentences.

## Related

- Setup interview: `skills/pm-getting-started/SKILL.md`

*Last updated: 2026-12-29*
