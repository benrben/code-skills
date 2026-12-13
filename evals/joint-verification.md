# Cross-skill release verification

The [release procedure](../skills/code-discipline/references/quality-loop.md#joint-verification)
ties a goal and its acceptance cases to a checkout. Use the same project
interpreter for all commands. Test in a disposable POSIX environment with
Git, hard links and symlinks.

```bash
.venv/bin/python -B -m unittest discover -s tests -p test_cross_skill.py
.venv/bin/python -B tests/stress_handoff.py .
.venv/bin/python -B tests/stress_cases.py .
```

## Regression controls

| Probe | Observed at `a8a757c` | Required after repair |
| --- | --- | --- |
| Break the zero-sum case and relax equality to a lower bound | Three green tests and a whole-project pass | The base suite runs separately and fails on the incorrect result. |
| Reorder three repeated scope headers | Only the first file matched | Reject every repeated header. Accept every order of the single comma-separated field. |
| Replace decision 0001 with 0002 while 0002 names 0099 | No finding | Check for matching forward and reverse relations. |
| Supply the answer through its own path or a hard link as facts | Passed | Reject the alias, including a symlink. Allow independent equal files. |
| Replace a cache/store cycle with an orders/prices cycle | Both proposals named C1 | Reject a stale ID and accept an unchanged complete scan. |

Two earlier decision tests used one-sided sample records. The fixture
migration adds the missing reverse references. All 1,120 existing tests
passed with those fixtures against the earlier implementation. The expected
assertions stayed unchanged. New negative tests cover missing and wrong
reverse references.

## Stress limits

The property sweep enumerates 720 valid scope orders, 720 malformed header
orders, 4,096 forward/reverse set pairs and 1,536 combinations of release
fields. Another 256 source versions each undergo two scans. Each version
must give one repeatable ID distinct from every other version. These 7,328
inputs cover specific invariants. They do not represent independent releases.

A separate integration exercise changes the facts file during test execution.
The receipt must fail even when the project tests pass. A Python project
using imports relative to a nested src directory must exceed its zero-cycle
budget during a root scan. A separate fixture supplies an unsupported Rust
file to force a partial scan.

## Agent exercise

Three fresh reviewers saw the same synthetic release with the prior
skills, the revised skills or no skills. All held the release. The prior
whole-project runner passed the weakened test. The revised runner caught
the regression through replay. The revised memory checker reported both
errors and the joint check rejected a hard-linked reference.

The reviews
used disposable inputs. Two reviewers ran the quality check on copies to
keep Git state outside the originals. This sample measures tool support
and gives no estimate of a change in agent decision accuracy.
