# Fixture: REPEAT-lock mechanical check actually passes

**Input fixture**: run
`python3 -m unittest tests.test_export_codex_skills.ExportCodexSkillsTests.test_force_reexport_preserves_hand_added_reference_files -v`
from the repo root. The test consumes `skills/triage-review-feedback/fixtures/repeat-exporter-dropped-references/hand-added-reference.md` byte-for-byte.

**Expected output**: exit code `0`, stderr contains `OK` (Python's default unittest runner
writes its summary, including the final `OK`, to stderr — verified against a real run before
this fixture was written).

**What this is evidence for**:
- `skills/triage-review-feedback/SKILL.md`'s REPEAT lock — the mechanical check named in its
  Step 3 (see `skills/triage-review-feedback/fixtures/repeat-exporter-dropped-references/`)
  really exists and really passes, not just described in prose.
- This is the same command as `skills/black-box-agent-qa/fixtures/repeat-lock-mechanical-check`,
  recorded here so the run record for this skill is produced from a fixture under this skill's
  own `fixtures/` directory. The check is not weakened: it still runs the real exporter test.

Invoke with:

```bash
python3 scripts/run_black_box_fixture.py \
  --fixture skills/triage-review-feedback/fixtures/repeat-lock-mechanical-check \
  --skill triage-review-feedback \
  --out skills/triage-review-feedback/black-box-run.json
```
