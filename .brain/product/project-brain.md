# project-brain

Status: Active
Applies to: skills/project-brain/
Source: skills/project-brain/SKILL.md
Source SHA256: 1e84e23d5ed8e81e165b5d32cf658749f56764732d5bc9b2c919f9b4c9b3c69f
Decisions: [0002](../decisions/0002-project-brain.md), [0013](../decisions/0013-lookup-before-every-edit.md)

## Personas

### Agent editing existing code

Runs the brain lookup on every file it will change and reads only the records
it lists, from pointers and `Applies to:` matches.

### Agent building something new

Has no pointers to follow. Reads the three `INDEX.md` files and opens only
the files that match.

### Project owner

Approves or rejects each proposed brain update.

## Invariants

### Three folders, three roles

`product/` is living truth, `decisions/` is append-only, and `experience/`
is short, merged, and pruned.

### Every file has a status

`Active`, `Superseded`, or `Deprecated`, in exactly one visible status line.
A status inside a code example or an HTML comment does not count. A pointer
targets only Active files. A Superseded record names its replacement, and
the replacements, followed inside the same folder, must end at an Active
record. A loop, a missing file or a Deprecated end is an error.
Source: SKILL.md, section 2.

### Conflicts stop the work

When the brain and the code directly conflict, the agent stops and reports
both sides. `product/` overrides the code, and `decisions/` override the
agent's preferences.

### Writes need approval

The agent proposes a brain update only after a non-trivial bug fix, a changed
invariant, or a rejected major alternative. It writes after the user approves.

## Contracts

### Citation checks

`check_handoff.py` checks inline path and locator pairs in standalone notes.
Require two distinct sources by default. Check repository containment,
line bounds or literal presence and the requested word limit. The author
must still inspect whether each source supports its claim.

Count hard links to the same source once. Trace the proposed test through
early returns. Distinguish unavailable actions from pending decisions.

For ordered choices, verify the complete eligible set after each state
change. Preserve the outcome of every requested branch after trimming.

### Requested handoffs

A handoff uses the requested destination and word limit. Verify the cited
locators, evidence, open decisions and conditions for review. A request for
a standalone note leaves approved memory unchanged.

### Brain check output

`scripts/brain_check.py --root <repo>` prints one finding per line and ends
with `BRAIN_ITEMS=n` and `BRAIN_WARNINGS=n`. It exits 1 on any error, and
warnings do not fail it. Errors include a project document's link to a
missing record, a record that no lookup reads, and an index line that calls an
active record retired. A stale `Applies to:` path is a warning in every
active record. Patterns with `*` are not checked.

### Scope and provenance

The `--for-path` lookup returns explicit pointers and active scope matches.
Each record comes with its index summary and the reason it matched. A `note:`
line names a path that is missing, is a folder or has no record, and a root
without a brain.
It takes several paths in one call and ignores example pointers in prose files.
Only header fields define scope and provenance. Reject duplicate scopes.

In a scope, `*` is the only wildcard, so the brackets in `app/[id]/` are plain
text. A folder covers its files with or without the last slash. A leading `./`
is ignored, and `.` covers the whole repository. A `--root` that is not a
folder exits 2.
Source: commit 066366b.

Match both directions of every decision replacement. Resolve outstanding
warnings before issuing a joint release receipt. Index links inside fenced
examples do not count. Reject ambiguous digests and competing successors.
Active product headers name their source. When a pinned source changes,
warn and verify the affected requirement before using it. Keep the original
status until an authorized change. Before retiring a lesson, replay its
regression case against the broken and corrected behavior.

An incident comparison needs the same test identities on both revisions, an observed failing case and a passing control. The result permits a proposal only. Recheck on recurrence and before retiring a lesson.

### Pointer format

One comment line, `@brain: <folder>/<file>.md`, with an optional `#anchor`.
The path starts at `.brain/`.

## Acceptance Criteria

### A clean brain

Given this repository, when the brain check runs, then it exits 0.

### Time-dependent handoffs

Compare offset-aware instants and distinguish UTC days from local dates.
Confirm the actual cutoff and persisted state before predicting a retry.
Check citations against the supplied source directory and trace shared cleanup.
For a serial daily guard, simulate the saved day after success and write failure.
