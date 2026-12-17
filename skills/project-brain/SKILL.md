---
name: project-brain
description: Use whenever a project has a `.brain/` folder, before you edit its code or start a feature there, even if nobody mentions the brain. Also use when the code and a written rule or decision disagree, when someone asks why the code is built this way, when the user wants to write down a decision, a lesson or a product rule ("remember this", "add an ADR"), and after a hard bug is fixed. It finds the records that cover a file and keeps them true.
---

# Project brain

The `.brain/` folder in git holds what code cannot tell an agent: product
rules, design reasons and past failures. Without it, agents guess rules and
"improve" code back into rejected patterns. Keep only approved memory there.
Never store secrets or personal data; anyone with the repository can read it.

For a standalone handoff note, read [handoff notes](references/handoff.md)
first. It covers tracing each claim, citations and the note checker.

## 1. Folder boundaries

| Folder | Answers | Holds | Mutability |
| --- | --- | --- | --- |
| `product/` | What must be true | Personas, business contracts, acceptance criteria, invariants | Living. Edit in place to match the current truth. |
| `decisions/` | Why, and at what cost | One ADR per file, with its rejected alternatives | Append-only. After acceptance, edit only the status lines. |
| `experience/` | What broke, and the guardrail | One scar per file: Trigger, What Broke, Rule | Short. Merge and prune it. |

Keep reasons in decisions, rules in product and failures in experience.
Then each kind of record has one home. Link related records. Each folder
needs an `INDEX.md`. Use the [templates](references/templates.md); the
check and the pointers depend on their headings and labels.

## 2. Lifecycle

Each record has exactly one status line near the top: `Status: Active`,
`Status: Superseded`, or `Status: Deprecated`.

- **Active:** current. Follow it.
- **Superseded:** replaced. Add `Superseded by: <file>`, and follow that file.
- **Deprecated:** no longer applies, and nothing replaces it.

Follow each replacement within the same folder until you reach an Active
record. A loop, a missing file or a Deprecated endpoint breaks the chain.
Status lines inside examples and HTML comments do not count. A pointer
must target an Active file, or it sends the reader to a rule that no longer
holds. Delete Deprecated `experience/` entries at the next consolidation;
git keeps the history.

## 3. Discovery: read only what the work needs

Do not read the whole brain into context; most of it does not concern the
task. Choose the route by the work.

- **Code to brain (you edit existing code).** You reach the code before the
  brain, so let the code lead you there. Before you edit a file, even one
  with no comments, run `python3 <skill-directory>/scripts/brain_check.py --root . --for-path <path>...`.
  A record can cover a file through `Applies to:` alone, with no comment.
  Pass every file you will change in one call. Read every record it lists.
  Also read the target of any `@brain:` pointer you meet while reading code.

  The lookup lists the pointers in each file and every Active record in any
  folder whose `Applies to:` covers it. Each record comes with its index
  summary and the reason it matched. Act on every `note:` line, because the
  list may be incomplete. A note means that a path is missing, is a folder
  or has no record, or that the root has no brain.

  A scope is one nonempty `Applies to:` header of comma-separated,
  repository-relative paths. A trailing slash covers descendants; wildcards
  can span directories. Duplicate scope fields make the scope unclear, so
  they stop the lookup; report that record instead of guessing. Read the
  matching rules and follow their relevant links. If lookup is unavailable,
  match headers manually.
- **Task to brain (you build something new).** Read the three `INDEX.md`
  files. Open only the files whose one-line summary matches the task.

Each `INDEX.md` lists every file in its folder, one line each:
`- [Title](file.md) — one-line summary`. Update it in the same change that
adds, renames, or deletes a file; new work finds records only through it.

## 4. Truth hierarchy

1. **`product/` overrides the code.** It states what must be true, so a
   mismatch can be a bug in the code. Check the named source for newer
   requirements before proposing a fix. Do not change the product file to
   match the code; that turns the bug into the rule.
2. **`decisions/` overrides your preferences.** An ADR records why each
   alternative lost. Do not bring one back because it looks cleaner.
3. **`experience/` is a hard guardrail.** Follow its rule, even when the
   intuitive fix looks better. That fix has already failed once.

**Hard stop.** If the brain and the existing code directly conflict, stop.
Report both sides with their paths, and ask. The code cannot show which side
is wrong; the owner can. Do not guess or settle on a silent compromise. That
hides the conflict and can break a rule or working code unnoticed.

## 5. Pointers

Code reaches the brain in two ways, and both work for all three folders:

- **`Applies to:` in the record's header.** Use it for a record that covers
  a whole file or folder. The code needs no comment, and the lookup finds it.
- **An `@brain:` comment on one line.** Add one only where a recorded reason
  explains surprising code, so a pointer always means "this looks wrong, but
  it is on purpose":
  - `decisions/`: code that looks odd because of a recorded choice, such as
    `// @brain: decisions/0004-optimistic-ui.md`.
  - `product/`: the line that enforces a rule the code alone does not
    explain, such as `# @brain: product/refunds.md#refund-window-30-days`.
  - `experience/`: the guard from a past failure that looks like a mistake
    someone would "fix", such as `# @brain: experience/retry-needs-jitter.md`.

Paths start under `.brain/`. Target a heading with `#anchor`, using
lowercase, hyphens for spaces and no punctuation. Move pointers when
superseding a target and remove them when deprecating it. Do both in the
same change, or the check fails on pointers to a retired record.

## 6. Writing rules per folder

### decisions/

- **Blast radius filter.** Write an ADR only for a cross-cutting decision, or
  a trade-off that would cause a regression if someone reversed it. A local
  choice gets no ADR: the code shows it, and each extra ADR dilutes the index.
- **Rejected Alternatives is required.** List each declined option and why
  it lost; this stops the next agent from bringing it back. An empty
  heading, placeholder bullet or example in a code block explains nothing.
- **Do not rewrite history.** Code built on the old reasoning still needs
  it. To change a decision, write a new ADR with `Supersedes: NNNN`. In the
  old ADR, set `Status: Superseded` and add `Superseded by:`. Both
  directions must agree. A merged decision can list several prior numbers
  on one comma-separated `Supersedes:` line.
- **Keep the routes working.** When files move or go, repair the `Applies to:`
  paths and the links of an accepted ADR. Make no other edit to it.

### product/

- State the current truth, and edit it in place when the truth changes.
- For time-sensitive rules, add `Review by: YYYY-MM-DD` when the owner gives a date.
  A warning prompts a source check. It never changes the rule or grants write access.
- Give each invariant, contract field, and criterion its own heading, so a
  pointer can target it.
- Link to the real schema, such as an OpenAPI or protobuf file. A copy drifts.
- Write only what a source says, and name the source: the user, a ticket,
  or a specification. Do not invent a business rule or reason; the next
  agent enforces this folder as truth.
- Put scope and provenance before the first section, because the check
  reads them only from the header. Use a visible index link, a single
  successor for each replacement and at most one digest.
- Include one `Source:` line in each active product header. For a local
  contract, pin its bytes with `Source SHA256:` at verification, so the
  check warns when the source changes. Then verify affected claims before
  relying on them. An overdue check never silently replaces an accepted
  rule. If the evidence conflicts, stop the affected action. Keep working
  on independent parts.

### experience/

- Write 10 to 15 lines at most, with the three labels **Trigger**,
  **What Broke**, and **Rule**. Agents read it in the middle of an edit.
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

Run the check after every brain edit and before handoff. A renamed heading
or a superseded target breaks pointers silently, and only the check sees it.

```bash
python3 <skill-directory>/scripts/brain_check.py --root .
```

It exits 1 on an error and prints `BRAIN_ITEMS=n` and `BRAIN_WARNINGS=n`.

| Errors | Warnings |
| --- | --- |
| A pointer to a missing, Superseded, or Deprecated file, to a file outside the three folders, or to a missing heading | More than 30 `experience/` entries: consolidate |
| A Markdown link from a record or a project document to a missing brain file | An `Applies to:` path that no longer exists, in an Active record or any `experience/` entry. Patterns with `*` are not checked |
| A file with no valid status, or a replacement chain with no Active end, a loop, or `Supersedes:` and `Superseded by:` lines that disagree | A Deprecated `experience/` entry: delete it |
| A file missing from its `INDEX.md`, or an index link to a missing file | An overdue or malformed review date on an Active product file |
| An index line that calls a record Superseded or Deprecated when its status differs | A pinned source that changed or cannot be found: recheck the rules it backs |
| A record in a subfolder or outside the three folders, where no lookup reads it | |
| A duplicate or empty `Applies to:` line, or an Active product file without one named `Source:` or with two `Source SHA256:` lines | |
| A missing or empty `## Rejected Alternatives` section | |
| An `experience/` entry over 15 lines, or with a missing or empty field | |

Add the check to the project's own check commands and CI, so it runs on
every change. The script is one dependency-free file a project can copy.

Clear warnings before a release by fixing what they point at. Never rewrite
a product file just to silence a warning. The warning says the rule may be
out of date, and editing it without the source turns a guess into truth.

## 8. Gated write-back

Do not write to the brain after every task, and do not leave all updates to
people. Automatic lessons bloat the brain, and a wrong one becomes a
guardrail that later agents obey. But people lack what you just learned.
At the end of a task, propose an update only when one of these is true:

- You fixed a non-trivial bug: the intuitive fix failed, or the cause was
  far from the symptom. Include the incident ID, reproducer and regression
  test in the proposal. Propose an `experience/` entry only for a remaining
  decision that automation cannot enforce; a test guards itself.
- A product invariant, contract, or acceptance criterion changed. Propose a
  `product/` edit.
- You rejected a major alternative, or made a cross-cutting trade-off.
  Propose an ADR.

Otherwise, propose nothing. A proposal gives the folder, the file name and
the full text. It also says how code reaches the record: its `Applies to:`
line, the pointers to add, or both. Write only after the user approves.
Commit only when authorized. Consolidation is a write-back too, so propose
it the same way.

## 9. Setup

Create all three folders and indexes. Point the project's agent instructions
to the discovery rules above, or agents never see the brain. Move existing
ADRs with `git mv` in a separate authorized commit, so history follows each
file. Preserve their meaning. A one-time migration may adjust status and
rejected-option headings. Add the checker to CI with approval.

## 10. Test a proposed lesson

A lesson becomes a guardrail, so prove it first. For a recurring failure,
run [incident replay](references/incident.md) before proposing a permanent
rule. Record the failing case, an unaffected control and both revisions.
A new failure, changed test identity or missing evidence blocks promotion.
Do not turn an inference, assumption or unknown into an active requirement
without source verification and approval.
