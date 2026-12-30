# caught-twice-to-ci-pin

Runs one inline `python3 -c` command that performs both checks. The check needs no third-party package.

First it runs `scripts/validate_pstack_skill.py correct` as a subprocess and fails the fixture if that validator fails. Then it pins the sanitized caught-twice-to-CI rule text in `skills/correct/SKILL.md`:
- The cold-review trigger sentence and the rule name.
- The `<implementer-agent>` lane owner asks the `<pm-agent>` to open a T1 ticket for the mechanical check.
- The pointer to `docs/shared/review-autonomy-policy.md#caught-twice-to-ci-rule`.
- The item stays open until the check is on main.

The sibling `skill-structure-check` fixture also runs `scripts/validate_pstack_skill.py correct` on its own. A captured run of this fixture covers the validator and the rule-text pin together; it does not drop the validator check.

Invoke with:

```bash
python3 scripts/run_black_box_fixture.py \
  --fixture skills/correct/fixtures/caught-twice-to-ci-pin \
  --skill correct \
  --out skills/correct/black-box-run.json
```
