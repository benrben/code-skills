"""Real runner output, trimmed to the lines that matter. Each sample was
recorded from the version named above it, not written by hand."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_gate_tests as earlier

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "code-discipline" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import gate_coverage_recipes as recipes  # noqa: E402
import gate_tests  # noqa: E402
import gate_tests_command  # noqa: E402
import quality_commands  # noqa: E402
from gate_types import CommandRun  # noqa: E402

# name -> ((parser, executed, passed, failed, skipped, retried, deselected), output)
RECORDED = {
    # Playwright Test 1.66.1.
    "playwright pass": (
        ("playwright", 3, 3, 0, 0, 0, 0),
        """\
Running 3 tests using 1 worker
  ✓  1 pass/a.spec.js:1:47 › adds (2ms)
  ✓  2 pass/a.spec.js:1:93 › subs (0ms)
  ✓  3 pass/a.spec.js:1:166 › g › mul (0ms)
  3 passed (273ms)
""",
    ),
    "playwright mixed": (
        ("playwright", 6, 2, 1, 3, 0, 0),
        """\
Running 6 tests using 1 worker
  ✓  1 mixed/a.spec.js:1:47 › ok (0ms)
  ✘  2 mixed/a.spec.js:1:69 › breaks (2ms)
  -  3 mixed/a.spec.js:1:120 › skipped
  -  4 mixed/a.spec.js:1:152 › fixme
  ✘  5 mixed/a.spec.js:1:178 › expected failure (3ms)
  -  6 mixed/a.spec.js:1:247 › late skip
  1 failed
    mixed/a.spec.js:1:69 › breaks ──────────────────────────────────────────────────────────────────
  3 skipped
  2 passed (443ms)
""",
    ),
    "playwright flaky": (
        ("playwright", 2, 2, 0, 0, 1, 0),
        """\
Running 2 tests using 1 worker
  ✘  1 flaky/a.spec.js:1:47 › flaky (4ms)
  ✓  2 flaky/a.spec.js:1:47 › flaky (retry #1) (2ms)
  ✓  3 flaky/a.spec.js:1:109 › ok (0ms)
  1 flaky
    flaky/a.spec.js:1:47 › flaky ───────────────────────────────────────────────────────────────────
  1 passed (473ms)
""",
    ),
    "playwright serial": (
        ("playwright", 3, 0, 1, 2, 0, 0),
        """\
Running 3 tests using 1 worker
  1 failed
    dep/a.spec.js:1:89 › one ───────────────────────────────────────────────────────────────────────
  2 did not run
""",
    ),
    "playwright shard": (
        ("playwright", 3, 3, 0, 0, 0, 1),
        """\
Running 3 tests using 1 worker, shard 1 of 2
  3 passed (298ms)
""",
    ),
    "playwright github reporter": (
        ("playwright", 6, 2, 1, 3, 0, 0),
        """\
Running 6 tests using 1 worker
  1 failed
  3 skipped
  2 passed (459ms)
::notice title=🎭 Playwright Run Summary::  1 failed%0A    mixed/a.spec.js:1:69 › breaks ──────────────────────────────────────────────────────────────────%0A  3 skipped%0A  2 passed (459ms)
""",
    ),
    # Pest 3.8.7.
    "pest pass": (
        ("pest", 4, 4, 0, 0, 0, 0),
        """\
   PASS  Tests\\PassTest
  ✓ adds
  ✓ it picks
  ✓ it data with (1)
  ✓ it data with (2)
  Tests:    4 passed (4 assertions)
  Duration: 0.04s
""",
    ),
    "pest mixed": (
        ("pest", 12, 7, 2, 3, 0, 0),
        """\
  Tests:    1 deprecated, 2 failed, 1 warning, 1 risky, 1 incomplete, 1 todo, 1 skipped, 4 passed (7 assertions)
  Duration: 0.05s
""",
    ),
    "pest colours": (
        ("pest", 4, 4, 0, 0, 0, 0),
        """\
  \x1b[90mTests:\x1b[39m    \x1b[32;1m4 passed\x1b[39;22m\x1b[90m (4 assertions)\x1b[39m
  \x1b[90mDuration:\x1b[39m \x1b[39m0.04s\x1b[39m
""",
    ),
    "pest bail": (
        ("pest", 1, 0, 1, 0, 0, 3),
        """\
   FAIL  Tests\\MoreTest
  ⨯ a                                                                    0.01s \x20
  Tests:    1 failed, 3 pending (1 assertions)
  Duration: 0.03s
""",
    ),
    "pest todos": (
        ("pest", 2, 0, 0, 2, 0, 0),
        """\
   TODO  Tests\\PassTest - 2 todos
  ↓ only todo
  ↓ two
  Tests:    2 todos (0 assertions)
  Duration: 0.03s
""",
    ),
    "pest parallel": (
        ("pest", 4, 4, 0, 0, 0, 0),
        """\
  \x1b[90mTests:\x1b[39m    \x1b[32;1m4 passed\x1b[39;22m\x1b[90m (4 assertions)\x1b[39m
  \x1b[90mDuration:\x1b[39m \x1b[39m0.15s\x1b[39m
\x1b[1A  \x1b[90mParallel:\x1b[39m \x1b[39m18 processes\x1b[39m
""",
    ),
    # cargo-nextest 0.9.154.
    "nextest pass": (
        ("nextest", 4, 4, 0, 0, 0, 0),
        """\
────────────
 Nextest run ID 930fc340-e68d-4599-920f-c9a8f32467e1 with nextest profile: default
    Starting 4 tests across 1 binary
        PASS [   0.006s] (1/4) demo tests::adds
        PASS [   0.006s] (2/4) demo tests::flaky
        PASS [   0.006s] (3/4) demo tests::breaks
        PASS [   0.006s] (4/4) demo tests::picks
────────────
     Summary [   0.008s] 4 tests run: 4 passed, 0 skipped
""",
    ),
    "nextest flaky": (
        ("nextest", 4, 4, 0, 0, 1, 0),
        """\
────────────
 Nextest run ID 7d9ffe60-37f5-4660-8e8b-f67d7b8a8d9a with nextest profile: default
    Starting 4 tests across 1 binary
  TRY 1 FAIL [   0.006s] (───) demo tests::flaky
  stdout ───
    running 1 test
    test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.00s
  stderr ───
  TRY 2 PASS [   0.005s] (4/4) demo tests::flaky
────────────
     Summary [   0.012s] 4 tests run: 4 passed (1 flaky), 0 skipped
   FLAKY 2/3 [   0.005s] (4/4) demo tests::flaky
""",
    ),
    "nextest stopped": (
        ("nextest", 2, 1, 1, 0, 0, 2),
        """\
 Nextest run ID 484e08f9-7727-4e76-afa3-7c555d9e552f with nextest profile: default
    Starting 4 tests across 1 binary
        FAIL [   0.006s] (2/4) demo tests::breaks
    test tests::breaks ... FAILED
    test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.00s
  Cancelling due to test failure
     Summary [   0.014s] 2/4 tests run: 1 passed, 1 failed, 0 skipped
        FAIL [   0.006s] (2/4) demo tests::breaks
warning: 2/4 tests were not run due to test failure (run with --no-fail-fast to run all tests, or run with --max-fail)
error: test run failed
""",
    ),
    "nextest filter": (
        ("nextest", 1, 1, 0, 0, 0, 3),
        """\
 Nextest run ID 83923ad5-d414-4fbe-b13c-5470c59a3873 with nextest profile: default
    Starting 1 test across 1 binary (3 tests skipped)
        PASS [   0.005s] (1/1) demo tests::adds
     Summary [   0.005s] 1 test run: 1 passed, 3 skipped
""",
    ),
    "nextest none": (
        ("nextest", 0, 0, 0, 0, 0, 4),
        """\
 Nextest run ID f95bbbb8-552a-47b7-b7ba-bfac14e5225a with nextest profile: default
    Starting 0 tests across 1 binary (4 tests skipped)
     Summary [   0.000s] 0 tests run: 0 passed, 4 skipped
error: no tests to run
""",
    ),
    "nextest no capture": (
        ("nextest", 4, 3, 1, 0, 0, 0),
        """\
 Nextest run ID 8e77c99a-1b92-49d3-80e1-0ba32a82d8e5 with nextest profile: default
    Starting 4 tests across 1 binary
test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.00s
test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.00s
test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.00s
test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.00s
     Summary [   0.018s] 4 tests run: 3 passed, 1 failed, 0 skipped
error: test run failed
""",
    ),
    "nextest colours": (
        ("nextest", 4, 4, 0, 0, 0, 0),
        """\
\x1b[32;1m Nextest run\x1b[0m ID \x1b[1mdd88e5b8-0a38-47bb-93d2-3ac68c53518c\x1b[0m with nextest profile: \x1b[1mdefault\x1b[0m
\x1b[32;1m    Starting\x1b[0m \x1b[1m4\x1b[0m tests across \x1b[1m1\x1b[0m binary
\x1b[32;1m     Summary\x1b[0m [   0.006s] \x1b[1m4\x1b[0m tests run: \x1b[1m4\x1b[0m \x1b[32;1mpassed\x1b[0m, \x1b[1m0\x1b[0m \x1b[33;1mskipped\x1b[0m
""",
    ),
    # .NET SDK 10.0.405 and 9.0.321, VSTest.
    "dotnet terminal pass": (
        ("dotnet", 4, 4, 0, 0, 0, 0),
        """\
\x1b[J  v10-xunit test \x1b[36;1mnet10.0\x1b[m \x1b[32;1msucceeded\x1b[m (0.3s)
Test summary: total: 4, failed: 0, \x1b[32;1msucceeded: 4\x1b[m, skipped: 0, duration: 0.3s
Build \x1b[32;1msucceeded\x1b[m in 0.6s
""",
    ),
    "dotnet terminal fail": (
        ("dotnet", 6, 3, 1, 2, 0, 0),
        """\
Test summary: total: 6, \x1b[31;1mfailed: 1\x1b[m, succeeded: 3, skipped: 1, duration: 0.7s
Build \x1b[31;1mfailed with 1 error(s)\x1b[m in 1.4s
""",
    ),
    "dotnet terminal inconclusive": (
        ("dotnet", 3, 2, 0, 1, 0, 0),
        """\
Test summary: total: 3, failed: 0, \x1b[32;1msucceeded: 2\x1b[m, skipped: 0, duration: 0.5s
Build \x1b[32;1msucceeded\x1b[m in 1.2s
""",
    ),
    "dotnet terminal none": (
        ("dotnet", 0, 0, 0, 0, 0, 1),
        """\
    /usr/share/dotnet/sdk/10.0.405/\x1b[1mMicrosoft.TestPlatform.targets\x1b[m(48,5): \x1b[33;1mwarning\x1b[m No test matches the given testcase filter `Name=Nothing` in /w/v10-nunit/bin/Debug/net10.0/v10-nunit.dll
Test summary: total: 0, failed: 0, succeeded: 0, skipped: 0, duration: 0.3s
Build \x1b[33;1msucceeded with 1 warning(s)\x1b[m in 0.7s
""",
    ),
    "dotnet project line inconclusive": (
        ("dotnet", 3, 2, 0, 1, 0, 0),
        """\
Test run for /w/a/bin/Debug/net10.0/a.dll (.NETCoreApp,Version=v10.0)
  Skipped Unsure [13 ms]
Passed!  - Failed:     0, Passed:     2, Skipped:     0, Total:     2, Duration: 15 ms - a.dll (net10.0)
""",
    ),
    "dotnet one project filtered out": (
        ("dotnet", 1, 1, 0, 0, 0, 1),
        """\
No test matches the given testcase filter `Name=One` in /w/b/bin/Debug/net10.0/b.dll
Passed!  - Failed:     0, Passed:     1, Skipped:     0, Total:     1, Duration: 1 ms - a.dll (net10.0)
""",
    ),
    "dotnet verbose pass": (
        ("dotnet", 4, 4, 0, 0, 0, 0),
        """\
Test Run Successful.
Total tests: 4
     Passed: 4
 Total time: 0.2379 Seconds
""",
    ),
    "dotnet verbose fail": (
        ("dotnet", 5, 3, 1, 1, 0, 0),
        """\
Test Run Failed.
Total tests: 5
     Passed: 3
     Failed: 1
    Skipped: 1
 Total time: 0.2959 Seconds
""",
    ),
    # Microsoft.Testing.Platform: MSTest 4.5.3 and xunit.v3 3.2.2.
    "platform pass": (
        ("dotnet", 3, 3, 0, 0, 0, 0),
        """\
Running tests from /w/ms10/bin/Debug/net10.0/ms10.dll (net10.0|arm64)
/w/ms10/bin/Debug/net10.0/ms10.dll (net10.0|arm64) passed (72ms)
Test run summary: Passed!
  total: 3
  failed: 0
  succeeded: 3
  skipped: 0
  duration: 149ms
""",
    ),
    "platform skip": (
        ("dotnet", 3, 2, 0, 1, 0, 0),
        """\
Test run summary: Passed!
  total: 3
  failed: 0
  succeeded: 2
  skipped: 1
  duration: 174ms
""",
    ),
    "platform solution fail": (
        ("dotnet", 5, 3, 2, 0, 0, 0),
        """\
Test run summary: Failed!
  /w/xu10/bin/Debug/net10.0/xu10.dll (net10.0|arm64) failed with 1 error(s) (188ms)
  /w/ms10/bin/Debug/net10.0/ms10.dll (net10.0|arm64) failed with 1 error(s) (138ms)
  total: 5
  failed: 2
  succeeded: 3
  skipped: 0
  duration: 259ms
Test run completed with non-success exit code: 2 (see: https://aka.ms/testingplatform/exitcodes)
""",
    ),
    "platform retry": (
        ("dotnet", 3, 3, 0, 0, 1, 0),
        """\
Test run summary: Failed! - /w/ms10/bin/Debug/net10.0/ms10.dll (net10.0|arm64)
  total: 3
  failed: 1
  succeeded: 2
  skipped: 0
  duration: 59ms
Retry: attempt 1/3 failed - 1 failing test(s), retrying
Retry summary: Passed! after 2/3 attempts
  total: 3
  failed: 0
  succeeded: 3
  skipped: 0
  flaky: 1 (passed after retry)
  retried: 1 test(s), 1 extra run(s)
  duration: 326ms
""",
    ),
    "platform retry, Retry extension 1": (
        ("dotnet", 3, 3, 0, 0, 1, 0),
        """\
Test run summary: Failed! - /w/ms10/bin/Debug/net10.0/ms10.dll (net10.0|arm64)
  total: 3
  failed: 1
  succeeded: 2
  skipped: 0
  duration: 63ms
Tests suite failed, total failed tests: 1, exit code: 2, attempt: 1/3
Test run summary: Passed! - /w/ms10/bin/Debug/net10.0/ms10.dll (net10.0|arm64)
  total: 1
  failed: 0
  succeeded: 1
  skipped: 0
  duration: 60ms
Tests suite completed successfully in 2 attempts
""",
    ),
    # Swift 6.3.3 on macOS and 6.2.4 on Linux.
    "swift testing pass": (
        ("swift", 3, 3, 0, 0, 0, 0),
        """\
✔ Test many(n:) with 3 test cases passed after 0.001 seconds.
✔ Test one() passed after 0.001 seconds.
✔ Test adds() passed after 0.001 seconds.
✔ Suite Group passed after 0.001 seconds.
✔ Test run with 3 tests in 1 suite passed after 0.001 seconds.
""",
    ),
    "swift testing mixed": (
        ("swift", 6, 1, 3, 2, 0, 0),
        """\
➜ Test later() skipped: "later"
◇ Test known() started.
✔ Test adds() passed after 0.001 seconds.
━ Test known() recorded a known issue at T.swift:8:39: Expectation failed: (add(1, 2) → 3) == 4
━ Test known() passed after 0.001 seconds with 1 known issue.
✘ Test breaks() failed after 0.001 seconds with 2 issues.
✘ Test many(n:) with 3 test cases failed after 0.001 seconds with 1 issue.
✘ Test throwsIt() failed after 0.001 seconds with 1 issue.
✘ Test run with 6 tests in 0 suites failed after 0.001 seconds with 5 issues (including 1 known issue).
""",
    ),
    "swift testing cancelled": (
        ("swift", 4, 2, 1, 1, 0, 0),
        """\
✔ Test ok() passed after 0.001 seconds.
⚠︎ Test warn() recorded a warning at T.swift:6:33: Issue recorded
✔ Test warn() passed after 0.001 seconds with 1 warning.
➜ Test stop() was cancelled after 0.001 seconds: "not here"
✘ Test some(n:) with 2 test cases failed after 0.001 seconds with 1 issue.
✘ Test run with 4 tests in 0 suites failed after 0.001 seconds with 2 issues (including 1 warning).
""",
    ),
    "swift testing known issue": (
        ("swift", 3, 1, 0, 2, 0, 0),
        """\
➜ Test later() skipped: "later"
✔ Test adds() passed after 0.001 seconds.
━ Test known() recorded a known issue at T.swift:5:39: Expectation failed: (add(1, 2) → 3) == 4
━ Test known() passed after 0.001 seconds with 1 known issue.
━ Test run with 3 tests in 0 suites passed after 0.001 seconds with 1 known issue.
""",
    ),
    "swift testing suite disabled": (
        ("swift", 5, 2, 0, 3, 0, 0),
        """\
➜ Test d(n:) skipped.
✔ Test ok() passed after 0.001 seconds.
➜ Suite Off skipped: "whole suite"
✔ Test c() passed after 0.001 seconds.
➜ Test b() skipped: "whole suite"
➜ Test a() skipped: "whole suite"
✔ Suite On passed after 0.001 seconds.
✔ Test run with 5 tests in 2 suites passed after 0.001 seconds.
""",
    ),
    "swift filter with xctest": (
        ("swift", 1, 1, 0, 0, 0, 1),
        """\
Test Suite 'Selected tests' started at 2026-12-23 14:57:07.571
Test Suite 'Selected tests' passed at 2026-12-23 14:57:07.572
\t Executed 0 tests, with 0 failures (0 unexpected) in 0.0 (0.0) seconds
✔ Test adds() passed after 0.001 seconds.
✔ Test run with 1 test in 0 suites passed after 0.001 seconds.
""",
    ),
    "swift xctest": (
        ("swift", 2, 1, 0, 1, 0, 0),
        """\
Test Suite 'All tests' started at 2026-12-23 14:57:18.215
\t Executed 2 tests, with 1 test skipped and 0 failures (0 unexpected) in 0.105 (0.105) seconds
\t Executed 2 tests, with 1 test skipped and 0 failures (0 unexpected) in 0.105 (0.105) seconds
Test Suite 'All tests' passed at 2026-12-23 14:57:18.321
\t Executed 2 tests, with 1 test skipped and 0 failures (0 unexpected) in 0.105 (0.105) seconds
✔ Test run with 0 tests in 0 suites passed after 0.001 seconds.
""",
    ),
    # Meson 1.13.1.
    "meson pass": (
        ("meson", 2, 2, 0, 0, 0, 0),
        """\
1/2 good - demo:ok one OK              0.29s
2/2 good - demo:ok two OK              0.29s
Ok:                2  \x20
Fail:              0  \x20
""",
    ),
    "meson mixed": (
        ("meson", 7, 2, 3, 2, 0, 0),
        """\
1/7 good - demo:ok two OK              0.29s
2/7 good - demo:ok one OK              0.29s
3/7 demo:upass         UNEXPECTEDPASS  0.28s
4/7 demo:bad           FAIL            0.58s   exit status 1
5/7 demo:xfail         EXPECTEDFAIL    0.57s   exit status 1
6/7 demo:skip          SKIP            0.85s   exit status 77
demo:slow time out (After 1 seconds)
7/7 demo:slow          TIMEOUT         1.00s   killed by signal 15 SIGTERM
3/7 demo:upass         UNEXPECTEDPASS  0.28s
4/7 demo:bad           FAIL            0.58s   exit status 1
7/7 demo:slow          TIMEOUT         1.00s   killed by signal 15 SIGTERM
Ok:                2  \x20
Expected Fail:     1  \x20
Fail:              1  \x20
Unexpected Pass:   1  \x20
Skipped:           1  \x20
Timeout:           1  \x20
""",
    ),
}

# Real output without a count: it must never read as a run.
UNCOUNTED = {
    "playwright found nothing": "Error: No tests found.\n",
    "playwright --list": (
        "Listing tests:\n  a.spec.js:1:47 › adds\nTotal: 3 tests in 1 file\n"
    ),
    "playwright --forbid-only": (
        "Error: item focused with '.only' is not allowed due to the "
        "'--forbid-only' CLI flag: \"only/a.spec.js two\"\n"
    ),
    "pest found nothing": "\n   INFO  No tests found.\n\n",
    "meson found nothing": "No suitable tests defined.\n",
    "dotnet build": "Build succeeded.\n    0 Warning(s)\n    0 Error(s)\n",
    "swift test --parallel hides the skipped XCTest tests": (
        "[1/2] Testing DemoTests.OldTests/testOne\n"
        "[2/2] Testing DemoTests.OldTests/testSkip\n"
        "✔ Test run with 9 tests in 2 suites passed after 0.001 seconds.\n"
    ),
}

# Summaries that contradict themselves.
CONTRADICTIONS = {
    "nextest": (
        " Nextest run ID 1 with nextest profile: default\n"
        "     Summary [   0.012s] 4 tests run: 3 passed, 0 skipped\n"
    ),
    "playwright": "Running 3 tests using 1 worker\n\n  2 passed (273ms)\n",
    "pest": "\n  Tests:    1 exploded, 4 passed (4 assertions)\n  Duration: 0.04s\n",
}


def counts_of(execution):
    names = "parser executed passed failed skipped retried deselected".split()
    return tuple(getattr(execution, name) for name in names)


def matching_parsers(output):
    """The parser of every family that reads ``output``."""
    text = gate_tests.clean_output(output)
    found = (
        gate_tests._family_execution(family, text)
        for family in gate_tests.PARSER_FAMILIES
    )
    return [execution.parser for execution in found if execution is not None]


def verdict(output, returncode=0):
    run = CommandRun(("test",), returncode, output, 1.0)
    execution = gate_tests.parse_test_execution(output)
    return gate_tests.evaluate_tests(run, execution, earlier.THRESHOLDS).status


class RecordedOutputTests(unittest.TestCase):
    def test_counts(self):
        for name, (expected, output) in RECORDED.items():
            with self.subTest(name):
                execution = gate_tests.parse_test_execution(output)
                self.assertTrue(execution.measured)
                self.assertEqual(counts_of(execution), expected)

    def test_exactly_one_parser_reads_each_sample(self):
        for name, (expected, output) in RECORDED.items():
            with self.subTest(name):
                self.assertEqual(matching_parsers(output), [expected[0]])

    def test_other_runners_output_is_left_to_their_parsers(self):
        samples = {
            "pytest": earlier.PYTEST_FAILED,
            "unittest": earlier.UNITTEST_MIXED,
            "vitest": earlier.VITEST_WORKSPACES,
            "jest": earlier.JEST_WORKSPACES,
            "cargo": earlier.CARGO_WORKSPACE,
            "mocha": earlier.MOCHA_OUTPUT,
            "rspec": earlier.RSPEC_OUTPUT,
            "phpunit": earlier.PHPUNIT_FAILED,
            "maven": earlier.MAVEN_MULTI_MODULE,
            "dotnet": earlier.DOTNET_OUTPUT,
            "swift": earlier.XCTEST_OUTPUT,
            "dart": earlier.DART_OUTPUT,
            "exunit": earlier.EXUNIT_OUTPUT,
            "minitest": earlier.MINITEST_OUTPUT,
            "go-json": earlier.GO_JSON,
        }
        for parser, output in samples.items():
            with self.subTest(parser):
                self.assertEqual(matching_parsers(output), [parser])

    def test_only_a_complete_run_passes(self):
        for name, (expected, output) in RECORDED.items():
            _, executed, _, failed, skipped, _, deselected = expected
            clean = executed and not (failed or skipped or deselected)
            with self.subTest(name):
                self.assertEqual(verdict(output), "pass" if clean else "fail")

    def test_output_without_a_count_is_blocked(self):
        for name, output in {**UNCOUNTED, **CONTRADICTIONS}.items():
            with self.subTest(name):
                self.assertEqual(verdict(output), "blocked")

    def test_two_runners_in_one_command_add_up(self):
        nextest, cargo = RECORDED["nextest pass"][1], earlier.CARGO_WORKSPACE
        alone = gate_tests.parse_test_execution(cargo)
        both = gate_tests.parse_test_execution(nextest + cargo)
        self.assertEqual(both.executed, alone.executed + 4)

    def test_pest_repeating_a_phpunit_summary_counts_once(self):
        pest = "\n  Tests:    4 passed (4 assertions)\n  Duration: 0.04s\n"
        same = pest + "\nOK (4 tests, 4 assertions)\n"
        self.assertEqual(gate_tests.parse_test_execution(same).executed, 4)
        other = pest + "\nOK (5 tests, 5 assertions)\n"
        self.assertEqual(verdict(other), "blocked")

    def test_playwright_errors_outside_tests_fail(self):
        output = (
            "Running 1 test using 1 worker\n\n  1 passed (300ms)\n"
            "  1 error was not a part of any test, see above for details\n"
        )
        self.assertEqual(verdict(output), "fail")

    def test_a_failed_swift_run_without_test_lines_counts_its_issues(self):
        output = "✘ Test run with 3 tests failed after 0.001 seconds with 2 issues.\n"
        execution = gate_tests.parse_test_execution(output)
        self.assertEqual((execution.executed, execution.failed), (3, 2))


class ToolCommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, name, text="", mode=0o644):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)
        return str(path)

    def plan(self, *command):
        tools = recipes.CoverageTools(cargo_llvm_cov="/tools/cargo-llvm-cov")
        return recipes.plan_coverage(self.root, command, self.root / "out", tools)

    def test_pest_is_preferred_to_the_phpunit_it_brings(self):
        phpunit = self.write("vendor/bin/phpunit", mode=0o755)
        self.assertEqual(gate_tests_command.infer_test_command(self.root), [phpunit])
        pest = self.write("vendor/bin/pest", mode=0o755)
        self.assertEqual(gate_tests_command.infer_test_command(self.root), [pest])

    def test_pest_writes_cobertura(self):
        for command in (["vendor/bin/pest"], ["php", "vendor/bin/pest"]):
            recipe = self.plan(*command)
            self.assertEqual(recipe.format, "cobertura")
            self.assertIn("--coverage-cobertura", " ".join(recipe.command))

    def test_nextest_runs_under_cargo_llvm_cov(self):
        recipe = self.plan("cargo", "nextest", "run", "--workspace")
        self.assertEqual(recipe.command[1:4], ("llvm-cov", "nextest", "--lcov"))
        self.assertEqual(recipe.command[-1], "--workspace")
        self.assertIsInstance(self.plan("cargo", "nextest", "list"), str)

    def test_vitest_reports_whole_statements(self):
        self.write(
            "package.json",
            '{"scripts": {"test": "vitest run"}, "devDependencies": '
            '{"vitest": "4", "@vitest/coverage-v8": "4"}}',
        )
        recipe = self.plan("npx", "vitest", "run")
        self.assertEqual(recipe.format, "istanbul-json")
        self.assertEqual(Path(recipe.report).name, "coverage-final.json")
        self.assertIn("--coverage.reporter=json", recipe.command)

    def test_the_testing_platform_has_no_collector(self):
        self.write("global.json", '{"sdk": {"version": "10.0.405"}}')
        self.assertEqual(self.plan("dotnet", "test").format, "cobertura")
        self.write("global.json", '{"test": {"runner": "Microsoft.Testing.Platform"}}')
        self.assertIn("Microsoft.Testing.Platform", self.plan("dotnet", "test"))


# The project's test commits to a repository of its own and reads its project.
PROJECT_TEST = """\
import pathlib, subprocess, tempfile, unittest

def git(folder, *arguments):
    identity = ["-c", "user.name=T", "-c", "user.email=t@example.invalid"]
    command = ["git", "-C", str(folder), *identity, *arguments]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout

class RepositoryTest(unittest.TestCase):
    def test_commits_elsewhere(self):
        with tempfile.TemporaryDirectory() as folder:
            git(folder, "init", "-q")
            (pathlib.Path(folder) / "other.txt").write_text("other")
            git(folder, "add", ".")
            git(folder, "commit", "-q", "-m", "from the test")
            self.assertEqual(git(folder, "ls-files").split(), ["other.txt"])

    def test_reads_the_project(self):
        self.assertIn("app.txt", git(".", "ls-files").split())
"""
HOOK = """\
#!{python}
import sys
from pathlib import Path
sys.path.insert(0, {scripts!r})
from quality_commands import runner_for
run = runner_for(Path.cwd())([sys.executable, "-m", "unittest", "test_app"], 60)
print(run.output)
sys.exit(run.returncode)
"""


class GitHookTests(unittest.TestCase):
    """The tests run from a real pre-commit hook, as Git starts it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name).resolve() / "project"
        self.project.mkdir()
        clean = quality_commands.environment_without(
            quality_commands.GIT_PLACE_VARIABLES
        )
        clean.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        environment = mock.patch.dict(os.environ, clean, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.git("init", "-q", "-b", "main")
        (self.project / "app.txt").write_text("one\n")
        (self.project / ".gitignore").write_text("__pycache__\n")
        (self.project / "test_app.py").write_text(PROJECT_TEST)
        self.git("add", ".")
        self.git("commit", "-q", "-m", "first")
        hook = self.project / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(HOOK.format(python=sys.executable, scripts=str(SCRIPTS)))
        hook.chmod(0o755)

    def git(self, *arguments, folder=None):
        identity = ("-c", "user.name=T", "-c", "user.email=t@example.invalid")
        done = subprocess.run(
            ["git", "-C", str(folder or self.project), *identity, *arguments],
            capture_output=True,
            text=True,
        )
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        return done.stdout

    def assert_committed(self, folder):
        log = self.git("log", "--format=%s", folder=folder).split("\n")
        self.assertEqual(log[:2], ["second", "first"])
        tracked = self.git("ls-files", folder=folder).split()
        self.assertEqual(tracked, [".gitignore", "app.txt", "test_app.py"])
        self.assertEqual(self.git("status", "--porcelain", folder=folder), "")
        self.assertEqual(self.git("config", "core.bare").strip(), "false")

    def test_commit_of_everything(self):
        (self.project / "app.txt").write_text("two\n")
        self.git("commit", "-q", "-a", "-m", "second")
        self.assert_committed(self.project)

    def test_commit_in_a_linked_worktree(self):
        linked = self.project.parent / "linked"
        self.git("worktree", "add", "-q", str(linked), "-b", "side")
        (linked / "app.txt").write_text("two\n")
        self.git("commit", "-q", "-a", "-m", "second", folder=linked)
        self.assert_committed(linked)
        self.assertEqual(self.git("log", "--format=%s", "main").split(), ["first"])


if __name__ == "__main__":
    unittest.main()
