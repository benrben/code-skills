"""prove-it: single test cases read from unittest, pytest and JUnit output."""

from __future__ import annotations

import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "prove-it" / "scripts"))
results = importlib.import_module("proof_results")
del sys.path[0]

UNITTEST_VERBOSE = """\
test_two_lattes (test_shop.Total) ... ok
test_save10 (test_shop.Total.test_save10) ... FAIL
test_crash (test_shop.Total)
The shop must not crash on an empty cart. ... ERROR
test_later (test_shop.Total) ... skipped 'not yet'
test_known (test_shop.Total) ... expected failure

======================================================================
ERROR: test_crash (test_shop.Total)
The shop must not crash on an empty cart.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "{root}/tests/test_shop.py", line 12, in test_crash
    total([])
  File "{root}/shop.py", line 4, in total
    return items[0]
IndexError: list index out of range

======================================================================
FAIL: test_save10 (test_shop.Total.test_save10)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "{root}/tests/test_shop.py", line 8, in test_save10
    self.assertEqual(total(2), 7.2)
AssertionError: 0.0 != 7.2

----------------------------------------------------------------------
Ran 5 tests in 0.001s

FAILED (failures=1, errors=1, skipped=1, expected failures=1)
"""

UNITTEST_QUIET = """\
F.
======================================================================
FAIL: test_save10 (test_shop.Total)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/elsewhere/test_shop.py", line 8, in test_save10
    self.assertEqual(total(2), 7.2)
AssertionError: 0.0 != 7.2

----------------------------------------------------------------------
Ran 6 tests in 0.001s

FAILED (failures=1)
"""

PYTEST = """\
tests/test_cart.py::test_total PASSED                                    [ 25%]
tests/test_cart.py::TestCodes::test_expired FAILED                       [ 50%]
tests/test_cart.py::test_param[2-4] PASSED                               [ 75%]
tests/test_cart.py::test_slow SKIPPED (slow)                             [100%]

=================================== FAILURES ===================================
____________________________ TestCodes.test_expired ____________________________

    def test_expired(self):
>       assert apply("OLD").status == 400
E       AssertionError: assert 200 == 400

tests/test_cart.py:14: AssertionError
=========================== short test summary info ============================
FAILED tests/test_cart.py::TestCodes::test_expired - AssertionError: assert 200 == 400
==================== 1 failed, 2 passed, 1 skipped in 0.05s ====================
"""

PYTEST_QUIET = """\
.F                                                                       [100%]
=========================== short test summary info ============================
FAILED tests/test_cart.py::test_expired - assert 200 == 400
========================= 1 failed, 11 passed in 0.03s =========================
"""

JUNIT = """\
<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="checkout">
    <testcase classname="checkout.Discount" name="valid coupon" time="0.012"/>
    <testcase classname="checkout.Discount" name="expired coupon" time="0.018">
      <failure message="Expected: 400 Received: 200">at src/discount.ts:44:7</failure>
    </testcase>
    <testcase classname="checkout.Discount" name="crash" time="2.5">
      <error>Traceback
  File "{root}/api.py", line 9, in handler
TypeError: nope</error>
    </testcase>
    <testcase classname="checkout.Discount" name="later"><skipped/></testcase>
  </testsuite>
</testsuites>
"""


PYTEST_TWINS = """\
tests/a/test_total.py::test_total FAILED                                 [ 20%]
tests/a/test_total.py::test_p[two words] FAILED                          [ 40%]
tests/a/test_total.py::test_p[x] PASSED                                  [ 60%]
tests/b/test_total.py::test_total PASSED                                 [ 80%]
tests/b/test_total.py::test_q[a - b] FAILED                              [100%]

=================================== FAILURES ===================================
__________________________________ test_total __________________________________
tests/a/test_total.py:3: AssertionError
_______________________________ test_p[two words] ______________________________
tests/a/test_total.py:6: AssertionError
_________________________________ test_q[a - b] ________________________________
tests/b/test_total.py:9: AssertionError
=========================== short test summary info ============================
FAILED tests/a/test_total.py::test_total - assert 1 == 2
FAILED tests/a/test_total.py::test_p[two words] - AssertionError: no
FAILED tests/b/test_total.py::test_q[a - b] - AssertionError: q
========================= 3 failed, 2 passed in 0.01s ==========================
"""

PYTEST_SAME_TITLE = """\
tests/a/test_x.py::test_go FAILED                                        [ 50%]
tests/b/test_x.py::test_go FAILED                                        [100%]
=================================== FAILURES ===================================
___________________________________ test_go ____________________________________
tests/a/test_x.py:3: AssertionError
___________________________________ test_go ____________________________________
shared.py:7: ValueError
============================== 2 failed in 0.01s ===============================
"""

XDIST = """\
[gw0] [ 33%] PASSED tests/test_a.py::test_one
[gw1] [ 66%] FAILED tests/test_a.py::TestC::test_p[two words]
[gw0] [100%] SKIPPED tests/test_a.py::test_later
=================== 1 failed, 1 passed, 1 skipped in 0.31s ===================
"""

UNITTEST_NOISY = """\
setUpClass (test_sub.S) ... ERROR
test_noisy (test_sub.T.test_noisy) ... warning: x
ok
test_s (test_sub.T.test_s) ...
  test_s (test_sub.T.test_s) (n=1) ... FAIL
  test_s (test_sub.T.test_s) (n=2) ... FAIL

======================================================================
FAIL: test_s (test_sub.T.test_s) (n=1)
----------------------------------------------------------------------
AssertionError: 1 != 0

----------------------------------------------------------------------
Ran 2 tests in 0.001s

FAILED (failures=2, errors=1)
"""

UNITTEST_TWINS = """\
test_total (shop.test_a.Total.test_total) ... FAIL
test_total (shop.test_b.Total.test_total) ... ok

======================================================================
FAIL: test_total (shop.test_a.Total.test_total)
----------------------------------------------------------------------
AssertionError: 1 != 2

----------------------------------------------------------------------
Ran 2 tests in 0.001s

FAILED (failures=1)
"""

PLAYWRIGHT = """\
<testsuites>
  <testsuite name="checkout.spec.ts" hostname="chromium">
    <testcase name="applies SAVE10" classname="checkout.spec.ts" time="1,234.5">
      <failure message="expected 7.20">checkout.spec.ts:12:5</failure>
    </testcase>
  </testsuite>
  <testsuite name="checkout.spec.ts" hostname="firefox">
    <testcase name="applies SAVE10" classname="checkout.spec.ts" time="soon"/>
  </testsuite>
  <testsuite name="cart.spec.ts" hostname="firefox">
    <testcase name="each" classname="the cart. All of it"/>
    <testcase name="each" classname="the cart. All of it"><skipped/></testcase>
  </testsuite>
</testsuites>
"""


def by_id(found: dict[str, Any]) -> dict[str, Any]:
    return {item["id"]: item for item in found["cases"]}


class Readers(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_unittest_verbose_output_names_every_case(self) -> None:
        found = results.read(UNITTEST_VERBOSE.format(root=self.root), self.root)
        cases = by_id(found)
        self.assertEqual(
            {key: item["outcome"] for key, item in cases.items()},
            {
                "Total.test_two_lattes": "passed",
                "Total.test_save10": "failed",
                "Total.test_crash": "failed",
                "Total.test_later": "skipped",
                "Total.test_known": "passed",
            },
        )
        crash = cases["Total.test_crash"]
        self.assertEqual(crash["message"], "IndexError: list index out of range")
        self.assertEqual(crash["where"], [["tests/test_shop.py", 12], ["shop.py", 4]])
        self.assertEqual(
            cases["Total.test_save10"]["message"], "AssertionError: 0.0 != 7.2"
        )
        self.assertEqual(cases["Total.test_save10"]["suite"], "Total")
        self.assertIsNone(cases["Total.test_two_lattes"]["ms"])
        self.assertEqual(found["totals"], {"passed": 2, "failed": 2, "skipped": 1})
        self.assertEqual(
            [c["outcome"] for c in found["cases"]][:2], ["failed", "failed"]
        )
        self.assertEqual(found["cases"][-1]["outcome"], "skipped")

    def test_quiet_unittest_output_lists_failures_and_counts_the_rest(self) -> None:
        found = results.read(UNITTEST_QUIET, self.root)
        self.assertEqual([c["id"] for c in found["cases"]], ["Total.test_save10"])
        self.assertEqual(found["cases"][0]["where"], [])
        self.assertEqual(found["totals"], {"passed": 5, "failed": 1, "skipped": 0})
        clean = "..\n" + "-" * 70 + "\nRan 2 tests in 0.0s\n\nOK\n"
        self.assertEqual(results.read(clean, self.root)["totals"]["passed"], 2)
        skipped = "s.\nRan 2 tests in 0.0s\n\nOK (skipped=1)\n"
        self.assertEqual(
            results.read(skipped, self.root)["totals"],
            {"passed": 1, "failed": 0, "skipped": 1},
        )

    def test_pytest_output_with_sections_and_a_summary(self) -> None:
        found = results.read(PYTEST, self.root)
        cases = by_id(found)
        expired = cases["TestCodes.test_expired"]
        self.assertEqual(expired["outcome"], "failed")
        self.assertEqual(expired["message"], "AssertionError: assert 200 == 400")
        self.assertEqual(expired["where"], [["tests/test_cart.py", 14]])
        self.assertEqual(cases["test_cart.test_total"]["outcome"], "passed")
        self.assertEqual(cases["test_cart.test_param[2-4]"]["outcome"], "passed")
        self.assertEqual(cases["test_cart.test_slow"]["outcome"], "skipped")
        self.assertEqual(
            (
                cases["test_cart.test_total"]["where"],
                cases["test_cart.test_total"]["message"],
            ),
            ([], ""),
        )
        self.assertEqual(found["totals"], {"passed": 2, "failed": 1, "skipped": 1})

    def test_quiet_pytest_output_still_names_the_failure(self) -> None:
        found = results.read(PYTEST_QUIET, self.root)
        self.assertEqual(
            [(c["id"], c["message"]) for c in found["cases"]],
            [("test_cart.test_expired", "assert 200 == 400")],
        )
        self.assertEqual(found["totals"], {"passed": 11, "failed": 1, "skipped": 0})

    def test_a_junit_report_wins_over_the_text(self) -> None:
        report = self.root / "junit.xml"
        report.write_text(JUNIT.format(root=self.root), encoding="utf-8")
        (self.root / "src").mkdir()
        found = results.read(UNITTEST_QUIET, self.root, report)
        cases = by_id(found)
        expired = cases["Discount.expired coupon"]
        self.assertEqual(
            (expired["outcome"], expired["ms"], expired["message"]),
            ("failed", 18, "Expected: 400 Received: 200"),
        )
        self.assertEqual(expired["where"], [["src/discount.ts", 44]])
        crash = cases["Discount.crash"]
        self.assertEqual(crash["ms"], 2500)
        self.assertEqual(
            (crash["message"], crash["where"]), ("TypeError: nope", [["api.py", 9]])
        )
        self.assertEqual(cases["Discount.later"]["outcome"], "skipped")
        self.assertIsNone(cases["Discount.later"]["ms"])
        self.assertEqual(found["totals"], {"passed": 1, "failed": 2, "skipped": 1})

    def test_a_long_report_message_is_cut(self) -> None:
        report = self.root / "junit.xml"
        report.write_text(
            f'<testsuite><testcase name="x"><failure message="{"m" * 900}"/>'
            "</testcase></testsuite>",
            encoding="utf-8",
        )
        found = results.read("", self.root, report)["cases"][0]
        self.assertEqual(found["message"], "m" * 500)

    def test_a_broken_or_empty_report_falls_back_to_the_text(self) -> None:
        report = self.root / "junit.xml"
        report.write_text("<testsuites", encoding="utf-8")
        self.assertEqual(
            results.read(UNITTEST_QUIET, self.root, report)["totals"]["failed"], 1
        )
        report.write_text("<testsuites/>", encoding="utf-8")
        self.assertEqual(
            results.read(UNITTEST_QUIET, self.root, report)["totals"]["passed"], 5
        )
        missing = self.root / "none.xml"
        self.assertEqual(
            results.read(UNITTEST_QUIET, self.root, missing)["totals"]["passed"], 5
        )

    def test_pytest_totals_count_errors_as_failures(self) -> None:
        cases = {
            "== 1 failed, 11 passed, 2 errors in 0.1s ==": (11, 3, 0),
            "== 2 passed, 1 error in 0.1s ==": (2, 1, 0),
            "== 1 failed, 3 skipped in 0.1s ==": (0, 1, 3),
        }
        for line, (passed, failed, skipped) in cases.items():
            with self.subTest(line):
                self.assertEqual(
                    results.pytest_totals(["...", line]),
                    {"passed": passed, "failed": failed, "skipped": skipped},
                )
        self.assertIsNone(results.pytest_totals(["2 passed the linter"]))

    def test_unknown_output_gives_no_cases(self) -> None:
        self.assertEqual(
            results.read("all good\n", self.root),
            {"cases": [], "totals": {"passed": 0, "failed": 0, "skipped": 0}},
        )

    def test_messages_prefer_the_error_line(self) -> None:
        self.assertEqual(
            results.message(["x", "ValueError: bad", "more"]), "ValueError: bad"
        )
        self.assertEqual(results.message(["  ", "last words"]), "last words")
        self.assertEqual(results.message([]), "")
        self.assertEqual(len(results.message(["E" * 900])), 500)

    def outcomes(self, found: dict[str, Any]) -> dict[str, str]:
        self.assertEqual(len(by_id(found)), len(found["cases"]), "ids must be unique")
        return {item["id"]: item["outcome"] for item in found["cases"]}

    def test_the_same_test_name_in_two_files_stays_two_cases(self) -> None:
        found = results.read(PYTEST_TWINS, self.root)
        self.assertEqual(
            self.outcomes(found),
            {
                "tests.a.test_total.test_total": "failed",
                "tests.b.test_total.test_total": "passed",
                "test_total.test_p[two words]": "failed",
                "test_total.test_p[x]": "passed",
                "test_total.test_q[a - b]": "failed",
            },
        )
        cases = by_id(found)
        self.assertEqual(
            {key: item["where"] for key, item in cases.items() if item["where"]},
            {
                "tests.a.test_total.test_total": [["tests/a/test_total.py", 3]],
                "test_total.test_p[two words]": [["tests/a/test_total.py", 6]],
                "test_total.test_q[a - b]": [["tests/b/test_total.py", 9]],
            },
        )
        self.assertEqual(cases["test_total.test_p[x]"]["message"], "")
        self.assertEqual(
            cases["test_total.test_q[a - b]"]["message"], "AssertionError: q"
        )

    def test_two_failures_with_one_title_each_keep_their_own_place(self) -> None:
        cases = by_id(results.read(PYTEST_SAME_TITLE, self.root))
        self.assertEqual(
            cases["tests.a.test_x.test_go"]["where"], [["tests/a/test_x.py", 3]]
        )
        self.assertEqual(cases["tests.b.test_x.test_go"]["where"], [["shared.py", 7]])

    def test_a_pass_never_hides_a_failure_of_the_same_test(self) -> None:
        lines = "a.py::test_x FAILED [ 50%]\na.py::test_x PASSED [100%]\n"
        found = results.read(lines, self.root)
        self.assertEqual(self.outcomes(found), {"a.test_x": "failed"})

    def test_parallel_and_colored_pytest_output_names_every_case(self) -> None:
        expected = {
            "test_a.test_one": "passed",
            "TestC.test_p[two words]": "failed",
            "test_a.test_later": "skipped",
        }
        self.assertEqual(self.outcomes(results.read(XDIST, self.root)), expected)
        colored = PYTEST.replace("PASSED", "\x1b[32mPASSED\x1b[0m").replace(
            "====", "\x1b[31m====\x1b[0m"
        )
        self.assertEqual(
            results.read(colored, self.root), results.read(PYTEST, self.root)
        )

    def test_quiet_pytest_totals_have_no_border(self) -> None:
        found = results.read("...F\n1 failed, 3 passed in 0.02s\n", self.root)
        self.assertEqual(found["totals"], {"passed": 3, "failed": 1, "skipped": 0})

    def test_unittest_output_with_prints_subtests_and_a_class_error(self) -> None:
        found = results.read(UNITTEST_NOISY, self.root)
        self.assertEqual(
            self.outcomes(found),
            {"S.setUpClass": "failed", "T.test_noisy": "passed", "T.test_s": "failed"},
        )
        self.assertEqual(found["totals"], {"passed": 1, "failed": 3, "skipped": 0})

    def test_the_same_class_in_two_modules_stays_two_cases(self) -> None:
        found = results.read(UNITTEST_TWINS, self.root)
        self.assertEqual(
            self.outcomes(found),
            {
                "shop.test_a.Total.test_total": "failed",
                "shop.test_b.Total.test_total": "passed",
            },
        )
        failed = by_id(found)["shop.test_a.Total.test_total"]
        self.assertEqual(failed["message"], "AssertionError: 1 != 2")

    def test_one_browser_that_passes_does_not_hide_another_that_fails(self) -> None:
        report = self.root / "junit.xml"
        report.write_text(PLAYWRIGHT, encoding="utf-8")
        found = results.read("", self.root, report)
        self.assertEqual(
            self.outcomes(found),
            {
                "chromium.checkout.spec.ts.applies SAVE10": "failed",
                "firefox.checkout.spec.ts.applies SAVE10": "passed",
                "firefox.the cart. All of it.each": "passed",
                "firefox.the cart. All of it.each (2)": "skipped",
            },
        )
        self.assertEqual(found["totals"], {"passed": 2, "failed": 1, "skipped": 1})
        failed = by_id(found)["chromium.checkout.spec.ts.applies SAVE10"]
        self.assertEqual((failed["suite"], failed["ms"]), ("checkout.spec.ts", 1234500))
        self.assertEqual(failed["where"], [["checkout.spec.ts", 12]])
        self.assertIsNone(by_id(found)["firefox.checkout.spec.ts.applies SAVE10"]["ms"])


if __name__ == "__main__":
    unittest.main()
