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

## The eleven gates

The gates run when you finish a piece of work, and they judge your change.
With `--local-changes` or `--commit`, only the lines and functions you added
or touched count. Whole-repository scope judges everything.

The gates need no project setup for common languages. They use the commands
the repository already declares, plus pinned tools the skill installs into its
own cache: lizard, Pygments, coverage.py, c8, cargo-llvm-cov, and JaCoCo. They
never install project dependencies. They run in this order:

1. **No shortcuts** (`--shortcuts`). The quickest ways to turn a red report
   green without a fix:

   - new suppression, ignore, skip, or focus markers on added lines of any
     file, such as `# type: ignore`, `eslint-disable`, `pragma: no cover`,
     `it.skip`, `.only`, and `#[ignore]`;
   - new silent error handlers in production code;
   - production files hidden by `source.exclude`;
   - edits to `.quality/` policy files.

   Policy edits pass only with `--allow-policy-change` after the user
   approves. Changed lint, type, or test configuration is listed for review,
   not failed. The gate needs no tools. It matches text, so it cannot judge
   whether a marker is justified.
2. **Secrets** (`--secrets`). Private keys and well-known token formats in
   every text file of the change, including `.env`, config, tests, and docs.
   The formats cover AWS, GitHub, GitLab, Slack, Stripe, Anthropic, OpenAI,
   Google, npm, PyPI, and others. A touched file with an old secret still
   fails. The gate needs no tools. It finds known formats only, not arbitrary
   passwords.
3. **File size** (`--loc`). A changed production file that crosses the line
   limit, or that was already over the limit and grew. This stops one file
   from absorbing every new feature. The gate needs no tools.
4. **Comments** (`--comments`). A comment block on added lines of production
   or test files: more consecutive full-line comments than the limit of 1.
   Also a pointer comment whose path does not exist: `@brain:` from
   `.brain/`, and `Why:` or `Example:` from the repository root. A shebang,
   a tool directive, a doc comment, and the header block at the top of a
   file are not judged. The gate needs no tools; it matches
   text. See [Comments point to the brain](#comments-point-to-the-brain).
5. **Project checks** (`--checks`). The repository's own lint, type, format,
   and build commands. The gate reads `package.json` scripts, configured ruff
   and mypy, `go vet` and `gofmt`, `cargo check` and `cargo fmt`,
   `dotnet build`, `swift build`, and Makefile targets. Each command must exit
   0. A command that fixes files or cannot fail (`--fix`, `--write`,
   `|| true`) is rejected. With nothing declared the gate is N/A.
6. **Tests** (`--tests`). The gate runs the test suite once and reads the
   runner's summary. It fails on failed, skipped, or filtered-out tests, on
   zero executed tests, and on a test count below the last full run.
   Removing tests needs user approval and
   `--allow-test-removal`. The gate uses the repository's own test command.
   Output with no recognizable summary is BLOCKED.
7. **Coverage** (`--coverage`). Line and branch coverage of the changed
   executable lines, measured from that same test run. A changed file the
   tests never load counts as uncovered. This proves that new code is
   exercised, not merely compiled.

   The skill wraps the test command for Python, JavaScript and TypeScript, Go,
   Rust, JVM, Ruby, Swift, and C/C++. C/C++ needs CMake or Meson; it is built
   with `--coverage` and read with gcov. .NET needs the `coverlet.collector`
   package in its test projects. PHP needs pcov or Xdebug. Until coverage can
   be measured the gate reports BLOCKED, never PASS.
8. **Complexity** (`--complexity`). Cyclomatic complexity, cognitive
   complexity, nesting depth, and CRAP of each touched function. New logic
   stays readable, and it is tested in proportion to its branching. The gate
   uses lizard; `lizard forgive` comments cannot hide a function. CRAP needs
   coverage data.
9. **Duplication** (`--duplication`). Copied code that touches your change,
   compared against every production file. Copies with renamed variables or
   inserted comments still match. The gate uses Pygments tokens; import blocks
   are ignored.
10. **Dead code** (`--dead-code`). Functions you added that nothing calls, and
    functions whose callers you removed. The gate uses lizard's function list
    and a name search across production files; a call from a test does not
    count. Exported, decorated, and method names are reported for review, not
    failed. They may be called from outside or registered dynamically.
11. **Vulnerable dependencies** (`--vulnerabilities`). Known advisories (OSV)
    for packages your change adds or upgrades in a lockfile. Whole-repository
    scope checks every locked package. A manifest with dependencies but no
    lockfile fails. The gate needs network access; offline it is BLOCKED.
    `--fast` defers only this gate, and the gate is N/A when the repository
    has no dependency manifest.

Read the [quality loop reference](references/quality-loop.md) for the exact
rules and [repository setup](references/repository-setup.md) for adapters.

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

Follow these thirteen steps in order for every change. The three stages are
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
     `@brain:` pointer in code you will change. For new work, read the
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

8. **Certify the final code.** Once fast checks pass, run the
   [full ship report](references/quality-loop.md#the-ship-report) without
   check flags. Use `--local-changes` for an existing change,
   whole-repository scope for a new project or audit, or `--commit [REF]` for
   a requested commit. Repair and repeat until it exits `0` with
   `QUALITY_LOOP=PASS`. Run in the foreground and capture that command's
   actual exit code; a pipe to `tee` can hide failure. Any later edit
   invalidates the handoff check.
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
11. **Commit green features, not micro-edits.** Keep incremental runs focused
    on new work. Empty scope proves nothing. Each commit message says why,
    what changed, and how it was proved. Never push, amend, or rewrite history
    unless the user asks.
12. **Fan out by ownership; measure once.** For more than 12 items across
    more than 3 files, or for independent directories, use at most four
    sub-agents. Each sub-agent owns one production file and its tests. The
    parent owns shared contracts, configuration, measurement, and commits.
    Sub-agents never run `--init`, edit `.quality/`, or commit. Wait for all of
    them, then run one parent fast gate.

    Keep the main thread small. Send bulk reading and searching to a
    sub-agent and keep its summary.
13. **Clean up.** Remove worktrees and temporary files you created once
    nothing in use needs them. Uncommitted work waits for the user's decision.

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
  policy. Keep frameworks, storage, networks, and external code behind small,
  tested interfaces. Avoid object chains; add layers for a second caller or
  implementation.

## Folders follow the logic

Group files by what they do, so that the folder tree shows the design.

- Give each folder one topic. Name it after the domain or the feature, such
  as `billing/` or `search/`. Do not name it after a kind of file, such as
  `utils/`, `helpers/`, `managers/`, or `misc/`.
- Put files that change together in the same folder. Keep a feature's code
  and its close helpers together.
- Split a folder when it grows. More than about 10 source files in one folder
  is the signal. Make sub-folders by sub-topic, along a real boundary in the
  logic.
- Keep the tree shallow: at most about 4 levels below the source root. Add a
  level only when it names a real sub-topic.
- Give shared code a folder named for what it provides, such as `http/` or
  `money/`. Move code there on its third use.
- Use another folder through its entry point. Do not reach into its inner
  files.
- Follow the project's existing layout and its framework's conventions first.
  Put tests where the project already puts them.
- Apply the rule to files you add or touch. Do not reorganize a project
  unasked. Move files in a commit of their own, separate from behavior
  changes.
- When the project documents its folder tree, update that document in the
  same change.

## Comments point to the brain

Do not explain code with comment blocks. Write the knowledge once in the
project brain, the `.brain/` folder, and leave one comment line that points
to it. The project-brain skill owns the folders, the templates, and the
write-back rules.

Before:

```js
// Retry three times because the billing API drops about 1% of calls.
// Wait longer after each attempt so a slow provider can recover.
// Never retry a 4xx response: the request itself is wrong.
const receipt = await retry(charge, RETRY_POLICY);
```

After:

```js
// @brain: decisions/0007-billing-retry-policy.md
const receipt = await retry(charge, RETRY_POLICY);
```

- Point only from code that looks counter-intuitive, suboptimal, or strange
  because of a product rule, a decision, or a past failure. Code that honest
  names make clear gets no comment and no pointer.
- Write one comment line per place:

  | Word | Points to | Path starts at |
  | --- | --- | --- |
  | `@brain:` | A file in `product/`, `decisions/`, or `experience/` | `.brain/` |
  | `Why:` | A decision record, in a project with no brain | The repository root |
  | `Example:` | A runnable example or a test that shows the usage | The repository root |

- The path must exist. Write or update the target in the same change. Never
  point to a line number; it goes stale. Point to a heading with `#anchor`.
- Apply the rule to lines you add or touch. Leave comments in untouched code.
  When you edit code under an old comment block, propose its knowledge as a
  brain update, and replace the block with the one-line pointer.
- Text that a tool or the language reads is outside this rule. Examples are
  a shebang, a licence header, a directive, and API documentation such as a
  docstring. Keep API documentation to what the caller needs.

The Comments gate checks this rule on the lines you add. It fails a comment
block and a pointer whose path does not exist. In whole-repository scope it
judges every comment block in the project. The project-brain check verifies
the rest: statuses, anchors, and every pointer in the repository.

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
