# 0014. Building, testing and proof live in one skill, prove-it

Status: Active
Date: 2026-12-19
Supersedes: none
Applies to: skills/prove-it/
Source: Ben, chat of 2026-12-19 ("develop and testing and proof can be one skill"; "plan -> test -> build until its pass -> proof")

## Context

Two talks on agent-built software (Lauren Tan of SpaceX AI, and a summary by
Nate Herk) found that most agent effort now goes into proving work, not
writing it. The skills had strong gates but no shared way to check a feature
as a user, weak guidance on writing tests, and no mutation check after
decision 0003 removed the old mutation and smoke gates.

## Decision

1. A new skill, prove-it, holds the work order plan, test, build until
   every check passes, proof. A problem the proof finds goes back to the
   test step.
2. `break_it.py` breaks the changed lines on purpose and reports breaks no
   test caught. It works on a temporary copy by default.
3. `proof_server.py` serves a local workspace with three views: ui, api and
   full. Proof records live in `.proof/<feature>/` in the target project.
4. The skill stands alone (decision 0011). It names code-discipline only as
   one example of "the project's full checks".
5. code-discipline keeps its thirteen-step work order (decision 0004) for
   now. Moving its build steps into prove-it needs a decision that
   supersedes 0004.

## Rejected Alternatives

- **Three skills: develop, testing and proof.** Each would need the others,
  which breaks decision 0011.
- **Put it all in code-discipline.** It is already the largest skill, and
  the installer would have to download the new files for every user.
- **Bring back the mutation and smoke gates.** Decision 0003 keeps the
  gates free of setup. A proof workspace needs per-project addresses and
  commands.
- **A static proof report only.** The user asked to try the feature and run
  the tests in the page, not only to read a report.

## Consequences

- The plugin ships five skills. The installer still installs
  code-discipline alone.
- The repository's ruff and mypy commands do not cover
  `skills/prove-it/scripts` until the policy adds them.

