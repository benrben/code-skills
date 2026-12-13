# Evaluate unseen tasks

Have an independent author prepare tasks, pinned source, checks and grading
criteria outside the development tree. Reviewers who edit the candidate
must keep those tasks closed until both skill trees are frozen. Keep the
three input directories separate. Use copies without links or caches.

```sh
python3 evals/holdout.py seal cases baseline candidate receipt.json
python3 evals/holdout.py check cases baseline candidate receipt.json
```

Record the receipt hash independently. Hashes detect changes. Use isolated
workers to keep answers and rubrics private. Review executable checks before
running them. Give each worker only one task, source copy and guide.
Randomize order. Keep the same model, effort, budget and tools for both arms.
Check the receipt again after testing. Reject results if inputs changed.

Score saved outputs against the fixed criteria with arm labels hidden.
Report both successes, both failures and disagreements per pair. Keep old
regressions separate. Retire opened tasks to regression use, including any
task that motivates a fix. Use fresh unseen tasks for the next comparison.
