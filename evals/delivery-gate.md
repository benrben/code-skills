# Host check before delivery

Use this boundary in the host that collects an agent's files. Keep drafts
private and expose only the new destination after a successful exit.
The host must own the checker, its inputs, the destination parent and the
decision to publish. Never let the worker choose the checker or write the
published directory. Stop worker writes before collecting a draft.

Run the command in an isolated job with one publisher. Give the job a fresh
destination on a filesystem that supports directory renames. Keep both the
checker and its reference data outside the draft directory.

```sh
python3 evals/delivery_gate.py draft accepted --check /trusted/contract.py --check /trusted/behavior.py --timeout 30
```

Each Python checker gets the staged directory as its first argument and
working directory. The host runs it with isolated Python and no bytecode.
Use standard library imports or installed packages. Check the exact file
list and the task's actual contract. Exit zero, print only PASS to standard
output and leave standard error empty on success. On failure, exit nonzero
and write a short reason to standard error without exposing test data.
An absent checker, timeout, changed submission or failed check blocks
delivery. The host must treat any unsuccessful exit as blocked, including
when a stale destination already exists.

## Choose independent evidence

- Code changes need an independent behavior probe as well as the submitted
  tests. Run untrusted code in a separate sandbox. Keep hidden grading
  examples out of repair feedback.
- For a graph, derive IDs, edge direction and counts from the pinned source.
  Check every field, including isolated nodes and ties.
- For a handoff or answer, validate length, language and any required
  locators. Have a separate reviewer trace claims against the sources.
  Bind the review to the exact files and source revision. An old review
  cannot authorize a new draft.

Allow at most one repair per evaluation attempt. Keep the same checkers,
source and task for the second check. Retain the first result for comparison.
If the checks still fail, report the block. Count the attempt as incomplete.

The runner checks file bytes and relative filenames. It does not sandbox
checker execution, authenticate the caller or assess the quality of a
checker. Run in a clean environment without credentials. A check that
inspects only format cannot establish factual correctness.

For an independent text review add `--approval /trusted/review.json` to
the host command. The host should save the result of a separate review
process. Set `accepted` to the boolean verdict. Set `files` to the mapping
from every submitted POSIX path to its lowercase SHA-256 hex digest. Use
`delivery_gate.snapshot` on the exact reviewed directory. Include the
task and source evidence in that directory or pin them in host policy.
Store this record outside the draft with host-only permissions. A hash
detects mismatches but does not establish who made a review.

## Optional checks in this repository

Run these from a trusted checker and translate their exit codes to the
PASS protocol. Each helper has a separate command-line interface.

- `evals/json_contract.py ANSWER --keys NAME ...` checks the exact key set.
- `evals/graph_contract.py --root REPO --src DIR --relative-to src`
  uses the import root as the ID base. Add `--distinct-counts` for other
  reachable nodes. Use `--check FILE --keys NAME ...` for a saved report.
- `evals/time_trace.py --target ISO --zone ZONE --window SECONDS ISO ...`
  compares instants. For serial last-day checks add `--daily-key utc`
  or `--daily-key local`, with optional `--last-day` and `--failed-write N`.
