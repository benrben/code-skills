# project-brain

Status: Active
Applies to: skills/project-brain/
Source: skills/project-brain/SKILL.md
Source SHA256: 8260bd7912e7d5fb09168ed823700160666b3b9f2c466bab7df3c7488e230afa
Decision: [0002](../decisions/0002-project-brain.md)

## Personas

### Agent editing existing code

Meets an `@brain:` pointer and reads only its target before the change.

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

`Active`, `Superseded`, or `Deprecated`. A pointer targets only Active files.

### Conflicts stop the work

When the brain and the code directly conflict, the agent stops and reports
both sides. `product/` overrides the code, and `decisions/` override the
agent's preferences.

### Writes need approval

The agent proposes a brain update only after a non-trivial bug fix, a changed
invariant, or a rejected major alternative. It writes after the user approves.

## Contracts

### Brain check output

`scripts/brain_check.py --root <repo>` prints one finding per line and ends
with `BRAIN_ITEMS=n` and `BRAIN_WARNINGS=n`. It exits 1 on any error, and
warnings do not fail it.

### Scope and provenance

The `--for-path` lookup returns explicit pointers and active scope matches.
Only header fields define scope and provenance. Reject duplicate scopes.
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
