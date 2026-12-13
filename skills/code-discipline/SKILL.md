---
name: code-discipline
description: Install and set up code-discipline for a project in Codex and Claude Code, including local checkout installs and a short conversation about checks and limits. Apply the saved policy during coding, review, refactoring, debugging, and tests.
---

# Code discipline

## Installation includes setup

A request to install code-discipline for a project includes first-time setup
in the same conversation. Do these steps in order:

1. Read [guided project setup](references/project-setup-chat.md) before you
   install.
2. Install the requested copy and verify it. When the user gives a checkout,
   use the supported local command. Do not download from GitHub instead, and
   do not improvise with installer internals.
3. Start the first setup question directly. Do not end with an installation
   summary. Do not ask whether to do setup next. A restart is only for future
   skill discovery, so read the installed instructions and continue now.
4. Complete the two user choices, save the policy, and verify the enabled
   checks before handoff.

Treat existing settings this way:

- Settings without `setup.completed: true`: keep them as the starting
  recommendation and finish the conversation.
- Settings with that marker: reuse the completed policy.

Pending user choices remain pending; installation alone is not "ready". Report
real verification blockers separately. Continue the setup choices that do not
depend on the blocker.

## Engineering discipline

Read the configured gates before you write code; they are the acceptance
criteria. Design the code and its tests together so that they pass on the
first run. Run the checks early. A first-run pass is a design target; it is
never a reason to delay checks. Own the complete result until every required
gate passes. Prefer code that a competent stranger understands quickly.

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

For multi-step work, carry one short task record through planning, execution
and handoff. Keep it internal unless the user asks. Record the goal, observable
acceptance cases, invariants, allowed actions, exclusions and required proof.
For each consequential assumption, choose a counterexample that would refute it.
Before handoff match each acceptance case to an observation on the final inputs.
Report missing evidence even when every enabled gate passes.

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

Quality settings belong only to the target project.

- Read its `.quality/quality-gate.json` and `.quality/quality-thresholds.json`
  before coding. Reuse saved choices; do not ask again.
- Never change the skill's bundled defaults, global settings, or another
  project's policy to configure this project.
- Installing or invoking the skill does not accept strict defaults.
- A project without a gate uses focused checks, unless the user asks to set
  up project gates.
- Existing configuration is already a project policy. Offer the guided setup
  when the user asks to review it.
- An audit or a certification run alone is read-only.

For first use, follow [guided setup](references/project-setup-chat.md). Offer
two short choices: recommended checks or customization, then suggested limits
or adjustments. Explain the recommendations briefly. Show individual gate keys
and detailed metrics only when the user asks or chooses customization. Discuss
the choices in chat before you initialize or run the baseline. Then initialize,
and save the choices in the target project's `.quality/` files before you run
checks.

Once the project is configured, know its commands, scope, coverage limits, and
complexity limits. Use `scripts/quality` and the
[repair procedure](references/quality-loop.md#results-and-the-repair-loop).
Read the other reference sections when you configure or diagnose their checks.
The runner may install quality tools, never project dependencies. A missing
prerequisite stays an explicit blocker; missing evidence is never a pass. See
[runner setup](references/quality-loop.md#first-use-setup) and
[repository setup](references/repository-setup.md) for installation and
adapters.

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
   - Decide once. One decision lives in one place. Ship the smallest edit
     that solves the problem.
   - Shape the data before the logic. Do first the step that helps every
     later step.
   - Remove before you add. Take out the complexity the change makes
     unnecessary before you add code.
   - Redesign for a new requirement; do not bolt it onto the old design. Ask
     what you would have built if the requirement had been there from the
     start. Then deliver that design in small pieces.
   - Aim at an end state you can check. A break in the middle is acceptable
     only when you planned it and can undo it.
   - Build the tool when the work is not obvious at a glance. Do one unit by
     hand, then make the tool reproduce that unit.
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

   Inspect missing test
   names, moves and changed assertions even when the total stays constant.
   Use the same test command across scopes to preserve the comparison.
   When code and tests change together, inspect the prior suite replay.
   Reproduce each failure and explain the changed behavior. An intentional
   change needs an accepted contract and a reviewed test migration.
6. **Repair until green.** Read the terminal report and
   `quality_items.py --next`. Fix the cause, run focused tests, then rerun the
   gate. Finish one small unit and check it before you start the next.

   Failures, missing coverage, broken adapters, and unfinished features are
   work to complete. They are never a successful stopping point. Do not hand
   back a repair list while you can act. There is no fixed retry count.

   Never lower thresholds or disable enabled gates merely to get green. The
   user can revise project policy explicitly; explain the changed evidence,
   save the choice, and rerun. Never weaken assertions, hide production files,
   or substitute no-ops.

   Track the failing check and location, hypothesis, attempted edit and result.
   If the same failure recurs without measurable improvement, a refuted
   hypothesis or new evidence, pause edits. Isolate a smaller reproducer.
   Resume on new evidence. Do not expand scope to escape a failing check.

   Question the premise after two failures. When two fixes built on the same
   assumption fail the same gate, write that assumption in one sentence and
   test it. Do not start a third fix until you have. When the test settles
   it, note the scar for a proposed `experience/` entry at handoff. Lower a
   function's CRAP by splitting it, testing it, or both.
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
