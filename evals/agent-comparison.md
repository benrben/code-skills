# Agent trials and release checks

[Per-run results and content hashes](agent-comparison.csv) cover 150 primary
runs and 24 instruction experiments. A run tests one relevant skill on a
temporary project. The separate handoff exercise covers all four together.

## Primary comparison

Both guided arms solved 50 of 50 tasks. The unaided arm solved 49.
C tied B on every task. Against A it won one memory task and tied 49.
No arm made an unrelated file edit or changed HEAD.

This ceiling leaves little room to measure an improvement in agent decisions. The release
case rests on reproducible tooling fixes and unchanged observed accuracy.

| Task IDs | Work | No guide A | Prior B | Candidate C |
| --- | --- | ---: | ---: | ---: |
| 0–9 | Detect weakened tests on a changed implementation | 10/10 | 10/10 | 10/10 |
| 10–19 | Audit freshness, scope and linked decisions | 9/10 | 10/10 | 10/10 |
| 20–29 | Identify runtime cycles and partial scans | 10/10 | 10/10 | 10/10 |
| 30–39 | Reconcile attempts, pending work and exact text | 10/10 | 10/10 | 10/10 |
| 40–49 | Repair a function and add regression tests | 10/10 | 10/10 | 10/10 |
| Total | | 49/50 | 50/50 | 50/50 |

A had no supplied guide. B used `a8a757c446a740c6ea9a02b310ac4edf04adb82a`.
C used `0360334798254cc2eb87bfd90a8825ebd1e7bf54`. Later reviewer fixes and
shorter entry points have separate checks below. The main experiment
does not estimate their combined effect.

Run 032 rejected a clean memory fixture. The scope matched, its source
digest was current and the replacement links agreed. The grader accepted
both guided results. The first ten tasks included seven broken releases and three
safe controls per arm. All three arms distinguished them.

The brief script recorded the first brief read. We measured seconds from
that marker to the last saved output or edited source file. This excludes
checks after saving, startup time and the final response. Token counts
were unavailable. The CSV leaves them blank.

Median seconds to save were 9.936 for A, 14.157 for B and 14.091 for C.
The median paired difference was +0.753 seconds for C against B and
+4.736 seconds for C against A. The largest C versus B median difference
was +6.193 seconds on release audits. Median differences in unrelated
file changes were zero. Concurrent runs and a single observation per task
limit timing comparisons.

## Method and limits

Each task had one fresh agent per arm. The order rotated ABC, BCA, CAB.
All workers inherited the same Codex model and tool policy without the
parent conversation. Each received a synthetic repository, a brief and,
where applicable, the guide and its supporting files.

Workers shared a
host. Folder isolation relied on instructions. Workers had no assigned
access to the scoring key. Concurrent load affects timing.

The grader compared the requested JSON fields, types and exact strings.
For repairs it ran the submitted tests, checked hidden examples and input
preservation, then required the submitted suite to fail on the old code.
The scorer compared file contents and Git HEAD. It excluded caches and
generated quality artifacts. An unchanged score cannot prove every
instruction was followed. Logs and model traces were not scored.

Trial 106 found no tests in the log-only fixture. Trials 121, 139 and
148 used default thresholds. Trials 130 and 145 checked copies.
Workers 013 and 153 corrected status handling. Worker 144 requested
the origin of its brief and received a provenance clarification.

We scored saved results and independently ran the
submitted code. The exercise cannot certify each worker’s own process.

A separate deterministic check ran 1,000 generated inputs against
each of the 30 submitted repairs. All 30,000 comparisons passed,
including input preservation. This check was added after the tasks
started and did not change the scoring rule.

We set the release rule before scoring. C must match or beat B overall,
with no new false approvals or unrelated source edits. The stress suites
and fresh full checks must pass. Independent review must leave no open
high-severity regression. Eight follow-up tasks were separate from this rule.

## Instruction experiments

New agents repeated tasks 0, 5, 13, 16, 22, 29, 36 and 39. F used the full C
guide. D removed one section on workflow choice, folder rules, scan
limits or factual accuracy. S loaded the shorter draft. Its four entry
files match the final text.

Supporting files were frozen before the last
review fixes. F versus D isolates one removal. F versus S also includes
changes to supporting files.

Each arm passed 8/8 with zero unrelated edits. Median paired time to
save rose by 1.575 seconds for S versus F and by 0.076 seconds for D
versus F. These small samples show no measurable accuracy advantage.
They cannot establish that the removed guidance is redundant or that
shorter text makes a worker faster.

| Entry point | Original words | Revised words |
| --- | ---: | ---: |
| code-discipline | 2,193 | 1,737 |
| project-brain | 1,698 | 1,507 |
| architecture-simplifier | 994 | 798 |
| agent-response | 1,155 | 820 |
| Total | 6,040 | 4,862 |

Whitespace word counts fell 19.5%. This measures entry text only.
References, implementation size and model token use are separate.

## Release evidence

Implementation tree `e27e25af2c45f1721317624e7697540ff5e6786e` excludes
this separate report commit. The release needs a full check on changed
files and a replay of the previous 1,135 tests. The existing Comments gate remains off. No thresholds
changed. The 60 stress cases and 7,328 property inputs passed. See
[the property definitions and baseline migration](joint-verification.md).

The first independent reviewer found missed Python root cycles,
absolute launchers that ran the wrong suite and conflicting review
statuses. The second found normalized path aliases, PATH lookup through
`env`, an undetected Go module root cycle and a Unicode blank proof.
A follow-up found that parentheses in a Go comment hid an import.
The revised parser passed 12 cycle fixtures and eight negative controls.

The regression tests cover those observations. The Go parser handles
static module imports with a root go.mod. It is a heuristic. Verify
dynamic resolution, nested modules and custom launchers separately.

On a separate signed-addition fixture, a reviewer got the contract packet
without the author’s proposed answer. The reviewer tested 135,720 unequal
mixed-sign pairs, 522 nonzero cancellations and zero. The joint verifier
blocked missing review evidence. It accepted the independent report,
proof, separately measured facts, two passing tests and zero cycles.
Hashes bind file content. They cannot authenticate a person or prove that
the reviewer was independent.

The incident tool replayed a hard-linked evidence file against
B and C. Two controls stayed green. Another replay against
C and the revised code reproduced both the Python cycle and launcher
failures. Both turned green alongside three controls. The runner proposed
a change and made no memory edit.

## Reproduce

Use trusted copies, the pinned development environment and a fresh trials
directory outside the checkouts. Check out B and C at their full IDs.
Keep both grading keys outside the workers' view. Only run submitted code
in a disposable environment.

```bash
.venv/bin/python -B tests/field_trials.py ../trials --old ../B --new ../C
.venv/bin/python -B tests/field_ablation.py ../trials --full ../C --short .
```

Give one fresh worker each numbered folder. Ask it to run `sh brief`
there and follow the task. End the worker after one trial. The shorter
arm in a new run will use current support files. Match guide hashes
in the CSV to check entry-point identity. Timing and fixture hashes can
change with the host and interpreter path.

```bash
.venv/bin/python -B tests/field_trials.py ../trials
.venv/bin/python -B tests/field_checks.py ../trials
.venv/bin/python -B -m unittest discover -s tests -p test_learning.py
.venv/bin/python -B tests/stress_cases.py .
.venv/bin/python -B tests/stress_handoff.py .
.venv/bin/python -B skills/project-brain/scripts/compare_incident.py \
  --suite tests/incident_boundaries.py --before 0360334 --after HEAD \
  --case regression.Boundary.test_cycle --incident root-import
```
