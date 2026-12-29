---
name: powerbuilding-wod-session
description: "Live workout session surface for a powerbuilding week-based program: today and tomorrow cards, set logging, undo and correct, close-out matrix, illness hard stop, and section-scoped history updates."
version: 1.0.0
---

# powerbuilding-wod-session

**Purpose**
Run a conversational or phone workout session against a powerbuilding program tree: cards, set logging, undo and correct, and close-out. **Tools own counters; models narrate.**

**Trigger**
A live workout session — today or tomorrow cards, set logging, undo or correct, close-out — against a powerbuilding program tree.

## Fill in before use

- `<program-dir>` — the program directory inside `<wiki-repo>` (see `skills/powerbuilding-wod-ops/SKILL.md` for the layout).
- `<week-count>` — number of weeks in the program (12 in the reference program).
- `<wod-engine>` — the engine CLI inside `<program-dir>` (reference name `wod.py`); it reads `WIKI_PATH`.
- `<schedule-rules>` — the day rules the program sets and `<wod-engine>` enforces: run-walk days, no-run days, refused movement text, and sauna days.
- `<excluded-movements>` — movement classes `<wod-engine>` rejects in every log form (agility, ladder, cone, plyo, jump work; jump rope stays allowed).
- `<wiki-repo>` — the wiki checkout that holds `<program-dir>`.
- `<sync-watcher>` — the scheduled watcher that syncs the dirty tree; see the ops skill.

## Preconditions

- Know the program tree root: `<program-dir>` inside `<wiki-repo>`. `<wod-engine>` reads `WIKI_PATH`.
- Prefer `<wod-engine>` (or equivalent) for cards, logs, and history.
- Read `.current-week` from disk every session — never hardcode the week. Valid weeks are 1 to `<week-count>`.

## Commands (intent)

| Intent | Action |
|--------|--------|
| Today / tomorrow / date card | Run `wod today` / `tomorrow` / `date YYYY-MM-DD`; enrich with `last:` from history + live X/Y from today's log |
| Week overview | Synthesize the training days from `.current-week` + logs (closed) + prescriptions (open) |
| Log strength | `log "<Exercise>" <weight> <reps> <rpe>` — one line per set |
| Log Run-walk | `wod log run-walk <mm:ss> <jog/walk> <effort>`, for example `wod log run-walk 20:00 30s/90s conversational` |
| Log cardio / recovery / note | Dedicated CLI forms; recovery never merges into finisher |
| Undo / correct | First-class; undo peels last line(s); re-log correct + any collateral |
| Done / verify | Close-out matrix (OK/SHORT), not an empty remaining card |

## Runtime log line SoT (mid-session)

```
- Back Squat: 200x5 @ RPE 7
- Run-walk: 20:00, 30s/90s, conversational
- Cardio: walk — 10:00 / 0.5mi @ 3.0 incline
- Recovery: sauna — 20:00
- Note: …
```

Pretty Aggregate/Strength templates (if present in the logs README) are optional close-out renders — **do not** invent mid-session structure that diverges from `<wod-engine>` append lines.

## Run-walk card

The run-walk finisher lands on the days named by `<schedule-rules>`. Show the card text from `program.md` as is. Log it with the Run-walk log form, not with `log cardio`. The effort word is free text (for example `conversational`).

## Run-support day

The run-support day named by `<schedule-rules>` carries the 8-minute block from `program.md` (single-leg calf raise, heel walks, band walk, dead bug). Show it as part of that day's finisher. That day has no run.

## Hard rules

1. After every log/undo/correct: **re-read** today's log before reporting X/Y — never chat memory.
2. Strength logs update `lift-history.md` **section-scoped only** (matching `## Exercise`). Never global rewrite of Last performed / All-time max. Mass-corruption signal: >3 sections share the same last line → FAIL and repair.
3. Recovery (sauna) → `- Recovery:` under Recovery — never Finisher. Sauna lands only on the days `<schedule-rules>` allows (the program sets this; `<wod-engine>` does not check it on log lines, so do not log sauna on other days).
4. Mid-set UX: short set ack + Remaining card; **no coaching essays** between identical working sets.
5. No mid-session git commit/push; leave the tree dirty for `<sync-watcher>` / batch sync.
6. Aliases → program Title Case names (see the alias and parse references in `skills/powerbuilding-wod-ops/SKILL.md`). Timed carries: load + duration + RPE.
7. Illness: fever hard stop; below-neck → rest or minimal maintenance; load the training-while-sick policy when relevant.
8. Overlays: if travel is active and the date is in the window → bodyweight maintenance cards, not barbell tables; RTT caps only when the RTT overlay has `status: active`.
9. No run on the no-run days named by `<schedule-rules>`. If the user asks to log a run or Run-walk on such a day, `<wod-engine>` rejects it: say so, and do not write the line.
10. No `<excluded-movements>` work. `<wod-engine>` rejects that text in every log form. Never probe `undo --help` (can delete a line).

## Post-log response shape

1. One-line `Lift set X/Y` (+ completed! at target)
2. History verify PASS/FAIL
3. Full Remaining card from disk X/Y (phone: denser/shorter Remaining)
4. On sauna / done → day matrix; do not re-list Remaining after clear close-out

## Related

- Ops wiring: `skills/powerbuilding-wod-ops/SKILL.md`
- Phone/product principles: `skills/workout-coach-product-principles/SKILL.md`

*Last updated: 2026-12-29*
