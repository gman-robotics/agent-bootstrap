# caught-twice-to-ci-pin

Runs an inline `python3 -c` check against `skills/correct/SKILL.md`. The check needs no third-party package.

It pins the sanitized caught-twice-to-CI rule text:
- The cold-review trigger sentence and the rule name.
- The `<implementer-agent>` lane owner asks the `<pm-agent>` to open a T1 ticket for the mechanical check.
- The pointer to `docs/shared/review-autonomy-policy.md#caught-twice-to-ci-rule`.
- The item stays open until the check is on main.

The sibling `skill-structure-check` fixture keeps running `scripts/validate_pstack_skill.py correct`. This fixture adds the rule-text pin on top; it does not replace that check.

Invoke with:

```bash
python3 scripts/run_black_box_fixture.py \
  --fixture skills/correct/fixtures/caught-twice-to-ci-pin \
  --skill correct \
  --out skills/correct/black-box-run.json
```
