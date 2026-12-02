---
name: code-discipline
description: Install and set up code-discipline for a project in Codex and Claude Code, including local checkout installs and a short conversation about checks and limits. Apply the saved policy during coding, review, refactoring, debugging, and tests.
---

# Code discipline

## Installation includes setup

A request to install code-discipline for a project includes first-time setup
in the same conversation. Read [guided project setup](references/project-setup-chat.md)
before installing. Install and verify the requested copy, then start the first
setup question directly; do not end with an installation summary or ask whether
to do setup next. A restart for future skill discovery does not prevent the
current agent from reading the installed instructions and continuing now.

Use the supported local command when a checkout is provided; do not download
GitHub instead or improvise with installer internals. Complete the two user
choices, save the policy, and verify the enabled checks before handoff. If the
project has settings but no `setup.completed: true`, preserve those settings as
the starting recommendation and finish the conversation. If that marker is
already true, reuse the completed policy. Pending user choices remain pending;
installation alone is not "ready". Report real verification blockers separately
and continue the setup choices when they do not depend on the blocker.

## Engineering discipline

Treat the configured gates as acceptance criteria before writing code. Design
the implementation and tests together to pass on the first run. Measure early;
first-pass green is a design target, never a reason to delay checks. Own the
complete result until every required gate passes. Prefer code a competent
stranger understands quickly.

## The ten gates

The gates run when you finish a piece of work and judge your change. With
`--local-changes` or `--commit`, only the lines and functions you added or
touched count; whole-repository scope judges everything. They need no project
setup for common languages: they use the commands the repository already
declares, plus pinned tools the skill installs into its own cache (lizard,
Pygments, coverage.py, c8, cargo-llvm-cov, JaCoCo). They never install project
dependencies. They run in this order:

1. **No shortcuts** (`--shortcuts`). New suppression, ignore, skip, or focus
   markers on added lines of any file (`# type: ignore`, `eslint-disable`,
   `pragma: no cover`, `it.skip`, `.only`, `#[ignore]`, and similar); new
   silent error handlers in production code; production files hidden by
   `source.exclude`; and edits to `.quality/` policy files. These are the
   quickest ways to turn a red report green without fixing anything. Policy
   edits pass only with `--allow-policy-change` after the user approves.
   Changed lint, type, or test configuration is listed for review, not failed.
   Needs no tools; it matches text, so it cannot judge whether a marker is
   justified.
2. **Secrets** (`--secrets`). Private keys and well-known token formats (AWS,
   GitHub, GitLab, Slack, Stripe, Anthropic, OpenAI, Google, npm, PyPI, and
   others) in every text file of the change, including `.env`, config, tests,
   and docs. A touched file with an old secret still fails. Needs no tools;
   it finds known formats only, not arbitrary passwords.
3. **File size** (`--loc`). A changed production file that crosses the line
   limit, or that was already over and grew. Stops one file from absorbing
   every new feature. Needs no tools.
4. **Project checks** (`--checks`). The repository's own lint, type, format,
   and build commands: `package.json` scripts, configured ruff and mypy,
   `go vet` and `gofmt`, `cargo check` and `cargo fmt`, `dotnet build`,
   `swift build`, or Makefile targets. Each must exit 0. A command that fixes
   files or cannot fail (`--fix`, `--write`, `|| true`) is rejected. Uses only
   what the repository declares; with nothing declared the gate is N/A.
5. **Tests** (`--tests`). Runs the test suite once and reads the runner's
   summary. Fails on failed, skipped, or filtered-out tests, on zero executed
   tests, and when the test count drops below the last full run. Removing
   tests needs user approval and `--allow-test-removal`. Uses the repository's
   own test command; output with no recognizable summary is BLOCKED.
6. **Coverage** (`--coverage`). Line and branch coverage of the changed
   executable lines, measured from that same test run. A changed file the
   tests never load counts as uncovered. Proves new code is exercised, not
   merely compiled. The skill wraps the test command for Python, JavaScript
   and TypeScript, Go, Rust, JVM, Ruby, Swift, and C/C++ (CMake or Meson,
   built with `--coverage` and read with gcov); .NET needs the
   `coverlet.collector` package in its test projects and PHP needs pcov or
   Xdebug. Until coverage can be measured the gate reports BLOCKED, never
   PASS.
7. **Complexity** (`--complexity`). Cyclomatic complexity, cognitive
   complexity, nesting depth, and CRAP of each touched function, so new logic
   stays readable and tested in proportion to its branching. Uses lizard;
   `lizard forgive` comments cannot hide a function. CRAP needs coverage data.
8. **Duplication** (`--duplication`). Copied code that touches your change,
   compared against every production file, including copies with renamed
   variables or inserted comments. Uses Pygments tokens; import blocks are
   ignored.
9. **Dead code** (`--dead-code`). Functions you added that nothing calls, and
   functions whose callers you removed. Uses lizard's function list and a
   name search across production files (a call from a test does not count); exported, decorated, and method names
   are reported for review rather than failed, because they may be called
   from outside or registered dynamically.
10. **Vulnerable dependencies** (`--vulnerabilities`). Known advisories (OSV)
    for packages your change adds or upgrades in a lockfile (every locked
    package in whole-repository scope). A manifest with
    dependencies but no lockfile fails. Needs network access; offline it is
    BLOCKED. `--fast` defers only this gate. N/A when the repository has no
    dependency manifest.

Read the [quality loop reference](references/quality-loop.md) for the exact
rules and [repository setup](references/repository-setup.md) for adapters.

## Repository quality loop

Quality settings belong only to the target project. Read its existing
`.quality/quality-gate.json` and `.quality/quality-thresholds.json` before coding.
Reuse saved choices without asking again. Never change the skill's bundled
defaults, global settings, or another project's policy to configure this project.
For first-time setup, read [guided project setup](references/project-setup-chat.md)
and offer a simple user flow: recommended checks or customization, then suggested
limits or adjustments. Explain the recommendations briefly; show individual
gate keys and detailed metrics only when requested. Discuss choices in chat
before initializing or running the baseline. Installation or invocation of the skill does not accept strict
defaults. Existing projects without a gate use focused checks unless the user
asks to set up project gates. Existing configuration is already a project policy;
offer the guided setup when the user asks to review it.

Once configured, know the commands, scope, coverage, and complexity requirements.
Use `scripts/quality` and the
[repair procedure](references/quality-loop.md#results-and-the-repair-loop).
Read additional reference sections when configuring or diagnosing their checks.
The runner may install quality tools, never project dependencies. Missing
prerequisites remain explicit blockers; do not treat missing evidence as a pass.

1. **Bootstrap before features.** Map requested behavior to tests and gate
   evidence. New projects need a manifest, a test command, and a real passing
   test before the first feature. Complete guided setup, initialize
   configuration without running checks, save the chosen policy, then make
   the skeleton's `--fast` run green. Verify coverage and analyzer support
   now; add a coverage adapter where the language needs one before adding
   features. Use whole-repository scope for new projects.
2. **Take no shortcuts.** Never add suppression, skip, or focus markers, empty
   error handlers, or `source.exclude` entries for production files to get
   past a gate. Fix the cause instead. Edit `.quality/` policy or delete tests
   only when the user explicitly approves, then rerun with
   `--allow-policy-change` or `--allow-test-removal`.
3. **Build complete connections.** Connect input, logic, dependencies, and visible
   results. For web apps, drive the browser and check that the page reports no
   errors. Prove a real write and read-back after reload when state changes.
   Exercise failure recovery.
4. **Repair until green.** Read the terminal report and `quality_items.py --next`.
   Fix the cause, run focused tests, then rerun the gate. Failures, missing
   coverage, broken adapters, and unfinished features are work to complete,
   never a successful stopping point. Do not hand back a repair list while you
   can act. No fixed retry count. Never lower thresholds or disable enabled
   gates merely to obtain green. The user can revise project policy explicitly;
   explain the changed evidence, save the choice, and rerun. Never weaken
   assertions, hide production files, or substitute no-ops.
5. **Certify the final code.** Once fast checks pass, run the
   [full ship report](references/quality-loop.md#the-ship-report) without check
   flags. Use `--local-changes` for an existing change, whole-repository scope
   for a new project or audit, or `--commit [REF]` for a requested commit.
   Repair and repeat until it exits `0` with `QUALITY_LOOP=PASS`.
   Run in the foreground and capture that command's actual exit code; a pipe
   to `tee` can hide failure. Any subsequent edit invalidates the handoff check.
6. **Stop only on evidence.** Deliver the complete requested result plus the
   fresh full-run status, scope, and disabled gates. A PASS certifies only the
   project's enabled checks. All gates OFF provides no certification.
   Fast/selected passes do not certify.
   A supervising agent must independently rerun certification and return
   failures for repair. Honor cancellation; if an external prerequisite truly
   prevents progress, report BLOCKED, evidence, and the exact dependency needed.
   Do not describe incomplete work as done.
7. **Keep gate choices honest.** Disabled checks remain OFF, never PASS or N/A.
   N/A counts only for Project checks with no declared commands and Vulnerable
   dependencies with no manifest. Any other gate that cannot measure is
   BLOCKED. Missing evidence for an enabled gate is a blocker.
8. **Commit green features, not micro-edits.** Keep incremental runs focused on
   new work. Empty scope proves nothing. Each commit message says why, what
   changed, and how it was proved. Never push, amend, or rewrite history
   unless the user asks.
9. **Fan out by ownership; measure once.** For more than 12 items across more
   than 3 files, or independent directories, use at most four sub-agents, each
   owning one production file and its tests. The parent owns shared contracts,
   configuration, measurement, and commits. Sub-agents never run `--init`, edit
   `.quality/`, or commit. Wait for all, then run one parent fast gate.

For first use, follow [guided setup](references/project-setup-chat.md): explain
the recommended checks and limits in two short choices. Walk through individual
settings only when the user chooses customization. Then initialize
and apply them in the target project's `.quality/` files before running checks.
See [runner setup](references/quality-loop.md#first-use-setup) and
[repository setup](references/repository-setup.md) for installation and adapters.
Audit or certification alone is read-only.

## Work in three passes

These practices are adapted from Robert C. Martin's
[ub-mode](https://github.com/unclebob/ub-mode) (MIT). Follow the passes in
order for every change. Where a practice and the quality loop above disagree,
the quality loop decides.

**1. Make it work.**

- Decide once. One decision lives in one place. Ship the smallest edit that
  solves the problem.
- Shape the data before the logic. Do first the step that helps every later
  step.
- Write the failing test before the code. Watch it fail for the reason you
  expect, then make the smallest change that passes. When an honest test is
  impractical, say so; never write a hollow one.
- Remove before you add. Take out the complexity the change makes
  unnecessary before adding code.
- Redesign for a new requirement; do not bolt it onto the old design. Ask
  what you would have built if the requirement had been there from the start,
  then deliver that design in small pieces.
- Aim at an end state you can check. A break in the middle is acceptable only
  when you planned it and can undo it.
- Build the tool when the work is not obvious at a glance. Do one unit by
  hand, then make the tool reproduce that unit.
- Question the premise after two failures. When two fixes built on the same
  assumption fail the same gate, write that assumption in one sentence and
  test it. Do not start a third fix until you have.

**2. Make it right.**

- Reproduce the problem and fix its cause. A guard that only hides the crash
  is not a fix.
- Finish one small unit and check it before starting the next.
- Measure with the gates: Complexity for CRAP, Duplication for copies,
  Coverage and Dead code for unexercised and unused code. Lower a function's
  CRAP by splitting it, testing it, or both.
- Probe the tests. A test that would still pass if the code returned nothing
  proves nothing; replace it. When the project has a mutation-testing tool,
  run it on the changed code, cover what is uncovered, and kill the surviving
  mutants.
- Refactor in three steps: pin what the code does, change the structure,
  prove the behavior did not change.

**3. Keep the work tidy.**

- Keep a short log of each action and its reason. Report it at handoff.
- Keep the main thread small. Send bulk reading and searching to a sub-agent
  and keep its summary.
- Remove worktrees and temporary files you created once nothing in use needs
  them. Uncommitted work waits for the user's decision.

## Readable design and architecture

- Use honest names and established idioms. Functions do one thing at one
  abstraction level; prefer guard clauses and a flat happy path. Prefer few
  arguments, group related values, and name operations instead of using
  boolean modes.
- Model the domain so that illegal states cannot be written. Keep a glossary
  of domain terms and use those terms in names. Leave code that is already
  clear and local.
- Check and parse outside data once, where it enters; trust it inside. Keep
  business rules in pure functions.
- Separate commands from queries. Make I/O, mutation, and complex conditions
  explicit. Make operations idempotent: a second run, or a rerun after a
  crash halfway through, ends in the same state.
- Keep shared mutable state rare, owned, guarded, and isolated. Give each
  part its own state when the parts need not share. When they must share,
  allow one writer and enforce that in the structure.
- Share abstractions only for genuinely shared domain rules; the third
  occurrence is the default signal. Avoid coupling unrelated ideas.
- Give each module one reason to change. Point dependencies toward stable
  policy; keep frameworks, storage, networks, and external code behind small,
  tested interfaces. Avoid object chains; add layers for a second caller or
  implementation.

## Comments point to decisions

Do not explain code with comment blocks. Write the reason in a decision record
(ADR) and leave one comment line that gives its path. Code that honest names
already make clear gets no comment.

Before:

```js
// Retry three times because the billing API drops about 1% of calls.
// Wait longer after each attempt so a slow provider can recover.
// Never retry a 4xx response: the request itself is wrong.
const receipt = await retry(charge, RETRY_POLICY);
```

After:

```js
// Why: docs/adr/0007-billing-retry-policy.md
const receipt = await retry(charge, RETRY_POLICY);
```

- Write at most one comment line per place. Use `Why: <path>` for a decision
  record, or `Example: <path>` for a runnable example or a test that shows
  the usage. Give the path from the repository root.
- The path must exist. Create or update the record in the same change.
- Use the project's decision-record folder. When the project has none, create
  `docs/adr/` and name each file `NNNN-short-title.md`. Keep a record short:
  the context, the decision, and what was rejected and why.
- One decision, one record. Point every place that depends on the decision
  to the same record. When the decision changes, update the record; do not
  add comments.
- Write a record only for a choice a competent reader could not infer: a
  trade-off, a workaround, or a constraint from outside the code. Never
  write one to restate what the code does.
- Apply the rule to lines you add or touch. Leave comments in untouched code.
  When you edit code under an old comment block, move its reasons into a
  record and replace the block with the one-line pointer.
- Text that a tool or the language requires is outside this rule: a shebang,
  a licence header, a directive, or API documentation such as a docstring.
  Keep API documentation to what the caller needs.

## Explicit failures

- Separate recovery from the happy path. Catch only what can be handled,
  preserve causes, and never silently swallow errors without a documented
  reason. Represent absence explicitly; documented not-found results are valid.
- Define and test partial failure for every new I/O path. Secondary features
  degrade without breaking the primary workflow; background failures are visible.
- Surface disconnection; reconnect or explain that recovery is unavailable.
  Queue offline edits or visibly refuse them; never silently lose data.
- Name any deferral and its reason. Never defer error handling for money,
  authorization, data integrity, or the riskiest tests.

## Tests and safe change

- Observe the regression test fail before fixing a bug. Match the reported
  symptom, magnitude, and realistic inputs; a nearby defect is not proof of cause.
- Test public behavior and the boundary beyond the fix. Call the code the
  way its user does and check the result that user would see. Use
  production-like values and fast, independent, deterministic tests wired
  into CI.
- Refactor structure only: preserve signatures, defaults, argument flow,
  statement order, and failure behavior. Ship behavior changes separately.
- Deliver the smallest complete fix. In reviews, report defects, then design,
  then style; state clearly when the code is sound.
