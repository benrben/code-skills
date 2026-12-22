---
name: prove-it
description: Use whenever you build a feature or fix a bug, even when nobody asks for tests or proof. Works in four steps - plan what done means, write tests that fail first, build until every check passes, then show the user visual proof in a local workspace (the screen before and after, an API panel, or a full-stack trace, beside the changed code and live test runs). Also use when tests look weak or only repeat the code, to break the code on purpose and find tests that catch nothing.
---

# Prove it

An agent stops when the work looks done. This skill makes it stop when the
work is shown to be done: first to the tests, then to the user.

Work in four steps, in this order:

**plan → test → build until it passes → proof**

If the proof shows a problem, go back to the test step. Each problem then
becomes a test, so it cannot come back.

## Match the effort to the risk

Full ceremony on a typo wastes the user's time. A light check on a payment
path misses damage.

| Change | What to do |
| --- | --- |
| Copy edit, a comment, a config value | Make the change, run the relevant check, show the result |
| A bug fix or a feature | All four steps |
| Money, permissions, deletion, a migration, anything public | All four steps, plus failure and recovery cases in the plan |

## 1. Plan: write down what "done" means

Write the acceptance cases before any code. A case written after the code
tends to describe what the code does, not what the user asked for.

- Write each case in the user's words, with real values: "Given 2 lattes at
  $4 and the code SAVE10, the total is $7.20."
- Add the cases nobody said out loud. Examples are empty input, a wrong
  value, a repeat, and a failure of a service the feature needs.
- Name what is out of scope.
- Choose the proof view now. Use `ui` for a screen and `api` for a
  backend change. Use `full` when one action crosses screen, API and storage.
  Use `script` for a tool, a script or a library.
- When the feature has more than one part, draw its diagram now. Give each
  part a box, such as a screen, a route or a table. Draw an arrow for each
  call between them. The user checks the shape before any code, and the
  workspace shows the same diagram as the proof.
- Name a scenario for each case, such as "SAVE10 on a 2-latte cart", with
  what the user should see. The user replays each one in the workspace.
- When the project has a `.brain/` folder, read the records that cover the
  files you will change before you plan. They hold rules that the code
  cannot show.

Keep each step small. One case at a time is easiest to prove and to undo.

## 2. Test: write tests that fail first

Read [testing](references/testing.md) before you write a test. It explains
how to write tests that catch real bugs, with examples.

1. Write a test for each acceptance case. Work out each expected value
   without the code: by hand, from the requirement, or from a known example.
   A value copied from the code's output proves only that the code agrees
   with itself.
2. Run the tests. **They must fail**, for the reason you expect. A test
   that passes before the code exists checks nothing; fix the test.
3. For a bug, reproduce it first with the reported input. The test fails
   on the bug, then passes on the fix.

## 3. Build until it passes

1. Make the smallest change that makes one failing test pass. Run it.
   Repeat for the next case.
2. Connect the whole path: input, logic, storage and what the user sees.
   Parts that pass alone often fail where they meet.
3. "Passes" means every check of the project passes, not only the new test:
   the full test suite, lint, type checks and the build. A new test can pass
   while an old feature breaks. When the project has quality gates, such as
   the code-discipline skill, their full run is this check.
4. Never edit a test to make it pass. A test changed to match the code no
   longer judges the code. If the test is wrong, go back to step 2, fix it,
   and tell the user why.
5. After two fixes based on the same idea fail, the idea is probably wrong.
   State it and test it before a third attempt.

Then break the code on purpose. `<skill-directory>` is the folder that holds
this file:

```bash
python3 <skill-directory>/scripts/break_it.py --root . -- <test command>
```

It changes the new lines one at a time, for example `>` to `>=` or a
result to `None`. After each change, it runs the tests. Each **missed**
break is a change to the code that every test let through. For each one,
add or sharpen a test until it fails on that break. If the break does not
change behavior, say why in your report. [Testing](references/testing.md)
explains the output and the exit codes.

## 4. Proof: show it working

Read [proof workspace](references/proof.md) before you start one. First,
use the feature yourself, the way a user would:

- Click every control that the change touched.
- Try a wrong input.
- Reload, and check that saved data is still there.
- Save screenshots of before and after when you can.

Then open the workspace for the user. The user reviews it like a pull
request. The left column shows the parts from the plan's diagram, each
passed, failed, out of date or not yet checked, and the changed files. The center shows
the feature. The right column shows the changed code, each test case and
the comments. One click on a failure replays its scenario, scrolls the code
to the failing line and shows the expected and actual result.

Debug records a test and plays it back line by line, with the values at each
step. Each test case says what it checks, so write a docstring or a first
comment for each test.

| View | The center shows |
| --- | --- |
| `ui` | The screen, before and after, to click and try |
| `api` | An API panel with saved calls and the OpenAPI list |
| `full` | The screen, the API panel, and a trace of each step: screen, API, database |
| `script` | Buttons that run the code the way a user would, with the output |

```bash
python3 <skill-directory>/scripts/proof_server.py --root . --feature <name>
```

When the change has no screen and no API, such as a library function or a
script, use the `script` view. Its buttons run the code for real, so the
user sees the output, not only the tests. For a one-line fix, the test run
and one real run in your answer are enough.

A pass counts only for the code it ran on: after a change, the page marks
it as old.

Before you hand it over, open the page yourself. Run all checks, each
scenario and each saved call, and check that every panel shows what it
should. Then give the user the address, what to try, and what you did not
check.

The user leaves comments, then approves or requests changes in the
page, and the answer is saved with it. On "request changes", read their
comments and fix each one. Stop the workspace when the user is done.

Never prove a change by running an action that cannot be undone, such as
sending email, charging money, deleting data or publishing, against real
data. Use a test account, a sandbox or a fake, and ask the user first.

## When the proof finds a problem

Go back to step 2. Write a test that fails because of the problem, watch it
fail, then fix the code. Rerun the full checks and the proof.

## Hand off

Report in this order:

1. The acceptance cases, and the evidence for each one.
2. The test run: how many ran and passed, and the full-check result.
3. The break result: tried, missed, and why any missed break is harmless.
4. The proof workspace address and the user's answer, if given.
5. What you did not check, and why.

Do not call a step done when it was skipped. Say which step is missing.
