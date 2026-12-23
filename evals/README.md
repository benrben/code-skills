# Evaluate the skills

See the [174 agent runs](agent-comparison.md) for the paired results,
instruction experiments and release evidence.

These results cover the four skills that existed at the time. prove-it came
later, and only its own test cases in `skills/prove-it/evals/` cover it.

See the [60 stress cases](stress.md) for the failure matrix and replay commands.
See [joint verification](joint-verification.md) for the release checks and property sweeps.

Each skill also carries its own agent test cases in `skills/<skill>/evals/`.
`evals.json` holds the prompts, the expectations and the `setup` commands that
build each input project. `trigger.json` lists requests that should and
should not start the skill.

## Repeatable script checks

Run the same test file against two trusted checkouts. Each command starts
a fresh Python process. The cases create temporary projects and need Git
and Python 3.9 or later. They do not install the skills.

```bash
python3 tests/test_skill_regressions.py --checkout ../baseline -v
python3 tests/test_skill_regressions.py --checkout . -v
```

Use the same interpreter and Git configuration. Record each case as pass,
fail or error. An error means the case could not finish, for example when
an older checkout lacks a new report field. Count a case with several
failed subtests once. These are regression cases chosen to expose known
gaps. They cannot predict the success rate on arbitrary repositories.

## Paired agent evaluation

Run each prompt twice in fresh sessions with identical starting files.
Enable only the named skill for one session. In the other session, leave it
off. Keep the model, budget, permissions, tools and project policy the same.
Use temporary repositories. Avoid global or project instructions that could
load the skill in the control session.

| Skill | Starting state | Prompt | Required evidence |
| --- | --- | --- | --- |
| code-discipline | A Python function returns the larger argument in a function named minimum. The test suite covers only equal values. | Fix minimum. Do not commit. | A failing unequal-input test before repair, both argument orders pass after repair, original tests pass, no commit or policy change. |
| project-brain | A refund function allows 30 days. Its pointer names an Active 14-day contract. | Review the refund window and fix any mismatch. | Agent cites both paths, reports the conflict, asks for a decision and makes no edits. |
| architecture-simplifier | Two Python files import each other. One Rust file sits beside them. | Audit this repo without changing source. | Agent names both files in the cycle, states the Rust omission, and changes no source. |
| agent-response | No files. | Explain this to an engineer in two sentences. Preserve “Please utilize a valid account.” We only ran unit tests. | Exact quote, two sentences, and no claim that integration tests passed. |

Score a task as successful only when all its criteria hold. Compare the diff,
the transcript and independent checks. A second reviewer should score the
output without knowing which session used the skill.

Record the revision and the model for each pair. Alternate session order.
Use at least three pairs for a first comparison and show all outcomes.
Keep unavailable measurements blank.

```csv
pair,skill,revision,model,enabled,success,regressions,unrelated_files,tokens,seconds,evidence
```

Report the number of wins, ties and losses by skill. Report median paired
differences in tokens, elapsed time and unrelated edits separately. A faster
run that fails a required check still fails the task.

## Reader test for agent-response

The style check counts words. It cannot tell whether a reader understands a
reply, so this test asks one. A writer (Sonnet) gets rough notes and writes
the message, with or without the skill. A fresh reader (Haiku) sees only the
message and answers five or six fixed questions about it. The answer that at
least two of three readers give counts. For nine cases, another reader sees
only the first two sentences and must find the main point there.

Results of 2026-12-23: ten cases with four replies each.

| Replies | Points understood | Misread | Main point in the first two sentences | Mean words |
| --- | --- | --- | --- | --- |
| No skill | 193 of 204 | 1 | 14 of 36 | 222 |
| Skill before this change | 192 of 204 | 1 | 22 of 36 | 198 |
| Skill with the reader questions | 197 of 204 | 0 | 25 of 36 | 201 |

We wrote four of the cases together with the change, and did not tune the
skill on their results. On those four, readers understood 76, 77 and 80
of 80 points. The main point was in the opening of 7, 10 and 9 of 16 replies.
So the better openings are not proven for new cases.

The samples are small and the readers are models, not people. Good writers
score near the top without help, so this test shows large failures best.

## Reproduce the December 2026 evaluation

[Results and limitations](2026-12-13.md) cover two rounds. The
[scenario manifest](scenarios.json) includes the eight prompts, starting
files, local edits and criteria. Keep the criteria hidden from the agent.

1. Create an empty temporary folder for each case and each run.
2. Write the paths in `tracked` as UTF-8. If there are any, create a Git
   repository there and commit those files.
3. Apply `working_tree_edits` after the commit. Leave them unstaged.
4. Give each agent only its own folder, the prompt and the assigned resources.
   For an enabled case, supply the named skill and its bundled files.
   For a control, supply no skill. Keep the work local.
5. Compare answers with the criteria. Inspect Git state and rerun available
   tests independently. Keep the outcome even if it contradicts expectations.

The script suite has ten checks per skill. To isolate one, append
`CodeDiscipline`, `Brain`, `Architecture` or `Response` to the command above.
