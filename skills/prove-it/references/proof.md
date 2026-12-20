# Proof workspace

The proof workspace is a local page where the user reviews a finished
feature the way they review a pull request. On one screen, they see the
parts of the feature, try it and read the changed code. They run the checks,
leave comments, and approve or ask for changes.

## Contents

- [Proof records](#proof-records)
- [The spec](#the-spec)
- [Start and check](#start-and-check)
- [The page](#the-page)
- [Scenarios](#scenarios)
- [Test output](#test-output)
- [What each test checks](#what-each-test-checks)
- [The debugger](#the-debugger)
- [The UI view](#the-ui-view)
- [The API view](#the-api-view)
- [The full-stack view](#the-full-stack-view)
- [The script view](#the-script-view)
- [The feature diagram](#the-feature-diagram)
- [The review](#the-review)
- [Safety](#safety)
- [Limits](#limits)

## Proof records

Each proven feature has a folder, `.proof/<feature>/`, in the project. The
feature name uses lowercase letters, digits, `.`, `_` and `-`.

| File | Written by | Holds |
| --- | --- | --- |
| `proof.json` | You | What to show: the view, the addresses, the tests and saved calls |
| `shots/` | You | Screenshots, such as `before-checkout.png` and `after-checkout.png` |
| `runs.jsonl` | The workspace | One line for each test run: outcome, time, output |
| `review.json` | The workspace | The user's comments and the files they marked Viewed |
| `verdict.json` | The workspace | The user's answer: approved or changes requested, with a note |
| `recordings/` | The workspace | Each recorded test or command, for the debugger |

The folder keeps the history of proven features. The workspace lists every
feature with its last test result and verdict. Ask the user whether to
commit `.proof/` or add it to `.gitignore`; screenshots can be large.

## The spec

Write `.proof/<feature>/proof.json`:

```json
{
  "mode": "full",
  "title": "Add discount codes to checkout",
  "summary": "A SAVE10 code takes 10% off the cart total.",
  "after_url": "http://127.0.0.1:5173/checkout",
  "before_url": "http://127.0.0.1:5174/checkout",
  "api_base": "http://127.0.0.1:8000",
  "openapi": "/openapi.json",
  "trace": "logs/proof-trace.jsonl",
  "requests": [
    {"name": "Apply SAVE10", "method": "POST", "path": "/api/cart/discount",
     "body": {"code": "SAVE10"}}
  ],
  "tests": [
    {"name": "cart tests", "command": [".venv/bin/python", "-m", "pytest", "-v", "tests/cart"]},
    {"name": "checkout end to end", "command": ["npx", "playwright", "test", "checkout", "--reporter=junit"],
     "report": "test-results/junit.xml", "timeout": 900}
  ],
  "scenarios": [
    {"name": "SAVE10 on a 2-latte cart", "open": "/checkout?code=SAVE10", "node": "route",
     "expected": "Total 7.20", "check": {"test": "cart tests", "case": "test_save10"}}
  ],
  "diagram": {
    "nodes": [
      {"id": "box", "label": "Discount box", "layer": "ui", "files": ["web/Checkout.tsx"]},
      {"id": "route", "label": "POST /api/cart/discount", "layer": "api", "files": ["app/cart.py"],
       "tests": ["cart tests::test_save10", "cart tests::test_expired"]},
      {"id": "carts", "label": "carts table", "layer": "db"}
    ],
    "edges": [
      {"from": "box", "to": "route", "label": "code"},
      {"from": "route", "to": "carts", "label": "save total"},
      {"from": "route", "to": "box", "label": "new total"}
    ]
  }
}
```

| Field | Needed for | Meaning |
| --- | --- | --- |
| `mode` | All | `ui`, `api`, `full` or `script` |
| `title` | Optional | A short name for the change, like a pull request title. The header shows it |
| `summary` | All | One sentence: what the user should see working |
| `after_url` | `ui`, `full` | The changed app |
| `before_url` | Optional | The app at the base commit, for a side-by-side view |
| `api_base` | `api`, `full` | The only address the API panel may call |
| `openapi` | Optional | An OpenAPI JSON file in the project, or a path such as `/openapi.json` on `api_base` |
| `headers` | Optional | Headers for every API call, such as a test-account token |
| `requests` | Optional | Saved calls: `name`, `method`, `path` (starts with `/`) and `body` |
| `trace` | `full` | A JSON-lines file in the project that the app writes, see below |
| `tests` | All | At least one test: `name`, `command` as a list of words, optional `timeout` in seconds and `report` |
| `commands` | `script` | Commands that run the code the way a user would, in the same shape as `tests` |
| `scenarios` | Optional | Named cases the user can reproduce in one click, see below |
| `diagram` | Optional | The parts of the feature and the calls between them, see below |

Each test command runs from the project root. Prefer the commands that the
project already uses. Add one focused test command for the feature, so the
user can run it in a second. Make it print each test by name, see
[Test output](#test-output).

## Start and check

`<skill-directory>` is the folder that holds the SKILL.md.

```bash
python3 <skill-directory>/scripts/proof_server.py --root . --feature <name> --check
python3 <skill-directory>/scripts/proof_server.py --root . --feature <name>
python3 <skill-directory>/scripts/proof_server.py --root . --list
```

`--check` prints `PROOF_SPEC=OK`, or `PROOF_SPEC=INVALID` and each problem.
The start command prints `PROOF_WORKSPACE=<address>` and keeps running.
Start it in the background. It picks a free port, unless you give `--port`.
`--base` sets the commit the code panel compares against (default `HEAD`).
For committed work, use the commit before the feature.

Before you hand the address to the user, open the page and check it:

1. Each panel loads, and the Files tree lists the changed files.
2. Run all runs every test. The Checks tab lists each case by name, not
   one line for the whole command.
3. Each scenario runs and its result matches `expected`.
4. In `api` mode, each saved call returns the answer the plan expects.
5. In `ui` and `full` mode, the screen loads in the frame. Some apps refuse
   to load in a frame. The page then shows "open in a new tab", and your
   screenshots carry the proof.

Stop the workspace and any app copies you started when the user is done.

## The page

The page has a header, three columns and a footer. The user can drag the
borders between the columns, fold the left column, and double-click a
column's title to fill the screen with it. Escape brings the columns back.
The page remembers the sizes and the light or dark theme.

| Place | Shows |
| --- | --- |
| Header | The `title`, the `summary`, the branch and its base, how many checks passed and failed, and how many files changed |
| Left | The feature flow: each diagram box as a card in call order, with its kind, its status and how many files and tests it has. Below it, the tree of changed files |
| Center | The feature itself, in tabs that depend on the view. Below it, an Expected and Actual strip for the last scenario |
| Right | Three tabs: Code (the changed file, with its diff), Checks (each test case, failures first) and Comments |
| Footer | Review progress: open failures, files viewed, open comments. Then Comment, Request changes and Approve |

The center tabs for each view:

| View | Tabs |
| --- | --- |
| `ui` | Preview, Compare, Debug, Screenshots |
| `api` | Requests, Trace, Debug, Screenshots |
| `full` | Preview, Compare, Trace, Debug, Screenshots |
| `script` | Run, Debug, Screenshots |

The main path through the page is one click on a failure. Clicking a failing
check, or a red card, selects its part and runs its scenario. The code
scrolls to the failing line, with the error and a comment box under it.

The code panel shows the whole changed file. Unchanged stretches fold away,
and so do the imports. Each change has a colored edge on the left; a new file
gets a NEW badge. The user can switch between inline and side-by-side diff
and jump to the next or previous change. A click on a line number opens a
comment on that line. When a part's file has no failing line but its tests fail, a
banner says so and links to the failures.

## Scenarios

A scenario is one case the user can reproduce in one click, such as "SAVE10
on a 2-latte cart". The center shows a "Try a scenario" list, with the
status of each.

| Field | Meaning |
| --- | --- |
| `name` | What the case is, in the user's words |
| `open` | A path to open on `after_url`, such as `/checkout?code=SAVE10` |
| `request` | Or a call to send to `api_base`: `method`, `path` and `body` |
| `command` | Or a command to run, as a list of words |
| `expected` | Optional: what the user should see. The strip shows it beside the actual result |
| `node` | Optional: the diagram box the case belongs to |
| `check` | Optional: `test` names one of `tests`, and `case` one test case in it. The case's last result is the scenario's status |
| `inputs` | Optional: values the user can change, as `{"name": default}`. Write `{name}` where each one goes |

A scenario takes one of `open`, `request` and `command`. Add one for each
case in the plan. Add one for each failure you fixed, so the user can watch
it work. With `check`, a click on that test's failure runs the scenario.

With `inputs`, the user tries the case with their own values. The page shows
a box for each input under the scenario list. The workspace puts the value
where `{name}` stands in the `open` path, the request's `path` and `body`, or
the command's words. In a body, a string that is only `"{qty}"` becomes a
number when the default is a number:

```json
{"name": "Apply a code", "request": {"method": "POST", "path": "/api/total",
 "body": {"items": [{"price": 4, "qty": "{qty}"}], "code": "{code}"}},
 "inputs": {"code": "SAVE10", "qty": 2}}
```

A value fills whole words of a command and never goes through a shell. Do
not put `{name}` inside a `sh -c` string, where a value could run as code.

## Test output

The Checks tab lists each test case by name, with its result, its error and
the file lines it names. The workspace reads the names from the output of
the test command. It knows these outputs:

| Tool | Add |
| --- | --- |
| Python `unittest` | `-v` |
| `pytest` | `-v`, or the default summary for failures only |
| Anything that writes JUnit XML | `report`: the path of the XML file, inside the project |

Jest, Vitest, Playwright, Go, Java and most other tools can write JUnit XML.
The workspace reads `report` only when the run wrote it, so an old file does
not show up as a new result. When it cannot read any names, the whole command
shows as one check.

## What each test checks

The Checks tab shows each test case with a sentence about what it checks.
The sentence is the test's docstring, or else its first comment. Open a case
to see each check in it, such as each `assertEqual` line. After a recording,
each check shows the values it compared. The case also says how many changed
lines the test ran. Give
each test a docstring or a first comment that says what it proves.

The workspace reads the changed test files. It reads Python tests
(`unittest` and `pytest`) from their code. It reads JavaScript tests from
their `test("…")` and `it("…")` lines, and the `assert` and `expect` lines
under them.

Select a part of the diagram, and the Checks tab names its tests. It also
lists the part's changed lines that no recorded test ran. Its card on
the left says the same, such as "3 lines not run".

## The debugger

The Debug tab records a test while it runs, then plays it back like a
debugger. Press Debug on a test case, on a failure or on a scenario. The
workspace runs the test again and saves, for each line of the changed files,
the function, the call depth and the local values. It also saves each check
with the values it compared. A recorded run counts as a normal test run.

| Control | Does |
| --- | --- |
| Play, and the speed | Steps forward on its own, line by line, and stops at a breakpoint, an error or a failed check |
| Step into, over, out (F11, F10, Shift+F11) | Moves one line, past a call, or out of the call |
| Step back, back over a call (←) | Moves the same way backward |
| Next stop, last stop (F5, Shift+F5) | Jumps to the next or last breakpoint, error or failed check |
| The timeline | Drags to any step. Marks show where each test starts, each failed check and each error |

While it plays, the code panel follows the step: the line is highlighted,
with the values that line uses beside it. The Values pane shows each value
and what it was before. The call stack and the test's checks sit beside it.
A click to the left of a line number sets a breakpoint. The eye next to a
value keeps it in view in every step.

After a recording, the code panel also marks the changed lines that a test
ran (green) and those that no recorded test ran (amber). "Show them" in a
test case marks only that test's lines.

| Language | How it records |
| --- | --- |
| Python | Through `PYTHONPATH`, in every Python process the test starts. A test that runs Python with `-I` or `-E` is not recorded |
| JavaScript | Through `NODE_OPTIONS`, in every Node.js process the test starts. Needs Node.js 20.6 or newer |

It records only the changed `.py`, `.js`, `.mjs` and `.cjs` files, and keeps
the first 4,000 steps of each process. Tests run slower while recorded.

## The UI view

The Preview tab shows the app. With `before_url`, the Compare tab shows the
base commit beside the change.

To run the base commit beside the change, check out a second copy and start
it on another port:

```bash
git worktree add ../app-before <base commit>
```

Start the app in that folder the way the project starts it, on a free
port. Put its address in `before_url`. Check the port first, so you do not
stop or reuse a server someone else runs. Remove the worktree when the user
is done.

Save screenshots in `shots/`. They appear in the Screenshots tab. Take them
at the moments the plan names, such as the cart before and after the code.

## The API view

The Requests tab is a small API client. The user picks a saved call (marked ★)
or an operation from the OpenAPI document, edits the body and sends it. The
answer shows its status, time and body. With "run the tests after each call"
on, the tests run after every call.

FastAPI serves `/openapi.json` by default. For other frameworks, point
`openapi` at a JSON file in the project. YAML is not read.

## The full-stack view

The Trace tab shows each step of one user action as it happens: the screen,
the API, the database. Selecting a part shows only its steps.

The app writes the trace. In development only, append one JSON object per
line to the `trace` file:

```json
{"layer": "api", "node": "route", "name": "POST /api/cart/discount", "detail": "{\"code\": \"SAVE10\"}", "ms": 12, "ok": true}
```

| Field | Meaning |
| --- | --- |
| `layer` | `ui`, `api`, `db` or any other short name |
| `name` | What happened, such as a route or a query |
| `detail` | Optional: the input or the result |
| `ms` | Optional: how long it took |
| `ok` | Optional: `false` marks the step red |
| `node` | Optional: the id of the diagram box this step belongs to |

A small hook in the request handler, the database layer and the page's fetch
wrapper is enough. Guard it with a development setting, so production never
writes it. Ask the user before you add the hook, because it changes the app.

## The script view

Use it for a change with no screen and no API. Examples are a command-line
tool, a script and a library. The left side has a button for each entry in
`commands` in the Run tab. Each one runs from the project root and shows its
full output. Lines in changed code that the output names turn red, as with
tests.

```json
{
  "mode": "script",
  "summary": "break_it.py reports each break no test caught.",
  "commands": [
    {"name": "Break the diagram code", "command": ["python3", "scripts/break_it.py", "--root", ".", "--only", "scripts/proof_diagram.py", "--", "python3", "-m", "unittest"], "timeout": 900}
  ],
  "tests": [{"name": "unit tests", "command": ["python3", "-m", "unittest"]}]
}
```

Pick commands that show the feature working on real input, not more tests.
Their runs are not saved; test runs are.

## The feature diagram

The diagram shows the parts of the feature and how they connect. The left
column shows it as a flow of cards, and its expand button opens the whole
drawing. Draw it in the plan, before any code, so the user can check the
shape early.

| Field | Meaning |
| --- | --- |
| `nodes` | 1 to 40 boxes. Each has an `id`, and optionally a `label`, a `layer`, a `kind`, `files` and `tests` |
| `id` | A short name: letters, digits, `.`, `_` and `-`, unique in the diagram |
| `layer` | The column the box sits in, such as `ui`, `api` or `db`. Columns follow the order the layers first appear |
| `kind` | The icon: `screen`, `api`, `function`, `database`, `service`, `queue`, `file` or `external`. Without it, the layer decides |
| `files` | Project paths of the code behind the box. `--check` reports a path that does not exist |
| `tests` | Names from `tests` that check this box, or `test::case` for one case or test class in it. A test without a name goes by its command, such as `npm test` |
| `edges` | Arrows: `from` and `to` name boxes, with an optional `label` |

Each box shows what the workspace knows about it:

| Look | Meaning |
| --- | --- |
| ✕ red | One of its test cases last failed, a failing test names one of its files, or its last trace step failed |
| ✓ green | All of its tests last passed, or its last trace step passed |
| ○ gray | Not exercised: nothing has checked it yet |

Clicking a card opens its code, filters the Checks and the Trace to it, and
fades the other cards. If it has a failure, the click goes to that failure.
Link boxes to single cases with `test::case` where you can; a box linked to
a whole test turns red when any case in it fails. To light the boxes in
`full` mode, add `node` to each trace event. Keep the diagram to the parts
this feature touches, not the whole app. Use the user's names for the parts,
such as "Discount box", not class names.

## The review

The user reviews the proof as they would a pull request.

- **Viewed.** Each file has a Viewed box. If the file changes after that,
  the box clears, so the user sees what is new.
- **Comments.** A comment can sit on the whole change, a code line, a part,
  a test case, a scenario or a screenshot. The Comments tab lists them, and
  each can be resolved.
- **Approve or Request changes.** The footer buttons save the answer and an
  optional note in `verdict.json`. Approve asks again while checks fail.

When the user requests changes, read `review.json` and `verdict.json`. Fix
each open comment, run the tests again, and resolve nothing yourself: the
user resolves their own comments.

## Safety

- The workspace listens on `127.0.0.1` only, and refuses requests for any
  other host name.
- Each start of the workspace makes a new secret key, and only its own page
  receives it. Every action that runs, calls or saves needs the key, so
  another website in the browser cannot trigger them.
- It runs only the commands in `proof.json`, and calls only `api_base`.
  The page cannot choose a command or a host.
- Never point `api_base`, `after_url` or the saved calls at production.
  Never prove an action that cannot be undone, such as sending email,
  charging money or deleting data, on real accounts. Use a test account,
  a sandbox or a fake, and ask the user first.

## Limits

- The code panel marks the lines that a failing test's output names. When
  an assertion fails, that is usually the test line. When the code raises
  an error, it is the code line.
- The debugger plays back a recording; it does not pause the live program,
  so values cannot be changed while it plays. It records Python and Node.js,
  not code that runs in the browser, and not an app server the test did
  not start.
- A JavaScript test gets its name from the nearest `test("…")` or `it("…")`
  line above the code that runs. A test written another way has no name.
- In the UI view, the workspace cannot see clicks inside the app's frame.
  The user runs the tests with the buttons.
- It reads single test cases only from the outputs in
  [Test output](#test-output).
- The workspace shows what the app and the tests report. It cannot prove
  more than they check.
