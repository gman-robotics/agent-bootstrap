---
name: powerbuilding-wod-ops
description: "Wiring and production ops for a powerbuilding week-based program and its workout engine: program parse contract, week and overlay state machine, sync watcher, log corrections, and card generation rules."
version: 1.0.0
---

# powerbuilding-wod-ops

**Purpose**
Wire and keep healthy a powerbuilding program stack: program parse, week and overlay state, git watch, log corrections, and card generation rules. Load `skills/powerbuilding-wod-session/SKILL.md` for live logging UX.

**Trigger**
Wiring or repairing the program parse, week or overlay state, the sync watcher, log corrections, or card generation for a powerbuilding program.

## Fill in before use

- `<program-dir>` — the program directory inside `<wiki-repo>` (program markdown, week pointer, overlays, logs, history, engine).
- `<week-count>` — number of weeks in the program (12 in the reference program).
- `<wod-engine>` — the engine script inside `<program-dir>` (reference name `wod.py`) plus its unit tests.
- `<sync-watcher>` — the scheduled git watcher that pushes dirty fitness-tree changes to the wiki remote.
- `<wiki-repo>` — the wiki checkout that holds `<program-dir>`.
- `<schedule-rules>` — the day rules the program sets and `<wod-engine>` enforces: which days carry the run-walk finisher, which days refuse a run, which text is refused in cards and logs, and which days allow sauna.
- `<excluded-movements>` — movement classes `<wod-engine>` rejects in every card and log form (agility, ladder, cone, plyo, jump work; jump rope stays allowed).
- `<owner>` — the human who accepts program-changing decisions.

## Canonical pieces (relative to `<program-dir>`)

| Piece | Path |
|-------|------|
| Program | `program.md` |
| Week pointer | `.current-week` |
| Travel overlay | `travel-overlay.md` |
| Return-to-training overlay | `return-to-training.md` |
| Logs / history | `logs/`, `lift-history.md` |
| Engine | `<wod-engine>` (set `WIKI_PATH` to the wiki root) |
| Engine tests | the engine's unit-test module beside it |
| Sync watcher | `<sync-watcher>` |

## Wiki path

`<wod-engine>` reads `WIKI_PATH`. If it is not set, the engine uses the checkout that holds the script. Never hardcode a home path. If `<program-dir>` is missing under the path, the engine stops with an error.

## program.md parse contract

`<wod-engine>` cards parse:

1. `## Week N – <Phase>` for N=1..`<week-count>`
2. `### Day D – <Theme>` (the last training day carries the full-body power and conditioning theme)
3. Body: Main Lifts, accessories, finisher/conditioning

Unicode `×` OK. Never ship "coming soon" stubs. Read cards from `program.md` only. There is no older-version fallback: if `program.md` is missing or has no card for the week and day, the engine stops with an error. A week `<week-count>`+1 request is an error.

## Run-walk card and schedule rules

- The run-walk finisher lands only on the days named by `<schedule-rules>`: `Run-walk phase <A-D>` with the time and the jog/walk split, from `program.md`. The last run day can be a brisk walk if legs are cooked.
- The no-run days say `No run`.
- Do not copy the phase numbers into other files. `program.md` owns them.
- Run text on a no-run day, and any `<excluded-movements>` text, in a card or a log are rejected by `<wod-engine>`.

## Run-support day

The run-support day named by `<schedule-rules>` carries an 8-minute block: single-leg calf raise 2×10/side, heel walks 2×20 steps, band walk 2×10/side, dead bug 2×8/side. That card says `Run-support 8 min` and `No run`.

## Sauna

Sauna lands only on the days `<schedule-rules>` allows (15–20 min). Every other card says `No sauna`. The program sets this; `<wod-engine>` does not check sauna on log lines. Log sauna as `- Recovery:`.

## Card generation order (overlay order)

1. **Travel first** — if the travel overlay has `status: active` and the date is inside its window → bodyweight maintenance or OFF cards
2. Else week from `.current-week`; day from the training-day map
3. Enrich with history `last:` + live log X/Y

## State machine

- Return-to-training volume and RPE caps apply **only** while the RTT overlay has `status: active`
- After the last training day closes and the phase advances: bump `.current-week`; close RTT when re-entry is done
- Travel: keep `freeze_week`; do not week-close on travel days; on return run `set-week` to `resume_week`
- Post-travel soft week: ~90% openers, soft RPE ~8, SHORT reps still count set volume

## Git policy and sync watcher

- Mid-session logs: write files only — no agent git unless explicitly asked
- `<sync-watcher>` (~5 min): if the fitness tree is dirty → run the wiki ingest-complete sync
- Force ingest only when an immediate push is needed
- Single writer: one owner writes logs and history at a time (session owner or watcher batch) — no dual-write without merge rules

## Log corrections

1. Mis-tagged sets: identify by disk order, not memory
2. Interleaved undo may peel collateral — re-log corrected **and** collateral
3. Never probe `undo --help` (can delete a line)
4. Verify log + section-scoped history after fixes

## Smoke (run from `<program-dir>`)

```bash
cat .current-week
python3 scripts/wod.py today | head -30
rg -c '^## Week ' program.md   # expect <week-count>
! rg -qi 'coming soon' scripts/wod.py
(cd scripts && python3 -m unittest test_wod)
```

The engine and test paths above use the reference layout; point them at `<wod-engine>` and its test module in your tree.

## Related

- Session UX: `skills/powerbuilding-wod-session/SKILL.md`
- Product: `skills/workout-coach-product-principles/SKILL.md`

*Last updated: 2026-12-29*
