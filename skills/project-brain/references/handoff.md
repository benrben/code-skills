# Standalone handoff notes

Keep a private record for each claim in the note. Record the source path,
the revision, the input and the result you saw. A changed source makes
its record stale. Check the note's format, the code's real behavior and
the reader's decision as three separate questions.

When a claim is disputed, run the test that decides it before you reject it.
Missing evidence calls for a check. It cannot settle the dispute.

To repair a note, change only the part that failed. Then rerun the failed
check and each check that passed before. Report a block for any required
condition that the note cannot meet.

Deliver only the requested note. Resolve its absolute destination first.
A sibling file belongs in the project's parent. Keep project memory unchanged.

1. Write a private execution trace before the note. Follow each requested
   case through callers and callbacks to its actual return or exception.
   Record the first deciding condition, the state that survives, and what
   the next step reads. Derive test predictions from that trace. Keep
   disputed branch outcomes when shortening the note.
2. Trace the disputed claim through the implementation, example and tests.
   Record each deciding condition **and its effect**. Check equality,
   disabled values and overrides. For a compatibility difference, explain
   which option restores which missing behavior. Separate intent from
   observed coverage. For retries distinguish the original action from
   later state.

   For a policy with branches, inspect the deciding function and callers.
   Before writing, fill one private row per case. Use the fields below.
   Keep every condition that changes the outcome when trimming.

   `input | exclusions | first return | action or wait | saved state | reset`

   Trace the no-match case before the approval path. Check pending,
   denial and acceptance separately. Identify the key for remembered
   answers, overrides and the exact retry limit. Check the last attempt.

   For ordered choices, run a small reproduction of the selection loop
   on the supplied IDs. Check that every eligible ID appears exactly once.
   Recompute after removal and return, including candidates absent from
   saved preferences. Compare each shortcut from the same starting state.

3. Cite with inline code such as `src/store.py#load`, `docs/api.md#L42` or
   `docs/api.md#L42-L50`.
   Use paths from the repository root, including repeated citations. Include independent sources when
   available. Give a test with expected results and a reason to revisit.
4. Trace your proposed regression from its exact setup. Can it reach
   the line that produces the expected effect? If a guard stops it,
   correct the prediction and check a nearby input that passes the guard.

   Reopen the note. Run the checker, including after trimming.
   `<skill-directory>` is the folder that holds `SKILL.md`. Omit the word option without a cap.
   Use `--min-sources 1` if only one source applies.

```bash
python3 <skill-directory>/scripts/check_handoff.py <note> --root <repo> --max-words <limit>
```

Fix each error and rerun. The checker tests the cited lines or
literal text and counts distinct files. Hard links count once. Read the cited passages to verify
meaning. Remove unsupported claims. If a required fact remains unresolved,
name it and the smallest check that would settle it.
