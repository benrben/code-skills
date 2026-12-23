# Repository quality loop

Read this reference before running or updating the bundled quality loop.
Read only the section the task needs.

## Contents

- [Entrypoint and configuration](#entrypoint-and-configuration): the command, the policy files, updates.
- [First-use setup](#first-use-setup): the first run in a new project.
- [The twelve gates](#the-twelve-gates): what each gate checks, its tools and its limits.
- [Scope](#scope): whole repository, local changes, or one commit.
- [Choosing a check](#choosing-a-check): which flags to run after which edit.
- [The report](#the-report): how to read the terminal output.
- [Results and the repair loop](#results-and-the-repair-loop): what to do for each exit code.
- [quality_items.py: what to fix next](#quality_itemspy-what-to-fix-next): the items of one file.
- [The per-step cycle](#the-per-step-cycle): the order of work for each feature.
- [Sub-agent briefs](#sub-agent-briefs): repair work split by file.
- [Certification inputs and recovery](#certification-inputs-and-recovery): drift checks, test history, replay.
- [Independent review](#independent-review): a second check for Strict work.
- [The ship report](#the-ship-report): the full run before handoff.
- [Readable design and architecture](#readable-design-and-architecture): structure rules for a change.
- [Folders follow the logic](#folders-follow-the-logic): where a new file goes.
- [Comments point to the brain](#comments-point-to-the-brain): one pointer line instead of a comment block.
- [Explicit failures](#explicit-failures): error handling and partial failure.
- [Tests and safe change](#tests-and-safe-change): bug fixes, refactors and reviews.

## Entrypoint and configuration

Run from the target repository root, in the foreground, and read its exit code:

```bash
<skill-directory>/scripts/quality --root . --local-changes --fast
```

The POSIX launcher supports macOS and Linux on x86_64 and arm64. It uses an
existing Python 3.9+ or downloads pinned, checksum-verified `uv` and a managed
Python into the user cache. This bootstrap owns only quality tools.

The gate
never installs or restores project dependencies, so a check run cannot change
the project it measures. It applies offline and
no-sync settings to project commands. It uses offline or no-restore modes for
inferred Cargo, Maven, Gradle, and .NET commands. It fingerprints manifests,
lockfiles, and common dependency restore markers around the test run. Missing
project dependencies produce `BLOCKED` evidence; they do not trigger a restore.

In a Claude Code plugin, the skill directory is
`${CLAUDE_PLUGIN_ROOT}/skills/code-discipline`; in Codex, use the directory of
the loaded `SKILL.md`.

`.quality/quality-gate.json` owns project gate choices, commands, and adapters.
Its `gates` object maps the twelve gate keys to booleans: `shortcuts`,
`secrets`, `file_loc`, `folder_size`, `comments`, `project_checks`, `tests`,
`coverage`, `complexity`, `duplication`, `dead_code`, and `vulnerabilities`. See the
[setup guide](project-setup-chat.md#choose-gates-one-topic-at-a-time).

Explicit `true` enables a gate and needs its evidence. `false` prevents its
execution and reports OFF, even if a check flag selects it. An omitted key
leaves its gate on, so a project that predates a gate gets it on. This policy does not turn a full run into a selected run.
All gates OFF cannot certify.

Older configurations keep working. Legacy keys map to the new gates:

- `quality` → `tests`, `coverage`, and `complexity`
- `test_execution` → `tests`
- `format_lint` and `types` → `project_checks`
- `scope` → `shortcuts`
- `error_handling` → `shortcuts` and `coverage`
- `cognitive` → `complexity`

A new key set explicitly wins over a legacy key. Keys of removed gates are
ignored, and the report says so (`ignored removed gate X`).

The same file holds the optional adapters:

- `test.command`: the complete test command, when inference picks the wrong one.
- `test.junit`: JUnit XML globs to read when the runner prints no summary.
- `project_checks.commands`: the lint, type, format, or build commands; they
  replace inference.
- `coverage.command`, `coverage.report`, `coverage.format`: a coverage adapter
  that always wins over the built-in recipes.
- `folder_size.flat`: patterns of the folders that must stay flat, such as
  `["web/pages"]`. Add one only when a framework or tool fixes the layout.

`.quality/quality-thresholds.json` owns every numeric goal and overrides the
bundled defaults in `../quality-thresholds.json` (schema version 3), including
`file_loc.max_lines: 600` and `folder_size.max_files: 10`. The runner reads limits
only from the thresholds file, so a copy in `.quality/quality-gate.json` has no
effect and misleads the next reader. A schema version 2 file is migrated in memory. The
coverage, complexity, CRAP, cognitive, nesting, file-size, and test-count goals
move to their new sections. Everything else is dropped. Nothing writes the
migrated values back, so edit the file yourself to make them permanent.

To update the complete installed skill:

```bash
python3 <skill-directory>/scripts/install.py --update-current [--ref REF]
```

Updates also refresh a repository's `.quality/toolchain.json` code-skills pin
and its clean checkout when present. Existing HTML is rendered again from saved
measurements without changing their timestamp or pass/fail results. Reports made
before render snapshots were supported need one quality-loop run first. An active
run blocks the repository refresh; retry after it finishes. `--update-all` performs
this for the repositories containing the registered skill installations.

## First-use setup

An installation request includes the guided setup in this conversation. The
user has already asked for setup, so do not stop after installation to ask
permission; go straight to its first question. Read the installed guide
directly if automatic skill discovery needs a restart.

For agent-led first-time setup, follow [guided project setup](project-setup-chat.md).
Discuss gates and limits in chat, then initialize configuration without running
checks using `python3 <skill-directory>/scripts/quality_loop.py --root . --init`.
`--init` asks no questions. It writes `.quality/quality-gate.json` and
`.quality/quality-thresholds.json` from what it detects and refuses to
overwrite existing files.

It checks files that already exist and exits 2 when
a value would stop a run. It adds `.quality/.gitignore` when there is none, so
that run results stay out of commits. Save accepted choices before running the
first baseline. All settings belong to this project's `.quality/` files; reuse them
on later tasks.

## The twelve gates

Each gate works across projects. Language support varies by tool. Each gate
uses only the repository's own commands or pinned tools the skill installs into
its own cache. In `--local-changes` or `--commit` scope each gate judges the
agent's change: its changed lines, functions, and files. In whole-repository
scope it judges everything. Gates run, and appear in the report, in this order.

| Gate | What it checks in the change | Why it matters | Tools | Limits |
|---|---|---|---|---|
| No shortcuts (`shortcuts`) | New suppression, ignore, skip, or focus markers on added lines of any text file. Examples: `# noqa`, `# type: ignore`, `@ts-ignore`, `eslint-disable`, `pragma: no cover`, `@pytest.mark.skip`, `it.only`, `t.Skip`, `#[ignore]`, `XCTSkip`. New silent error handlers in production code, such as `except: pass`, empty `catch {}`, `.catch(() => {})`, empty `if err != nil {}`, and `rescue … end`. Production files hidden by `source.exclude`. Edits to `.quality/quality-gate.json` or `.quality/quality-thresholds.json`. | An agent under pressure can make a red check green without a fix. It can silence the check, skip the test, swallow the error, hide the file, or loosen the policy. This gate makes those moves visible failures. | None. | A fixed marker list and common handler shapes, not a parser. A file that cannot be read, or Python that the running interpreter cannot parse, is named and makes the gate BLOCKED. Changed check settings (`tsconfig*.json`, ESLint, Ruff, mypy, `pyproject.toml`, `package.json`, and similar) are listed for review but never fail. |
| Secrets (`secrets`) | Known private-key and provider-token formats in every text file, including `.env`, YAML, JSON, tests, and docs. Providers: AWS, GitHub, GitLab, Slack, Stripe, Anthropic, OpenAI, Google, npm, PyPI, Hugging Face, SendGrid, Twilio. In incremental scope every line of a changed file is scanned. | A committed credential needs rotation the moment it lands. | None. | Only high-confidence formats; generic passwords are not guessed. Template values such as `ghp_xxxx…` and `sk-ant-your-key-here` do not count. Matched values are never stored in terminal, JSON, or HTML output. |
| File size (`file_loc`) | Physical lines per production file. Incremental scope fails a file that crosses the limit, a new file over it, or a file already over it that grew. | Agents tend to append to one file until it mixes responsibilities and becomes hard to review. | None. | Counts lines, not responsibilities. Files already over the limit pass until they grow. |
| Folder size (`folder_size`) | Production files directly in one folder; sub-folders count for themselves. Incremental scope fails a folder the change takes past `folder_size.max_files` (10), or a folder already past it that gained files. | Agents tend to drop every new file in one folder until nobody can see which files belong together. | None. | Counts files, not topics. Not counted: tests, tooling files, `__init__.py`, `__main__.py`, `index.*`, `mod.rs`, and migrations. Moving files out always passes, and a renamed folder is judged as the folder it was. In Go a folder is a package, so a split changes the API; consider a higher limit there. |
| Comments (`comments`) | Comment blocks on added lines of any source file, production or test: more consecutive full-line comments than `comments.max_block_lines` (1). Pointer comments whose path does not exist: `@brain:` under `.brain/`, and `Why:` or `Example:` under the repository root. | A reason written as a comment block drifts away from the code and repeats in many places. The project brain (`.brain/`) holds the reason once, and one line points to it. | None. | Matches text. Not judged: a shebang, a tool directive, a doc comment (`///`, `/** */`, and similar), and the header block before the first code line. In Go and Ruby a block directly above a declaration is its documentation. Outside Python the gate cannot tell a comment marker inside a multi-line string from a comment. Whole-repository scope judges every comment block, so a project with old blocks converts them or turns the gate off. |
| Project checks (`project_checks`) | Every lint, type, format, and build command the repository declares exits cleanly. The gate reads `package.json` scripts such as `lint`, `typecheck`, `check:types`, `format:check`, and `build`, and runs them through the repo's package manager. When there is no plain `lint` or `typecheck`, it runs the parts, such as `lint:js` and `typecheck:app`. It runs local `tsc`, and Ruff and mypy when they are configured and installed in the project environment. It also runs `go vet` and `gofmt -l`, `cargo check` and `cargo fmt --check`, `dotnet build`, `swift build`, and Makefile `lint`/`typecheck`/`check` targets. | Keeps the repository's own rules binding on the agent's change. | The repository's own. | Never installs a checker. N/A when nothing is declared; a script that only prints, such as `echo no lint`, declares nothing. A missing executable is BLOCKED. A command that cannot fail or that rewrites files (`--fix`, `--write`, `--exit-zero`, `\|\| true`) is reported as a finding. |
| Tests (`tests`) | The complete test command exits zero, and its output proves how many tests ran, passed, failed, and were skipped or filtered. Fails on any failure, skip, deselection, or `todo`, on fewer than the minimum executed, and when the executed count drops below the last full run. | Stops an empty, miswired, or quietly trimmed suite from passing by doing nothing. | The repository's own runner. | Reads pytest, unittest, Jest, Vitest, Playwright, Mocha, node:test, Deno, Bun, Go, Cargo, and cargo-nextest summaries. Also reads RSpec, Minitest, PHPUnit, Pest, Maven, dotnet, Swift, Dart, Elixir, CTest, Meson, and TAP summaries, or JUnit XML. A zero exit without a recognizable summary is BLOCKED. RSpec names its `include` and `exclude` filters but not how many examples they left out, so a filtered run counts one deselected test. Some runners never show a filter (see [filters the output hides](#filters-the-output-hides)). A test count drop passes only with `--allow-test-removal` after the user approves. |
| Coverage (`coverage`) | Line and branch coverage of the changed executable lines, from the same single test run. Uncovered lines are grouped by function; a changed production file the tests never load counts as fully uncovered. | An agent can add code, including error and fallback paths, that no test ever runs. | The test runner plus pinned coverage tools in the skill cache (see below). | Branch data depends on the runtime; when it is missing the report says so. A changed line inside a longer statement counts with that statement where the report allows it (see [statements over several lines](#statements-over-several-lines)). A changed file that holds no executable code, such as type declarations or re-exports, is listed and needs no coverage. A configured report measures only the languages it lists. Without a recipe or adapter the gate is BLOCKED, never PASS. |
| Complexity (`complexity`) | Cyclomatic complexity, cognitive complexity, nesting depth, and CRAP (`complexity² × (1 − coverage)³ + complexity`) for each function the change touches. | Long chains of conditions are hard to test and easy to break; CRAP ranks complex code that is also untested. | Pinned Lizard 1.26.0. | Covers the languages Lizard reads; other files (Elixir, Groovy) are listed as not analyzed. When they are all that changed, the gate is BLOCKED. `lizard forgive` comments are ignored, and CRAP needs coverage for the function. Nesting is the deepest level of the cognitive-complexity counter. Control structures, `catch`/`except`, ternaries, and lambdas add a level; a `try` body and a `with` block do not. For Ruby, Lua, Erlang, Fortran, PL/SQL, and Structured Text, nesting and cognitive increments come from the indentation of lines starting with a control keyword. |
| Duplication (`duplication`) | Copies of at least 50 tokens and 5 lines where one side touches an added line, searched against all production code. Renamed variables, changed literals, and inserted blank lines or comments still match. | Agents often copy an existing function instead of reusing it, and copies drift apart. | Pinned Pygments 2.21.0 lexers. | Finds copy-and-rename clones, not rewritten logic with the same behavior. Import and include blocks are ignored. Files without a lexer are skipped. |
| Dead code (`dead_code`) | Functions the change adds that nothing references, and functions whose last caller the change removed. | Agents leave helpers behind after a refactor or write code that is never wired in. | Pinned Lizard 1.26.0 (the function list complexity already built). | A name-based search over production files. A call from a test does not count, and a C or C++ declaration (a prototype in a header) does not count. A function that only tests call is reported as "only tests call it". Functions with decorators or attributes, methods, and exported or public names are listed for review; they do not fail. The same holds for names a framework calls, such as `pytest_*` hooks, PHP magic methods, and an Alembic `upgrade`. A new private function, or a new top-level Python or Ruby function, fails when it has zero references. |
| Vulnerable dependencies (`vulnerabilities`) | Locked package versions have zero OSV advisories. Incremental scope runs only when a manifest or lockfile changed and checks only new or changed packages. | A newly added or upgraded dependency can carry a known attack path. | None installed; queries OSV over the network. | A manifest with dependencies but no lockfile fails ("add a lockfile"). Requirements files under other names (`requirements/*.txt`, `dev-requirements.txt`) and the files they include with `-r` count too. The project's own packages are not looked up. Unsupported lockfile formats, ecosystems without a readable lockfile (such as Maven), and offline or network failures are BLOCKED. N/A only when the repository has no dependency manifest. Deferred in `--fast`. |

### Coverage recipes

The tests gate runs the test command once, wrapped by the coverage recipe for
its language, so tests and coverage come from the same execution:

| Language | How coverage is collected | Needs |
|---|---|---|
| Python | `coverage run --branch` around the project's own command | Pinned coverage.py from the skill cache |
| JavaScript / TypeScript | Jest `--coverage`, Vitest `coverage-final.json` when its provider is installed, otherwise Node's built-in V8 coverage converted by c8 | Pinned c8 10.1.3 in the skill cache for the V8 path |
| Go | `-coverprofile` added to `go test` | Nothing extra |
| Rust | `cargo llvm-cov` replaces `cargo test`, and `cargo llvm-cov nextest` replaces `cargo nextest run` | cargo-llvm-cov in the skill cache |
| Java / Kotlin | JaCoCo agent attached to every JVM the build starts | Pinned, checksum-verified JaCoCo 0.8.12 jars in the skill cache |
| .NET | `--collect:"XPlat Code Coverage"` | `coverlet.collector` in the test projects; with Microsoft.Testing.Platform as the runner, configure an adapter |
| Ruby | Ruby's built-in `Coverage` module, loaded through `RUBYOPT` | Nothing extra |
| Swift | `--enable-code-coverage`, read with llvm-cov | Nothing extra |
| PHP | PHPUnit or Pest with `--coverage-cobertura` | The pcov or Xdebug PHP extension; otherwise BLOCKED |
| C / C++ (CMake, Meson) | `--coverage` build in a build directory of the run's own, read with gcov or `llvm-cov gcov` | CMake or Meson, a C/C++ compiler, and its gcov; otherwise BLOCKED |
| Others | No built-in recipe | Configure `coverage.command`, `coverage.report`, and `coverage.format`; until then BLOCKED |

A configured adapter always wins. Supported report formats are coverage.py
JSON, Istanbul JSON, LCOV, Cobertura, JaCoCo, Go cover profiles, llvm-cov JSON,
Ruby coverage JSON, and gcov text.

.NET 10 can run Microsoft.Testing.Platform instead of VSTest, which `global.json`
selects. That runner rejects the collector. Add the
`Microsoft.Testing.Extensions.CodeCoverage` package, then set `coverage.command`
with `--coverage --coverage-output-format cobertura`.

### Filters the output hides

A filter leaves tests out. The gate sees it only when the runner prints it:

| Runner | Shown, so the run fails | Never shown |
|---|---|---|
| Playwright | `--shard`, tests that did not run | `--grep`, `test.only`, `test.fail()` |
| Pest | Tests left out by `--bail` | `--filter`, `->only()` |
| cargo-nextest | Every filter and ignored test | None |
| .NET | A filter that matches nothing in a test project | A filter that matches some tests |
| Swift | A filter on a run that includes XCTest | A filter on Swift Testing alone |
| Meson | None | Test names, `--suite`, `--slice` |

Set `test.command` to the complete run. A test count drop still fails, and a new
`test.only` in a JavaScript test is a shortcut finding.

Some output has no count, so the gate is BLOCKED:

- Playwright with only the `html` reporter. Add the `list` reporter, or the
  `junit` reporter with `test.junit`.
- `swift test --parallel` with XCTest tests, because it hides the skipped ones.
- A run that found no test and prints only a message.

### Statements over several lines

Many reports name only the first line of a statement. A change to a later line
counts with the hits of the statement around it:

| Report | How the statement is found |
|---|---|
| coverage.py JSON | Python's own parser |
| Istanbul JSON (`coverage-final.json`) | The statement's first and last line in the report |
| LCOV from Rust, Jest, or c8; Go cover profiles; llvm-cov; Cobertura | The report lists the inner lines itself |
| LCOV from Istanbul or Vitest, JaCoCo, gcov, Ruby | The `(` or `[` brackets around the line |

Brackets do not cover every statement. Three kinds of inner line can stay unseen:

- a value in a `{ }` literal;
- a later line of a template string;
- a continued operator line outside brackets.

For JavaScript and TypeScript, prefer `istanbul-json` in a configured adapter; it
has none of these gaps.

Blank lines and full-line comments never need coverage. Neither do lone brackets
and types in JavaScript, TypeScript, and Go. In other languages a lone brace counts
when the report lists it. It can be the only evidence for an empty method.

### Runs from a Git hook

Git gives a hook variables such as `GIT_DIR` and `GIT_INDEX_FILE`. The project's
test and check commands do not receive them. Otherwise a test that makes its own
repository would write to your index and branch. During `git commit -a`, a test
or check that reads the staged files sees the index from before the commit.

### Statuses

Every gate reports `PASS`, `FAIL`, `BLOCKED`, `N/A`, `OFF`, `SKIPPED`, or
`DEFERRED`. Only PASS contributes to certification. `N/A` counts as passing
only for project checks (nothing declared) and vulnerable dependencies (no
manifest). Any other gate that cannot measure is BLOCKED and names the missing
prerequisite. The explicit states are the portable answer when a machine lacks
a runtime, a dependency cache, a tool, or a network connection.

## Scope

- `--local-changes` selects staged, unstaged, and untracked files.
- `--commit [REF]` selects a committed diff; omitted `REF` means `HEAD`.
- Omitting both selects the whole repository.

A scope without a changed or deleted file gives `QUALITY_LOOP=NOTHING_CHANGED`
and exit 1. The tests may be green, but no change was judged, so this result
neither certifies nor means READY_FOR_FULL. A change that only deletes files is
judged like any other.

Commit checks read files from disk. The requested revision must resolve to
the commit at HEAD. The runner stops with exit 2 if tracked files differ or
if it finds untracked source files. Ignored build output is outside this
check. Use a separate clean worktree for a historical commit. Use
`--local-changes` only when you intend to judge the current edits.

In a shallow clone that lacks the parent commit, `--commit` stops and tells you
to fetch it.

Incremental scope limits every gate to the change:

- added lines for shortcuts, comments, coverage, and duplication;
- touched functions for complexity;
- added or orphaned functions for dead code;
- changed files for secrets and file size;
- folders that gained or lost files, or hold an edited file, for folder size;
- changed manifests and lockfiles for vulnerabilities.

`--root` may point at a package inside a larger repository. Then only changes
inside that package count, and Git's ignore rules still apply.

A tracked source file in a folder named `build`, `dist`, `out`, or similar is
judged like other source. At the root, or beside a manifest, two things still
count as build output: JavaScript and TypeScript files, and everything in `obj`
or `target`.

The test suite and project checks
still run the repository's complete commands. An incremental pass says nothing
about the code outside the change, so do not report it as whole-repository
certification.

## Choosing a check

| Flags | Runs | Use it when |
|---|---|---|
| `--fast` | every gate except vulnerable dependencies, which needs the network and is deferred | first look after a change |
| `--shortcuts` (`--scope`, `--silent-errors`) | suppression and skip markers, silent handlers, hidden files, policy edits | after silencing a warning or changing error handling |
| `--checks` (`--lint`, `--types`) | the repository's declared lint, type, format, and build commands | after an edit or a signature change |
| `--tests` (`--test-count`) | the complete test suite plus its execution counts | after writing a test |
| `--coverage` (`--branches`, `--failure-paths`) | tests plus line and branch coverage of the changed lines | deciding which test to write next |
| `--complexity` (`--crap`, `--cognitive`) | tests, coverage, and per-function complexity, nesting, and CRAP | after a refactor, before a commit |
| `--loc` · `--folders` · `--comments` · `--duplication` · `--dead-code` | file size; source files per folder; comment blocks and pointers; copied code; unused functions | before handoff, after moving code |
| `--secrets` · `--vulnerabilities` | credential formats; OSV advisories | after touching config or dependencies |
| *(no check flags)* | **the ship report**: every enabled gate | before handoff, until it is green |

Check flags combine (`--coverage --checks`). Selecting coverage or complexity
also runs the tests. A run with check flags is a *partial* run: it exits 0 when
every selected check passes, and it never certifies. Runs with no check flags
are full runs; `--fast` is a full run that defers vulnerable dependencies, so it
never exits 0.

Two flags record the user's explicit approval. An agent that adds one on its own
claims an approval that the user never gave:

- `--allow-policy-change`: the user approved this change to
  `.quality/quality-gate.json` or `.quality/quality-thresholds.json`.
- `--allow-test-removal`: the user approved removing tests, so a lower test
  count passes.

## The report

Every mode prints the same report to the terminal (the HTML file is for
people):

1. `QUALITY REPORT · mode · scope` — one line.
2. One line per gate, in gate order:
   `[PASS|FAIL|BLOCKED|N/A|OFF|SKIPPED|DEFERRED] title: summary`. A failing
   gate adds up to eight lines that name the exact items, in the form
   `path:line name: metric value, limit`. `[N/A]` means the gate has nothing to measure in
   this repository; the line says so and it is not a to-do item.
3. `Coverage today:` — printed in every mode; when a run measures nothing it
   repeats the last measurement with its timestamp. Use it to plan tests, not
   to discover gaps at the end.
4. The HTML report shows each gate with its items and measurements. These
   are test counts, line and branch coverage, clone locations, secret kinds
   and locations, and OSV findings. It ranks the riskiest functions by
   complexity and CRAP, with P50/P95/maximum values against the configured
   limits. Missing
   measurements are explicit. The responsible file, function, or package
   remains visible.
5. `Since last run: fixed n · remaining m · new k` — compared with the
   previous state file, so a cycle's effect is visible without reading twice.
6. `To fix:` up to twelve items from failing gates. Above twelve, the list
   is grouped by file with counts: most items first, repository-level items
   last. `Next file:` follows; it is the `quality_items.py --next` command that
   prints the first file's items.
7. The next step. After a red run it is the exact command to rerun. After a
   green fast run, review only authorized changes and continue to the full
   report. A passing full run prompts a check against the original request.
8. `QUALITY_LOOP=PASS|SELECTED_PASS|READY_FOR_FULL|NOTHING_CHANGED|FAIL|ERROR`,
   `ITEMS_TO_FIX=n`, `STATE=`, `HTML=`.

Any gate can be saved as OFF in the project's `gates` object; re-enable it
there before selecting it with a check flag. Nothing is skipped silently:
skipped, deferred, and off gates are listed.

## Results and the repair loop

- Exit `0` with `QUALITY_LOOP=PASS`: the full ship report passed.
  A successful partial run exits `0` with `QUALITY_LOOP=SELECTED_PASS`;
  it cannot authorize handoff.
- Exit `1`: read the `To fix` list, run `quality_items.py --next` for the
  items of the first file, fix that file, and rerun the same command. Let the
  items script read the state file: the file holds every measurement of the run,
  and the script prints only the items you need. Verify a fix with
  that file's own test only. The suite, coverage, and project checks all run
  in the next fast run: one turn instead of four. In fast mode exit 1 may
  instead mean READY_FOR_FULL: commit the step when authorized and continue.
  With `NOTHING_CHANGED` there is nothing to repair: the scope was empty.
- Exit `2`: configuration, an adapter, or the runner failed; repair that
  blocker first — it is an item to fix, not a reason to stop.

Fix a shortcuts finding at its cause. Remove the marker and fix the warning or
test. Restore the source settings. Raise the error or handle it visibly. Fix a
comments finding the same way.

Write the reason in the project brain, leave one pointer line, and make sure
the path and the heading exist.

A policy edit or a test removal needs the user's explicit approval first; then
rerun with `--allow-policy-change` or `--allow-test-removal`.

Run the loop in the foreground and read the exit code in the same command.
Never run it in the background or wait for a notification: a session that ends
while a run is in flight has produced nothing. Coverage and CRAP numbers from a
failing test run are diagnostic only.

Before the first run, preserve existing worktree changes. Only one loop may run
per repository; coverage tools often share temporary paths.

## quality_items.py: what to fix next

Reads the state file the loop wrote and prints only what the next cycle needs:

| Command | Prints |
|---|---|
| `quality_items.py --root . --next` | the first file with open items: every item with line, metric, value, and limit |
| `quality_items.py --root . --file PATH` | the same for one file (full path or file name) |
| `quality_items.py --root . --summary` | files and counts only |
| `quality_items.py --root . --briefs N` | one ready-to-send sub-agent brief per file for the N files with the most items |

`--state PATH` selects another state file. Exit 2 means the loop has not run
yet.

## The per-step cycle

For a new project, follow this order:

1. Build the skeleton: a manifest, a test runner, and one passing test of one
   real function.
2. Complete guided setup and initialize configuration only.
3. Save the project policy.
4. Make `--local-changes --fast` green with 0 items.
5. Commit when authorized. Otherwise keep the work local.

When commits are authorized, use this cycle for each feature: write its test and code →
`--local-changes --fast` → `quality_items.py --next` → fix that file → rerun →
… → READY_FOR_FULL → `git commit`. Because each step is committed, every fast
run measures only the current step. Before hand-off: the whole-repository
ship report (`quality_loop.py --root .`, no scope flag).

## Sub-agent briefs

When delegation is permitted and items sit in several files, the parent can use briefs. `quality_items.py
--briefs 4` prints one brief per file. Each brief names the file the
sub-agent owns, plus its test file, and lists its items. It also carries the
rules:

- edit only those files;
- no `--init`, no `.quality/`, no commit;
- verify with that file's test;
- stop and report when a fix needs another file.

These rules keep two sub-agents out of one file, and leave policy, commits and
the measurement to the parent. The parent edits shared modules first, waits for every sub-agent, then reruns
the fast run once — that report is the evidence. The same pattern builds a new
project in parallel. After the skeleton is green, the parent writes the shared
contracts and their tests, then starts one sub-agent per directory.

## Certification inputs and recovery

Before and after each run, the runner checks HEAD, discovered files,
policy and custom engine inputs. It compares content, file mode, inode and
change and modification times. Report outputs and excluded files stay out
of scope. Drift blocks certification.

Editing and restoring the same bytes
can leave a timestamp change. These snapshots can still miss changes if
all measured values match. Isolate checks with side effects.

Each worktree has one lock and verified history in its Git directory under
`quality-loop/`. Outside Git the runner uses `.quality/quality-loop/`.
Moving reports or changing the cache leaves that history in place.

Full
runs of one test command share a minimum count across scopes. The report
mirrors verified counts and case names for recovery. A new command starts
a separate series. Review any command change.

The runner compares named test declarations with the last certified suite
and the Git base of changed test files. It recognizes Python test functions
and methods and common JS, TS, Go and Rust forms.

A rename or move can
trigger review. Inspect the diff before requesting approval. Counts and
names cannot prove that assertions, generated cases or parameters survived.
Errors, selected checks and failed runs cannot authorize a lower baseline.

### Prior tests

When implementation and tests change together, full certification replays
the base tests against the current implementation in a temporary directory.
The usual suite supplies coverage and counts. Replay runs separately and
cannot increase those counts. Inspect the Tests gate and its `replay`
measurement.

The summary line gives its duration. A failed or unmeasured
replay blocks certification. A replay that cannot start blocks only the Tests
gate, so the other results stay in the report.

Local changes compare with HEAD. A commit compares with its first parent.
Whole-repository runs check the working diff first. If it lacks paired
changes, compare the checkout to the parent of HEAD as well. Unrelated
local files cannot hide the last commit from replay.

Replay needs Git history and recognized source and test paths. A missing
baseline or a change outside those paths gives no replay evidence. Review
the diff manually in those cases.

Use a trusted test command with relative
project paths. The copy isolates files. It cannot isolate external services,
absolute paths in test code or writes outside the temporary directory.

The copy holds these files:

- Every tracked file and every untracked file that Git does not ignore. For a
  package inside a larger repository, that is the whole repository.
- Symbolic links, when they are relative and stay inside the project. A link
  back into the checkout stops the replay.
- Links to the entries of ignored `node_modules`, `vendor`, `.venv` and `venv`
  folders. Tool caches such as `node_modules/.cache` are left out, so the
  replay writes its own. A test that changes an installed package changes it
  in the checkout too, as the usual run does.

Other ignored files, such as a local `.env` or a built bundle, are missing from
the copy. If a prior test needs one, let the test create it. CMake and Meson
projects are built again for the replay, which can take longer than the tests.

## Independent review

Use this for Strict work. A reviewer who has read the author's reasoning tends
to confirm it instead of testing it. These steps keep the review independent.

1. Choose the risk profile before work starts. Freeze the goal and the
   acceptance cases that the owner approved. Keep a copy outside the
   implementation checkout, so the work cannot change what it is judged by.
2. Use a fresh reviewer that the owner authorized. A reviewer who wrote or
   planned the change is not fresh.
3. Give them the frozen contract, a read-only copy of the relevant
   implementation, the source requirements and the tests needed to reproduce
   the behavior.
4. Withhold the author's explanation, the expected verdict and earlier
   reviews. Each one tells the reviewer what to find.
5. Ask for missing requirements, a simpler solution, possible regressions and
   one counterexample they tried for each acceptance case.
6. Have them write down what they actually observed for each case, in a
   record separate from the author's work.
7. Mark each case as a fact, an inference, an assumption or unknown. Only an
   observed fact passes a case. An open finding blocks the handoff.
8. Review again after any change, because the review judged the old version.

Names and hashes in a review record do not prove who the reviewer is or that
they were independent. Make sure of that in the review process itself.

## The ship report

Before handoff use whole-repository scope for a new project or audit,
`--local-changes` for existing work, or `--commit REF` for a requested commit.
Omit all check flags. A green ship report means every enabled, applicable
gate passed. The gates are no shortcuts, no secrets, file size, folder size,
comments, project checks, tests, coverage, complexity, duplication, dead code,
and vulnerable dependencies. Red means not finished: fix every listed item and
rerun until it exits `0`.

Never lower thresholds or disable a gate merely to get green: the green would
then no longer measure what the user asked for. The user can
explicitly revise project policy; save their choice, rerun with
`--allow-policy-change`, and make the reduced evidence clear. Never skip
tests, weaken assertions, add suppressions, broaden allow-lists, exclude
production files, or replace checks with no-ops. Each of these hides the
failure and leaves its cause in place. If a gate cannot measure valid code,
repair the adapter or configuration. The fault is then in the measurement, so
do not rewrite correct code merely to give the gate something it can measure.

After a passing run, match the acceptance cases to current evidence.
Report the scope, status, disabled gates and any missing proof. Further
edits invalidate certification. Run again on the final inputs.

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
  `utils/`, `helpers/`, `managers/`, or `misc/`. Such a folder collects
  unrelated files and says nothing about the design.
- Put files that change together in the same folder. Keep a feature's code
  and its close helpers together.
- Split a folder when it grows. The Folder size gate fails a change that takes
  a folder past 10 source files, or adds to a folder already past it. Put the
  new file in a sub-folder that names its topic. When no topic fits, split the
  folder first.
- Find the sub-folders by how the files connect, not by their kind. Strong
  signs are files that import each other, change in the same commits, or
  have the same users. Alike names are a weak sign. When the
  architecture-simplifier skill is installed, its `scripts/arch_groups.py`
  lists these groups. Treat them as leads and read the files first.
- Keep the tree shallow: at most about 4 levels below the source root. Add a
  level only when it names a real sub-topic.
- Give shared code a folder named for what it provides, such as `http/` or
  `money/`. Move code there on its third use.
- Use another folder through its entry point. Do not reach into its inner
  files, so that the folder can change its inside without breaking callers.
- Follow the project's existing layout and its framework's conventions first.
  Put tests where the project already puts them.
- Apply the rule to files you add or touch. Do not reorganize a project
  unasked: a large move is hard to review and collides with other work. Move
  files in a commit of their own, separate from behavior changes. The diff
  then shows each move as a rename.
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

- A record that covers a whole file or folder needs no pointer. Its
  `Applies to:` header lets the project-brain lookup find it.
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
  reason. A swallowed error hides the failure from the user and from the
  tests. Represent absence explicitly; documented not-found results are valid.
- Define and test partial failure for every new I/O path. Secondary features
  degrade without breaking the primary workflow; background failures are visible.
- Surface disconnection; reconnect or explain that recovery is unavailable.
  Queue offline edits or visibly refuse them; never silently lose data.
- Name any deferral and its reason. Never defer error handling for money,
  authorization, data integrity, or the riskiest tests. A failure there costs
  the most and is the hardest to undo.

## Tests and safe change

- Observe the regression test fail before fixing a bug. A test that never
  failed may not test the bug at all. Match the reported
  symptom, magnitude, and realistic inputs; a nearby defect is not proof of cause.
- Test public behavior and the boundary beyond the fix. Call the code the
  way its user does and check the result that user would see. Use
  production-like values and fast, independent, deterministic tests wired
  into CI.
- Refactor structure only: preserve signatures, defaults, argument flow,
  statement order, and failure behavior. Ship behavior changes separately, so
  that a reviewer or a failing test points to one kind of change.
- Deliver the smallest complete fix. In reviews, report defects, then design,
  then style; state clearly when the code is sound.
