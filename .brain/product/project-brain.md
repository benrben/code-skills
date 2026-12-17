# project-brain

Status: Active
Applies to: skills/project-brain/
Source: skills/project-brain/SKILL.md
Source SHA256: ce2ba0f18b0a876f9a5a34c2b8bcfd42becd78d3dbe1e71b911d54cc32880031
Decision: [0002](../decisions/0002-project-brain.md)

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

`Active`, `Superseded`, or `Deprecated`. A pointer targets only Active files.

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
warnings do not fail it.

### Scope and provenance

The `--for-path` lookup returns explicit pointers and active scope matches.
It takes several paths in one call and ignores example pointers in prose files.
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

### Time-dependent handoffs

Compare offset-aware instants and distinguish UTC days from local dates.
Confirm the actual cutoff and persisted state before predicting a retry.
Check citations against the supplied source directory and trace shared cleanup.
For a serial daily guard, simulate the saved day after success and write failure.
