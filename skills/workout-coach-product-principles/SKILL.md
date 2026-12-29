---
name: workout-coach-product-principles
description: "Product principles for an LLM workout companion grounded in a markdown program and workout engine: tools own counters, overlays are first-class, quiet mid-set UX, safe illness protocol, offline session path, and human-accepted reprogramming."
version: 1.0.0
---

# workout-coach-product-principles

**Purpose**
Design or implement an LLM workout companion (phone or chat) grounded in a markdown program plus a workout engine. Prefer **code/tools over models** for anything already correct in `<wod-engine>` or the WOD skills.

**Trigger**
Designing or implementing a workout companion product surface, or deciding which requests go to tools versus a model.

## Fill in before use

- `<program-dir>` — the program directory inside `<wiki-repo>` (program markdown, `.current-week`, overlays, logs, history).
- `<week-count>` — number of weeks in the program (12 in the reference program).
- `<wod-engine>` — the engine script that owns cards, counters, and log lines.
- `<schedule-rules>` — the day rules the program sets and `<wod-engine>` enforces (run-walk days, no-run days, sauna days).
- `<excluded-movements>` — movement classes `<wod-engine>` rejects in every card and log form.
- `<wiki-repo>` — the wiki checkout that holds `<program-dir>`.
- `<owner>` — the human who accepts open product decisions and program changes.

## Source of truth

- Program + logs live in markdown under `<program-dir>` (or a structured export of that schema).
- Do not hide periodization only inside model weights or a proprietary cloud DB.
- Single writer for logs / lift-history (phone session owner vs desktop agent) — no dual-write without merge rules.

## Architecture rule of thumb

| Request | Path |
|---------|------|
| Today card / remaining X/Y | **Tools only** |
| Log / undo / correct | **Tools** (+ tiny NLU if needed) |
| Last load for exercise | **Tools** (history + logs) |
| Add a back-off set? | Edge first; escalate if program-changing |
| Multi-week plateau / deload / reprogram | **Remote model** + human accept |
| Free-form coaching | Edge FAQ → remote if thin; never between identical work sets |

## Non-negotiables

1. Tools own counters; models narrate. Re-read storage after every log.
2. Overlays are first-class: return-to-training, travel, hotel day-of, post-travel soft week.
3. Mid-set UX is dense and quiet — Remaining card, not essays.
4. Corrections are normal — undo + re-log must be easy.
5. Illness protocol is safety-critical (fever hard stop; below-neck rest options).
6. Offline session path required; batch sync when online.
7. Sauna/recovery never merged into finisher.
8. Section-scoped history updates only.
9. `<schedule-rules>` and `<excluded-movements>` are engine-enforced; the coach never writes a line the engine would reject.

## Suggested v0 (phone)

1. Read-only today card from synced program + `.current-week` + today's log (weeks 1..`<week-count>`)
2. Structured log UI writing the same line format as `<wod-engine>`
3. Optional edge NLU: "bench 185 for 4 at 8" → structured log
4. Sync to the wiki when online
5. One Ask-coach → remote with retrieved context; advisory only until accept

## Skills to implement against

- `skills/powerbuilding-wod-session/SKILL.md`
- `skills/powerbuilding-wod-ops/SKILL.md`

## Open product decisions (need `<owner>`)

Platform (native phone vs other), embedded model class, sync path, single-user vs multi-user, remote backend, voice vs type in the gym.

*Last updated: 2026-12-29*
