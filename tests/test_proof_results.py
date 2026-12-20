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


if __name__ == "__main__":
    unittest.main()
