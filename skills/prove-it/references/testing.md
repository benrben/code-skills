# Tests that catch real bugs

A test earns its place only if it fails when the code is wrong. Agents often
write tests that cannot fail: they read the code, then write a test that
repeats it. This file explains how to write tests that judge the code, and
how to check that they do.

## Contents

- [Why tests go weak](#why-tests-go-weak)
- [The rules](#the-rules)
- [Choose the hard cases](#choose-the-hard-cases)
- [Signs of a weak test](#signs-of-a-weak-test)
- [Break it on purpose](#break-it-on-purpose)

## Why tests go weak

The usual cause is a test written from the code instead of from the
requirement. The test then copies the code's logic, so a bug in the code is
also a bug in the test, and both agree.

Weak:

```python
def test_total():
    cart = Cart([Item(price=4, qty=2)], code="SAVE10")
    expected = cart.subtotal() - cart.subtotal() * CODES["SAVE10"] / 100
    assert cart.total() == expected
```

If `CODES["SAVE10"]` holds the wrong number, the test still passes.

Strong:

```python
def test_save10_takes_ten_percent_off():
    # 2 lattes at $4 = $8.00; 10% off = $0.80; total $7.20
    cart = Cart([Item(price=4, qty=2)], code="SAVE10")
    assert cart.total() == Decimal("7.20")
```

The expected value comes from the requirement, worked out by hand. The test
does not care how the code gets there.

## The rules

1. **Work out the expected answer without the code.** Use the requirement, a
   worked example, a known reference value or a law that must hold. Never
   compute the expected value with the same formula, helper or constant as
   the code. Write the working in a short comment when it is not obvious.
2. **Test through the front door.** Call what the user calls: a public
   function, an endpoint, a command or a screen. Check what
   the user would see. That is the returned value, the response status and
   body, the row after a reload, or the text on the screen. A test of a private helper breaks
   on every refactor and still misses the bug in the wiring.
3. **Fake only what is outside.** Replace the network, the clock, randomness
   and paid third-party services. Do not fake the code under test or its own
   parts. A test full of fakes tests the fakes.
4. **Assert the exact result.** `assert result` or `assert x is not None`
   passes for almost any wrong answer. Compare the whole value: the number,
   the full object, the exact error type and message.
5. **One reason to fail per test, and a name that says it.**
   `test_expired_code_leaves_total_unchanged` tells the reader what broke
   without opening the file.
6. **Watch it fail.** Write the test before the code and run it. When you
   add a test to existing code, break the code by hand or with `break_it.py`
   and check that the test goes red.
7. **Check rules over many inputs.** Some rules hold for every input, such
   as "the total is never negative" or "decoding an encoded value gives it
   back". Check those rules on many generated inputs. Use the project's property-testing
   tool if it has one, such as Hypothesis or fast-check. Otherwise loop over
   a fixed list of varied inputs.
8. **Keep tests repeatable.** Fix the clock and the random seed. Wait for a
   condition, never for a fixed time. A test that fails one run in twenty
   teaches everyone to ignore red.

## Choose the hard cases

Bugs live at the edges. Pick the cases that apply to the change:

| Kind | Examples |
| --- | --- |
| Boundaries | 0, 1, the limit, one past the limit, the largest allowed value |
| Empty and missing | An empty list, an empty string, a missing field, `None` or `null` |
| Wrong input | The wrong type, a negative amount, a malformed date, extra fields |
| Real-world data | Names with accents or emoji, long text, large numbers, money rounding |
| Repeats | The same request twice; the second must not charge or create twice |
| Failures | The database or an API is down, slow or returns an error |
| State | A reload after a save; two users changing the same thing |
| Permissions | A user who must not see or change the thing |

## Signs of a weak test

Rewrite a test that shows one of these signs:

- The expected value comes from the code, or was pasted from its output
  without a check.
- It asserts only that something exists, is true, or has a length above 0.
- It asserts that a fake was called, but not what the user gets.
- It catches every error, or skips itself.
- It sleeps for a fixed time.
- It tests a private helper instead of the behavior.
- It has never failed.

## Break it on purpose

`break_it.py` checks that the tests judge the new code. It reads the lines
the change added (against `--base`, default `HEAD`, plus new untracked
files). Then it makes one small break at a time and runs the tests after
each one.

```bash
python3 <skill-directory>/scripts/break_it.py --root . -- .venv/bin/python -m pytest -q
```

The breaks flip comparisons, such as `>` to `>=` and `==` to `!=`. They
swap `and` and `or`, `True` and `False`, and `+` and `-`. They also add 1 to
a number, drop a `not`, and return `None`, `null` or `nil`. They leave test
files, comments, one-line strings, Python docstrings and imports alone. A
string that spans lines in another language can still be broken; treat such
a miss as harmless. The script works on Python, JavaScript and TypeScript,
Ruby, and the C-like languages.

A break that is not valid code proves nothing: every test would fail on it.
The script never makes such a break, so `tried` counts only real ones.

By default it works on a copy of the project in a temporary folder, so a
running dev server never sees a broken file. The copy holds the files git
tracks plus new files, and it links `.venv`, `venv` and `node_modules`. Add
`--link .env` for another ignored file the tests need.

Breaks run side by side, each worker in its own copy: half the processors,
at most 4, or `--workers N`. `--in-place` runs one at a time. So do tests
that pass alone but fail side by side, such as tests with one fixed port.
A break gets 5 times the unbroken run, at least 30 seconds and at most
`--timeout`; one that runs longer counts as caught, and the report says how
many did.

The tests must import the copy, not your own folder. The script handles
editable Python installs and npm workspace packages, and it keeps `uv run`
from changing your environment. Check another setup by hand: when every
break is missed, the tests probably still read the original files.

Use `--in-place` only when the tests must run inside the real folder. Every
file gets its exact bytes back afterwards, also when you press Ctrl-C or stop
the script with `kill` or `kill -9`. The tests of a run stopped with
`kill -9` can go on until they end by themselves.

While a break is in place, the original is in `.proof/.break-it/`. After a
power cut, the next run puts it back and says so. If you edited the file in
between, the run stops and tells you where the original is. Two runs cannot
use `--in-place` in one project at the same time.

| Result | Exit code | Meaning |
| --- | --- | --- |
| `BREAK_IT=PASS` | 0 | The tests caught every break they were given, and at least one was tried |
| `BREAK_IT=FAIL` | 1 | Some breaks were missed; each one is listed with its line |
| `BREAK_IT=NONE` | 0 | There was nothing to break, so nothing was checked. For committed work, give `--base` |
| `BREAK_IT=BLOCKED` | 2 | The tests fail before any break, the command cannot run, or the run was stopped early |

Options: `--max` (default 30 breaks), `--per-line` (default 2),
`--timeout` (seconds per test run, default 300), `--json`. Add
`--only <path>` to break only the files under that path. The breaks are
taken in file order, so a large change can use up `--max` on its first
files. The output then ends with `skipped=<number>`, the breaks it did not
try. A pass says nothing about those. Raise `--max`,
or check the rest with `--only`.

For each missed break, do one of two things:

1. **Add or sharpen a test** that fails on it. This is the usual answer.
2. **Explain why it is harmless.** Some breaks do not change behavior. For
   example, in `if discount > total: return 0`, the change to `>=` gives the
   same result when the two are equal, because `total - discount` is also 0.
   Say so in your report. Do not add a test that cannot fail.

A clean result covers only the lines and breaks it tried. It does not prove
the code is right; it shows that the tests would notice these changes.
