# Controlled incident replay

Keep the experiment separate from any decision to write memory. Reproduce
an observed failure, identify a minimal test and add at least one control
that must pass before and after the fix. Use a trusted external Python
unittest file. It reads the exported checkout from the TARGET_ROOT
environment variable. Test names start with `regression.` and include the
class and method. `<skill-directory>` is the folder that holds `SKILL.md`.

```bash
python3 <skill-directory>/scripts/compare_incident.py --root /path/to/repo \
  --before BROKEN_SHA --after FIXED_SHA --suite /path/to/repro.py \
  --case regression.Invoice.test_credit --incident billing-42
```

The program runs the same suite against two temporary Git exports. It
leaves local edits alone. It rejects changed case sets, skipped tests,
errors, absent controls and any failing candidate case. A blocked run
names the test and its error. A successful
receipt identifies both revisions and the exact suite bytes.

It permits
a proposal only. The runner executes trusted code and provides file
isolation only. Dependencies and submodule contents need separate setup.

Keep this record with the review.

| Field | Required evidence |
| --- | --- |
| Trigger | Smallest input and affected scope |
| Failure | Prior result and observed consequence |
| Correction | Proposed rule or executable regression |
| Proof | Receipt, passing controls and full project checks |
| Approval | Named decision and scope, recorded separately |
| Follow-up | Replay on recurrence and before consolidation |

Prefer an executable regression test. Propose an experience entry only
for a decision automation cannot enforce. Track recurrences against the
same incident ID. Reopen if the lesson stops distinguishing the two
outcomes. Never auto-promote a finding to policy or rewrite history.
