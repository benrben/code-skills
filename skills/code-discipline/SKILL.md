---
name: code-discipline
description: Install and set up code-discipline for a project in Codex and Claude Code, including local checkout installs and a short conversation about checks and limits. Apply the saved policy during coding, review, refactoring, debugging, and tests.
---

# Code discipline

## Installation includes setup

On installation, follow [guided setup](references/project-setup-chat.md)
in this conversation. Install and verify the requested source. Use the
supported local command for a supplied checkout. Read the installed copy
now and start the first question. No restart is needed for setup.

Reuse policy marked `setup.completed: true`. Otherwise keep existing
settings as recommendations. Finish both choices, save them, and verify
enabled gates. Report blockers separately. Pending choices stay pending.

## Engineering discipline

Read the configured gates first. Design implementation and tests together.
Run checks early. Own the result through verification.

## Hard cases

Read [hard cases](references/hard-cases.md) before the work when one applies:

- Someone disputes a result, or a fix must stay inside a set scope.
- A test waits on threads, processes or timers.
- A step can fail after the main work succeeds. Examples are publication,
  a partial write and cleanup.
- A browser bug involves focus or scrolling.

## Choose the workflow

Match the work to the risk. These profiles guide the agent. They are not
CLI flags and never change saved gates, thresholds, or final evidence.

| Profile | Choose when | Work before certification |
| --- | --- | --- |
| Light | One local fix, copy edit, or small test change | Reproduce the issue or inspect the text. Run the relevant check. Skip unrelated setup, planning prose and delegation. |
| Standard | A feature or refactor in one area | Pin behavior with tests. Implement one change at a time and run the fast loop. |
| Strict | A migration, public contract, permissions, money, or possible data loss | Add failure and recovery tests. Verify compatibility, rollback and any stored state in a safe test environment. |
| Certification | A request to verify existing work | Leave source and policy untouched. Run the full report for the requested scope. Report failures with evidence. |

Escalate when the change crosses a boundary or the risk becomes unclear.
A small patch to a payment path is Strict. A label edit is usually Light.
Use project conventions over personal design preferences. Respect user and
repository limits on commits, delegation, and side effects.

For multi-step work record the goal, acceptance cases, invariants, allowed
actions, exclusions and required proof. For each consequential premise,
mark one state before acting.

- **Fact** has a fresh observation on the relevant inputs.
- **Inference** follows from observations. Name the dependency.
- **Assumption** needs a test. Try the counterexample that would change the decision.
- **Unknown** lacks evidence. Identify the missing observation.

Pause only the action that depends on an unresolved premise. Check the
counterexample before taking that action. Invalidate the classification
when its source changes. Match each case to final evidence at handoff.

For Strict work, use the [independent review](references/quality-loop.md#independent-review)
procedure when authorized. A reviewer needs fresh context without the
author's reasoning. If unavailable, report that gap. Never label your
own second pass independent.

When `.brain/` exists, run the project's trusted brain checker before handoff.
Use the installed project-brain checker if needed. If unavailable, mark this
check BLOCKED. A broken pointer fails the handoff even when Comments is off.
During setup include the checker in project checks and CI with policy approval.

For a release claim that uses all four skills, run the
[joint verification](references/quality-loop.md#joint-verification) on
the final checkout. Use `scripts/verify_handoff.py` with the approved goal,
independent facts and proposed release record. A blocked result prevents
the release claim. Keep ordinary single-skill tasks independent.

## The eleven gates

The runner checks shortcuts, secrets, file size, comments, project commands,
tests, coverage, complexity, duplication, dead code and vulnerable dependencies.
Tests and coverage share one run. Fast runs defer the dependency lookup.
A selected or fast pass never certifies a change.

Read the [gate table](references/quality-loop.md#the-eleven-gates) for a
specific failure, tool, or limit. Read [repository setup](references/repository-setup.md)
when the project needs an adapter.

## Project policy

Read the target's `.quality/quality-gate.json` and `.quality/quality-thresholds.json`.
Respect existing settings. Only explicit approval permits a policy change.
Never change bundled defaults, global settings or another project's policy.
Audit and certification leave the source and policy untouched.

Without a gate, run focused checks unless setup was requested. For first
use follow [guided setup](references/project-setup-chat.md). Confirm checks
and limits before initialization. Installation never implies accepting defaults.

For configured projects use `scripts/quality` and the
[repair procedure](references/quality-loop.md#results-and-the-repair-loop).
The runner may install quality tools only. See [runner setup](references/quality-loop.md#first-use-setup)
and [adapters](references/repository-setup.md) for missing prerequisites.

## The work order

Follow the applicable steps in order for the chosen profile. The three stages are
adapted from Robert C. Martin's [ub-mode](https://github.com/unclebob/ub-mode)
(MIT).

### Make it work

1. **Bootstrap before features.** Map requested behavior to tests and gate
   evidence. A new project needs a manifest, a test command, and a real
   passing test before the first feature. Complete guided setup, initialize
   configuration without running checks, and save the chosen policy. Then
   make the skeleton's `--fast` run green. Verify coverage and analyzer
   support now; where the language needs a coverage adapter, add it before
   features. Use whole-repository scope for new projects.
2. **Plan the smallest change.**

   - Read the brain, but only what the work needs. Read the target of every
     `@brain:` pointer in code you will change. Also match active `Applies to:`
     paths with the project-brain lookup, even in files without pointers. For new work, read the
     `INDEX.md` files in `.brain/` and open only the matching files. If the
     brain and the code conflict, stop and report both sides.
   - Keep each decision in one place. Design the data first. Remove obsolete
     complexity before adding code. For a new requirement, reconsider the
     design and deliver the smallest reversible steps.
   - Automate repetitive work after reproducing one unit by hand.

3. **Write the failing test first.** Watch it fail for the reason you expect.
   Then make the smallest change that passes. When an honest test is
   impractical, say so; never write a hollow one.
4. **Build complete connections.** Connect input, logic, dependencies, and
   visible results. For web apps, drive the browser and check that the page
   reports no errors. When state changes, prove a real write and a read-back
   after reload. Exercise failure recovery.

### Make it right

5. **Take no shortcuts.** Reproduce the problem and fix its cause. A guard
   that only hides the crash is not a fix. Never add suppression, skip, or
   focus markers, empty error handlers, or `source.exclude` entries for
   production files to get past a gate. Edit `.quality/` policy or delete
   tests only when the user explicitly approves. Then rerun with
   `--allow-policy-change` or `--allow-test-removal`.

   Inspect missing tests, moves and changed assertions even at equal counts.
   Keep the command stable across scopes. When code and tests both change,
   inspect prior-suite replay. Reproduce and explain each regression.
   Intentional changes need an accepted contract and reviewed test migration.

6. **Repair until green.** Inspect the report and `quality_items.py --next`.
   Fix one cause, run focused tests, then rerun the gate. Never lower
   thresholds, weaken assertions, hide files or use no-ops to pass.
   A user-approved policy change needs a new run and an explanation.

   Record the failing check, location, hypothesis, edit and outcome. When
   progress stalls, stop editing and isolate the failure. Resume on new
   evidence. After two fixes based on the same premise fail, state and
   test it before a third attempt. Use the incident replay in project-brain
   for a durable lesson. Stay within the original scope.

7. **Probe the tests, then refactor.** A test that would still pass if the
   code returned nothing proves nothing; replace it. When the project has a
   mutation-testing tool, run it on the changed code. Cover what is uncovered
   and kill the surviving mutants. Refactor in three steps: pin what the code
   does, change the structure, prove the behavior did not change.

### Certify and hand off

8. **Certify the final code.** For a configured project, run the
   [full ship report](references/quality-loop.md#the-ship-report) without
   check flags. Use `--local-changes` for an existing change,
   whole-repository scope for a new project or audit, or `--commit [REF]` for
   a requested commit. Verify the requested commit in a clean checkout at
   that revision. Never discard someone else's work to prepare it.

   For implementation tasks, repair and repeat until
   the runner exits `0` with `QUALITY_LOOP=PASS`. Run in the foreground.
   Capture that command's
   actual exit code; a pipe to `tee` can hide failure. Any later edit
   invalidates the handoff check. If inputs change during a run, inspect the
   diff for side effects and rerun on stable inputs. Preserve other people's edits.
9. **Stop only on evidence.** Deliver the complete requested result plus the
   fresh full-run status, scope, and disabled gates. A PASS certifies only the
   project's enabled checks. All gates OFF gives no certification. Fast and
   selected passes do not certify. A supervising agent must rerun
   certification independently and return failures for repair.

   Honor cancellation. If an external prerequisite truly prevents progress,
   report BLOCKED, the evidence, and the exact dependency needed. Do not
   describe incomplete work as done. Keep a short log of each action and its
   reason, and report it at handoff. When the project has `.brain/`,
   propose brain updates that meet the project-brain threshold. Write them
   only after the user approves.
10. **Keep gate choices honest.** Disabled checks remain OFF, never PASS or
    N/A. N/A counts only for Project checks with no declared commands and
    Vulnerable dependencies with no manifest. Any other gate that cannot
    measure is BLOCKED. Missing evidence for an enabled gate is a blocker.
11. **Commit only when authorized.** Keep incremental runs focused
    on new work. Empty scope proves nothing. After committing, verify the
    requested commit or run the whole repository for a series of commits.
    Each commit message says why, what changed, and how it was proved.
    Never push, amend, or rewrite history unless the user asks.
12. **Delegate only when permitted.** For more than 12 items across
    more than 3 files, or for independent directories, use at most four
    sub-agents. Each sub-agent owns one production file and its tests. The
    parent owns shared contracts, configuration, measurement, and commits.
    Sub-agents never run `--init`, edit `.quality/`, or commit. Wait for all of
    them, then run one parent fast gate.

    Without delegation, work through those files in sequence.
13. **Clean up.** Remove worktrees and temporary files you created once
    nothing in use needs them. Uncommitted work waits for the user's decision.

## Design and tests

Follow local conventions. Keep business rules separate from I/O. Check
inputs at the boundary and test failure paths. Use focused changes and
preserve behavior during structural refactors.

Read the [design guide](references/quality-loop.md#readable-design-and-architecture)
for structural changes. Read the [pointer rules](references/quality-loop.md#comments-point-to-the-brain)
before replacing an explanation or adding an `@brain:` comment.
