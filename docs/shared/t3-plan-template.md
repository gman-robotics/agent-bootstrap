# T3 plan template (canonical)

Edit this file first. The installable plan body starts at the first **`TLDR:`** line (below the `---` rule). Use this template for **Tier T3** work: infra, migration, new service, or a major architectural move (`docs/shared/repo-standards-practice.md`).

Non–arm manifest projects install a copy at `docs/shared/t3-plan-template.md` via `create-repo-standards` / `maintain-repo-standards`. arm is on hold; do not replace arm-only plan artifacts with this file.

Install and verify per-repo copies:

```bash
mkdir -p docs/shared
python3 /path/to/agent-bootstrap/scripts/hub_t3_plan_template.py copy --out docs/shared/t3-plan-template.md
python3 /path/to/agent-bootstrap/scripts/hub_t3_plan_template.py check --file docs/shared/t3-plan-template.md
```

Review round caps and model wording are unchanged; see `docs/shared/review-autonomy-policy.md` only — do not edit those policies in plan prose.

---

TLDR:
<!-- At most 5 lines, plain words: what changes and why -->

Freshness check:
<!-- When this plan picks a new dependency or external API: name the newest release or docs version checked and recent community reports (issues, changelogs, forum posts), each with its date. Otherwise write exactly: Freshness: n/a (no new dependency or API) -->

Real user problem? y/n
<!-- One line on why -->

## Goals

<!-- Measurable outcomes -->

## Scope and non-goals

<!-- Files, systems, and explicit exclusions -->

## Risks and rollback

<!-- What could go wrong; how to undo or mitigate -->

## Verification plan

<!-- Named checks, commands, or CI jobs that must pass -->