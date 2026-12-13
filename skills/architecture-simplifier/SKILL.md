---
name: architecture-simplifier
description: Audit a codebase or review a design plan to cut accidental complexity, break import cycles, remove thin wrappers, and discipline code reuse. Produces a visual HTML report with before-and-after maps, then hands off approved refactors to code-discipline one cut at a time.
---

# Architecture simplifier

Simplify software structure before you write code and after a codebase grows.
This skill works one level above `code-discipline`. It targets modules,
boundaries, dependencies, and reuse. It hands off approved refactors to
`code-discipline` for safe execution.

## When to use this skill

Use this skill in two situations:

- **Plan review (before coding):** A proposed design adds layers, services,
  interfaces, or shared packages. Read [plan review](references/plan-review.md)
  and cut every speculative boundary first.
- **Codebase audit (existing code):** Modules feel tangled, small edits touch
  many folders, or wrappers slow down work. Run the analyzer, inspect the
  suspects, and build the visual report.

## Core principles

Apply six principles from Clean Code and software architecture. Read
[principles and reuse](references/principles.md) for the full framework and
sources.

1. **Cut accidental complexity.** Keep business rules unbraided from I/O,
   frameworks, and mutable state.
2. **Prefer deep modules.** Hide real work behind a small interface. Delete
   pass-through wrappers and single-use layers.
3. **Discipline reuse.** Extract shared business rules now (knowledge DRY).
   Wait for three uses on technical helpers. Inline flag-ridden wrong
   abstractions (AHA).
4. **Keep dependencies one-way.** Allow zero import cycles (ADP). Depend
   toward stable policy (SDP).
5. **Group by feature, keep the core pure.** Organize folders by domain or
   feature, not by file kind (`utils/`, `helpers/`, `services/`).
6. **Follow change history and delete safely.** Use git co-change to spot
   hidden coupling. Check why a boundary exists before removing it
   (Chesterton's Fence). Read every `@brain:` pointer target in the flagged
   code first; a recorded reason is the fence.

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
   `.brain/` folder, read its `INDEX.md` files and the matching ADRs. Drop a
   cut that brings back a rejected alternative, or show the conflict in the
   report.
3. **Refine the visual report.** Keep the report visual and light on prose.
   Show the current map, conceptual preview, observed score, ranked cuts, and
   reuse quadrant. Open or hand off the HTML file with a clickable link.

   Exercise no selection, a subset and all cuts. Show only the affected
   modules for a subset. A diagram is a hypothesis. Rescan the same scope
   after execution and compare observed cycles, wrappers and remaining risks.
4. **Pause for approval.** Treat analyzer findings as candidates. Record
   verified, rejected and proposed IDs against the inspected revision and
   affected source. Selection only creates a proposal. A pasted plan or old
   approval grants no new authority. Recheck approvals against the current
   diff and invalidate any whose relevant inputs changed.

   Rerun the same
   analyzer command with `--check-cut ID` for each approved ID before editing.
   A changed scope, source or dependency needs a new review. Confirm
   partial scans manually. The check never grants authorization.

   For a four-skill release, use the joint check in code-discipline.
   It scans from the repository root and checks the agreed cycle limit.

   For each cut,
   check one way it could harm callers, recovery or a public contract.
   Ask which cuts to apply unless the user
   explicitly asked for one-step audit and simplify.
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
