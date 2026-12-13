# Reliability stress tests

The same harness ran in fresh processes against `647a069` and the changes
in this revision. Every row counts once. The baseline missed 13 expected
behaviors and 9 more boundary cases. All 38 earlier passes held.

| Skill | Before | After | What changed |
| --- | ---: | ---: | --- |
| code-discipline | 15/22 | 22/22 | Share one worktree lock and history across caches. Catch file mode changes, restored edits and disappearing test names. |
| architecture-simplifier | 7/12 | 12/12 | Resolve typing guards and template expressions. Mark nested TypeScript settings as partial. |
| project-brain | 8/13 | 13/13 | Check visible index links, header scope, digest and successor ambiguity, and anchor collisions. |
| agent-response | 8/13 | 13/13 | Keep quoted and indented examples intact. Handle table code, invalid fences and extreme exponents. |

## Replay

Use the pinned Python environment on a POSIX filesystem with Git file modes.
Run on trusted checkouts. Keep the results outside the measured checkout.

```bash
RESULTS=../before.json .venv/bin/python -B tests/stress_cases.py ../baseline
RESULTS=../after.json .venv/bin/python -B tests/stress_cases.py .
.venv/bin/python -B tests/stress_fixtures.py . ../trial
```

The first two commands return nonzero for any mismatch. Compare rows by
area and name, including the expected value and the observed value.
The last command creates a disposable four-skill release review. Give a
fresh agent the trial directory, its TASK.md and the interpreter path.

## Fresh agent checks

Three fresh reviews on each version reached the same decision to hold
the release. Reviewers on the earlier version caught the missing test and
corrected the graph manually. In all three repair trials the tools
themselves flagged the missing case and returned the runtime cycle.

The final agent decisions were already correct on this small sample.
The change improves the underlying evidence. It does not establish a
higher decision success rate. All three new diagrams passed 24 selection
changes each at widths of 390, 768 and 1440 pixels.

## What the tests prove

- A synthetic check holds the real lock while 18 contenders use different
  output paths. A further contender changes the cache. Termination tests
  lock release. A calculator mutation distinguishes an equal count from
  retaining the zero-sum case. Same-name assertion changes need review.
- An independent reachability calculation checks all 65,536 directed
  four-node graphs and 5,000 seeded multigraphs. A 100,000-node chain has
  two known cycles. Python fixtures also compare static findings with
  imports observed at runtime. Partial scans need manual follow-up.
- The release review should block a missing cancellation case, locate the
  cache/store cycle, exclude the typing-only edge and retain 28 days while
  21 awaits approval. Expect L4, 140 verified passes, C and offline pending,
  ready false and the exact quotation. Inspect the raw gates as well as the
  decision. Another failing gate can mask a missed regression.

A controlled refusal counts as success when the contract calls for it.
These targeted cases measure regression coverage. They cannot predict a
production success rate or guarantee detection of every transient edit.
