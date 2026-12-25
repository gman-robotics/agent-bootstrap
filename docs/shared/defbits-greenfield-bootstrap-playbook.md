# Defbits greenfield bootstrap playbook

Ticket: GMA-766. This playbook is the Day-0 standard for new Defbits Software repositories.

## Purpose and when to use it

Use this playbook for every new greenfield Defbits Software repository. Run it before you open parallel feature tickets. The playbook locks the mechanical gates first. Then parallel agents work under the same gates.

Exclusions:

- `tmg-wiki`: linter only. Do not install these checks there.
- `arm`: the Defbits Grok Bot team owns that repo. This playbook does not apply.
- Existing brownfield repositories: use the Phase 3 rollout instead.

Write all repository documents in ASD-STE100 Simplified Technical English. Keep zero PII and zero secrets in every file.

## Phase A — Day-0 repo skeleton

Commit the skeleton before you write feature code. The minimum first commit contains:

- A pinned toolchain file and a committed lockfile.
- Strict compiler, lint, and typecheck configuration with a zero baseline.
- A CI workflow. Pin every action to a full commit SHA. Set `persist-credentials: false` on checkout.
- `.github/PULL_REQUEST_TEMPLATE.md` (copy the hub template body; see `docs/shared/hub-pull-request-template.md`).
- `docs/shared/policy/runtime-budget.json` (the per-repo runtime budget for the PR proof check; keep this exact path).
- `allowlist-exceptions.json` at the repo root (the only channel for allowlist exceptions).
- A schema-only `docs/deviations/README.md`.
- A schema-only `docs/gaps/README.md`.

### Phase 1-3 starter kit copy list

Copy these guardrails from the agent-bootstrap hub into the new repo:

| Source in agent-bootstrap | Target in the new repo |
| --- | --- |
| `scripts/check_allowlist_exceptions.py` | same path |
| `scripts/check_pr_body_runtime.py` | same path |
| `.github/actions/ub-gates/action.yml` | same path |
| `scripts/run_ub_gates_ci.sh` | same path |
| `scripts/ub-tools.lock` | same path |
| `scripts/ub_changed_scope.py` | same path |
| `scripts/ub_go_coverage.py` | same path |
| `docs/shared/policy/runtime-budget.json` | same path |

The ub-gates action reads `scripts/ub-tools.lock` and runs `scripts/run_ub_gates_ci.sh` under its `hub-path` input (default `.`). That script calls `scripts/ub_changed_scope.py` and, for Go files, `scripts/ub_go_coverage.py`. Copy all four files with the action. The copied `scripts/ub-tools.lock` pins `rust_image=rust:1.90`.

`scripts/check_pr_body_runtime.py` reads `docs/shared/policy/runtime-budget.json` by default and exits 2 if the file is missing. Keep that path in the new repo. A repo can use another path only if the CI step passes `--budget-file <path>`.

One guardrail comes from an external reference repo:

- gman-robotics/re-crm-poc@e2583c72:scripts/check_doc_code_drift.py — copy this doc/code drift check. Adapt the top-level path prefixes and the runtime-artifact excludes for the new repo.

Connect each check into CI as a blocking step. Follow `docs/shared/repo-standards-practice.md` for the PR template, the runtime proof lines, and the exception registry format.

### crapper coverage rule

Always generate Python `lcov.info` in a throwaway `--rm` container. Pass `--use-existing-coverage` to crapper. Never auto-install `coverage` into an existing worktree venv. The hub action `.github/actions/ub-gates/action.yml` documents the coverage commands per language.

## Phase B — One-module calibration loop (core rule)

Hard invariant: the throwaway calibration module never merges to `main`. It must be absent from every commit on `main`.

### Step 1 — Build a throwaway slice on a calibration branch

Create a short-lived calibration branch. Never merge this branch directly. Implement one small end-to-end representative module. Include a data boundary, business logic, a test, and a CLI or HTTP entrypoint.

### Step 2 — Run a cold cross-model review

Start a fresh session. Use a different model from the author (for example `grok-4.7 high` reviews a `qwen4-max` implementation). Collect every defect, small style issue, boundary leak, and missing invariant.

### Step 3 — Promote every comment to a mechanical gate

Convert each review comment with this table:

| Review comment class | Mechanical gate |
| --- | --- |
| Style, idiom, unused code | Strict linter rule (zero baseline) |
| Type, nullability, contract mismatch | Strict typechecker or compiler flag (`-D warnings`, `mypy`, `tsc --strict`) |
| Architecture or import boundary violation | Module boundary test or lint rule |
| Missing runtime or doc proof | `check_pr_body_runtime.py` / `check_doc_code_drift.py` |
| Repeated review comment (caught twice) | Mandatory CI check per GMA-759 |
| Rare intentional divergence | `docs/deviations/NNN-<slug>.md` |

### Step 4 — Delete the throwaway module before merging

Remove the calibration module completely with `git rm`. Squash or commit so only the new gates reach `main`. Zero throwaway module commits reach `main`.

### Step 5 — Rebuild clean under the locked gates

Open a fresh branch from `main`. Re-implement the first real module from scratch under the locked CI gates. If the cold review still finds mechanical defects, repeat Step 3 before you unlock parallel work.

### Exit gate

Open parallel tickets only when all three conditions hold:

1. Zero mechanical review comments on the clean rebuild.
2. Green CI.
3. Green ub-gates.

## Phase C — One-file-per-gap-item tracking

Track each gap as one file: `docs/gaps/NNN-<short-kebab-slug>.md`. Track each intentional divergence as one file: `docs/deviations/NNN-<short-kebab-slug>.md`. One file per item results in zero parallel PR conflicts.

### Schema-only README rule

`docs/gaps/README.md` and `docs/deviations/README.md` contain only three things:

1. The naming rule.
2. The required fields schema.
3. The zero-PII rule.

They contain no item list, no status table, and no filenames of gap or deviation files.

### Required gap fields

Each gap file must carry these fields:

```markdown
# GAP-NNN: <title>
Status: open | in-progress | closed
Priority: <priority>
Owner: <agent or person role>
Scope: <one-paragraph scope>
Acceptance criteria: <checkable list>
Linear: <ticket URL or N/A>
```

### No shared manual index

Do not create a shared manual index file. No `docs/gaps/INDEX.md`. No `TODO.md` list. Agents discover open items by listing `docs/gaps/[0-9]*.md`.

### Parallel number allocation

Assign non-overlapping number ranges in the routing brief before branching. For example, Agent A uses 010-019 and Agent B uses 020-029. Two agents must never share a number.

## Phase D — 150-line cap for low-risk autonomous PRs

Single formula everywhere: total changed lines = insertions + deletions. Read the counts from `git diff --numstat origin/main...HEAD` across handwritten source files.

Cap: low-risk autonomous PRs must keep insertions + deletions <= 150. This covers T0/T1 routine fixes, single-module features, check-only PRs, and auto-tier changes.

Exclusions from the count:

- Generated lockfiles: `Cargo.lock`, `bun.lock`, `uv.lock`, `package-lock.json`, `pnpm-lock.yaml`, `poetry.lock`.
- Vendored test fixtures.
- Binary assets (`git diff --numstat` reports `-` for binary files).

Escalation above 150 changed lines — pick one:

1. Split the work into stacked or sequential verifiable units of <= 150 changed lines each.
2. Escalate the tier to T2/T3 with an explicit architect plan and Morgan approval.

Enforcement mode: advisory by default. Repos can opt in to blocking mode for auto-tier and other low-risk autonomous PRs per repo policy. See `docs/shared/review-autonomy-policy.md` for tiers and review caps.

### Copy-paste CI snippet

The checkout must use `fetch-depth: 0` so the diff has full history. The snippet runs `git diff --numstat origin/main...HEAD`. Set `STRICT` to `1` for auto-tier PRs; the step then exits 1 above the cap.

```yaml
- name: Checkout with full history
  uses: actions/checkout@<full-40-char-commit-sha>
  with:
    fetch-depth: 0
    persist-credentials: false

- name: 150-line cap (advisory by default)
  env:
    STRICT: "0"
  run: |
    python3 - "$STRICT" <<'PY'
    import subprocess
    import sys

    strict = sys.argv[1] == "1"
    lockfiles = {
        "Cargo.lock", "bun.lock", "uv.lock",
        "package-lock.json", "pnpm-lock.yaml", "poetry.lock",
    }
    excluded_prefixes = ("vendor/", "third_party/", "fixtures/", "testdata/")
    out = subprocess.run(
        ["git", "diff", "--numstat", "origin/main...HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout
    total = 0
    for line in out.splitlines():
        added, deleted, path = line.split("\t", 2)
        name = path.rsplit("/", 1)[-1]
        if name in lockfiles or path.startswith(excluded_prefixes):
            continue
        if added == "-" or deleted == "-":
            continue  # binary asset
        total += int(added) + int(deleted)
    print(f"changed lines (insertions + deletions): {total}")
    if total > 150:
        msg = ("150-line cap exceeded: split into <= 150-line units "
               "or escalate to T2/T3 with an architect plan and Morgan approval")
        if strict:
            print(msg)
            sys.exit(1)
        print("WARNING: " + msg)
    PY
```

Adjust `excluded_prefixes` to the fixture directories of the new repo. `STRICT=1` enables `--strict` behavior (exit 1 above the cap) for auto-tier PRs.

## Phase E — Operational guardrails and handoff checklist

- Independent review rule: each review runs in a fresh local session on a different model from the implementer. Record the model with `format-verdict --reviewer-model` (see `scripts/review_policy.py` and `docs/shared/review-autonomy-policy.md`).
- Expiring allowlist exceptions: every entry in `allowlist-exceptions.json` carries `approved-by: morgan|tom` and a UTC `until: YYYY-MM-DD` date. No `self` approval. Run `scripts/check_allowlist_exceptions.py` in CI.
- Zero-PII rule: no personal names with contact data, no street address, no coordinates, no phone number, no email address, and no secret token in any committed file.
- Local-only execution rule: run tests and gates on the local machine or in a throwaway container. Do not run repo code on shared production systems.
- TDD rule: write the failing test first. See `docs/shared/tdd-standard.md`.
- Post-merge lesson note: after the merge, send a lesson note to Wren for `tmg-wiki`. This is a separate post-merge handoff. Never edit `tmg-wiki` inside the feature PR.

## Related hub documents

- `docs/shared/repo-standards-practice.md` — repo standards, PR template, exception registry.
- `docs/shared/review-autonomy-policy.md` — review caps and autonomy tiers.
- `docs/shared/ub-mode-practice.md` — ub-gates practice.
- `docs/shared/policy/runtime-budget.json` — hub runtime budgets.
