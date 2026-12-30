# Repo standards skills (hub)

## New greenfield Defbits repos

For a new greenfield Defbits Software repository, follow `docs/shared/defbits-greenfield-bootstrap-playbook.md` (GMA-766) before opening parallel feature tickets. It sequences the Day-0 skeleton, the one-module calibration loop, gap tracking, and the 150-line cap on top of the standards below.

## When to run

| Situation | Skill |
| --- | --- |
| New manifest project; agents guess PR shape | `create-repo-standards` once per repo |
| CI renamed, new verify skill, ub-mode adopted | `maintain-repo-standards` (trigger only — no scheduled routine) |
| agent-bootstrap hub skill only | Use `close-out` + black-box gate — not `create-repo-standards` |

**Do not** run `create-repo-standards` against arbitrary third-party repos from the hub task runner; run it only when the user targets a project they own and the agent may write `.github/` and harness skill dirs.

## Reading agent-bootstrap at a pinned hub SHA

When the run must cite a specific hub commit (for example a `manifest.yaml` pin), use **one** of these and confirm the bytes came from that ref:

| Method | Command / URL |
| --- | --- |
| **Contents API** | `gh api repos/<owner>/<repo>/contents/<path>?ref=<full-40-char-sha>` (decode `content` as UTF-8) |
| **Raw.githubusercontent.com** | `https://raw.githubusercontent.com/<owner>/<repo>/<full-sha>/<path>` |
| **Tarball** | `gh api repos/<owner>/<repo>/tarball/<full-sha>` → extract archive to a temp dir |

Hub skills and shared docs live at `skills/<name>/SKILL.md` and `docs/shared/` — not under `.cursor/skills/` on the hub repo. Record the full SHA and the path(s) read in interview notes. Do not fetch by bare SHA with git.

## Tier scale (copy into generated standards skills)

| Tier | Meaning |
| --- | --- |
| **T0** | Small change, docs-only, or check-only (hub Markdown, typos, config tweak) |
| **T1** | Medium feature or fix in an existing module |
| **T2** | Larger feature, new module, or cross-cutting behavior change |
| **T3** | Infra, migration, or new service / major architectural move |

Review round caps and autonomy approvers per tier: `docs/shared/review-autonomy-policy.md` (data in `docs/shared/policy/review-autonomy.json`).

`create-repo-standards` copies this table into each generated `standards-<repo>` skill. Repeat tier hints in an HTML comment **under** the `Tier:` line in `.github/PULL_REQUEST_TEMPLATE.md` (not only in one top-of-file comment block).

## T3 plan template (non–arm repos)

For **T3** tier work, start plan documents from the hub canonical file `docs/shared/t3-plan-template.md`. The plan body must open with these three labels in order (before any other plan content):

1. `TLDR:` — at most 5 lines; plain words; what changes and why.
2. `Freshness check:` — when the plan picks a new dependency or external API, name the newest release or docs version checked and recent community reports (issues, changelogs, forum posts), each with its date; otherwise write exactly `Freshness: n/a (no new dependency or API)`.
3. `Real user problem? y/n` — plus one line on why.

Install per-repo copies at `docs/shared/t3-plan-template.md` (same relative path as the hub):

```bash
mkdir -p docs/shared
python3 /path/to/agent-bootstrap/scripts/hub_t3_plan_template.py copy --out docs/shared/t3-plan-template.md
python3 /path/to/agent-bootstrap/scripts/hub_t3_plan_template.py check --file docs/shared/t3-plan-template.md
```

Do not use this template for arm-only plan flows (arm is on hold in the hub).

## Generated artifact

`standards-<repo>/SKILL.md` only in harness folders the project **already uses** (do not create `.claude/`, `.grok/`, or Cline-only paths unless that harness is present).

Examples when those folders exist:

- `.cursor/skills/standards-my-app/SKILL.md`
- `.claude/skills/standards-my-app/SKILL.md`
- `.grok/skills/standards-my-app/SKILL.md`

GitHub: `.github/PULL_REQUEST_TEMPLATE.md` (per-header HTML hints), `.github/ISSUE_TEMPLATE/*` with `config.yml` limited to `blank_issues_enabled` and `contact_links`, optional `STANDARDS.md`.

## How each harness loads the local skill

| Harness | Discovery |
| --- | --- |
| Cursor | Project rules + `.cursor/skills/`; user may invoke `/standards-<repo>` when packaged |
| Claude Code | `~/.claude/skills/` symlinks or project `.claude/skills/` |
| Grok | `.grok/skills/standards-<repo>/` slash command when exported |
| Cline / Roo Code | Reads `.clinerules` at repo root (bootstrap pointer to `AGENTS.md`). It does **not** load `.cursor/skills/`. Point `.clinerules` or `AGENTS.md` at the on-disk `standards-<repo>/SKILL.md` path if you use Cline. |
| Hub cloud agent | Read project `AGENTS.md` (or README-inferred habits) + `standards-<repo>/SKILL.md` when `manifest.yaml` names the project |

Hub workflows (`plan-code-review-workflow`, `expert-pr-review`, `lfg`) say: **if** `standards-<repo>` exists for the active project, follow its PR/issue formats before APPROVE. ub-gates (dryer, crapper, mutator) are blocking by default (`UB_GATES_ADVISORY=0`). The PR `Gates:` section reports the real results. Advisory mode is only `scripts/run_ub_gates_report.sh` or `UB_GATES_ADVISORY=1`.

## PR header order (hub default)

When the project has no overriding `standards-<repo>` skill, install the hub PR template body from `Tier:` (not the doc H1) and match `docs/shared/ub-mode-practice.md` header order:

```bash
mkdir -p .github
python3 /path/to/agent-bootstrap/scripts/hub_pull_request_template.py copy --out .github/PULL_REQUEST_TEMPLATE.md
python3 /path/to/agent-bootstrap/scripts/hub_pull_request_template.py check --file .github/PULL_REQUEST_TEMPLATE.md
```

Example Linear line (concrete): `Linear: https://linear.app/gman-personal-projects/issue/GMA-412` or `Linear: N/A`.

## Local runtime in PR proof

`## Verification evidence` must carry two runtime lines (GMA-760):

```
Local test runtime: 12.4s (baseline 11.6s on main 46d23a0)
Local build runtime: N/A (no build step)
```

Measure both on the local machine in the same session; the baseline is the same command on origin/main. `N/A (docs-only)` is allowed on both lines; `N/A (no build step)` only on the build line. The blocking CI step `PR body runtime (GMA-760)` runs `scripts/check_pr_body_runtime.py`: a runtime more than 25% over baseline, or over the repo budget in `docs/shared/policy/runtime-budget.json`, fails the PR. A `null` budget means the 25% rule only; `tmg-wiki` is exempt.

## Process fields in the PR body (GMA-783)

The hub template ends with a `## Process fields` section. The advisory check `scripts/advisory_pr_body_format.py` reads only the PR body and warns; it never fails the job.

- `Plan-doc:` — a Linear document URL (`https://linear.app/<org>/document/<slug>`). Required on every new PR, including T0 and `Linear: N/A` PRs.
- `Lesson:` — a lesson link (an https URL with a path) or `none: <reason>` with a real reason. Required on every new PR.
- `Review-round: N/cap` — write the current round so CI can require `Cap+1:` when the round is over the cap. The `Cap+1:` value is a Linear comment URL on the PR's Linear ticket.
- `Tom-decision:` — one distinct Linear comment URL for each distinct card id (`t<N>u`, `t<N>s<N>`) cited in the body. The decision record may be on another ticket.
- `Re-stamp:` — `<approved40>..<head40>` for a post-APPROVE re-stamp, plus a copy of the re-stamp verdict comment in the body. The re-stamp verdict is round 2/2 with the `re-stamp` suffix and a `Re-stamp-Range:` line; see "Post-APPROVE re-stamp" in `docs/shared/review-autonomy-policy.md`. Re-stamp findings report under the `Cap+1` field name.

Replay saved PR records with `python3 scripts/advisory_pr_body_format.py --replay records.json`. Replay skips `Plan-doc:` and `Lesson:` for PRs merged before the rollout (`2026-12-29T07:00:00Z`, override with `--rollout`); it always checks `Cap+1:` and `Tom-decision:`. Findings come in a stable order: duplicate-line warnings first, then `Plan-doc`, `Lesson`, `Cap+1`, `Tom-decision`.

The records file is `{"version": 1, "records": [...]}`. Each record needs `repo` (string), `number` (integer), `merged_at` (UTC ISO time or null), and `body` (string). `first_commit_at` and `verdicts` are optional. Each verdict entry holds `{"line": "Verdict: ...", "created_at": "UTC ISO time"}`. Save the first line and `createdAt` of each counted verdict on the ticket, including verdicts on sibling PRs. Save `first_commit_at` as the earliest `authoredDate` of the PR commits. A synthetic example (this block loads with `load_records`; a test pins it):

<!-- replay-record-example -->
```json
{
  "version": 1,
  "records": [
    {
      "repo": "example-org/example-repo",
      "number": 7,
      "merged_at": "2026-12-30T08:00:00Z",
      "first_commit_at": "2026-12-28T09:00:00Z",
      "body": "Tier: T1\nLinear: https://linear.app/example-org/issue/EX-1\nSummary: synthetic change\nPlan-doc: https://linear.app/example-org/document/example-plan-abc123\nLesson: none: routine fix\nReview-round: 2/2\n",
      "verdicts": [
        {"line": "Verdict: APPROVE @abcdef1 (round 2/2, example-model high)", "created_at": "2026-12-29T10:00:00Z"}
      ]
    }
  ]
}
```

Verdict selection: the earliest over-cap verdict wins; when none is over the cap, the highest round wins; when no entry parses, the body's `Review-round:`/`Verdict:` lines supply the round. An over-cap verdict with a missing or bad `created_at` is chosen with no time, so the `Cap+1:` time check reports `UNKNOWN` and cannot pass a late note.

`UNKNOWN Verdict` lines: an entry whose line starts with `Verdict:` (any case, with whitespace after the colon) but cannot be read reports `UNKNOWN ... Verdict: verdict entry N cannot be read`; an entry with a missing or bad `created_at` reports `verdict entry N has a missing or bad created_at`. These reports run with or without `--linear-json`, never quote the line, and are not flags.

The time checks read only the first `Plan-doc:` and first `Cap+1:` field line. An absent or invalid first line adds no `UNKNOWN`; the field check already flags it. A first `Cap+1:` line on another ticket skips the time check.

`--expect FILE` holds `{"repo#N": ["Cap+1"]}`. With `--expect`, every record is compared to its expectation; a record the file does not name expects no flags, and any flag on it counts as a mismatch. An expect key with no record also counts as a mismatch and is named: the text output adds `MISMATCH repo#N: expect key has no record` before `SUMMARY`, and the JSON output adds a top-level `missing_expect_keys` list. A clean sample passes with `mismatch=0`. Without `--expect`, `mismatch` stays 0.

`--linear-json FILE` adds local time checks. The file holds `{"version": 1, "items": [{"url": "...", "created_at": "..."}]}`; an operator fills it with the Linear connector or local tooling, and the script makes no network call. It flags `Plan-doc:` when the document was created at or after the record's `first_commit_at`, and `Cap+1:` when the note was created at or after the over-cap verdict. Missing data reports `UNKNOWN`, which is not a flag. Without `--linear-json`, no time check runs.

A repo that copies `advisory_pr_body_format.py` must also copy `pr_body_fields.py`, `pr_body_replay.py`, `markdown_sections.py`, and `review_policy.py`.

## Issue templates and labels

Before writing `.github/ISSUE_TEMPLATE/*`, list labels the repo actually has (`gh label list` or API). **Omit** a `labels:` key in a form when the label does not exist — GitHub rejects unknown labels. Add a question issue form only when a `question` label exists.

## Drift pass (`maintain-repo-standards`)

Use the explicit drift checklist in `skills/maintain-repo-standards/SKILL.md` (placeholders, tier table, CI pass bar step-for-step, test cites, per-header PR template hints, header order, `config.yml` keys, question label rule, skill id). Outcome **clean**, **changed**, or **blocked** — at most one PR when **changed**.

## Placeholder self-check

After generating or editing standards artifacts, strip HTML comments and grep for angle-bracket placeholders; output must be empty. See `create-repo-standards` step 5.

## Expiring allowlist exceptions

Every lint, test, or CI allowlist exception must carry approval and an expiry date. The registry `allowlist-exceptions.json` at the repo root is the only channel for an allowlist exception. The check does not scan source files for inline exceptions.

Registry format (version 1):

- `exceptions`: a list of entries. Each entry must have:
  - `id`: unique, lowercase kebab-case (`^[a-z0-9]+(-[a-z0-9]+)*$`).
  - `tool`: non-empty tool name (for example `index_skills`).
  - `kind`: one of `lint`, `test`, `ci`.
  - `path`: non-empty repo-relative path to the file that holds the allowlist.
  - `reason`: non-empty explanation.
  - `approved-by`: `morgan` or `tom` (case-insensitive). `self` and unknown approvers are rejected.
  - `until`: exact `YYYY-MM-DD` calendar date.
- `registered_allowlists`: a list of rows with `id`, `path`, `symbol`. Each `id` must have an entry in `exceptions` with `approved-by` and `until`. The file at `<root>/<path>` must exist and contain `symbol`, and the matching exception entry must use the same `path`.

Run the check from the repo root:

```bash
python3 scripts/check_allowlist_exceptions.py
```

Options: `--root PATH` (default: cwd), `--registry PATH` (default: `<root>/allowlist-exceptions.json`), `--today YYYY-MM-DD` (tests only; default is the current UTC date). Exit codes: `0` pass, `1` findings, `2` usage error (missing registry, invalid JSON, wrong top-level shape, invalid `--today`). The check prints all findings in one run.

Expiry rule (UTC): an exception is valid through its `until` date. The check fails when `today > until` and reports `expired: until <date> passed (today <date>); remove or renew the exception`. An expired entry reports `expired` only. Remove the exception or renew it with a new approval before the date passes. CI runs this check in the `unittest-and-live-gate` job (step "Expiring allowlist exceptions (GMA-761)").

Scope notes:

- `# noqa` and `# type: ignore` are per-line linter suppressions. They stay out of this check.
- Do not install this check on `tmg-wiki`. That repo is exempt (linter only).

### Ruff allowlist gate (GMA-773)

`scripts/check_ruff_allowlist.py` applies the same exception rule to ruff. It reads `ignore`, `extend-ignore`, `per-file-ignores`, and `extend-per-file-ignores` from both `[tool.ruff]` and `[tool.ruff.lint]` in the root `pyproject.toml`. Each ignored rule code needs an unexpired `kind=lint`, `tool=ruff` exception in `allowlist-exceptions.json`; findings name the table that holds the key.

The gate also fails (exit 1) on unmanaged ruff configs found by a walk of the root tree: any `ruff.toml` or `.ruff.toml` (also symlinks), any nested `pyproject.toml` with a `[tool.ruff]` table or invalid TOML, and any `[tool.ruff] extend` in the config file the gate reads. Move those settings into the root `pyproject.toml` `[tool.ruff.lint]`, or record an approved exception.

Run the check from the repo root:

```bash
python3 scripts/check_ruff_allowlist.py
```

Options match the registry check: `--root`, `--registry`, `--today`, plus `--pyproject` to read another config file. Exit codes: `0` pass, `1` findings, `2` usage error.

## Principles (names only)

See `skills/pstack-principles/SKILL.md`: **encode-lessons-in-structure**, **prove-it-works**, **sequence-verifiable-units**.
