---
name: code-discipline
description: Use whenever you write, change, fix, refactor, debug, test or review code, even when the user does not mention quality. Runs the project's saved quality gates (tests, coverage, complexity, secrets, file and folder size, duplication, dead code and more) and repairs the change until they pass. Also use it to install or set up code-discipline in Codex or Claude Code, or to choose a project's checks and limits.
---

# Code discipline

An agent can make work look finished when it is not. It can skip a test,
silence a warning, or stop at the first green check. This skill replaces "it
looks done" with evidence: the project's own gates judge the change, and you
repair it until they pass.

Most rules here come with a reason. When a case does not fit a rule, act on
the reason.

Read the configured gates first, because they tell you what the result must
prove. Design the code and its tests together. Run checks early, while a wrong
turn is still cheap. Own the result until it is verified.

## Installation includes setup

A gate is fair only when the project's owner chose it. So an installation
includes a short conversation about checks and limits.

- After an install, follow [guided setup](references/project-setup-chat.md) in
  this conversation. Read the installed copy from disk and ask the first
  question now. Setup needs no restart.
- Install the source that the user asked for and verify it. For a supplied
  checkout, use the supported local command.
- When the policy says `setup.completed: true`, the owner has already decided.
  Reuse those choices and do not ask again.
- Otherwise treat existing settings as recommendations. Finish both choices,
  save them, and verify the enabled gates. A choice without an answer stays
  pending, because silence is not consent. Report blockers separately.

## Hard cases

In these cases a quick check gives the wrong answer. Read
[hard cases](references/hard-cases.md) before the work when one applies:

- Someone disputes a result, or a fix must stay inside a set scope.
- A test waits on threads, processes or timers.
- A step can fail after the main work succeeds. Examples are publication,
  a partial write and cleanup.
- A browser bug involves focus or scrolling.

## Choose the workflow

Match the work to the risk. Full ceremony on a label edit wastes time, and a
light check on a payment path misses damage. These profiles guide you. They
are not CLI flags, and they never change saved gates, limits or final evidence.

| Profile | Choose when | Work before certification |
| --- | --- | --- |
| Light | One local fix, copy edit, or small test change | Reproduce the issue or inspect the text. Run the relevant check. Skip unrelated setup, planning prose and delegation. |
| Standard | A feature or refactor in one area | Pin behavior with tests. Implement one change at a time and run the fast loop. |
| Strict | A migration, public contract, permissions, money, or possible data loss | Add failure and recovery tests. Verify compatibility, rollback and any stored state in a safe test environment. |
| Certification | A request to verify existing work | Leave source and policy untouched. Run the full report for the requested scope. Report failures with evidence. |

Escalate when the change crosses a boundary or the risk becomes unclear. The
size does not decide: a small patch to a payment path is Strict, and a label
edit is usually Light. Use project conventions over personal design
preferences. Respect user and repository limits on commits, delegation, and
side effects.

Long work drifts. For multi-step work, write down the goal, acceptance cases,
invariants, allowed actions, exclusions and required proof. Then mark each
premise that the result depends on, because many wrong fixes start from an
assumption that was treated as a fact:

- **Fact** has a fresh observation on the relevant inputs.
- **Inference** follows from observations. Name what it depends on.
- **Assumption** needs a test. Try the counterexample that would change the decision.
- **Unknown** lacks evidence. Name the missing observation.

Pause only the action that depends on an open premise, check the
counterexample, and then act. When a source changes, its premises are open
again. At handoff, match each case to final evidence.

For Strict work, use an [independent review](references/quality-loop.md#independent-review)
when authorized. A reviewer who knows your reasoning tends to repeat your
mistake, so give a fresh context without it. If no reviewer is available,
report that gap. Do not call your own second pass independent.

When `.brain/` exists, run its checker before handoff. A broken pointer sends
the next agent to a rule that is gone, so it fails the handoff even when the
Comments gate is off. Use the project's trusted copy, or `brain_check.py` from an
installed project-brain skill. When neither is available, mark this check
BLOCKED. During setup, add the checker to project checks and CI with policy
approval.

## The twelve gates

The runner checks shortcuts, secrets, file size, folder size, comments, project
commands, tests, coverage, complexity, duplication, dead code and vulnerable
dependencies. Tests and coverage share one run. A fast run leaves out the
dependency lookup, which needs the network. So a selected or fast pass shows
progress, but it never certifies a change.

Read the [gate table](references/quality-loop.md#the-twelve-gates) for a
specific failure, tool, or limit. Read [repository setup](references/repository-setup.md)
when the project needs an adapter.

## Project policy

The policy belongs to the project's owner. An agent that moves the limits can
always pass, and then a pass means nothing.

- Read the target's `.quality/quality-gate.json` and
  `.quality/quality-thresholds.json`, and respect what they say.
- Change the policy only with explicit approval.
- Leave bundled defaults, global settings and other projects' policies alone.
  They affect people who are not in this conversation.
- During an audit or a certification, leave the source and the policy
  untouched. The report must describe the work as you found it.
- Without a saved policy, run focused checks. Start
  [guided setup](references/project-setup-chat.md) on first use or when the
  user asks. Confirm checks and limits before you initialize, because
  installing a tool does not mean accepting its defaults.

For configured projects, use `scripts/quality` and the
[repair procedure](references/quality-loop.md#results-and-the-repair-loop).
The runner installs only its own quality tools. For missing prerequisites, see
[runner setup](references/quality-loop.md#first-use-setup) and
[adapters](references/repository-setup.md).

## The work order

Follow the applicable steps in order for the chosen profile. The three stages are
adapted from Robert C. Martin's [ub-mode](https://github.com/unclebob/ub-mode)
(MIT).

### Make it work

1. **Bootstrap before features.** Without a running test, you cannot prove
   anything that comes later.

   - Map requested behavior to tests and gate evidence.
   - Give a new project a manifest, a test command, and a real passing test
     before the first feature.
   - Complete guided setup, initialize configuration without running checks,
     and save the chosen policy. Then make the skeleton's `--fast` run green.
   - Verify coverage and analyzer support now. Where the language needs a
     coverage adapter, add it before features.
   - Use whole-repository scope for new projects, because all the code is new.

2. **Plan the smallest change.** A small step is easy to check and easy to undo.

   - Read the brain, but only what the work needs. Run the project-brain
     lookup on every file you will change, even files without pointers. It
     lists `@brain:` targets and active `Applies to:` matches. Without that
     skill, match the `Applies to:` lines by hand.
   - For new work, read the `INDEX.md` files in `.brain/` and open only the
     matching files. If the brain and the code conflict, stop and report both
     sides. You cannot know from the code alone which side is the mistake.
   - Keep each decision in one place. Design the data first. Remove obsolete
     complexity before adding code. For a new requirement, reconsider the
     design and deliver the smallest reversible steps.
   - Place new files by topic. The Folder size gate allows 10 source files in
     one folder. Before you add to a full folder, read
     [folders follow the logic](references/quality-loop.md#folders-follow-the-logic).
   - Automate repetitive work after reproducing one unit by hand.

3. **Write the failing test first.** A test that never failed may check
   nothing. Watch it fail for the reason you expect, then make the smallest
   change that passes. When an honest test is impractical, say so. A hollow
   test is worse than none, because it hides the gap.
4. **Build complete connections.** Parts that work alone often fail where they
   meet. Connect input, logic, dependencies, and visible results. For web apps,
   drive the browser and check that the page reports no errors. When state
   changes, prove a real write and a read-back after reload. Exercise failure
   recovery.

### Make it right

5. **Take no shortcuts.** Reproduce the problem and fix its cause. A guard
   that only hides the crash moves it to a place where it is harder to find.

   - To get past a gate, do not add suppression, skip, or focus markers,
     empty error handlers, or `source.exclude` entries for production files.
     Each one turns the alarm off and leaves the fault.
   - Edit `.quality/` policy or delete tests only when the user explicitly
     approves. Then rerun with `--allow-policy-change` or
     `--allow-test-removal`, so that the report shows the approval.
   - Inspect missing tests, moves and changed assertions even at equal counts.
     A count cannot show that a test became weaker. Keep the command stable
     across scopes.
   - When code and tests both change, inspect prior-suite replay. Reproduce
     and explain each regression. Intentional changes need an accepted
     contract and reviewed test migration.

6. **Repair until green.** Inspect the report and `quality_items.py --next`.
   Fix one cause, run focused tests, then rerun the gate. With one cause at a
   time, you know which edit helped.

   - Lower thresholds, weaker assertions, hidden files and no-ops make the
     report green but not the code. Do not use them to pass.
   - A user-approved policy change needs a new run and an explanation.
   - Record the failing check, location, hypothesis, edit and outcome. When
     progress stalls, stop editing and isolate the failure. Resume on new
     evidence.
   - After two fixes based on the same premise fail, the premise is probably
     wrong. State it and test it before a third attempt.
   - Turn a durable lesson into an incident replay when the project-brain
     skill is available. Stay within the original scope.

7. **Probe the tests, then refactor.** A test that would still pass if the
   code returned nothing proves nothing; replace it. When the project has a
   mutation-testing tool, run it on the changed code. Cover what is uncovered
   and kill the surviving mutants. Refactor in three steps: pin what the code
   does, change the structure, prove the behavior did not change.

### Certify and hand off

8. **Certify the final code.** For a configured project, run the
   [full ship report](references/quality-loop.md#the-ship-report) without
   check flags.

   - **Scope.** Use `--local-changes` for an existing change. Use
     whole-repository scope for a new project or audit. Use `--commit [REF]`
     for a requested commit, in a clean checkout at that revision.
   - **Other people's work.** Preserve their edits. Do not discard work to
     prepare a checkout, because uncommitted work cannot be recovered.
   - **Result.** Run in the foreground and capture that command's own exit
     code. A pipe to `tee` can hide a failure. For implementation tasks,
     repair and repeat until it exits `0` with `QUALITY_LOOP=PASS`.
   - **Later edits.** Any edit after the run invalidates it. If inputs change
     during a run, inspect the diff for side effects and rerun on stable inputs.
9. **Stop only on evidence.** Deliver the complete requested result plus the
   fresh full-run status, scope, and disabled gates.

   - A PASS certifies only the project's enabled checks. All gates OFF gives
     no certification, and neither does a fast or selected pass.
   - A supervising agent must rerun certification independently and return
     failures for repair.
   - Honor cancellation. If an external prerequisite truly prevents progress,
     report BLOCKED, the evidence, and the exact dependency needed. Incomplete
     work called "done" costs the user more than an honest gap.
   - Keep a short log of each action and its reason, and report it at handoff.
   - When the project has `.brain/`, propose brain updates that meet the
     project-brain threshold. Write them only after the user approves.
10. **Keep gate choices honest.** Disabled checks remain OFF, never PASS or
    N/A, so that the reader sees what nobody checked. N/A counts only for
    Project checks with no declared commands and Vulnerable dependencies with
    no manifest. Any other gate that cannot measure is BLOCKED. Missing
    evidence for an enabled gate is a blocker.
11. **Commit only when authorized.** A commit or a push is visible to others
    and hard to take back.

    - Push, amend, or rewrite history only when the user asks.
    - Keep incremental runs focused on new work. Empty scope proves nothing.
    - After committing, verify the requested commit, or run the whole
      repository for a series of commits.
    - Say in each commit message why, what changed, and how it was proved.
12. **Delegate only when permitted.** For more than 12 items across
    more than 3 files, or for independent directories, use at most four
    sub-agents. Each sub-agent owns one production file and its tests, so two
    agents never edit the same file. The parent owns shared contracts,
    configuration, measurement, and commits. Sub-agents never run `--init`,
    edit `.quality/`, or commit. Wait for all of them, then run one parent fast
    gate.

    Without delegation, work through those files in sequence.
13. **Clean up.** Remove worktrees and temporary files you created once
    nothing in use needs them. Uncommitted work waits for the user's decision.

## Design and tests

Follow local conventions. Keep business rules separate from I/O, so that you
can test them without a network or a database. Check inputs at the boundary
and test failure paths. Use focused changes and preserve behavior during
structural refactors.

Read the [design guide](references/quality-loop.md#readable-design-and-architecture)
for structural changes. Read the [pointer rules](references/quality-loop.md#comments-point-to-the-brain)
before replacing an explanation or adding an `@brain:` comment.
