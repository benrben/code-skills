# architecture-simplifier

Status: Active
Applies to: skills/architecture-simplifier/
Source: skills/architecture-simplifier/SKILL.md, commits d3c70b6, 1a1ded5, cd672f3, 37a9655, 65d10d2, 066366b; the user, 2026-12-19, after the FactoryAnything audit

## Personas

### Developer or agent before coding

Has a design plan that adds layers, services, or shared packages. Wants the
speculative parts cut while they are cheap.

### Maintainer of a grown codebase

Feels that small edits touch many folders. Wants a visual map of what to cut,
ranked by value and risk.

## Invariants

### Metrics are leads, not proof

The analyzer flags suspects. The agent reads the flagged code before it
proposes a cut. It checks whether a wrapper is a public contract, and whether
a shared helper holds a business rule.

### Approval before any cut

The agent asks which cuts to apply, unless the user asked for a one-step
audit and simplify.

### Cuts go through code-discipline

Each approved cut is applied alone. Tests pin the behavior first. The
agent checks behavior and rescans the scope after each cut. A selection
drafts a proposal. Approval applies to the reviewed change. Verify the
inputs again if they drift. Bind cut IDs to the scanned source and graph.
A matching ID verifies freshness only. Joint verification checks the cycle
limit on a complete scan. Commit only with separate authorization.

Treat static edges as inferences and try to disprove them against the source before approving a structural change.

### Modules by place

A module is a top-level folder of the source root. Top-level files form
`root`, the entry layer. A top-level file that a package imports is shared
code, not entry code. It becomes a module of its own, named by its file
(`toolkit.py`).

A real cycle through such a file is still found. A project with only
top-level files keeps one `root` module. Source: the user, 2026-12-19.

### Local imports start at a module

An absolute Python import is local only when a scanned file answers it from
an import root. That is a folder that Python can have on its path, and never a
package. `alembic.runtime` is not the local `runtime/`. A name that
Python itself ships means the standard library. The exception is a file right
beside a script in an import root, because Python reads that file first.

A Go path under its `go.mod` is local only when its first part is a module.
Without a `go.mod`, and for unresolved script paths, the module name can
sit anywhere in the path. Source: the user, 2026-12-19; commit 066366b.

### Script names follow the project's own settings

A JavaScript or TypeScript import means what the project's settings say.
Source: SKILL.md, "Honest limits"; scripts/script_projects/.

- Config: each file uses the closest `tsconfig.json` or `jsconfig.json` that
  covers it, also through `references`. `extends` works as in TypeScript: the
  later value wins, `paths` is replaced whole, and each path starts at the
  config that defines it.
- Workspace packages: a package name leads to its source. A path to build
  output, such as `dist/index.js`, leads to the source file of the same name.
  The pnpm lockfile beats a guess from versions.
- Gaps: a local name that leads nowhere is listed in `coverage.unresolved`. A
  wrong edge is worse than a listed gap. Outside packages are not listed.

Compare a change to these rules with the TypeScript compiler on real
repositories, because small samples miss the wrong edges.

### A missing import makes the scan partial

A local import that no scanned file answers is listed in
`coverage.unresolved`. It counts only when the gap is certain. A folder
without `__init__.py` can share its name with a library. A module can also
exist on disk outside the scan. Neither is reported.
Source: commit 066366b.

### Installed and ignored code is not scanned

The scan skips hidden folders, dependency and build folders, untracked files
that Git ignores, and every folder that holds a `pyvenv.cfg`, whatever its
name is. Source: commit 066366b.

### Imports inside functions

An import inside a function runs when the function is called, not when the
module loads, so it cannot break loading. The scan still counts it as a
dependency. A class body runs at load time. Source: the user, 2026-12-19.

### Zero dependencies

The analyzer uses only the Python standard library. Source: commit d3c70b6.

### No evidence, no score

A score needs usable source. When the scan finds none, the status is
`UNSUPPORTED`: the command exits 2 and JSON has `baseScore: null`. When the
scan skips some files, the status is `PARTIAL`, and any score comes with the
omissions named. A score of 100 means the scanner found nothing it measures.
It is not proof of a sound design.
Source: SKILL.md, "Audit workflow"; commit 37a9655.

### Detector thresholds

A detector flags a problem only when two signals agree. Source: commits
1a1ded5, cd672f3.

- Git coupling: at least 6 shared commits and a 60% ratio. The pair also
  needs 1.5 times the shared commits that chance predicts from how often
  each module changes. A module that changes in nearly every commit pairs with
  everything by chance. A commit that touches 8 or more modules is a bulk
  sweep and is ignored.
- Git history: the scan reads the last 500 commits. With fewer
  than 30 commits that touch the scanned source, coupling is unknown. With
  enough history and no pair, it is 0.
- God hub: fan-in of 6 or more and fan-out of 6 or more. The two signals
  together keep entry layers and composition roots out, because their
  fan-in is low. No list of names exempts a module.
- Grab bag: a folder with a grab-bag name, such as `utils`, needs a second
  signal. It is flagged with 8 or more files. It is also flagged with 5 or
  more files, fan-in of 3 or more and fan-out of 1 or more.
- Dominant module: the scan needs at least 3 modules and 50 files. A module
  is flagged when it has at least 50 files and more than half of all files.
  The finding names the folder inside it that holds the bulk. Independent
  parts with no imports between them are not flagged.
- Cycle cuts: upward back-edges come first, meaning an edge from a stable
  module to a less stable one. Among equals, fewer imports come first.
- Cycles that close only through imports inside functions: medium, and the
  finding says so. The weight is 6 plus the cycle size, at most 20. A
  cycle with a load-time cycle inside it stays high. This holds for module
  cycles and for file cycles inside a module.
- Layer rules: a file counts when its name and its content both say so. A
  layer test needs "layer", "architecture" or "boundar" in a test file name
  and both "import" and "layer" in its text. An `.importlinter` file needs
  "layers". A `setup.cfg`, `pyproject.toml` or `tox.ini` needs
  "importlinter" and "layers". A `.dependency-cruiser` file needs
  "forbidden". Hidden folders and dependency folders are skipped.
- Zone of Pain: a stable, concrete module with 8 or more commits. Config,
  types, and schema modules are exempt.
- Flag arguments: 2 or more positional booleans, or 3 or more in total.
- Exclude typing-only imports. Respect aliases, local overrides and negation.
  Count runtime imports in template expressions.

## Contracts

### Direct Python imports

For a scoped file graph, `scripts/arch_direct.py --root <repo> --src <dir>`
reports local imports, edge count, incoming counts and cyclic components.
It uses repository-relative paths and prefers explicit submodules over
implicit package loads. This view leaves the normal audit unchanged.

Evaluate compound boolean guards when the runtime result is certain.
Keep both possibilities for unknown conditions. For migrations, verify
edge changes and cross-check path counts independently.

### Analyzer command

`scripts/arch_analyze.py --root <repo>` takes `--src <dir>`, `--html <path>`,
and `--json <path>`. It prints the score and `ARCH_CUTS=n`. When the project
checks its own layer order, it prints `Layer rules:` with the files, and JSON
lists them in `coverage.layerRules`. Each cycle finding then says to read
them first.

When git coupling is unknown, the summary gives the reason.
`coverage.gitStatus` is `disabled`, `unavailable`, `too little` or
`available`. `coverage.gitSourceCommits` counts the commits that touch the
scanned source.

A `--root` or `--src` that does not exist exits 2.
Source: SKILL.md, "Audit workflow"; commit 066366b.

### Review verdicts on cuts

`--reject ID=REASON` keeps a cut in the report with its reason, and the user
cannot select it. `--note ID=TEXT` shows a finding from the review. Neither
changes the score or the ID. An ID that is not in the scan, or an empty text,
exits 2.

`--check-cut ID` exits 1 with the reason when a cut cannot go ahead:

- `STALE`: the ID is gone, because the code or the scan options changed.
- `INCOMPLETE`: files or imports are missing from the scan. The message names
  up to five of them.

An ID covers the whole scan, so the first applied cut makes the others stale.
Source: SKILL.md, "Audit workflow"; commit 066366b.

### Suggested folder groups

`scripts/arch_groups.py --root <repo>` takes `--src <dir>`, `--folder <dir>`,
`--limit <n>` and `--json`. It groups the files of a full folder by imports,
shared commits, shared users and names, and ends with `ARCH_GROUPS=n`. It
names the files that many others use and those with no clear group. It never
moves a file. The audit names the groups in its crowded-folder finding.
Decision: [0010](../decisions/0010-folder-size-gate.md).

## Acceptance Criteria

### A visual report

Given an audit, when the analyzer finishes, then the HTML report shows four
parts. Show the current map and selection preview, current heuristic score,
ranked cuts and reuse quadrant. A rescan measures the actual impact.
Missing history yields unknown coupling. Unresolved local imports make the
scan partial. Source: SKILL.md, steps 1 to 5.

### Scoped graph output

Use the requested path base on both passes. Check closed keys and original
file or edge membership against the scan. Verify transformed graphs and
ordering independently.
Exclude self-reachability from distinct pairs, even through cycles.
