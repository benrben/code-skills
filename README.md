# code-skills

Five Codex and Claude Code skills that make a coding agent work like a careful
developer on your project. They are shipped together as the `code-skills`
plugin.

| Skill | What it does |
|---|---|
| [code-discipline](skills/code-discipline/SKILL.md) | Twelve quality gates judge every change, and the agent repairs until they pass |
| [prove-it](skills/prove-it/SKILL.md) | Plan, write tests that fail first, build until every check passes, then show visual proof in a local workspace |
| [project-brain](skills/project-brain/SKILL.md) | `.brain/` keeps product truth, decisions, and past failures; a lookup finds the ones that cover the code you change |
| [architecture-simplifier](skills/architecture-simplifier/SKILL.md) | Audits structure, cuts accidental complexity, and draws a visual report |
| [agent-response](skills/agent-response/SKILL.md) | Clear, plain replies, with a diagram, page, or video when it helps |

The skills work together. code-discipline checks that `@brain:` pointers
exist, and the brain check verifies the rest. architecture-simplifier reads
the brain's decisions before it cuts, and hands each approved cut to
code-discipline. prove-it runs the project's full checks, such as the
code-discipline gates, as its "build until it passes" step. The plugin ships
all five skills. The `install.py` installer below installs code-discipline
alone.

## code-discipline

code-discipline is a self-contained skill for engineering discipline. When
an agent finishes a change, twelve generic quality gates judge that change.
Every failure goes back into the agent's loop. Common languages need no
project setup. First-time [guided setup](skills/code-discipline/references/project-setup-chat.md)
explains gates and limits in chat; saved choices are reused, and disabled gates
stay OFF. The launcher uses Python 3.9+ or downloads a pinned runtime; it
never installs project dependencies.

### Choose the workflow

Light covers a small local fix. Standard covers a feature. Strict adds
failure and recovery checks when the risk is high. Certification checks
existing work without editing it. These choices change the work plan.
Every configured project keeps its saved gates and final checks.

### The workflow for an authorized series of commits

```mermaid
flowchart LR
    S["skeleton:<br/>manifest · test runner<br/>one real test"] --> I["guided setup<br/>project gates + limits"]
    I --> F["fast run<br/>--local-changes --fast"]
    F -->|"items"| N["quality_items.py --next<br/>fix one file"] --> F
    F -->|"0 items"| K["git commit"]
    K -->|"next feature:<br/>test + code"| F
    K -->|"all features done"| R["ship report<br/>quality_loop.py --root .<br/>all twelve gates"]
    R -->|"green"| H["HAND OFF NOW"]
    R -->|"red"| N
```

### The twelve gates

| Gate | What it checks in the agent's change | Tools |
|---|---|---|
| No shortcuts | New suppression, skip, or focus markers; silent error handlers; hidden production files; edits to `.quality/` policy | none |
| Secrets | Private keys and known token formats in every touched text file | none |
| File size | A production file that crosses 600 lines, or grows while over | none |
| Folder size | A folder that crosses 10 source files, or gains files while over; tests, entry files, and migrations do not count | none |
| Comments | New comment blocks over 1 line; `@brain:`, `Why:`, or `Example:` pointers to a path that does not exist | none |
| Project checks | The repository's own lint, type, format, and build commands pass, and none can silently succeed | the repo's own |
| Tests | The suite runs once; no failed, skipped, or filtered tests; the count never drops | the repo's own |
| Coverage | Changed executable lines and branches are covered by that same test run | pinned (coverage.py, c8, cargo-llvm-cov, JaCoCo) or the runtime's own |
| Complexity | Cyclomatic, cognitive, nesting, and CRAP limits for touched functions | pinned lizard |
| Duplication | Copied code touching the change, even with renamed variables | pinned Pygments |
| Dead code | New functions nothing calls, and functions orphaned by removed callers | pinned lizard |
| Vulnerable dependencies | Known OSV advisories for added or upgraded locked packages; manifests without a lockfile | network (OSV) |

Each gate closes a way an agent can hand back a green-looking but risky
result. Examples are silencing a check, skipping or deleting tests, leaking a
key, leaving new code unexercised, and copying instead of reusing. Shortcuts,
Secrets, and Comments match known text patterns; Dead code reports exported,
decorated, and method names for review. C and C++ projects built with CMake or Meson get tests and
gcov coverage with no setup. Coverage needs setup for PHP (pcov or Xdebug)
and .NET (`coverlet.collector`); until then, like any
gate that cannot measure, it reports BLOCKED, never PASS. Policy edits and test
removal need the user's approval: `--allow-policy-change`, `--allow-test-removal`.

The work order of [SKILL.md](skills/code-discipline/SKILL.md) has thirteen
steps in three stages. The stages are adapted from Robert C. Martin's
[ub-mode](https://github.com/unclebob/ub-mode) (MIT). One line each:

Make it work:

1. Bootstrap first — guided setup and one real passing test before features.
2. Plan the smallest change; shape the data first and remove before you add.
3. Write the failing test first.
4. Build complete connections; prove real writes and read-back.

Make it right:

5. Take no shortcuts; fix the cause and ask the user before policy changes.
6. Repair until green from the report; never lower limits to get there.
7. Probe the tests, then refactor without changing behavior.

Certify and hand off:

8. Certify with the full ship report, run in the foreground.
9. Stop only on evidence; report BLOCKED with the exact missing dependency.
10. Disabled gates stay OFF; missing evidence is never a pass.
11. Commit only when authorized. Push or rewrite history only when asked.
12. When permitted, delegate by file to at most four agents and measure once.
13. Clean up worktrees and temporary files.

The [design guide](skills/code-discipline/references/quality-loop.md#readable-design-and-architecture) covers folders and comments.

**Folders follow the logic.** Each folder has one topic and is named after a
domain or a feature, not after a kind of file. The Folder size gate holds each
folder to 10 source files, and
[architecture-simplifier](#architecture-simplifier) suggests how to split a
full one. The tree stays at most about 4
levels deep.

**Comments point to the brain.** An agent does not explain code with comment
blocks. It writes the knowledge once in the project brain, `.brain/`, and
leaves one line that points to it. The Comments gate checks that the path
exists:

```js
// @brain: decisions/0007-billing-retry-policy.md
const receipt = await retry(charge, RETRY_POLICY);
```

This repository saves the Comments gate as OFF for now, because its scripts
predate the rule. See [the decision record](.brain/decisions/0001-comments-gate.md).

### Fanning out repair work

When delegation is allowed, the parent assigns disjoint files
and keeps the only measurement:

```mermaid
flowchart TB
    P["parent: items grouped by file<br/>quality_items.py --briefs 4"] --> A["up to four sub-agents<br/>each owns one file + its test"]
    A --> M["parent: rerun --local-changes --fast once<br/>the report is the evidence"]
    M --> K["git commit"]
```

Sub-agents never run `--init`, edit `.quality/`, or commit; a sub-agent's
"green" is a claim, the parent's single rerun is the evidence.

### Install and set up

Ask: "Install code-discipline here from /path/to/code-skills." The agent installs it and starts setup in the same chat. Its local command is `/path/to/code-skills/skills/code-discipline/scripts/quality --install --root .`. For GitHub installation:

```bash
curl -fsSL -H "Accept: application/vnd.github.raw+json" "https://api.github.com/repos/benrben/code-skills/contents/skills/code-discipline/scripts/install.py?ref=main" | python3 - --repo --root .
```

Globally for all repositories on this computer:

```bash
curl -fsSL -H "Accept: application/vnd.github.raw+json" "https://api.github.com/repos/benrben/code-skills/contents/skills/code-discipline/scripts/install.py?ref=main" | python3 - --global
```

Read the installed guide and finish setup now; restart later for automatic discovery. Codex reads
`.agents/skills/code-discipline`; Claude Code reads its `.claude/skills` link;
global installation creates the same paths under `$HOME`.

### Update

```bash
python3 .agents/skills/code-discipline/scripts/install.py --update-current
python3 "$HOME/.agents/skills/code-discipline/scripts/install.py" --update-current
python3 .agents/skills/code-discipline/scripts/install.py --update-all
```

The first two update this repository and the global copy (`--ref TAG_OR_COMMIT`
pins a version); the third refreshes every recorded copy. Updates preserve
repository configuration, [refresh pinned toolchains and saved HTML](skills/code-discipline/references/quality-loop.md#entrypoint-and-configuration),
and restore each `.claude/skills` link. Every skill change is also published as
`oci://ghcr.io/benrben/code-skills.code-discipline:latest`.

### Run the quality gate

```bash
.agents/skills/code-discipline/scripts/quality --root . --init
.agents/skills/code-discipline/scripts/quality --root . --local-changes --fast
python3 .agents/skills/code-discipline/scripts/quality_items.py --root . --next
.agents/skills/code-discipline/scripts/quality --root . --local-changes   # ship report for a change
.agents/skills/code-discipline/scripts/quality --root .   # ship report for a new project or an audit
```

Targeted checks never certify: `--shortcuts`, `--secrets`, `--loc`, `--folders`,
`--comments`, `--checks`, `--tests`, `--coverage`, `--complexity`, `--duplication`, `--dead-code`,
`--vulnerabilities`; `--fast` defers only the network-bound vulnerability check.
Every run prints each gate, a `To fix` list, the exact next command, and
`QUALITY_LOOP=` / `ITEMS_TO_FIX=`. Every run writes `.quality/quality-gate-report.html`
and `.quality/quality-gate-state.json`; `--html PATH` moves the HTML. Only a full run prints
`QUALITY_LOOP=PASS`. The [setup guide](skills/code-discipline/references/repository-setup.md)
covers adapters; the [loop reference](skills/code-discipline/references/quality-loop.md) covers reports and repairs.

Default limits:

| Limit | Default |
|---|---|
| Lines per production file | 600 |
| Production files per folder | 10 |
| Comment lines in one place | 1 |
| Line and branch coverage of changed lines | 90% each |
| Cyclomatic complexity per function | 10 |
| Cognitive complexity per function | 15 |
| Nesting depth per function | 4 |
| CRAP per function | 10 |
| Smallest copy that counts as a clone | 50 tokens and 5 lines |
| Executed tests | at least 1 |
| Every other count | 0 |

### Prompt for an agent: install in this repository

```text
Install the complete code-discipline skill in this repository using the
repository install command in README.md. Do not clone the code-skills repo.
Preserve existing work and quality configuration. Read repository-setup.md,
configure this repository's real toolchain, verify both scripts with
--version, then run the fast local-change loop and report the results.
```

### Verify and develop

```bash
python3 .agents/skills/code-discipline/scripts/quality --version   # 7.2.0
python3 -m venv .venv && .venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests
.venv/bin/python skills/code-discipline/scripts/quality_loop.py --root . --local-changes
.venv/bin/python skills/project-brain/scripts/brain_check.py --root .
```

Run this repository's gate with `.venv/bin/python`. The `quality` launcher
picks the first `python3` on the PATH, which lacks the pinned tools. After a
pin in `requirements-dev.txt` changes, install it again. The full gate uses
`.quality/quality-thresholds.json`. In blind A/B
rounds, v3.5 delivered 3 of 4 green hand-offs where v3.4 delivered 0 of 2;
fan-out also cleared a previously fatal 95-item report.

For a release of this repository, follow the [release check](docs/release-check.md).
Each skill has test cases in `skills/<skill>/evals/`. In `evals.json` each case
has a `setup` command, and `trigger.json` lists prompts that should and should
not start the skill. skill-creator can run both files.

## prove-it

[prove-it](skills/prove-it/SKILL.md) makes the agent stop when the work is
shown to be done, not when it looks done. It works in four steps:

**plan → test → build until it passes → proof**

The plan lists the cases in the user's words, with real values. The tests are
written first and must fail before the code exists. The build runs the
project's full checks until every one passes. The proof shows the result to
you. A problem the proof finds becomes a new test.

`break_it.py` breaks the changed lines on purpose, one at a time, and reports
each break that no test caught. It works on a copy, so your files never
change:

```bash
python3 skills/prove-it/scripts/break_it.py --root . -- python3 -m unittest
```

`proof_server.py` opens a local workspace for one feature, laid out like a
code review. It shows the changed code, a diagram of the feature, and the
tests with their runs. The proof sits beside them: screens before and after,
an API panel, or a trace across screen, API and storage. You approve or ask for changes there.

```bash
python3 skills/prove-it/scripts/proof_server.py --root . --feature <name>
```

The workspace also explains each test: its sentence, the values it checks,
and the lines it ran. The Debug tab records a test, command or scenario in
Python or JavaScript, then plays it back like a debugger. You can step forward
and back, set breakpoints, and see the values, the call stack and the checks.
A scenario can ask
for its own input values, so you can try the feature with your own data. The
feature's records live in `.proof/<feature>/` in your project.

## agent-response

[agent-response](skills/agent-response/SKILL.md) is the skill for how an
agent writes to the user. It has writing defaults adapted from ASD-STE100,
a [word list](skills/agent-response/references/words.md), and examples for
each kind of reply. A style check counts long sentences, long paragraphs, and
words from the word list:

```bash
python3 skills/agent-response/scripts/style_check.py --summary README.md skills/*/SKILL.md
```

The checker treats paired quotations as verbatim text. It uses 20 words
for common commands and 25 for descriptions. Review its guesses in context.
A count cannot prove that a text follows ASD-STE100.

## project-brain

[project-brain](skills/project-brain/SKILL.md) is the skill that keeps what a
developer needs to be effective on a project. The `.brain/` folder has three
folders with strict roles:

| Folder | Holds | Changes |
|---|---|---|
| `.brain/product/` | Current truth: personas, contracts, acceptance criteria, invariants | Edited in place |
| `.brain/decisions/` | ADRs, each with its Rejected Alternatives | Append-only; superseded, never rewritten |
| `.brain/experience/` | Scars from past failures: Trigger, What Broke, Rule | 15 lines at most; merged and pruned |

An agent reaches the code first, so the code leads it to the brain in two
ways. A record names the files it covers in an `Applies to:` line. Code that
looks strange for a reason carries one pointer line, such as
`// @brain: decisions/0004-optimistic-ui.md`. A pointer can name a file in
any of the three folders. Before an edit, the agent runs the lookup on the
files it will change and reads only what it lists. The lookup shows why each
record matched, and it says when a path is misspelled or has no record:

```bash
python3 skills/project-brain/scripts/brain_check.py --root . --for-path src/billing.py src/cart.py
```

For new work, it reads the `INDEX.md` of each folder. It
stops when the brain and the code conflict, and it proposes brain updates for
your approval instead of writing them on its own. A checker verifies the
whole brain, every pointer, and every link from your documents into it:

```bash
python3 skills/project-brain/scripts/brain_check.py --root .
```

The checker rejects empty lists of rejected alternatives. An optional
`Review by: YYYY-MM-DD` line on a product file prompts a source review.
Both checkers handle Git paths that contain non-ASCII characters.

See [this repository's decisions](.brain/decisions/INDEX.md) and
[the decision behind the brain](.brain/decisions/0002-project-brain.md).

## architecture-simplifier

[architecture-simplifier](skills/architecture-simplifier/SKILL.md) is the skill
for simplifying software architecture before coding and in existing
repositories. It applies Clean Code, deep modules, reuse discipline (DRY, AHA,
CRP, Rule of Three), and git change coupling, then hands off approved cuts to
`code-discipline`.

Run the zero-dependency analyzer to build the visual HTML report:

```bash
python3 skills/architecture-simplifier/scripts/arch_analyze.py \
  --root . \
  --html .quality/architecture-report.html
```

Python analysis follows static imports between files, including files in
the same folder. JavaScript and TypeScript follow relative imports, tsconfig
path aliases and workspace package names. Go uses module-level patterns.

A second script suggests how to split a crowded folder. It groups files that
import each other, change in the same commits, or have the same users. It only
prints the groups; it never moves a file:

```bash
python3 skills/architecture-simplifier/scripts/arch_groups.py --root . --folder src/app
```

Review unresolved imports and history
coverage before making a recommendation. Select cuts to draft a proposal.
Get approval to apply it and separate permission to commit. Rescan after edits.

Check the scope and the file counts before reading the score. A partial
scan lists omissions. With no usable sources, the analyzer exits 2 and
reports `UNSUPPORTED` without a score.

## Compare skill versions

See the [reliability comparison](evals/reliability.md) for multi-step failures,
paired agent trials, reproducible fixtures and sources.

Run the [regression cases and paired evaluation](evals/README.md) to compare
the same tasks across checkouts. Keep script results separate from live
agent results.

See the [December 2026 results](evals/2026-12-13.md) for regression counts,
paired outcomes and limits of the comparison.
