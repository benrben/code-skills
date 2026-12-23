---
name: architecture-simplifier
description: Use whenever code is too complex, hard to change or tangled, has circular imports, too many layers or thin wrappers, or a folder with too many files, and when the user asks to clean up the structure, audit the architecture or review a design before coding, even if they never say architecture. Finds import cycles, pass-through wrappers and wrong reuse, ranks the cuts, and refactors only approved cuts, one at a time. A full audit adds a visual HTML report with before-and-after maps; a narrow question gets a direct answer.
---

# Architecture simplifier

For a design proposal, read [plan review](references/plan-review.md).
Challenge speculative boundaries before coding, while a cut is still cheap.
For existing modules, audit coupling and check each proposed change before
editing.

A full audit produces the visual HTML report. For a narrow request about
files, imports or a graph, read [scoped file analysis](references/scoped-analysis.md).
Use only the requested scope and output, and answer directly. Skip HTML and
refactoring unless the user asks for them. A full report would bury the
answer the user asked for.

## Core principles

Read [principles and reuse](references/principles.md) for the full framework.
Keep business rules independent of I/O, so you can test them without a
database or a server. Prefer a small interface over pass-through layers.
Share business rules at once. Wait for three uses before you extract a
technical helper, because two similar pieces of code often grow apart.
Inline misleading abstractions.

Group by feature and point dependencies toward stable policy. Investigate
cycles and files that change together. A static edge is an inference
until you check it against source. The scanner reads import text and does
not run the code. Try to disprove an edge with a type-only import or a
runtime branch.

A boundary that looks useless can exist for a reason that the code does
not show. Before you propose a removal, run the project-brain lookup on the
files it touches and read what it lists. If the project-brain skill is not
installed, do the lookup by hand. Read the `INDEX.md` files in `.brain/`
and open the records they list. Match each record's `Applies to:` line to
the files, and follow any `@brain:` comment in them. A project with no
`.brain/` folder has no records to check.

## Audit workflow

Run these five steps in order for an existing codebase:

1. **Measure structure.** Run the analyzer from the target repository's root.
   `<skill-directory>` is the folder that holds this file:

   ```bash
   python3 <skill-directory>/scripts/arch_analyze.py \
     --root . \
     --html .quality/architecture-report.html
   ```

   Add `--json path.json` when you also want the raw metrics. Add `--src dir`
   to scope the scan to one source root. The report is generated output, so
   keep it out of version control.

   Check the reported scope first, because a score over the wrong scope
   misleads. The denominator counts supported files and recognized
   unsupported source types within that scope. Tests and generated folders
   are excluded. Use `--src .` to include other source roots.

   - `UNSUPPORTED` means no usable source. The CLI exits 2 and JSON has
     `baseScore: null`. Check the path, language, and syntax before proceeding.
   - `PARTIAL` means some files were skipped. Name the omissions with any
     score. Check `coverage.parseErrors`, `coverage.unresolved` and
     `coverage.unsupported` in JSON. Report missing history or insufficient
     co-change evidence as unknown, with the reason the summary gives. An
     unresolved local import can close a cycle that the scan cannot see.
     Verify each one before you claim a boundary is acyclic.
   - `Layer rules:` names files where the project checks its own layer
     order, such as a layer test or an import-linter contract. Read them
     before step 2. They can allow an upward import on purpose, with a
     reason. Report such a cycle as known, not as a new defect.
   - A cycle marked "closes only through imports inside functions" cannot
     break loading. It is a medium lead. Check whether the code keeps those
     imports on purpose before you propose a cut.
   - `OK` describes the scan scope. A score estimates structural issues. It
     counts only what the scanner measures. Never treat 100 as proof of a
     sound design.
2. **Verify every lead.** Static metrics point to suspects, not proof. Read
   the flagged modules. A metric cannot tell whether a wrapper is a public
   contract or whether a shared helper holds a true business rule. Check
   both in code.

   When the project has a `.brain/` folder, run the project-brain lookup on
   the flagged files and read what it lists. Drop a cut that brings back a
   rejected alternative, breaks a product rule or removes a guard from a
   past failure. If you keep such a cut, show the conflict in the report.

   Put your findings on the cards. Run the analyzer again with
   `--reject ID=REASON` for each cut you ruled out, and `--note ID=TEXT` for
   what you confirmed. A rejected cut stays visible with its reason, and the
   user cannot select it. The score does not change.
3. **Refine the visual report.** Keep the report visual and light on prose.
   Show the current map, conceptual preview, observed score, ranked cuts, and
   reuse quadrant. Open or hand off the HTML file with a clickable link.

   The user selects cuts in the report. Try it with no selection, a subset
   and all cuts. Show only the affected modules for a subset. The preview
   is a prediction, not a measurement. After the cuts are made, rescan the
   same scope. Compare the observed cycles, wrappers and remaining risks
   with the preview.
4. **Pause for approval.** Record verified, rejected and proposed IDs
   against the reviewed revision. Then an approval cannot carry over to
   code that changed after the review. A selection in the report, a pasted
   plan or an old approval never authorizes work. Only the user's current
   approval of the reviewed cuts does. Check caller, recovery and contract
   risk. Ask which cuts to apply unless the user asked for one-step
   execution.

   Before you edit, repeat the scan with `--check-cut ID` for each approved
   cut and the same `--src` and `--no-git` options. This confirms that the
   cut still fits the current code. Exit code 1 names the reason:

   - `STALE` means the ID is gone, so the inputs changed. Review the cut again.
   - `INCOMPLETE` means the scan has gaps. Check the files it lists by hand.

   An ID covers the whole scan, so the first applied cut makes the other IDs
   stale. Rescan after each cut and find the next one by its title. Its
   approval holds only if your last cut did not change the code it describes.
   If it did, ask again.

5. **Refactor through `code-discipline`.** Apply approved cuts one at a
   time, so a failure points to one cut and you can undo it alone. If the
   `code-discipline` skill is not installed, do the same steps by hand. Run
   the project's own tests and checks after each cut in place of its
   quality gate.
   - Pin current behavior with tests first. Then you can show that the cut
     changed no behavior.
   - Change structure only. Ship behavior changes separately, because a
     mixed change hides which part caused a failure.
   - Run the `code-discipline` quality gate until green.
   - When the cut passes the brain's blast radius filter, propose an ADR.
     Write it only after the user approves. When it reverses an older ADR,
     supersede the old one.
   - Recheck the original behavior and structural goal. Record the observed
     change. Commit only with separate authorization, because approval of a
     cut is not approval to commit. Otherwise keep each cut independently
     reviewable.

## Split a crowded folder

Use this when a folder holds too many files, or when the Folder size gate of
code-discipline fails. The script suggests sub-folders from four kinds of
connection, strongest first:

1. One file imports the other.
2. The files change in the same commits.
3. The same files import them.
4. Their names start alike. This only breaks ties.

```bash
python3 <skill-directory>/scripts/arch_groups.py --root . --folder src/app
```

Leave out `--folder` to see every crowded folder. Add `--limit N` for a
limit other than 10, or `--json` for data. The output lists each group with its
connections, the files that many others use, and the files with no clear group.
The script never moves a file.

Treat each group as a lead, not a decision. In tests on real projects,
about half to nine in ten of the suggested pairs matched the folders people
had chosen. Then:

1. Read the files of a group and name its topic. Name the folder for the
   domain, not for a kind of file. A folder such as `utils/` collects
   unrelated code. When you find no topic, do not make the folder.
2. Keep files that many others use where they are, or give them a folder
   named for what they provide. They belong to no single group.
3. Show the proposed folders and get approval. Keep framework folders flat,
   because a framework can expect files at fixed paths.
4. Move one group at a time through `code-discipline`, or by hand as in
   step 5. Update the imports, run the tests, and change no behavior.

## Honest limits

Python imports use the standard syntax tree. Check aliases, rebinding
and runtime branches before acting on a typing guard. The scanner retains
both branches when it cannot determine the condition. The analyzer checks cycles
between modules and between files inside each Python module. JavaScript and
TypeScript use pattern matching for relative imports, re-exports and
`require` calls. The analyzer resolves file extensions and directory indexes.

An absolute Python import is local when a scanned file answers it from an
import root. A name that Python itself ships, such as `logging`, means the
standard library. Folders that Git ignores and virtual environments are
skipped.

Names in JavaScript and TypeScript follow the project's own settings. Each
file uses the closest `tsconfig.json` or `jsconfig.json` that covers it. The
analyzer applies `extends`, `baseUrl`, `paths` and `references`. It also finds
workspace packages from npm, yarn, pnpm and lerna, and `#name` imports. When a
package points to build output such as `dist/index.js`, the edge goes to the
matching source file.

A local name that leads nowhere stays in `coverage.unresolved`, and the scan
is partial. These entries need a check by hand:

- A config that `extends` names and that is not on disk, such as a generated one.
- A build output that has no source file of the same name.
- A `.vue` or `.svelte` file, because the scan does not read those.

Some links leave no trace in the scan, so check them by hand. An alias can be
set only in a bundler config. A dynamic import can compute its name, and a path
can depend on the running program. Go analysis works at module level.

The analyzer script measures import cycles, fan-in, fan-out, instability,
thin pass-through files, folder layout, and git change coupling. It cannot
judge whether two similar functions share one business rule or whether a
wrapper is a public API. Always verify those in code before cutting.
