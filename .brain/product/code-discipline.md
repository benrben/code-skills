# code-discipline

Status: Active
Applies to: skills/code-discipline/, docs/release-check.md
Source: README.md, skills/code-discipline/SKILL.md, skills/code-discipline/references/quality-loop.md, commit 066366b

## Personas

### Coding agent

Works in Codex or Claude Code. It writes the change, runs the gates, and
repairs until the full run passes. It needs exact next steps, not hints.

### Project owner

Installs the skill and makes two choices in chat: which gates, and which
limits. Approves every policy edit and every test removal.

### Supervising agent

Reruns certification on its own and sends failures back for repair.

## Invariants

### Missing evidence is never a pass

A gate that cannot measure reports BLOCKED and names the missing
prerequisite. Only PASS counts toward certification.
Source: quality-loop.md, "Statuses".

### Disabled gates stay OFF

A disabled gate shows OFF, never PASS or N/A. N/A counts as passing only for
Project checks with nothing declared, and for Vulnerable dependencies with no
manifest. Source: SKILL.md, work order step 10.

### Only a full run certifies

Only a full run prints `QUALITY_LOOP=PASS`. A fast or selected run cannot
authorize a handoff. Source: README.md, quality-loop.md.

### A run that measured nothing never certifies

A full run certifies only when at least one gate measured a real PASS. When
every gate is OFF, SKIPPED, DEFERRED or N/A, the run fails, even though no
gate failed.

A scope without a changed or deleted file gives
`QUALITY_LOOP=NOTHING_CHANGED` and exit 1, even when the tests are green. The
files that the loop itself writes are not a change.
Source: quality-loop.md, "Scope"; `passed` in quality_model.py.

### The change is judged, not the repository

With `--local-changes` or `--commit`, only added or touched lines and
functions count. A folder counts when the change adds files to it.
Whole-repository scope judges everything. `--root` may name a package inside
a larger repository. Then only changes inside that package count.
Decisions: [0003](../decisions/0003-ten-generic-gates.md),
[0010](../decisions/0010-folder-size-gate.md).

### A commit is checked only in a clean checkout of that commit

`--commit [REF]` takes the changed lines from the commit and reads the files
from disk, so both must describe the same code. The runner stops with exit 2
when REF is not the commit at HEAD. It also stops when a tracked file
differs from that commit, or when an untracked source file exists. Ignored
build output is not checked.

A historical commit needs its own clean worktree. Never discard someone's
work to make a checkout clean.
Source: quality-loop.md, "Scope"; commit bd1bdfb.

### A changed line counts with its statement

Many coverage reports name only the first line of a statement. A change to a
later line counts with the hits of the statement around it. The statement
comes from the report, from Python's own parser, or from the brackets around
the line. Blank lines and full-line comments never need coverage. Neither do
lone brackets and types in JavaScript, TypeScript and Go.
Source: quality-loop.md, "Statements over several lines";
gate_coverage_lines.py.

### Runner summaries come from real runs

Test each summary parser against recorded output of the real tool. A summary
that no parser can read is BLOCKED. Some runners never print that a filter left
tests out, such as Playwright with `--grep`. The guide lists them, and
`test.command` must be the complete run.
Source: quality-loop.md, "Filters the output hides";
tests/test_gate_tests_recorded.py.

### Project commands do not inherit a hook's repository

Git gives a hook variables such as `GIT_DIR` and `GIT_INDEX_FILE`. The
project's test and check commands run without them, so a test that makes its
own repository cannot write to the real index and branch.
Source: quality-loop.md, "Runs from a Git hook"; `runner_for` in
quality_commands.py.

### Project dependencies are never installed

The runner may install pinned quality tools into its own cache. It never
installs project dependencies. Source: README.md, SKILL.md.

### Policy belongs to the project

Settings live only in the target project's `.quality/` files. A policy edit
needs the user's approval and `--allow-policy-change`. A test removal needs
approval and `--allow-test-removal`. Saved values survive new defaults.
Decisions: [0005](../decisions/0005-crap-limit-10.md),
[0007](../decisions/0007-threshold-goals-from-defaults.md).

### Python 3.9 or later

Every script runs on Python 3.9.
Decision: [0009](../decisions/0009-python-3-9.md).

### Tracked source is judged in any folder

A tracked source file in a folder named `build`, `dist`, `out` or similar is
judged like other source. At the root, or beside a manifest, two things still
count as build output: JavaScript and TypeScript files, and everything in
`obj` or `target`. Standard test patterns that name a capital, such as
`*Test.java`, match case, so `Latest.java` is production code.
Source: quality-loop.md, "Scope"; source_files.py.

## Default limits

| Limit | Default |
| --- | --- |
| Lines per production file | 600 |
| Production files per folder | 10 |
| Comment lines in one place | 1 |
| Line and branch coverage of changed lines | 90% each |
| Cyclomatic complexity per function | 10 |
| Cognitive complexity per function | 15 |
| Nesting depth per function | 4 |
| CRAP per function | 10 |
| Smallest copy that counts as a clone | 50 tokens and 5 lines |

Source: README.md, "Default limits".

## Contracts

### Failure after success

Verify a secondary failure against a successful control. Preserve the
primary outcome unless the contract requires rollback. Assert the separate
warning and test a real primary failure.

Required publication can fail after computation. For shared work, verify
failure propagation to waiters, release before callbacks and immediate retry.
Bound waits on both revisions. Verify that failed writes preserve prior
values and accounting.

### Browser focus

For focus and scrolling regressions, verify the active element's position
relative to its visible owner. Exercise keyboard and pointer input. Check
the surrounding layout as well as the reported symptom.

### Command output

Every run prints each gate, a `To fix` list, the next command,
`QUALITY_LOOP=`, and `ITEMS_TO_FIX=`. It writes
`.quality/quality-gate-report.html` and `.quality/quality-gate-state.json`.

- Exit 0: `QUALITY_LOOP=PASS`, or `SELECTED_PASS` for a partial run.
- Exit 1: items to fix, `NOTHING_CHANGED`, or `READY_FOR_FULL` in fast mode.
- Exit 2: the configuration, an adapter, or the runner failed.

Source: quality-loop.md, "Results and the repair loop".

### Certification evidence

Before and after each run, hash the discovered inputs, HEAD and policy.
Check file metadata as well as content. Drift blocks the run. One worktree
shares a lock across caches and report paths. For the same test command,
retain verified counts across scopes and flag lost case names even when
the count stays constant. An error cannot replace an earlier trusted count. A repeated
failure without new evidence requires diagnosis before further edits.

For multi-step tasks, check the goal, acceptance cases and permitted actions
at handoff. A passing report covers only enabled gates. In a project with
brain records, check the memory contracts before handoff. When both code
and tests change, replay the Git base tests separately
([0012](../decisions/0012-replay-prior-tests.md)). Joint release checks
compare independent facts with fresh results from all four skills and block
on missing evidence or input drift.

For Strict joint releases, require a fresh independent review against the frozen contract. Missing proof and unresolved premises block the claim. An ordinary contract keeps its existing checks.

### The replay copy

The copy holds every tracked file and every untracked file that Git does not
ignore. For a package, that is the whole repository. It links the entries of
ignored `node_modules`, `vendor`, `.venv` and `venv` folders, without their
tool caches. Other ignored files, such as `.env`, are missing. A link that
leads back into the checkout stops the replay. CMake and Meson projects are
built again.

The summary line gives the replay's duration. A failed or unmeasured replay
blocks certification. A replay that cannot start blocks only the Tests gate,
so the other results stay in the report.
Source: quality-loop.md, "Prior tests"; quality_replay.py.

### Project policy files

`.quality/quality-gate.json` holds the gates, source scope, test command, and
project checks, plus the folders that must stay flat. `.quality/quality-thresholds.json` holds the limits, at
schema version 3. Source: commit 2861058.

## Acceptance Criteria

### Install includes setup

Given a user asks to install code-discipline, when the install is verified,
then the agent asks the first setup question in the same chat. It does not
stop at "Installed". Source: references/project-setup-chat.md.

### Hand off only on evidence

Given an enabled gate fails, when the agent can act, then it keeps repairing.
It hands off only after a full run exits 0 with `QUALITY_LOOP=PASS`, or it
reports BLOCKED with the exact missing dependency. Source: SKILL.md, steps 6
to 9.

### Boundary evidence

Test threshold neighbors and state across failure and retry. For skill
comparisons, seal inputs and score fresh pairs separately from replays.
