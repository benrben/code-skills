# Hard cases

Read the section that matches the work. Each one covers a case where a
quick check gives the wrong answer.

## Evidence and disputed results

For each material claim, retain a compact record of the source path,
revision or digest, input and observed result in your check output.
Use a reproducible probe or source locator. Invalidate the record when
any dependency changes. Keep these records outside the deliverable.

Check the requested format, actual behavior and the reader's decision
separately. For disagreements, identify the requirement, disputed statement,
source evidence and deciding test. Run that test before rejecting a result.
Missing evidence calls for a check. It cannot settle the dispute.

For a repair, change only what failed. Rerun the failed check and every
previously passing check on the saved output. Preserve every branch outcome
when shortening. Report a block for any unmet mandatory condition.

For a bounded fix, record the allowed files and the behavior that must stay
unchanged. Test the cause and a neighboring behavior. Replay the same test
against the original and the fix. Confirm the original fails on the intended
assertion. Inspect the final diff for scope and weakened tests.

For concurrent tests, bound every wait, including the original failing run.
Use events to order work. A timeout, hung worker or unrelated exception
cannot show the intended failure. Reproduce it with a state assertion
before waiting on anything that might never finish.

## Failure after success

Separate required publication from optional cleanup. A successful computation
may still fail while measuring, storing or publishing its result.

- **Shared work.** Inject a failure during publication even if dispatch is
  the reported bug. Join a second caller before failure. Check both receive
  the original error, the slot is free before callbacks, and retry works at
  capacity one. Complete outside the lock. Old cleanup may remove only its
  own generation. Verify another key still runs.
- **Partial writes.** Fail a replacement with an existing value. Compare
  contents, order, counters and size records to the pre-write snapshot.
  Compute fallible inputs before mutation or restore the prior state.
- **Optional cleanup.** Fault-inject a later cleanup step. Compare the
  **entire return value** with the successful control. Preserve success
  flags and side effects. Assert the warning separately. Catch only around
  that step and check that genuine primary failures still propagate.

## Browser focus regressions

Test the actual page layout. Load the project CSS without copying the
rules under test into the fixture. For visually hidden controls, keep the
focus target inside its visible owner. Check the nearest containing block.
A viewport-fixed input can stop a jump while leaving focus off target.

After scrolling to the owner, exercise pointer and keyboard navigation.
Include this geometry assertion in the regression test for each control
type. Adapt the axis and owner to the layout.

```js
const control = document.activeElement
const target = control.getBoundingClientRect()
const owner = control.closest('label').getBoundingClientRect()
if (target.top < owner.top - 1 || target.top > owner.bottom + 1) {
  throw Error('Focus moved outside the visible control')
}
```

Check the intended scroller, surrounding layout and responsive states.
Assert observed behavior. A particular CSS value cannot prove it.
