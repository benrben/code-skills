---
name: project-brain
description: Keep the project brain in `.brain/`. `product/` holds the current truth (personas, contracts, acceptance criteria, invariants), `decisions/` holds append-only ADRs, and `experience/` holds short guardrails from past failures. Code points into it with `@brain:` comments. Use when you edit code that has a pointer, start a feature, find the brain and the code in conflict, or finish a task that fixed a non-trivial bug, changed an invariant, or rejected a major alternative.
---

# Project brain

## Evidence and disputed results

For each material claim, retain a compact record of the source path,
revision or digest, input and observed result in your check output.
Use a reproducible probe or source locator. Invalidate the record when
any dependency changes. Keep these records outside the deliverable.

Check the requested format, actual behavior and the reader's decision
separately. For disagreements, identify the requirement, disputed statement,
source evidence and deciding test. Run that test before rejecting a result.
Missing evidence calls for a check. It cannot settle the dispute.

For a repair, change only what failed. Rerun the failed check and every
previously passing check on the saved output. Preserve every branch outcome
when shortening. Report a block for any unmet mandatory condition.

## Standalone handoff

Deliver only the requested note. Resolve its absolute destination first.
A sibling file belongs in the project's parent. Keep project memory unchanged.

1. Write a private execution trace before the note. Follow each requested
   case through callers and callbacks to its actual return or exception.
   Record the first deciding condition, the state that survives, and what
   the next step reads. Derive test predictions from that trace. Keep
   disputed branch outcomes when shortening the note.
2. Trace the disputed claim through the implementation, example and tests.
   Record each deciding condition **and its effect**. Check equality,
   disabled values and overrides. For a compatibility difference, explain
   which option restores which missing behavior. Separate intent from
   observed coverage. For retries distinguish the original action from
   later state.

   For a policy with branches, inspect the deciding function and callers.
   Before writing, fill one private row per case. Use the fields below.
   Keep every condition that changes the outcome when trimming.

   `input | exclusions | first return | action or wait | saved state | reset`

   Trace the no-match case before the approval path. Check pending,
   denial and acceptance separately. Identify the key for remembered
   answers, overrides and the exact retry limit. Check the last attempt.

   For ordered choices, run a small reproduction of the selection loop
   on the supplied IDs. Check that every eligible ID appears exactly once.
   Recompute after removal and return, including candidates absent from
   saved preferences. Compare each shortcut from the same starting state.

3. Cite with inline code such as `src/store.py#load` or `docs/api.md#L42`.
   Use paths from the repository root, including repeated citations. Include independent sources when
   available. Give a test with expected results and a reason to revisit.
4. Trace your proposed regression from its exact setup. Can it reach
   the line that produces the expected effect? If a guard stops it,
   correct the prediction and check a nearby input that passes the guard.

   Reopen the note. Run the checker from the folder containing this guide,
   including after trimming. Omit the word option without a cap.
   Use `--min-sources 1` if only one source applies.

```bash
python3 <skill-directory>/scripts/check_handoff.py <note> --root <repo> --max-words <limit>
```

Fix each error and rerun. The checker tests the cited line number or
literal text and counts distinct files. Hard links count once. Read the cited passages to verify
meaning. Remove unsupported claims. If a required fact remains unresolved,
name it and the smallest check that would settle it.

Keep approved project memory under `.brain/` in git. Never store secrets
or personal data. Each folder needs an `INDEX.md`.

## 1. Folder boundaries

| Folder | Answers | Holds | Mutability |
| --- | --- | --- | --- |
| `product/` | What must be true | Personas, business contracts, acceptance criteria, invariants | Living. Edit in place to match the current truth. |
| `decisions/` | Why, and at what cost | One ADR per file, with its rejected alternatives | Append-only. After acceptance, edit only the status lines. |
| `experience/` | What broke, and the guardrail | One scar per file: Trigger, What Broke, Rule | Short. Merge and prune it. |

Keep reasons in decisions, current rules in product, and past failures
in experience. Link related records. Use the [templates](references/templates.md).

## 2. Lifecycle

Each record has exactly one status line near the top: `Status: Active`,
`Status: Superseded`, or `Status: Deprecated`.

- **Active:** current. Follow it.
- **Superseded:** replaced. Add `Superseded by: <file>`, and follow that file.
- **Deprecated:** no longer applies, and nothing replaces it.

Follow each replacement within the same folder until you reach an Active
record. A loop, a missing file or a Deprecated endpoint breaks the chain.
Status lines inside examples and HTML comments do not count.

A pointer must target an Active file. Delete Deprecated `experience/`
entries at the next consolidation; git keeps the history.

## 3. Discovery: read only what the work needs

Never read the whole brain into context. Choose the route by the work.

- **Code to brain (you edit existing code).** Before you change a line under
  an `@brain:` pointer, read its target. For every affected path, including
  unmarked code, run `python3 <skill-directory>/scripts/brain_check.py --root . --for-path <path>`.

  The lookup lists pointers and active `Applies to:` matches. A trailing slash
  covers descendants. Use repository-relative paths and comma-separated
  patterns in one nonempty header. Stop lookup on duplicate scope fields.

  Wildcards can span directories. Read the matching rules and
  follow their relevant links. If lookup is unavailable, match headers manually.
- **Task to brain (you build something new).** Read the three `INDEX.md`
  files. Open only the files whose one-line summary matches the task.

Each `INDEX.md` lists every file in its folder, one line each:
`- [Title](file.md) — one-line summary`. Update it in the same change that
adds, renames, or deletes a file.

## 4. Truth hierarchy

1. **`product/` overrides the code.** Treat a mismatch as a possible bug.
   Check the named source for newer requirements before proposing a fix.
   Do not change the product file to match the code.
2. **`decisions/` overrides your preferences.** Do not bring back a rejected
   alternative because it looks cleaner.
3. **`experience/` is a hard guardrail.** Follow its rule, even when the
   intuitive fix looks better.

**Hard stop.** If the brain and the existing code directly conflict, stop.
Report both sides with their paths, and ask. Never guess, and never settle
on a silent compromise.

## 5. Pointers

Add one comment like `// @brain: decisions/0004-optimistic-ui.md` only when
a recorded reason explains surprising code. Paths start under `.brain/`.
Target a heading with `#anchor`, using lowercase, hyphens for spaces and
no punctuation. Move pointers when superseding a target and remove them
when deprecating it. Do both in the same change.

## 6. Writing rules per folder

### decisions/

- **Blast radius filter.** Write an ADR only for a cross-cutting decision, or
  a trade-off that would cause a regression if someone reversed it. A local
  choice gets no ADR.
- **Rejected Alternatives is required.** List each declined option and why
  it lost. An empty heading, placeholder bullet or example in a code block
  does not explain the choice.
- **Never rewrite history.** To change a decision, write a new ADR with
  `Supersedes: NNNN`. In the old ADR, set `Status: Superseded` and add
  `Superseded by:`. Both directions must agree. A merged decision can list
  several prior numbers on one comma-separated `Supersedes:` line.
  Those are the only edits to an accepted ADR.

### product/

- State the current truth, and edit it in place when the truth changes.
- For time-sensitive rules, add `Review by: YYYY-MM-DD` when the owner gives a date.
  A warning prompts a source check. It never changes the rule or grants write access.
- Give each invariant, contract field, and criterion its own heading, so a
  pointer can target it.
- Link to the real schema, such as an OpenAPI or protobuf file. Do not copy
  it.
- Never invent a business rule or reason. Write only what a source says,
  and name the source: the user, a ticket, or a specification.
- Put scope and provenance before the first section. Use a visible index
  link, a single successor for each replacement and at most one digest.
- Include one `Source:` line in each active product header. For a local
  contract, pin its bytes with `Source SHA256:` at verification. When the
  source changes, verify affected claims before relying on them. An overdue
  check never silently replaces an accepted rule. If the evidence conflicts,
  stop the affected action. Keep working on independent parts.

### experience/

- Write 10 to 15 lines at most, with the three labels **Trigger**,
  **What Broke**, and **Rule**.
- Write one scar per file. Make the rule something an agent can do now.
- **Consolidate and prune.** Do this when the check warns, or when a new
  entry overlaps an old one:
  1. Merge entries with the same trigger into one file. Delete the others,
     and move their pointers.
  2. Delete entries whose code or tool no longer exists.
  3. Before proposing removal, link the original reproducer to the replacement
     guard. Replay it against the broken and fixed behavior in isolation.
     Retain the lesson if the guard is absent or cannot distinguish the two.

## 7. Verification

For a four-skill release, pass current memory findings to the joint check
in code-discipline. Resolve source warnings before certifying the claim.
Never rewrite the contract to silence a warning.

Run the check after every brain edit and before handoff:

```bash
python3 <skill-directory>/scripts/brain_check.py --root .
```

It exits 1 on an error and prints `BRAIN_ITEMS=n` and `BRAIN_WARNINGS=n`.

| Errors | Warnings |
| --- | --- |
| A pointer to a missing, Superseded, or Deprecated file, to a file outside the three folders, or to a missing heading | More than 30 `experience/` entries: consolidate |
| A file with no valid status, or Superseded with no existing `Superseded by:` file | An `Applies to:` path that no longer exists |
| A file missing from its `INDEX.md`, or an index link to a missing file | A Deprecated `experience/` entry: delete it |
| A missing or empty `## Rejected Alternatives` section | An overdue or malformed review date on an Active product file |
| An `experience/` entry over 15 lines, or with a missing or empty field | |

Add the check to the project's own check commands and CI, so it runs on
every change. The script is one file with no dependencies; a project can
copy it.

## 8. Gated write-back

Do not write to the brain after every task, and do not leave all updates to
people. At the end of a task, propose an update only when one of these is
true:

- You fixed a non-trivial bug: the intuitive fix failed, or the cause was
  far from the symptom. Include the incident ID, reproducer and regression
  test in the proposal. Propose an `experience/` entry only for a remaining
  decision that automation cannot enforce.
- A product invariant, contract, or acceptance criterion changed. Propose a
  `product/` edit.
- You rejected a major alternative, or made a cross-cutting trade-off.
  Propose an ADR.

Otherwise, propose nothing. A proposal gives the folder, the file name, the
full text, and the pointers to add. Write only after the user approves. Commit only when authorized. Consolidation is a write-back
too, so propose it the same way.

## 9. Setup

Create all three folders and indexes. Point the project's agent instructions
to the discovery rules above. Move existing ADRs with `git mv` in a separate
authorized commit. Preserve their meaning. A one-time migration may adjust
status and rejected-option headings. Add the checker to CI with approval.

## 10. Test a proposed lesson

For a recurring failure run [incident replay](references/incident.md)
before proposing a permanent rule. Record the failing case, an unaffected
control and both revisions. A new failure, changed test identity or missing
evidence blocks promotion. Never convert an inference, assumption or unknown
into an active requirement without source verification and approval.
