# 0012. Certification replays the old tests on the new code

Status: Active
Date: 2026-12-13
Supersedes: none
Applies to: skills/code-discipline/scripts/quality_replay.py, skills/code-discipline/scripts/quality_loop.py, skills/code-discipline/references/quality-loop.md
Source: commits 0360334, d5e1563, 473a16c; evals/joint-verification.md

## Context

A change can weaken a test and still pass. In the stress run, a change broke
the zero-sum case and relaxed an equality to a lower bound. The result was
three green tests and a whole-project pass. Counts and test names cannot
show that a test became weaker.

## Decision

1. When code and tests change together, a full run restores the base tests
   into a temporary copy of the current code and runs them. The base is HEAD
   for local changes and the first parent for a commit.
2. Replay runs apart from the normal suite. The suite supplies coverage and
   counts, and replay cannot raise them.
3. A failed or unmeasured replay blocks certification. A missing baseline, or
   a change outside recognized source and test paths, gives no replay
   evidence, so the agent reviews the diff by hand.
4. An intended behavior change still shows red. It needs an accepted contract
   and a reviewed test migration.

## Rejected Alternatives

- **Compare test counts and names only.** The runner still does this, but a
  count cannot show that a test became weaker.
- **Silence a red replay by weakening the old tests or the limits.** That
  turns the alarm off and leaves the fault.

## Consequences

- An intended change shows red until its tests are migrated. Commit 473a16c
  shipped with 7 of 1,181 old tests failing, each one pinning behavior the
  change replaced on purpose, and its message says so. Report a red replay;
  do not hide it.
- A new check that rejects old fixtures needs a fixture migration that keeps
  the assertions (commit 52611c9).
- The copy isolates files. It cannot isolate external services, absolute
  paths in test code or writes outside the temporary directory.
- The copy holds every file Git lists, even under vendor/ or build/. It
  shares the project's Git history, so tests that call git see the same
  commits. Files Git ignores are not copied.
