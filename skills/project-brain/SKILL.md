---
name: project-brain
description: Keep the project brain in `.brain/`. `product/` holds the current truth (personas, contracts, acceptance criteria, invariants), `decisions/` holds append-only ADRs, and `experience/` holds short guardrails from past failures. Code points into it with `@brain:` comments. Use when you edit code that has a pointer, start a feature, find the brain and the code in conflict, or finish a task that fixed a non-trivial bug, changed an invariant, or rejected a major alternative.
---

# Project brain

The brain holds what the code cannot say: what must stay true, why the
design is this way, and what broke before. It lives in `.brain/`, in three
folders with strict roles.

```text
.brain/
  product/INDEX.md      product/<feature>.md, product/glossary.md
  decisions/INDEX.md    decisions/NNNN-short-title.md
  experience/INDEX.md   experience/short-title.md
```

Commit the whole folder. Never write a secret or personal data into it.

## 1. Folder boundaries

| Folder | Answers | Holds | Mutability |
| --- | --- | --- | --- |
| `product/` | What must be true | Personas, business contracts, acceptance criteria, invariants | Living. Edit in place to match the current truth. |
| `decisions/` | Why, and at what cost | One ADR per file, with its rejected alternatives | Append-only. After acceptance, edit only the status lines. |
| `experience/` | What broke, and the guardrail | One scar per file: Trigger, What Broke, Rule | Short. Merge and prune it. |

Keep each kind of knowledge in its own folder:

- A reason goes in `decisions/`. A product file states the rule and links to
  the ADR when a reason exists.
- A failure story goes in `experience/`. An ADR links to the entry instead
  of retelling it.
- Product truth goes in `product/`. An ADR or an entry links to it instead of
  restating it.

Use the [templates](references/templates.md). Every file follows one.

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

Write one comment line, with the path from `.brain/`:

```ts
// @brain: decisions/0004-optimistic-ui.md
```

Add `#anchor` to target one heading, such as one invariant:
`# @brain: product/refunds.md#refund-window`. The anchor is the heading in
lowercase, with hyphens for spaces and no punctuation.

Put a pointer only where the code looks counter-intuitive, suboptimal, or
strange because of a product contract, a decision, or an experience scar.
The pointer stops the next agent from "fixing" it. Never point from code
that explains itself.

When a target is superseded, move its pointers to the new file in the same
change. When a target is deprecated, remove its pointers.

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

1. Create the three folders, each with an `INDEX.md`.
2. Add one line to the project's `AGENTS.md` or `CLAUDE.md`: "Before you edit
   code under an `@brain:` pointer, read its target. For new work, read the
   `INDEX.md` files in `.brain/`."
3. Move existing ADRs, such as `docs/adr/`, with `git mv` in a commit of
   their own. A one-time format change may rename the status line and the
   rejected-options heading. Never change what a decision says.
4. Add the check to the project's check commands.

Start empty. The brain grows from approved write-backs.

## Other skills

- **code-discipline:** the Comments gate fails an `@brain:` pointer whose
  file does not exist. The work order reads pointer targets before it plans,
  and proposes write-backs at handoff.
- **architecture-simplifier:** reads ADRs and their rejected alternatives
  before it proposes a cut. It proposes an ADR for an approved cut that
  passes the blast radius filter.
