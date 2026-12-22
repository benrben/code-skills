# Scoped file analysis

Keep a private record for each claim about the graph. Record the file, the
revision, the scanner input and the result you saw. A changed file makes
its record stale.

When a result is disputed, find the import pair that decides it. Read that
pair in source before you reject the result. To repair an output, change
only the part that failed. Then rerun the failed check and each check that
passed before. Report a block for any required field you cannot produce.

For a narrow request, use only the requested scope and output. Skip HTML
and refactoring unless requested. Resolve the delivery path before changing
directories. A sibling file belongs in the named directory’s parent.

For direct Python file imports, run this read-only command first.
`<skill-directory>` is the folder that holds `SKILL.md`.

```bash
python3 <skill-directory>/scripts/arch_direct.py --root <repo> --src <import-root>
```

It prints JSON to stdout and scans the Python files under one import root.
Hidden folders, virtual environments and dependency or build folders such as
`node_modules` and `dist` are skipped. Exit code 2 comes with one line that
names the problem, such as a file that cannot be parsed.

Convert every scanner path to the requested ID before graph calculations.
For relative paths use `Path(id).relative_to(import_root).as_posix()`
when both paths are repository-relative. Round-trip every saved ID back
to its source. Check the exact requested field types, including maps
versus lists of pairs.

Each distinct pair counts once in `edge_count`. A named
submodule takes precedence over its package. Self and implicit parent
edges are excluded.

Check these assumptions against the request. Inspect local imports for
aliases, missing modules or dynamic loading. For advice, verify the caller
and target in source. Name the behavior at risk and a specific check to run
before editing.

Use the scanner's `imports` as the input to every graph calculation.
An unfiltered AST walk can reintroduce type-only edges. If another parser
disagrees, inspect the differing pairs in source before proceeding.

```python
# Load the scanner's JSON output into report.
before = {path: set(deps) for path, deps in report["imports"].items()}
assert sum(map(len, before.values())) == report["edge_count"]
after = {path: deps.copy() for path, deps in before.items()}
```

For a proposed migration, apply changes to `after` only.
Verify the exact added and removed pairs. Recompute reachability and
components on the new graph. For simple paths, keep visited nodes per path
and stop at the target. Check counts independently by traversing the
reversed graph from the target.

For minimum cuts, rule out smaller sets
and check all ties against protected edges. State any search limit.

Reopen the requested destination. Check the exact requested keys, types,
sorting and path base. Leave diagnostic fields out of a closed schema.
Check isolated files and ties. Verify identifiers remain unique before
shortening paths.
