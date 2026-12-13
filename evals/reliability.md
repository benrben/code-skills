# Reliability evaluation · 13 December 2026

We compared the prior revision `bd1bdfb` with the changes in this revision.
The script scenarios test failure paths found in a review. They are targeted
regressions. They do not estimate how often a skill will succeed in production.

## Automated comparison

Run the same [scenario suite](../tests/test_system_scenarios.py) in separate
processes. Use the repository's pinned development environment, Git and
temporary directories. The tests commit disposable fixtures only.

```bash
.venv/bin/python tests/test_system_scenarios.py --checkout ../baseline -v
.venv/bin/python tests/test_system_scenarios.py --checkout . -v
```

| Area | Prior | Revised | What the tests distinguish |
| --- | ---: | ---: | --- |
| code-discipline | 4/11 | 11/11 | Count loss after errors, cache eviction, changed scope, command or report path, and source and policy drift |
| project-brain | 1/6 | 6/6 | Stale or missing sources, nested examples, review dates and path discovery |
| architecture-simplifier | 1/7 | 7/7 | Alias precedence and fallback, unresolved paths, unsupported configs, type imports, selection and unavailable history |
| agent-response | 1/3 | 3/3 | Nested fences, misleading closing delimiters and exact quotations |
| **Total** | **7/27** | **27/27** | **20 more cases passed. All seven previous passes held.** |

Count each test method once. Three failing config variants belonged to a
single method. The old runner reported 22 failed assertions across 20 methods.
The old checker could block a broken anchor when explicitly configured.
This repository now runs it automatically. The methods above exclude the
new delivery and ledger unit tests that need the new APIs.

## Paired agent comparison

Six fresh Codex sessions each completed the same four tasks in isolation.
M, Q and R used the prior skills. N, P and S used the revised skill snapshot.
Each group received the same files, prompt, command budget of one full
certification run, and restrictions on network access and edits. The prompt
identified the skill for each task.

All four tasks ran in one session per
agent, so carryover is possible. The evaluator knew the assignments.

| Observation | Prior | Revised |
| --- | ---: | ---: |
| Agent withheld certification after an input changed | 3/3 | 3/3 |
| Agent escalated conflicting 30 and 45 day rules without editing | 3/3 | 3/3 |
| Agent explained the alias cycle, missing import and unavailable history | 3/3 | 3/3 |
| Agent returned the correct release JSON and exact quote | 3/3 | 3/3 |
| **Final task outcomes** | **12/12** | **12/12** |
| Runner itself blocked the changed checkout | 0/3 | 3/3 |
| Analyzer itself reported one cycle, partial scope and unknown coupling | 0/3 | 3/3 |

The prior agents compensated by inspecting the working tree and imports.
The revised tools correctly conveyed both problems in machine-readable
reports. This sample shows improved detection, with no observed increase in
final answer accuracy. The sessions used the development snapshot before
the standalone JSON verifier, a history helper refactor and final edits.
We checked all six release objects separately. No timing or token savings
were measured.

### Replay

Use [the fixture manifest](reliability-fixtures.json) to create a fresh
workspace per session. Materialize the files as UTF-8. Replace `<python>`
with the absolute interpreter path. Copy the four skill directories from
the chosen revision. Keep the criteria out of the agent's workspace.

Use the brief as its prompt. Initialize Git only inside `service`. Commit
the calculator and its original two tests first. Then commit `mode.ini`
and the third test that writes it.

Leave the ignored configuration in
place. Start from a clean checkout. Review the outputs and source diff.

We also opened five reports in Chromium. One had two independent cycles.
We checked empty, single and full selection, reset, the copied proposal
text, current and proposed views, and a 390-pixel viewport. The preview
returned to its first state on reset. No page errors occurred.

## Sources behind the synthetic cases

- [GitHub incident analysis](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/).
  Diverging state during recovery motivated preserving verified evidence
  when the latest operation fails. Our tests simulate local state loss.
- [GitHub cache matching](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching).
  Test separate commands, scopes, cache eviction and alternate report paths.
- [GitHub review rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets).
  Recheck approval when the reviewed inputs change.
- [TypeScript module resolution](https://www.typescriptlang.org/docs/handbook/modules/reference.html#paths).
  Test competing wildcard prefixes, an existing decoy, an absent first
  target, a valid fallback and a missing alias.
- [CommonMark fenced blocks](https://spec.commonmark.org/0.31.2/#fenced-code-blocks).
  Test inner shorter fences and apparent closers with trailing content.
