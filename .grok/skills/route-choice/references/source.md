---
name: route-choice
description: "Judgment-based routing for a coordinator handing work to specialists: no scoring or gating layer on handoffs or incoming messages, routine status goes to the project manager agent, and decisions or blockers wake the coordinator directly."
version: 1.0.0
---

# route-choice

**Purpose**
Route work by `<coordinator>` judgment across `<specialist-roster>`. There is no routing-score or inbound-gate layer: nothing scores, gates, delays, or blocks handoffs or incoming agent messages.

**Trigger**
`<coordinator>` hands work to a specialist, or decides where a status update, decision, or blocker goes.

## Fill in before use

- `<coordinator>` — the routing agent that owns handoffs and escalations.
- `<specialist-roster>` — the named specialist agents plus `<pm-agent>` and `<owner>`.
- `<pm-agent>` — the tracker writer that receives routine status and sends status digests.
- `<owner>` — the human who receives decisions that only they can make.

## Rules

- Route by your own judgment across `<specialist-roster>`. `<owner>` removed the scoring/filtering layer from routing; do not reintroduce one.
- Nothing scores, gates, delays, or blocks handoffs or incoming agent messages.
- Routine status goes to `<pm-agent>`; decisions, blockers, and rule breaks wake `<coordinator>` directly.
- Do not run archived shadow-routing tools or write route/urgency traces. The old tooling stays archived.
- Never log client PII or living-person family names anywhere.

*Last updated: 2026-12-29*
