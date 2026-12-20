"""prove-it: review comments, scenarios, page files and JUnit reports."""

from __future__ import annotations

import http.client
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_fixtures import (
    PASS,
    Project,
    Served,
    actions,
    review,
    store,
    write,
)


class ReviewStore(Project):
    def test_comments_are_saved_numbered_and_resolved(self) -> None:
        self.spec()
        for target, text, error in [
            ("nowhere", "hi", "needs a target"),
            ("line:app.py:2", "   ", "1 to 5000"),
            ("node:x", "y" * 5001, "1 to 5000"),
        ]:
            with self.subTest(target), self.assertRaisesRegex(ValueError, error):
                review.add_comment(self.root, "demo", target, text)
        review.add_comment(self.root, "demo", "change", " looks close ")
        longest = review.add_comment(self.root, "demo", "change", "y" * 5000)
        self.assertRegex(longest["comments"][-1]["at"], r"^\d{4}-\d\d-\d\dT\d\d:")
        review.save(self.root, "demo", {**longest, "comments": longest["comments"][:1]})
        data = review.add_comment(self.root, "demo", "line:app.py:2", "why 2?")
        self.assertEqual([c["id"] for c in data["comments"]], [1, 2])
        self.assertEqual(data["comments"][0]["text"], "looks close")
        self.assertFalse(data["comments"][1]["resolved"])
        data = review.resolve(self.root, "demo", 2, True)
        self.assertTrue(data["comments"][1]["resolved"])
        self.assertFalse(data["comments"][0]["resolved"])
        with self.assertRaisesRegex(ValueError, "no comment number 9"):
            review.resolve(self.root, "demo", 9, True)

    def test_viewed_files_and_a_broken_review_file(self) -> None:
        self.spec()
        self.assertEqual(review.load(self.root, "demo"), {"comments": [], "viewed": {}})
        review.mark_viewed(self.root, "demo", "app.py", "abc")
        review.mark_viewed(self.root, "demo", "b.py", "def")
        data = review.mark_viewed(self.root, "demo", "app.py", "")
        self.assertEqual(data["viewed"], {"b.py": "def"})
        review.path(self.root, "demo").write_text("[]", encoding="utf-8")
        self.assertEqual(review.load(self.root, "demo"), {"comments": [], "viewed": {}})

    def test_git_info_names_the_branch_and_the_base(self) -> None:
        info = store.git_info(self.root, "HEAD")
        self.assertEqual(info["base"], "last commit")
        self.assertTrue(info["branch"])
        self.assertEqual(store.git_info(self.root, "abc123")["base"], "abc123")
        with tempfile.TemporaryDirectory() as plain:
            self.assertEqual(store.git_info(Path(plain), "HEAD")["branch"], "")


class ScenarioChecks(unittest.TestCase):
    BASE = {
        "mode": "full",
        "after_url": "http://a",
        "api_base": "http://a",
        "tests": [{"name": "unit", "command": ["x"]}],
        "diagram": {"nodes": [{"id": "box"}]},
    }

    def found(self, **extra: Any) -> list[str]:
        return list(store.problems({**self.BASE, **extra}))

    def test_each_scenario_mistake_is_named(self) -> None:
        cases = {
            "not a list": ({}, "scenarios must be a list"),
            "no name": ([{"open": "/"}], "scenarios[0] needs a name"),
            "not an object": (["x"], "scenarios[0] needs a name"),
            "two actions": (
                [{"name": "a", "open": "/", "command": ["x"]}],
                "scenarios[0] takes one of open, request or command",
            ),
            "open": ([{"name": "a", "open": "x"}], "scenarios[0].open must be a path"),
            "request": (
                [{"name": "a", "request": {"path": "/x"}}],
                "scenarios[0].request needs a method",
            ),
            "command": (
                [{"name": "a", "command": "x"}],
                "scenarios[0].command must be a list",
            ),
            "check": (
                [{"name": "a", "check": {"test": "e2e"}}],
                "scenarios[0].check.test must name",
            ),
            "check shape": ([{"name": "a", "check": "unit"}], "check.test must name"),
            "node": ([{"name": "a", "node": "nope"}], "scenarios[0].node must name"),
        }
        for name, (scenarios, message) in cases.items():
            with self.subTest(name):
                found = self.found(scenarios=scenarios)
                self.assertTrue(any(message in p for p in found), found)
        good = [
            {"name": "page", "open": "/cart", "node": "box", "expected": "x"},
            {"name": "call", "request": {"method": "GET", "path": "/c"}},
            {"name": "run", "command": ["x"], "check": {"test": "unit", "case": "t"}},
        ]
        self.assertEqual(self.found(scenarios=good), [])
        no_diagram = {
            **self.BASE,
            "diagram": None,
            "scenarios": [{"name": "a", "node": "box"}],
        }
        self.assertIn(
            "scenarios[0].node must name a diagram box", store.problems(no_diagram)
        )

    def test_scenarios_wait_for_the_rest_of_the_spec(self) -> None:
        broken = {**self.BASE, "tests": [], "scenarios": [{"open": "/"}]}
        self.assertEqual(
            store.problems(broken), ["tests must list at least one {name, command}"]
        )

    def test_box_kinds_and_single_case_links(self) -> None:
        bad = {"nodes": [{"id": "a", "kind": "robot"}]}
        self.assertTrue(
            any("kind must be one of" in p for p in self.found(diagram=bad))
        )
        good = {"nodes": [{"id": "a", "kind": "database", "tests": ["unit::test_x"]}]}
        self.assertEqual(self.found(diagram=good), [])
        wrong = {"nodes": [{"id": "a", "tests": ["e2e::test_x", 3]}]}
        self.assertTrue(
            any("tests must list names" in p for p in self.found(diagram=wrong))
        )
        self.assertEqual(store.proof_diagram.test_groups("x"), "x")


class ReviewServer(Served):
    def test_the_page_files_are_served_and_nothing_else(self) -> None:
        status, body = self.call("/assets/js/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"export", body)
        self.assertEqual(self.call("/assets/workspace.css")[0], 200)
        self.assertEqual(self.call("/assets/js/none.js")[0], 404)
        self.assertEqual(self.call("/assets/../scripts/proof_server.py")[0], 404)
        self.assertEqual(self.call("/assets/js/app.py")[0], 404)

    def test_the_overview_carries_the_review_and_git(self) -> None:
        overview = self.call("/api/overview")[1]
        self.assertEqual(overview["review"], {"comments": [], "viewed": {}})
        self.assertEqual(overview["git"]["base"], "last commit")

    def test_comments_viewed_and_resolve_through_the_page(self) -> None:
        status, data = self.call("/api/comment", {"target": "node:box", "text": "ok"})
        self.assertEqual((status, data["comments"][0]["target"]), (200, "node:box"))
        self.assertEqual(self.call("/api/comment", {"text": "no target"})[0], 400)
        data = self.call("/api/resolve", {"id": 1})[1]
        self.assertTrue(data["comments"][0]["resolved"])
        data = self.call("/api/resolve", {"id": 1, "resolved": False})[1]
        self.assertFalse(data["comments"][0]["resolved"])
        data = self.call("/api/viewed", {"path": "app.py", "digest": "abc"})[1]
        self.assertEqual(data["viewed"], {"app.py": "abc"})
        data = self.call("/api/viewed", {"path": "app.py", "digest": None})[1]
        self.assertEqual(data["viewed"], {})
        self.assertEqual(
            self.call("/api/comment", {"target": "change", "text": "x"}, token=None)[0],
            403,
        )

    def test_a_resolve_without_a_number_or_a_body_length_changes_nothing(self) -> None:
        self.call("/api/comment", {"target": "change", "text": "first"})
        connection = http.client.HTTPConnection(self.url.split("//")[1], timeout=10)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/api/resolve?feature=demo")
        connection.putheader("X-Proof-Token", self.space.token)
        connection.endheaders()
        answer = connection.getresponse()
        self.assertEqual(answer.status, 400)
        self.assertIn(b"no comment number 0", answer.read())
        comments = self.call("/api/overview")[1]["review"]["comments"]
        self.assertFalse(comments[0]["resolved"])

    def test_scenarios_open_call_or_run(self) -> None:
        self.spec(
            after_url="http://127.0.0.1:1/shop/",
            scenarios=[
                {"name": "page", "open": "/cart?x=1"},
                {
                    "name": "call",
                    "request": {"method": "POST", "path": "/c", "body": {"a": 1}},
                },
                {"name": "run", "command": PASS},
            ],
        )
        opened = self.call("/api/scenario", {"index": 0})[1]
        self.assertEqual(opened, {"kind": "open", "url": "http://127.0.0.1:1/cart?x=1"})
        called = self.call("/api/scenario", {"index": 1})[1]
        self.assertEqual((called["kind"], called["answer"]["status"]), ("request", 201))
        ran = self.call("/api/scenario", {"index": 2})[1]
        self.assertEqual((ran["kind"], ran["run"]["outcome"]), ("command", "passed"))
        self.assertEqual(store.runs(self.root, "demo"), [])
        self.assertEqual(
            self.call("/api/scenario", {"index": 3})[1]["error"], "no scenario number 3"
        )

    def test_a_scenario_without_a_page_address_opens_nothing(self) -> None:
        spec = self.spec(
            "tool",
            after_url="",
            mode="script",
            commands=[{"command": PASS}],
            scenarios=[{"name": "p", "open": "/"}],
        )
        self.assertEqual(
            actions.reproduce(self.root, spec, 0, "HEAD"), {"kind": "open", "url": ""}
        )


class Reports(Project):
    def test_a_fresh_junit_report_inside_the_project_gives_the_cases(self) -> None:
        report = "out/junit.xml"
        writer = (
            "import pathlib; p = pathlib.Path('out'); p.mkdir(exist_ok=True); "
            "(p / 'junit.xml').write_text('<testsuite><testcase classname=\"a.B\" name=\"c\"/></testsuite>')"
        )
        spec = self.spec(
            tests=[
                {
                    "name": "js",
                    "command": [sys.executable, "-c", writer],
                    "report": report,
                }
            ]
        )
        run = actions.run_test(self.root, spec, 0, "HEAD")
        self.assertEqual([c["id"] for c in run["cases"]], ["B.c"])
        self.assertEqual(run["totals"], {"passed": 1, "failed": 0, "skipped": 0})

    def test_old_or_outside_reports_are_ignored(self) -> None:
        write(self.root / "old.xml", "<testsuite><testcase name='x'/></testsuite>")
        os.utime(self.root / "old.xml", (1, 1))
        later = time.time()
        self.assertIsNone(actions.fresh_report(self.root, {"report": "old.xml"}, later))
        self.assertIsNotNone(actions.fresh_report(self.root, {"report": "old.xml"}, 2))
        self.assertIsNone(actions.fresh_report(self.root, {"report": "../x.xml"}, 0))
        self.assertIsNone(actions.fresh_report(self.root, {"report": "none.xml"}, 0))
        self.assertIsNone(actions.fresh_report(self.root, {}, 0))


if __name__ == "__main__":
    unittest.main()
