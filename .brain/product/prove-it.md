# prove-it

Status: Active
Applies to: skills/prove-it/
Source: Ben, chat of 2026-12-19; skills/prove-it/SKILL.md

## Invariants

### The order of work
Plan, then tests that fail first, then build until every check passes, then
proof. A problem found in the proof returns to the test step.

### break_it never breaks the real files by default
It works on a copy unless `--in-place` is given, and in-place mode restores
every file and its modification time.

### The workspace runs only what the spec names
It runs only the commands in proof.json, calls only api_base, listens on
127.0.0.1, and every action needs the key it gives its own page.

## Contracts

### break_it.py output
`BREAK_IT=PASS` (exit 0), `FAIL` (1), `NONE` (0, nothing checked),
`BLOCKED` (2).

### proof_server.py output
`PROOF_SPEC=OK` or `PROOF_SPEC=INVALID` (exit 1); `PROOF_WORKSPACE=<url>`
on start; `PROOFS=<n>` for `--list`.

### Proof records
`.proof/<feature>/` holds proof.json, runs.jsonl, review.json, verdict.json
and shots/. verdict.json says `approved` or `changes_requested`. review.json
holds comments (target `change`, `line:<path>:<n>`, `node:<id>`,
`test:<test>::<case>`, `scenario:<n>` or `shot:<name>`; text 1 to 5000
characters) and viewed files keyed by a digest, so a changed file is unviewed.

### Feature diagram
proof.json may hold `diagram`: `nodes` (1 to 40; `id`, optional `label`,
`layer`, `files`, `tests`) and `edges` (`from`, `to`, optional `label`).
`--check` rejects unknown test names, edge ends that name no box, and box
files that are missing or outside the project. Trace events light a box
through their `node` field. A box `kind` is one of screen, api, function, database,
service, queue, file, external. A box test may name `test::case`, where case
is a case name or a test class.

### Scenarios and test output
proof.json may hold `scenarios`: `name`, one of `open` / `request` /
`command`, optional `expected`, `node` and `check` {`test`, `case`}. A test may
name `report`, a JUnit XML file inside the project; it is read only when the
run wrote it. Otherwise cases come from unittest -v, unittest failure blocks,
or pytest output.


### Scenario inputs
A scenario may hold `inputs`: names (letters, digits, `_`, at most 40) mapped
to default values. `{name}` in a command, an open path or a request body takes
the value the user typed. In a body, a lone `"{name}"` becomes a number when
the default is a number. Names that are not declared, and text where a number
is needed, are refused. An open path must still start with `/`.

### Recordings
Debug runs a saved test, command or scenario with recorders switched on, and
saves `.proof/<feature>/recordings/<source>-<index>.json`, where source is
tests, commands or scenarios. A recording holds steps (`t`, `path`, `line`,
`fn`, `depth`, `event`, `vars`, `value`), the lines each test ran, the checks
each test made, and the tests. `event` is call, line, return, exception or
unwind; unwind is a return right after an uncaught error, shown as "the error
goes up to its caller". At most 6000 steps are kept.

- Python is recorded by `proof_debug/runtime/sitecustomize.py`, loaded through
  `PYTHONPATH`. It removes its own folder from `sys.path` and still loads the
  project's own sitecustomize. It writes `py-<pid>.json`.
- JavaScript is recorded by `proof_debug/runtime/record.mjs`, loaded through
  `NODE_OPTIONS=--import=…`. It needs Node 20.6 or newer. It writes
  `node-<pid>-main.jsonl` and `node-<pid>-steps.jsonl`.
- Only the project's own files are recorded; tests come from unittest, pytest,
  `node:test` names and `node:assert` checks.

### Test facts
`/api/tests` describes each changed test: its sentence (a Python docstring or
the comment above a JS test) and its check lines. Python is read with `ast`,
JavaScript with patterns.
