---
name: blocker-walkthrough
description: "Use when Tom asks to walk through open decisions or manual actions ('walk me through the blockers', 'actions-decisions'), or at a Morgan decision batch. It screens decisions by autonomy tier, asks one decision card at a time, logs each answer, and ends with a live-checked list of manual actions."
version: 1.1.0
---

# blocker-walkthrough — Walk Tom through open decisions and manual actions

**Purpose**
Use this when Tom asks to be walked through the blockers or the open decisions. It explains each blocking decision one at a time with context and answer options, until all blockers are clear. It also lists the manual actions that only Tom can do.

**Trigger**
Use this when Tom asks: "walk me through the blockers" (or the same request in other words). Also use it when Tom asks for "actions-decisions", or when Morgan starts a decision batch.

**Do not use for**
- Deciding whether to ask Tom a question during agreed work → `project-carry-through`

## Terms
- The autonomy tiers come from `docs/shared/policy/review-autonomy.json` (GMA-552).
- Autonomy Tier 1: the bot does the item, then tells Morgan.
- Autonomy Tier 2: Morgan approves the item.
- Autonomy Tier 3: Tom approves the item.
- Write "autonomy Tier 3". This name is different from the Kin T1–T3 tiers and from the PR size tiers.

## Phase 0 — Collect and screen (Morgan, before the first question)
1. Collect the decisions that wait on Tom. Use these sources:
   - Linear GMA issues with the label `needs-tom-yes`, `needs-tom-prod-yes`, `needs-tom-second-ok`, `needs-tom-migrate-yes`, `needs-owner-yes`, or `on-hold-tom`. Do not collect an issue if its answer is already logged.
   - PRs that wait on Tom. Record the live head SHA and the checks of each PR.
   - Morgan's latest digest.
   - Pending question cards and open questions in chat.
2. Keep only the autonomy Tier 3 items. An item with no entry in the policy file is autonomy Tier 3, because the default approver is Tom. If an autonomy Tier 1 item is not done, the bot does it and then tells Morgan. Send the autonomy Tier 2 items to Morgan.
3. Bundle only uniform items into one card. Examples: tickets with no priority, or parked holds as "defer all" or "walk through". Keep each Kin Tier 3 item on its own card, unless Tom approves bundling. Kin Tier 3 items are merges, deletes, name changes, and parent or spouse links.
4. Count the cards. This count is N. Put the card that unblocks the most work first. Show N to Tom.
5. If N = 0, tell Tom that the decision queue is clear. Then go to Phase 2.

## Phase 1 — Decision K of N (one decision card per turn)
1. Write 2 to 6 lines, in this order:
   - What is blocked, and by this decision.
   - The live facts and the links.
   - The tradeoff. What each option does, in plain words.
   - What happens if Tom does not answer.
   - Your recommendation and the reason.
2. Put the question card after these lines. The answer options go at the END of the message.
   - Put the recommended option first. Mark it "(Recommended)".
   - Give 2 to 4 real options.
   - Do not add a skip option.
3. Wait for the answer. Do not explain blocker 2 until Tom answers blocker 1. A Skip or silence is not an answer. After a Skip or silence, keep the same card open.
4. When Tom answers, do these steps in the same turn:
   - Morgan sends Tom's exact words, the chosen option, the card ID, and the time (MT) to the acting bot.
   - Morgan sends Piper a priority handoff. Only Piper writes to Linear.
   - Piper posts the decision comment on the ticket. The comment contains Tom's exact words, the chosen option, the card ID, and the time (MT). If no ticket fits, Piper files one. Then Piper removes the label, if the issue has one.
   - Confirm the log with the Linear comment URL.
   - Route the work through Morgan. Use a direct path only where Tom set one. Example: Kin merges its own green PRs.
5. Write one sentence that confirms what was routed.
6. If K is less than N, show Decision K+1 in the same turn. Do not ask "ready for the next one?" If K = N, go to Phase 2 in the same turn.
7. Repeat until Tom answers all N decisions.

## Phase 2 — Manual actions (after all decisions, or at once if N = 0)
1. Collect the candidate manual actions. Use the Phase 0 sources and Morgan's latest digest. Also use the items that the Phase 1 answers left for Tom.
2. Check the live state of each item on GitHub (PR or branch) and in Linear.
3. Remove the items that are done.
4. Remove the items that a bot can do. Send those items to Morgan.
5. List the actions that only Tom can do: sign-ins, credentials, payments, outside sends, prod steps, and AWS steps. Put the action that unblocks the most work first.
6. For each action, give:
   - What the action is, and what it unblocks.
   - The exact next step.
   - The prepared link or runbook.
7. You can list AWS steps for Tom. No bot starts AWS. No bot sends anything outside.
8. If no manual action is necessary, say so in one line.
9. Report what is now unblocked and what still waits on a manual action.

## Rules
- One blocker at a time. One question at a time. One decision card at a time.
- Answer options go at the end of the explanation, not at the start.
- Do not present an autonomy Tier 3 decision without a recommendation.
- Do not list a manual action before you check its live state.
- Start the message with the decision or the action.
- Do not hide risk. Do not push for a fast answer.
- Follow skill `asd-ste100-writing` for all text.

## Companions

| Skill | Role here |
|---|---|
| `project-carry-through` | Step 4 of that skill writes the blockers that this skill explains |
| `asd-ste100-writing` | Writing rule for all text that this skill writes |

**Verification**
- You screened the items by autonomy tier before you showed a decision to Tom
- You explained one blocker and asked one question per message
- The answer options are at the end of the message
- You logged each answer to Linear in the same turn, through Piper, with the card ID and the chosen option
- You showed the next decision in the same turn after each answer
- You checked the live state of each manual action before you listed it
- You record each answer and send its unblocked work on

Last updated: 2026-12-21
