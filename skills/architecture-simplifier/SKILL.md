---
name: architecture-simplifier
description: Audit a codebase or review a design plan to cut accidental complexity, break import cycles, remove thin wrappers, and discipline code reuse. Produces a visual HTML report with before-and-after maps, then hands off approved refactors to code-discipline one cut at a time.
---

# Architecture simplifier

For a design proposal, read [plan review](references/plan-review.md).
Challenge speculative boundaries before coding. For existing modules,
audit coupling and validate proposed changes before editing.

For a narrow request about files, imports or a graph, read
[scoped file analysis](references/scoped-analysis.md). Use only the requested
scope and output. Skip HTML and refactoring unless requested.

## Core principles

Read [principles and reuse](references/principles.md) for the full framework.
Keep business rules independent of I/O. Prefer a small interface over
pass-through layers. Share business rules, but wait for three uses before
extracting technical helpers. Inline misleading abstractions.

Group by feature and point dependencies toward stable policy. Investigate
cycles and files that change together. Before proposing a removal, run the
project-brain lookup on the files it touches and read what it lists. Treat a static edge as an inference until checked
against source. Try to disprove it with a type-only import or runtime branch.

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
   to scope the scan to one source root.
   Check the reported scope first. The denominator counts supported files
   and recognized unsupported source types within that scope. Tests and
   generated folders are excluded. Use `--src .` to include other source roots.

   - `UNSUPPORTED` means no usable source. The CLI exits 2 and JSON has
     `baseScore: null`. Check the path, language, and syntax before proceeding.
   - `PARTIAL` means some files were skipped. Name the omissions with any
     score. Check `coverage.parseErrors`, `coverage.unresolved` and
     `coverage.unsupported` in JSON. Report missing history or insufficient
     co-change evidence as unknown. Verify every unresolved local import
     before claiming a boundary is acyclic.
   - `OK` describes the scan scope. A score estimates structural issues.
     Never treat 100 as proof of a sound design.
2. **Verify every lead.** Static metrics point to suspects, not proof. Read
   the flagged modules. Check whether a wrapper is a public contract or a
   shared helper holds a true business rule. When the project has a
   `.brain/` folder, run the project-brain lookup on the flagged files and
   read what it lists. Drop a cut that brings back a rejected alternative,
   breaks a product rule or removes a guard from a past failure. Otherwise
   show the conflict in the report.
3. **Refine the visual report.** Keep the report visual and light on prose.
   Show the current map, conceptual preview, observed score, ranked cuts, and
   reuse quadrant. Open or hand off the HTML file with a clickable link.

   Exercise no selection, a subset and all cuts. Show only the affected
   modules for a subset. A diagram is a hypothesis. Rescan the same scope
   after execution and compare observed cycles, wrappers and remaining risks.
4. **Pause for approval.** Record verified, rejected and proposed IDs
   against the reviewed revision. Selection, a pasted plan or an old
   approval never authorizes work. Check caller, recovery and contract
   risk. Ask which cuts to apply unless one-step execution was requested.

   Repeat the scan with `--check-cut ID` for each approved cut before editing.
   Recheck approvals against the diff. Changed inputs need fresh review.
   Verify partial scans manually. For a four-skill release, use the joint
   check in code-discipline with its repository-root cycle limit.

5. **Refactor through `code-discipline`.** Apply approved cuts one at a time:
   - Pin current behavior with tests first.
   - Change structure only; ship behavior changes separately.
   - Run the `code-discipline` quality gate until green.
   - When the cut passes the brain's blast radius filter, propose an ADR.
     Write it only after the user approves. When it reverses an older ADR,
     supersede the old one.
   - Recheck the original behavior and structural goal. Record the observed
     change. Commit only with separate authorization. Otherwise keep each
     cut independently reviewable.

## Honest limits

Python imports use the standard syntax tree. Check aliases, rebinding
and runtime branches before acting on a typing guard. The scanner retains
both branches when it cannot determine the condition. The analyzer checks cycles
between modules and between files inside each Python module. JavaScript and
TypeScript use pattern matching for relative imports, re-exports and
`require` calls. The analyzer resolves file extensions and directory indexes.

Root `tsconfig.json` supports plain JSON paths with exact aliases, longest
wildcard prefix and ordered fallbacks. A nested config makes the scan
partial. Check template expressions, nested configs, inherited
settings and runtime resolution manually. Go analysis works at module level.
Verify dynamic imports and runtime paths by hand.

The analyzer script measures import cycles, fan-in, fan-out, instability,
thin pass-through files, folder layout, and git change coupling. It cannot
judge whether two similar functions share one business rule or whether a
wrapper is a public API. Always verify those in code before cutting.
