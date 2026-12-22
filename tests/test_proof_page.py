"""The workspace page's own code, run in Node with a small stand-in for the DOM."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_fixtures import ROOT, write

PAGE = ROOT / "skills" / "prove-it" / "assets" / "js"
NODE = shutil.which("node")
# Enough of a browser to load the page: a tree of nodes, storage and fetch.
BROWSER = """
import { readFileSync } from "node:fs";
const setup = JSON.parse(readFileSync(process.argv[2], "utf8"));
class Node {
  constructor(tag) {
    Object.assign(this, { tag, id: "", className: "", value: "", title: "", hidden: false, disabled: false, own: "", children: [], attributes: {}, dataset: {}, listeners: {} });
    this.style = { setProperty() {} };
    this.classList = { add() {}, remove() {}, toggle() {} };
  }
  get textContent() { return this.own + this.children.map((c) => (c instanceof Node ? c.textContent : String(c))).join(""); }
  set textContent(text) { this.children = []; this.own = String(text); }
  append(...nodes) { this.children.push(...nodes); nodes.forEach((n) => { if (n instanceof Node) n.parent = this; }); }
  replaceChildren(...nodes) { this.own = ""; this.children = []; this.append(...nodes); }
  setAttribute(name, value) { this.attributes[name] = String(value); if (name === "class") this.className = String(value); }
  addEventListener(name, fn) { (this.listeners[name] = this.listeners[name] || []).push(fn); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); }
  focus() {}
  scrollIntoView() {}
  all() { return [this, ...this.children.flatMap((c) => (c instanceof Node ? c.all() : []))]; }
}
const body = new Node("body");
const windowEvents = {};
globalThis.location = { search: "?feature=cart" };
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.matchMedia = () => ({ matches: false });
globalThis.CSS = { escape: (text) => text };
globalThis.addEventListener = (name, fn) => { windowEvents[name] = fn; };
globalThis.window = globalThis;
globalThis.ResizeObserver = class { observe() {} disconnect() {} };
globalThis.setTimeout = () => 0;
globalThis.document = {
  body, documentElement: new Node("html"),
  querySelector: () => ({ content: "token" }), querySelectorAll: () => [], addEventListener() {},
  createDocumentFragment: () => new Node("span"), createTextNode: (text) => text,
  createElement: (tag) => new Node(tag), createElementNS: (space, tag) => new Node(tag),
  getElementById: (id) => body.all().find((node) => node.id === id) || null,
};
for (const id of ["header", "footer", "main", "flow", "flow-rail", "files", "files-count", "expand-flow", "collapse-left", "expand-left", "resize-left", "resize-right", "center-tabs", "center-body", "right-tabs", "code-pane", "code-bar", "code-body", "checks-body", "comments-body"]) {
  body.append(Object.assign(new Node("div"), { id }));
}
const asked = [];
globalThis.fetch = async (url) => {
  const path = url.split("?")[0];
  asked.push(path);
  const found = setup.answers[path];
  return { ok: found !== undefined, json: async () => (found === undefined ? { error: "no answer for " + path } : found) };
};
const settle = async () => { for (let i = 0; i < 20; i += 1) await new Promise((done) => setImmediate(done)); };
const core = await import("./core.js");
await import("./app.js");
await settle();
const text = (id) => document.getElementById(id).textContent;
const find = (wanted, tag = "button") => body.all().find((n) => n.tag === tag && n.textContent.includes(wanted));
const click = async (wanted) => { find(wanted).listeners.click.forEach((fn) => fn({ target: {} })); await settle(); };
const wake = async () => { if (windowEvents.focus) windowEvents.focus(); await settle(); };
const steps = new Function("page", "return (async () => { with (page) { " + setup.steps + " } })()");
const result = await steps({ core, state: core.state, setup, text, find, click, wake, asked, body });
process.stdout.write(JSON.stringify(result));
"""


def case(name: str, outcome: str = "passed", suite: str = "Cart") -> dict[str, Any]:
    full = f"{suite}.{name}" if suite else name
    found = {"id": full, "name": name, "suite": suite, "outcome": outcome}
    return {**found, "ms": 1, "message": "", "where": []}


def run(cases: Any = (), code: str = "now", **facts: Any) -> dict[str, Any]:
    failed = any(item["outcome"] == "failed" for item in cases)
    return {
        "test": "unit",
        "outcome": "failed" if failed else "passed",
        "exit": 1 if failed else 0,
        "code": code,
        "cases": list(cases),
        "totals": None,
        "failing": {},
        "output": "",
        "seconds": 1,
        "at": "2026-01-01T10:00:00",
        **facts,
    }


NODES = [
    {"id": "total", "label": "Total", "files": ["cart.py"], "tests": ["unit"]},
    {"id": "code", "label": "Code", "tests": ["unit::test_code"]},
]


class Page(unittest.TestCase):
    def page(self, steps: str, runs: Any = (), **facts: Any) -> Any:
        """Open the page on these runs, take the steps, and return their result."""
        self.assertIsNotNone(NODE, "install Node.js to run the page tests")
        spec = {
            "feature": "cart",
            "title": "Cart",
            "mode": "script",
            "tests": [{"name": "unit", "command": ["x"]}],
            "diagram": {"nodes": NODES, "edges": []},
            **facts.get("spec", {}),
        }
        empty: dict[str, Any] = {"shots": [], "verdict": None, "git": {}}
        overview = {
            **empty,
            "spec": spec,
            "runs": list(runs),
            "proofs": [],
            "recordings": facts.get("recordings", []),
            "review": {"comments": [], "viewed": {}},
        }
        answers = {
            "/api/overview": overview,
            "/api/code": {"files": [], "digest": "now"},
            "/api/tests": {"files": facts.get("tests", [])},
            "/api/operations": {"operations": facts.get("operations", [])},
            **facts.get("answers", {}),
        }
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            shutil.copytree(PAGE, home / "js")
            write(home / "js" / "package.json", '{"type": "module"}')
            script = write(home / "js" / "browser.js", BROWSER)
            setup = write(
                home / "setup.json", json.dumps({"answers": answers, "steps": steps})
            )
            done = subprocess.run(
                [str(NODE), str(script), str(setup)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)


class OldResults(Page):
    """A pass counts only for the code it ran on."""

    LOOK = """return {
      header: text("header"), footer: text("footer"), checks: text("checks-body"),
      tab: text("right-tabs"), flow: text("flow"),
      nodes: core.nodes().map((node) => core.nodeStatus(node).status),
      totals: core.totals(), failures: core.failures().length,
      cards: body.all().filter((n) => n.className.startsWith("flow-card")).map((n) => n.title),
    };"""

    def test_a_pass_on_this_code_counts(self) -> None:
        seen = self.page(self.LOOK, [run([case("test_code")])])
        self.assertIn("1 check passed", seen["header"])
        self.assertIn("All checks pass", seen["footer"])
        self.assertIn("1/1", seen["tab"])
        self.assertEqual(seen["nodes"], ["passed", "passed"])

    def test_a_pass_from_before_the_last_change_is_not_a_pass(self) -> None:
        for old in (
            run([case("test_code")], code="before"),
            {k: v for k, v in run([case("test_code")]).items() if k != "code"},
        ):
            with self.subTest(code=old.get("code")):
                seen = self.page(self.LOOK, [old])
                self.assertEqual(seen["nodes"], ["stale", "stale"])
                self.assertEqual(seen["totals"]["passed"], 0)
                self.assertEqual(seen["totals"]["stale"], 1)
                self.assertEqual(seen["failures"], 0)
                self.assertNotIn("checks pass", seen["footer"])
                self.assertIn("1 check is older than the code", seen["footer"])
                self.assertIn("1 passed before the last change", seen["header"])
                self.assertNotIn("not run yet", seen["header"])
                self.assertIn("0/1", seen["tab"])
                self.assertIn("older code", seen["checks"])
                self.assertIn("Passed before the last change", seen["cards"][0])

    def test_a_failure_stays_a_failure_after_a_change(self) -> None:
        cases = [case("test_code", "failed"), case("test_sum")]
        counts = {"passed": 1, "failed": 1, "skipped": 0}
        seen = self.page(self.LOOK, [run(cases, code="before", totals=counts)])
        self.assertEqual(seen["failures"], 1)
        self.assertEqual(seen["nodes"], ["failed", "failed"])
        self.assertIn("1 unresolved failure", seen["footer"])
        self.assertIn("unit1/2", seen["checks"])

    def test_tests_that_never_ran_keep_the_page_from_saying_all_pass(self) -> None:
        tests = [{"name": "unit", "command": ["x"]}, {"name": "ui", "command": ["y"]}]
        seen = self.page(self.LOOK, [run([case("test_code")])], spec={"tests": tests})
        self.assertNotIn("All checks pass", seen["footer"])
        self.assertIn("1 test not run", seen["footer"])

    def test_approving_warns_about_old_and_missing_results(self) -> None:
        steps = 'await click("Approve"); return body.children.at(-1).textContent;'
        tests = [{"name": "unit", "command": ["x"]}, {"name": "ui", "command": ["y"]}]
        old = [run([case("test_code")], code="before")]
        warned = self.page(steps, old, spec={"tests": tests})
        self.assertIn("1 check is older than the code", warned)
        self.assertIn("1 test not run", warned)
        self.assertIn("Approve anyway", warned)
        clean = self.page(steps, [run([case("test_code")])])
        self.assertNotIn("Approve anyway", clean)

    def test_a_part_without_a_test_is_green_only_after_a_good_step(self) -> None:
        steps = """const look = () => core.nodeStatus({ id: "alone" }).status;
        const before = look();
        state.hits.alone = "ok"; const good = look();
        state.hits.alone = "bad"; return [before, good, look()];"""
        self.assertEqual(self.page(steps), ["idle", "passed", "failed"])

    def test_each_status_has_its_own_icon(self) -> None:
        steps = """const drawn = (status) => core.statusIcon(status).children[0].children[0].attributes.d || "circle";
        return ["passed", "failed", "timeout", "stale", "idle"].map(drawn);"""
        passed, failed, timeout, stale, idle = self.page(steps)
        self.assertEqual(failed, timeout)
        self.assertEqual(idle, "circle")
        self.assertEqual(len({passed, failed, stale, idle}), 4)

    def test_coming_back_to_the_page_finds_a_change_made_meanwhile(self) -> None:
        steps = """const before = core.totals();
        await wake();
        const same = core.totals();
        setup.answers["/api/code"] = { files: [], digest: "later" };
        await wake();
        return [before, same, core.totals()].map((t) => [t.passed, t.stale]);"""
        seen = self.page(steps, [run([case("test_code")])])
        self.assertEqual(seen, [[1, 0], [1, 0], [0, 1]])


class Matching(Page):
    """Which case a part or a scenario names, and what that says about it."""

    def outcome(self, wanted: str, cases: Any, **facts: Any) -> str:
        scenario = {"name": "s", "check": {"test": "unit", "case": wanted}}
        steps = "return core.scenarioOutcome(core.scenarios()[0]);"
        spec = {"scenarios": [scenario]}
        return str(self.page(steps, [run(cases, **facts)], spec=spec))

    def test_a_scenario_whose_case_is_not_in_the_run_has_no_result(self) -> None:
        self.assertEqual(self.outcome("test_gone", [case("test_code")]), "idle")
        self.assertEqual(self.outcome("test_code", [case("test_code")]), "passed")
        self.assertEqual(self.outcome("test_code", []), "passed")
        old = self.outcome("test_code", [case("test_code")], code="before")
        self.assertEqual(old, "stale")

    def test_the_page_says_why_a_scenario_has_no_result(self) -> None:
        scenario = {"name": "Pay", "expected": "5", "inputs": {}}
        steps = """state.scenario = 0; state.scenarioSource = "scenario";
        core.render(); return text("strip-slot");"""
        check = {"test": "unit", "case": "test_gone"}
        named = self.page(
            steps,
            [run([case("test_code")])],
            spec={"scenarios": [{**scenario, "check": check}]},
        )
        self.assertIn("The last run of unit names no case test_gone", named)
        waiting = self.page(steps, spec={"scenarios": [{**scenario, "check": check}]})
        self.assertIn("The linked test has not run yet", waiting)
        alone = self.page(steps, spec={"scenarios": [scenario]})
        self.assertIn("no test checks this yet", alone)
        old = self.page(
            steps,
            [run([case("test_code")], code="before")],
            spec={"scenarios": [{**scenario, "check": {"test": "unit"}}]},
        )
        self.assertIn("The linked test passed before the last change", old)

    def test_a_link_finds_every_case_of_a_test_with_many_inputs(self) -> None:
        good = [case("test_code[a-1]"), case("test_code[b.c]")]
        self.assertEqual(self.outcome("test_code", good), "passed")
        self.assertEqual(self.outcome("Cart.test_code", good), "passed")
        self.assertEqual(self.outcome("test_code[a-1]", good), "passed")
        bad = [*good, case("test_code[x]", "failed")]
        self.assertEqual(self.outcome("test_code", bad), "failed")
        self.assertEqual(self.outcome("test_code[a-1]", bad), "passed")

    def test_cases_with_one_name_are_told_apart(self) -> None:
        twins = [case("test_code", suite="Cart"), case("test_code", suite="Bill")]
        steps = """state.groupOpen.unit = true; core.render();
        return body.all().filter((n) => n.className === "case-name").map((n) => n.textContent);"""
        names = self.page(steps, [run([*twins, case("test_abs[-1]")])])
        self.assertEqual(names, ["Cart.test_code", "Bill.test_code", "Abs[-1]"])


class LiveResults(Page):
    """What trying a scenario says, by the answer the app gave."""

    def result(self, scenario: Any, result: Any, linked: str = "idle") -> str:
        given = json.dumps([scenario, result, linked])
        return str(self.page(f"return core.resultOutcome(...{given});"))

    def answer(self, code: Any, linked: str = "idle", **scenario: Any) -> str:
        result = {"kind": "request", "answer": {"status": code, "body": ""}}
        return self.result(scenario, result, linked)

    def command(self, code: Any, linked: str = "idle", **scenario: Any) -> str:
        outcome = "passed" if code == 0 else "failed"
        found = {"outcome": outcome, "exit": code, "output": ""}
        return self.result(scenario, {"kind": "command", "run": found}, linked)

    def test_a_scenario_may_expect_a_refusal(self) -> None:
        self.assertEqual(self.answer(422, status=422, expected="refused"), "passed")
        self.assertEqual(self.answer(200, status=422, expected="refused"), "failed")
        self.assertEqual(self.command(2, status=2), "passed")
        self.assertEqual(self.command(0, status=2), "failed")

    def test_a_refusal_nobody_declared_is_not_called_a_pass(self) -> None:
        self.assertEqual(self.answer(404, expected="refused"), "idle")
        self.assertEqual(self.answer(404, "passed", expected="refused"), "idle")
        self.assertEqual(self.answer(404, "failed", expected="refused"), "failed")
        self.assertEqual(self.answer(404), "failed")
        self.assertEqual(self.answer(400, "passed", expected="refused"), "idle")
        self.assertEqual(self.answer(399, "passed", expected="moved"), "passed")
        self.assertEqual(self.command(3, expected="stops"), "idle")
        self.assertEqual(self.command(3), "failed")

    def test_a_broken_app_fails_whatever_was_expected(self) -> None:
        self.assertEqual(self.answer(500, expected="refused"), "failed")
        self.assertEqual(self.answer(None, status=422), "failed")
        self.assertEqual(self.command(None, expected="stops"), "failed")

    def test_a_good_answer_follows_the_linked_test(self) -> None:
        self.assertEqual(self.answer(200, "passed"), "passed")
        self.assertEqual(self.answer(200, "stale"), "stale")
        self.assertEqual(self.answer(200, "failed", status=200), "failed")
        self.assertEqual(self.command(0), "passed")


class FullStack(Page):
    FULL = {
        "mode": "full",
        "after_url": "http://127.0.0.1:1",
        "api_base": "http://127.0.0.1:2",
        "scenarios": [
            {
                "name": "Refuse a bad code",
                "request": {"method": "POST", "path": "/codes"},
                "status": 422,
                "expected": "422",
            }
        ],
    }

    def test_full_mode_can_send_requests(self) -> None:
        steps = """const tabs = text("center-tabs");
        await click("Requests");
        return { tabs, view: text("view-slot"), asked };"""
        operations = [{"name": "", "method": "GET", "path": "/items"}]
        seen = self.page(steps, spec=self.FULL, operations=operations)
        self.assertIn("Requests", seen["tabs"])
        self.assertIn("/items", seen["view"])
        self.assertIn("/api/operations", seen["asked"])

    def test_a_request_scenario_shows_its_answer_and_verdict(self) -> None:
        steps = """await click("Try a scenario"); await click("Refuse a bad code");
        const strip = document.getElementById("strip-slot");
        return { tab: state.centerTab, view: text("view-slot"), kind: strip.children[0].className, sent: state.requestDraft.path };"""
        sent = {"method": "POST", "path": "/codes?try=1"}
        answer = {"status": 422, "body": '{"error":"no such code"}', "ms": 3}
        given = {
            "/api/scenario": {"kind": "request", "request": sent, "answer": answer}
        }
        seen = self.page(steps, spec=self.FULL, answers=given)
        self.assertEqual(seen["tab"], "requests")
        self.assertIn("no such code", seen["view"])
        self.assertIn("passed", seen["kind"])
        self.assertEqual(seen["sent"], "/codes?try=1")


class Explained(Page):
    """What the page promises about the checks inside one test."""

    def explain(self, line: str, name: str = "test_code", **facts: Any) -> str:
        item = case(name, suite="")
        test = {"id": "test_code", "name": "test_code", "suite": "", "about": ""}
        found = {**test, "line": 1, "checks": [{"line": 2, "text": line}]}
        steps = """state.groupOpen.unit = true;
        state.caseOpen["unit::" + state.runs[0].cases[0].id] = true;
        core.render(); return text("checks-body");"""
        tests = facts.get("tests") or [{"path": "test_cart.py", "tests": [found]}]
        return str(self.page(steps, [run([item])], tests=tests))

    def test_a_bare_assert_promises_no_values(self) -> None:
        shown = self.explain("assert total(2) == 3")
        self.assertNotIn("see the values", shown)
        self.assertIn("A plain assert keeps no values", shown)
        for line in ("self.assertEqual(total(2), 3)", "assert.equal(total(2), 3)"):
            self.assertIn("see the values", self.explain(line))

    def test_one_case_of_many_finds_its_test(self) -> None:
        shown = self.explain("assert total(2) == 3", name="test_code[2-3]")
        self.assertIn("test_cart.py:1", shown)

    def recorded(self, code: str, files: Any, steps: str) -> Any:
        rows = [["+", None, 1, "a = 1"], ["+", None, 2, "b = 2"]]
        changed = {"status": "modified", "added": 2, "removed": 0, "digest": "d"}
        recording = {
            "name": "tests-0",
            "title": "unit",
            "focus": "",
            "at": "2026-01-01T10:00:00",
            "code": code,
            "files": files,
            "outcome": "passed",
            "lines": {"Cart.test_code": {"cart.py": [1, 2]}},
            "checks": [
                {
                    "t": "Cart.test_code",
                    "line": 9,
                    "path": "test_cart.py",
                    "method": "assertEqual",
                    "values": ["3", "3"],
                    "ok": True,
                }
            ],
        }
        changes = [
            {**changed, "path": path, "rows": rows} for path in ("cart.py", "cart.css")
        ]
        node = {**NODES[0], "files": ["cart.py", "cart.css"]}
        return self.page(
            steps,
            [run([case("test_code"), case("test_code", suite="Bill")])],
            spec={"diagram": {"nodes": [node], "edges": []}},
            recordings=[recording],
            answers={"/api/code": {"files": changes, "digest": "now"}},
        )

    PART = (
        """state.selectedNode = "total"; core.render(); return text("checks-body");"""
    )

    def test_lines_count_as_run_only_on_this_code(self) -> None:
        both = ["cart.py", "cart.css"]
        old = self.recorded("before", both, self.PART)
        self.assertIn("Record the tests to see which ones they run", old)
        self.assertIn("Record all tests", old)
        new = self.recorded("now", both, self.PART)
        self.assertIn("2 not run by any recorded test", new)

    def test_a_file_no_recording_follows_is_not_called_run(self) -> None:
        shown = self.recorded("now", ["cart.py"], self.PART)
        self.assertNotIn("Every one ran", shown)
        self.assertIn("No recording follows cart.css", shown)

    def test_recorded_checks_belong_to_one_test_class(self) -> None:
        steps = """state.groupOpen.unit = true;
        for (const id of ["Cart.test_code", "Bill.test_code"]) state.caseOpen["unit::" + id] = true;
        core.render();
        return body.all().filter((n) => n.className === "explain").map((n) => n.textContent.includes("got 3"));"""
        self.assertEqual(self.recorded("now", ["cart.py"], steps), [True, False])


if __name__ == "__main__":
    unittest.main()
