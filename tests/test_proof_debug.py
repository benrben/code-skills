"""prove-it's debugger: the recorders, the recordings, test facts and scenario values."""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_fixtures import (
    SCRIPTS,
    Project,
    Served,
    actions,
    store,
    write,
)

del sys.path[0]
sys.path.insert(0, str(SCRIPTS))
recording = importlib.import_module("proof_debug.recording")
facts = importlib.import_module("proof_debug.facts")
del sys.path[0]

RUNTIME = SCRIPTS / "proof_debug" / "runtime"
_spec = importlib.util.spec_from_file_location(
    "proof_runtime", RUNTIME / "sitecustomize.py"
)
assert _spec is not None and _spec.loader is not None
runtime = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runtime)
HERE = os.path.realpath(__file__)

APP_TESTS = """import unittest
from app import total


class Total(unittest.TestCase):
    def test_two(self):
        '''The total is two.'''
        self.assertEqual(total(), 2)

    def test_three(self):
        self.assertEqual(total(), 3)
"""


def node_version() -> tuple[int, ...]:
    node = shutil.which("node")
    if not node:
        return (0,)
    text = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    return tuple(int(part) for part in text.strip().lstrip("v").split(".")[:2])


class Broken:
    def __repr__(self) -> str:
        raise RuntimeError("no repr")


class Recorder(unittest.TestCase):
    def recorder(self, focus: str = "", limit: int = 100) -> Any:
        return runtime.Recorder(str(Path(HERE).parent), {HERE}, focus, limit)

    def test_values_leave_out_modules_functions_and_hidden_names(self) -> None:
        frame = sys._getframe()
        number, broken, __hidden = 3, Broken(), 1
        found = runtime.values(frame)
        self.assertEqual(found["number"], "3")
        self.assertTrue(found["broken"].startswith("<Broken instance"))
        with mock.patch.object(runtime.SHORT, "repr", side_effect=RuntimeError):
            self.assertEqual(
                runtime.text(broken), "<Broken: repr failed with RuntimeError>"
            )
        self.assertNotIn("__hidden", found)
        self.assertNotIn("runtime", found)
        with mock.patch.object(runtime, "VALUES_PER_STEP", 1):
            self.assertEqual(len(runtime.values(frame)), 1)
        self.assertEqual((number, __hidden), (3, 1))
        self.assertIsNone(runtime.stop_tracing(frame, "call", None))

    def test_a_focus_names_a_test_its_method_or_its_class(self) -> None:
        for focus in ("Total.test_two", "test_two", "Total"):
            self.assertTrue(runtime.matches("Total.test_two", focus))
        self.assertFalse(runtime.matches("Total.test_two", "test_three"))
        self.assertTrue(runtime.test_file("/x/test_shop.py"))
        self.assertTrue(runtime.test_file("/x/shop_test.py"))
        self.assertFalse(runtime.test_file("/x/shop.py"))
        self.assertIsNone(runtime.failures(None))

    def test_a_watched_frame_records_its_call_lines_errors_and_return(self) -> None:
        recorder = self.recorder()
        frame = sys._getframe()
        tracer = recorder.on_call(frame, "call", None)
        self.assertEqual(tracer, recorder.on_event)
        self.assertEqual(recorder.test, "Recorder." + frame.f_code.co_name)
        recorder.on_event(frame, "exception", (ValueError, ValueError("bad"), None))
        recorder.on_event(frame, "line", None)
        recorder.on_event(frame, "return", 5)
        events = [step["event"] for step in recorder.steps]
        self.assertEqual(events, ["call", "exception", "line", "return"])
        self.assertFalse(recorder.truncated)
        self.assertEqual(recorder.steps[1]["value"], "ValueError: ValueError('bad')")
        self.assertEqual(recorder.steps[3]["value"], "5")
        self.assertEqual(recorder.steps[0]["path"], Path(HERE).name)
        self.assertEqual(recorder.depths, {})
        self.assertIn(
            frame.f_lineno - 9, recorder.lines[recorder.test][Path(HERE).name]
        )

    def test_an_error_no_line_catches_leaves_the_call(self) -> None:
        recorder = self.recorder()
        frame = sys._getframe()
        recorder.on_call(frame, "call", None)
        recorder.on_event(frame, "exception", (KeyError, KeyError("x"), None))
        recorder.on_event(frame, "return", None)
        self.assertEqual(
            [step["event"] for step in recorder.steps], ["call", "exception", "unwind"]
        )
        self.assertNotIn("value", recorder.steps[2])
        self.assertEqual((recorder.depths, recorder.raising), ({}, set()))

    def test_other_frames_and_events_are_not_traced(self) -> None:
        recorder = self.recorder()
        frame = sys._getframe()
        self.assertIsNone(recorder.on_call(frame, "line", None))
        recorder.files = set()
        self.assertIsNone(recorder.on_call(frame, "call", None))
        self.assertEqual(recorder.steps, [])
        self.assertEqual(recorder.place("/elsewhere/x.py"), "/elsewhere/x.py")
        self.assertEqual(recorder.depth_of(None), -1)

    def test_a_focus_and_the_step_limit_keep_lines_but_not_steps(self) -> None:
        recorder = self.recorder(focus="Other.test_x", limit=1)
        frame = sys._getframe()
        recorder.on_call(frame, "call", None)
        self.assertEqual(recorder.steps, [])
        self.assertTrue(recorder.lines)
        recorder = self.recorder(limit=1)
        recorder.in_unittest = True
        recorder.on_call(frame, "call", None)
        recorder.on_event(frame, "line", None)
        self.assertEqual(len(recorder.steps), 1)
        self.assertTrue(recorder.truncated)
        self.assertEqual(recorder.test, "")

    def test_a_plain_test_function_is_a_test_outside_unittest_only(self) -> None:
        def test_plain() -> Any:
            return sys._getframe()

        recorder = self.recorder()
        recorder.in_unittest = True
        recorder.function_test(test_plain())
        self.assertEqual(recorder.tests, [])
        recorder.in_unittest = False
        recorder.function_test(test_plain())
        self.assertEqual(recorder.test, "test_proof_debug.test_plain")

    def test_unittest_runs_and_checks_are_recorded(self) -> None:
        inside: list[bool] = []

        class Probe(unittest.TestCase):
            def test_good(self) -> None:
                inside.append(recorder.in_unittest)
                self.assertEqual({"a": 1}, {"a": 1})

            def test_bad(self) -> None:
                self.assertEqual(1, 2)

        recorder = self.recorder()
        runtime.watch_unittest(recorder, Probe)
        result = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromTestCase(Probe).run(result)
        Probe("test_good").run()
        self.assertEqual(len(result.failures), 1)
        ok = {test["name"]: test["ok"] for test in recorder.tests}
        self.assertEqual(ok, {"test_bad": False, "test_good": None})
        self.assertEqual([test["ok"] for test in recorder.tests[:2]], [False, True])
        checks = {check["t"]: check for check in recorder.checks}
        self.assertEqual(checks["Probe.test_bad"]["values"], ["1", "2"])
        self.assertFalse(checks["Probe.test_bad"]["ok"])
        self.assertIn("1 != 2", checks["Probe.test_bad"]["message"])
        self.assertTrue(checks["Probe.test_good"]["ok"])
        self.assertEqual(len(recorder.checks), 3)
        self.assertEqual(recorder.test, "")
        self.assertEqual(inside, [True, True])
        self.assertFalse(recorder.in_unittest)
        recorder.end(True)

    def test_the_result_is_saved_as_json_when_the_process_ends(self) -> None:
        recorder = self.recorder()
        recorder.lines = {"T.test_a": {"a.py": {3, 1}}}
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(runtime.sys, "settrace"),
            mock.patch.object(runtime.threading, "settrace"),
        ):
            recorder.save(folder)
            saved = json.loads(Path(folder, f"py-{os.getpid()}.json").read_text())
        self.assertEqual(saved["lines"], {"T.test_a": {"a.py": [1, 3]}})
        self.assertEqual(saved["lang"], "py")

    def test_install_only_when_asked(self) -> None:
        self.assertIsNone(runtime.install({}))
        environ = {
            "PROOF_RECORD": "/tmp/out",
            "PROOF_RECORD_FILES": json.dumps([HERE]),
            "PROOF_RECORD_FOCUS": "test_x",
            "PROOF_RECORD_STEPS": "9",
        }
        with (
            mock.patch.object(runtime, "watch_unittest") as watch,
            mock.patch.object(runtime.sys, "settrace") as trace,
            mock.patch.object(runtime.threading, "settrace"),
            mock.patch.object(runtime.atexit, "register") as register,
        ):
            found = runtime.install(environ)
        self.assertEqual((found.focus, found.limit, found.files), ("test_x", 9, {HERE}))
        watch.assert_called_once_with(found)
        trace.assert_called_once_with(found.on_call)
        register.assert_called_once_with(found.save, "/tmp/out")

    def test_the_projects_own_sitecustomize_still_loads(self) -> None:
        with tempfile.TemporaryDirectory() as other:
            write(
                Path(other) / "sitecustomize.py",
                "import os\nos.environ['PROOF_SEEN'] = '1'\n",
            )
            with (
                mock.patch.object(sys, "path", [runtime.HERE, other]),
                mock.patch.dict(os.environ),
            ):
                runtime.load_hidden_sitecustomize()
                self.assertEqual(os.environ.get("PROOF_SEEN"), "1")
                self.assertEqual(sys.path, [other])
            with mock.patch.object(sys, "path", [runtime.HERE]):
                runtime.load_hidden_sitecustomize()


class Recordings(Project):
    def setUp(self) -> None:
        super().setUp()
        write(self.root / "tests" / "test_app.py", APP_TESTS)
        command = [sys.executable, "-m", "unittest", "-v", "tests.test_app"]
        self.data = self.spec(
            tests=[{"name": "app tests", "command": command}],
            commands=[{"command": [sys.executable, "-c", "import app; app.total()"]}],
            scenarios=[
                {
                    "name": "say",
                    "command": [sys.executable, "-c", "print('{word}')"],
                    "inputs": {"word": "hi"},
                },
                {"name": "page", "open": "/"},
            ],
        )

    def test_the_environment_switches_on_the_recorders_it_needs(self) -> None:
        with mock.patch.dict(
            os.environ, {"PYTHONPATH": "/mine", "NODE_OPTIONS": "--x"}
        ):
            python = recording.environment(self.root, ["a.py"], "/out", "")
            both = recording.environment(self.root, ["a.py", "b.mjs"], "/out", "T")
        self.assertEqual(
            python["PYTHONPATH"], str(recording.RUNTIME) + os.pathsep + "/mine"
        )
        self.assertEqual(python["NODE_OPTIONS"], "--x")
        self.assertTrue(both["NODE_OPTIONS"].startswith("--import=file://"))
        self.assertTrue(both["NODE_OPTIONS"].endswith(" --x"))
        self.assertEqual(
            json.loads(both["PROOF_RECORD_FILES"])[1], str(self.root / "b.mjs")
        )
        self.assertEqual(both["PROOF_RECORD_FOCUS"], "T")

    def test_a_recorded_test_keeps_its_steps_checks_and_lines(self) -> None:
        done = recording.record(self.root, self.data, "tests", 0, "HEAD", "test_three")
        found = done["recording"]
        self.assertEqual(done["run"]["outcome"], "failed")
        self.assertEqual(store.runs(self.root, "demo")[-1]["outcome"], "failed")
        self.assertEqual(found["files"], ["app.py", "tests/test_app.py"])
        self.assertEqual({step["t"] for step in found["steps"]}, {"Total.test_three"})
        self.assertIn(
            {"path": "app.py", "line": 2},
            [{k: s[k] for k in ("path", "line")} for s in found["steps"]],
        )
        failed = [check for check in found["checks"] if not check["ok"]]
        self.assertEqual(failed[0]["values"], ["2", "3"])
        self.assertEqual(found["lines"]["Total.test_two"]["app.py"], [1, 2])
        self.assertEqual(found["languages"], ["py"])
        self.assertEqual(found["note"], "")
        loaded = recording.load(self.root, "demo", "tests-0")
        self.assertEqual(loaded["steps"], found["steps"])
        summary = recording.summaries(self.root, "demo")[0]
        self.assertNotIn("steps", summary)
        self.assertEqual(summary["count"], len(found["steps"]))

    def test_commands_and_scenarios_with_values_can_be_recorded(self) -> None:
        command = recording.record(self.root, self.data, "commands", 0, "HEAD")
        self.assertEqual(command["recording"]["steps"][-1]["value"], "2")
        self.assertEqual(len(store.runs(self.root, "demo")), 0)
        said = recording.record(
            self.root, self.data, "scenarios", 0, "HEAD", inputs={"word": "yo"}
        )
        self.assertIn("yo", said["run"]["output"])

    def test_what_cannot_be_recorded_says_why(self) -> None:
        with self.assertRaisesRegex(ValueError, "record one of"):
            recording.record(self.root, self.data, "calls", 0, "HEAD")
        with self.assertRaisesRegex(ValueError, "only a test"):
            recording.record(self.root, self.data, "scenarios", 1, "HEAD")
        with self.assertRaisesRegex(ValueError, "no recording called"):
            recording.load(self.root, "demo", "../x")
        with self.assertRaisesRegex(FileNotFoundError, "yet"):
            recording.load(self.root, "demo", "tests-3")
        self.assertEqual(recording.summaries(self.root, "demo"), [])
        write(self.root / "notes.txt", "changed")
        (self.root / "app.py").unlink()
        (self.root / "tests" / "test_app.py").unlink()
        with self.assertRaisesRegex(ValueError, "no changed Python or JavaScript"):
            recording.record(self.root, self.data, "tests", 0, "HEAD")

    def test_a_run_python_does_not_record_says_so(self) -> None:
        isolated = dict(
            self.data, tests=[{"command": [sys.executable, "-I", "-c", "print(1)"]}]
        )
        found = recording.record(self.root, isolated, "tests", 0, "HEAD")["recording"]
        self.assertEqual(found["steps"], [])
        self.assertIn("Nothing was recorded", found["note"])

    def test_node_processes_are_joined_by_their_order(self) -> None:
        folder = self.root / "out"
        lines = [
            {"k": "start", "started": 2.0, "argv": ["a.test.js"]},
            {
                "k": "check",
                "seq": 2,
                "t": "adds",
                "path": "a.test.js",
                "line": 4,
                "method": "equal",
                "values": ["1", "1"],
                "ok": True,
                "message": "",
            },
            {
                "k": "check",
                "seq": 5,
                "t": "fails",
                "path": "a.test.js",
                "line": 8,
                "method": "equal",
                "values": ["1", "2"],
                "ok": False,
                "message": "no",
            },
            {
                "k": "check",
                "seq": 6,
                "t": "only checks",
                "path": "a.test.js",
                "line": 9,
                "method": "ok",
                "values": ["true"],
                "ok": True,
                "message": "",
            },
        ]
        write(
            folder / "node-7-main.jsonl",
            "\n".join(json.dumps(item) for item in lines) + "\n{broken",
        )
        steps = [
            {
                "k": "step",
                "seq": 1,
                "t": "adds",
                "path": "a.js",
                "line": 1,
                "fn": "add",
                "depth": 0,
                "event": "line",
                "vars": {},
            },
            {
                "k": "step",
                "seq": 3,
                "t": "fails",
                "path": "a.js",
                "line": 1,
                "fn": "add",
                "depth": 0,
                "event": "line",
                "vars": {},
            },
            {
                "k": "step",
                "seq": 4,
                "t": "",
                "path": "a.js",
                "line": 2,
                "fn": "add",
                "depth": 0,
                "event": "line",
                "vars": {},
            },
            {"k": "cov", "t": "adds", "path": "a.js", "line": 1},
            {"k": "truncated"},
        ]
        write(
            folder / "node-7-steps.jsonl", "\n".join(json.dumps(item) for item in steps)
        )
        write(
            folder / "py-1.json",
            json.dumps(
                {
                    "lang": "py",
                    "started": 1.0,
                    "steps": [{"t": "", "path": "b.py", "line": 1}],
                    "checks": [{"t": "", "step": 1}],
                    "tests": [
                        {"id": "T.test", "name": "test", "start": 0, "end": 1},
                        {"id": "T.open", "name": "open", "start": 1},
                    ],
                    "lines": {"": {"b.py": [1]}},
                    "truncated": False,
                }
            ),
        )
        found = recording.merge(recording.parts(folder))
        self.assertEqual(
            [step["path"] for step in found["steps"]], ["b.py", "a.js", "a.js", "a.js"]
        )
        self.assertEqual([check["step"] for check in found["checks"]], [1, 2, 4, 4])
        tests = {test["id"]: test for test in found["tests"]}
        self.assertEqual(
            (tests["adds"]["start"], tests["adds"]["end"], tests["adds"]["ok"]),
            (1, 2, True),
        )
        self.assertFalse(tests["fails"]["ok"])
        self.assertIsNone(tests["T.open"].get("end"))
        self.assertEqual(tests["only checks"]["start"], 4)
        self.assertEqual(found["lines"]["adds"], {"a.js": [1]})
        self.assertTrue(found["truncated"])
        self.assertEqual(found["languages"], ["js", "py"])
        self.assertNotIn("seq", found["steps"][1])
        self.assertEqual(recording.json_lines(folder / "none.jsonl"), [])
        with mock.patch.object(recording, "STEP_LIMIT", 2):
            self.assertEqual(len(recording.merge(recording.parts(folder))["steps"]), 2)

    def test_a_recording_is_cut_only_past_its_limit(self) -> None:
        main = self.root / "plain" / "node-8-main.jsonl"
        write(main, json.dumps({"k": "cov", "t": "a", "path": "a.js", "line": 1}))
        part = recording.node_part(main)
        self.assertEqual((part["started"], part["truncated"]), (0, False))
        two = dict(part, steps=[{"t": ""}, {"t": ""}], tests=[])
        with mock.patch.object(recording, "STEP_LIMIT", 2):
            self.assertFalse(recording.merge([two])["truncated"])
            self.assertTrue(recording.merge([two, dict(two, steps=[{}])])["truncated"])

    def test_a_node_test_is_recorded_line_by_line(self) -> None:
        """Needs Node.js 20.6 or newer on the PATH, like the recorder itself."""
        self.assertGreaterEqual(node_version(), (20, 6), "install Node.js 20.6+")
        write(self.root / "package.json", '{"type": "module"}\n')
        write(
            self.root / "cart.js",
            "export function total(a, b) {\n  const sum = a + b;\n  return sum;\n}\n",
        )
        write(
            self.root / "test" / "cart.test.js",
            'import { test } from "node:test";\nimport assert from "node:assert/strict";\nimport { total } from "../cart.js";\n\n// Two and two.\ntest("adds two numbers", () => {\n  assert.equal(total(2, 2), 5);\n});\n',
        )
        data = self.spec(
            tests=[{"name": "node", "command": ["node", "--test", "test/cart.test.js"]}]
        )
        found = recording.record(self.root, data, "tests", 0, "HEAD")["recording"]
        lines = [(step["path"], step["line"]) for step in found["steps"]]
        self.assertIn(("cart.js", 2), lines)
        values = [
            step["vars"]
            for step in found["steps"]
            if step["path"] == "cart.js" and step["line"] == 3
        ]
        self.assertEqual(values[0]["sum"], "4")
        check = found["checks"][0]
        self.assertEqual(
            (check["t"], check["values"], check["ok"]),
            ("adds two numbers", ["4", "5"], False),
        )
        self.assertEqual(found["tests"][0]["name"], "adds two numbers")
        self.assertIn(2, found["lines"]["adds two numbers"]["cart.js"])


class TestFacts(Project):
    def test_python_tests_say_what_they_check(self) -> None:
        source = (
            "import pytest\n\n"
            "class Cart:\n"
            "    def test_doc(self):\n"
            "        '''Adds two lattes.\n\n        More.'''\n"
            "        assert total() == 8\n"
            "    def test_comment(self):\n"
            "        # A comment says why.\n"
            "        with pytest.raises(ValueError):\n"
            "            self.assertEqual(1, 1)\n"
            "    def helper(self):\n"
            "        pass\n\n"
            "async def test_plain():\n"
            "    x = 1\n"
            "    # Not about the test.\n"
        )
        found = facts.python_tests(source, "tests/test_cart.py")
        self.assertEqual(
            [t["id"] for t in found],
            ["Cart.test_doc", "Cart.test_comment", "test_cart.test_plain"],
        )
        self.assertEqual(found[0]["about"], "Adds two lattes.")
        self.assertEqual(
            found[0]["checks"], [{"line": 8, "text": "assert total() == 8"}]
        )
        self.assertEqual(found[1]["about"], "A comment says why.")
        self.assertEqual([c["line"] for c in found[1]["checks"]], [11, 12])
        self.assertEqual((found[2]["about"], found[2]["checks"]), ("", []))
        self.assertEqual(facts.python_tests("def (:", "x.py"), [])

    def test_javascript_tests_say_what_they_check(self) -> None:
        source = (
            'describe("cart", () => {\n'
            "  // Two lattes cost eight.\n"
            '  it("adds", () => {\n'
            "    expect(total()).toBe(8);\n"
            "  });\n"
            "  test.skip('skips', () => {\n"
            "    assert.equal(1, 1);\n"
            "  });\n"
            "});\n"
        )
        found = facts.script_tests("const a = 1;\nassert(a);\n" + source)
        self.assertEqual([t["id"] for t in found], ["cart.adds", "cart.skips"])
        self.assertEqual(found[0]["about"], "Two lattes cost eight.")
        self.assertEqual(found[0]["checks"][0]["line"], 6)
        self.assertEqual(found[1]["about"], "")
        self.assertEqual(
            facts.script_tests('test("top", () => {});\n// Not about it.'),
            [
                {
                    "id": "top",
                    "name": "top",
                    "suite": "",
                    "line": 1,
                    "about": "",
                    "checks": [],
                }
            ],
        )

    def test_only_changed_test_files_are_read(self) -> None:
        write(self.root / "tests" / "test_app.py", APP_TESTS)
        write(self.root / "tests" / "cart.test.js", 'test("x", () => {});\n')
        write(self.root / "tests" / "notes.md", "not code")
        write(self.root / "tests" / "test_empty.py", "x = 1\n")
        write(self.root / ".proof" / "demo" / "test_x.py", "def test_a():\n    pass\n")
        found = facts.test_files(self.root, "HEAD")
        self.assertEqual(
            [item["path"] for item in found],
            ["tests/cart.test.js", "tests/test_app.py"],
        )
        self.assertEqual(found[1]["tests"][0]["about"], "The total is two.")
        self.assertEqual(facts.facts(self.root, "tests/gone.py"), [])


class ScenarioValues(unittest.TestCase):
    SCENARIO = {
        "name": "x",
        "request": {
            "method": "POST",
            "path": "/items/{id}",
            "body": {
                "qty": "{qty}",
                "code": "{code}",
                "note": "for {code}",
                "list": ["{code}"],
                "n": 1,
            },
        },
        "inputs": {"qty": 2, "code": "SAVE10", "id": "a", "rate": 1.5},
    }

    def test_values_fill_requests_with_their_types(self) -> None:
        found = actions.with_inputs(self.SCENARIO, {"qty": "3", "code": "NOPE"})
        body = found["request"]["body"]
        self.assertEqual(found["request"]["path"], "/items/a")
        self.assertEqual(
            body,
            {"qty": 3, "code": "NOPE", "note": "for NOPE", "list": ["NOPE"], "n": 1},
        )
        self.assertEqual(
            actions.with_inputs(self.SCENARIO)["request"]["body"]["qty"], 2
        )
        self.assertEqual(actions.typed("rate", "2.5", 1.5), 2.5)
        self.assertEqual(actions.typed("flag", "yes", True), "yes")

    def test_commands_and_pages_take_values_as_text(self) -> None:
        command = {"command": ["echo", "{word}!", "{other}"], "inputs": {"word": "hi"}}
        self.assertEqual(
            actions.with_inputs(command, {"word": "yo"})["command"],
            ["echo", "yo!", "{other}"],
        )
        page = {"open": "/items/{id}", "inputs": {"id": "1"}}
        self.assertEqual(actions.with_inputs(page, {"id": "7"})["open"], "/items/7")
        plain = {"open": "/"}
        self.assertIs(actions.with_inputs(plain, None), plain)

    def test_wrong_values_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "no input called 'x'"):
            actions.with_inputs(self.SCENARIO, {"x": "1"})
        with self.assertRaisesRegex(ValueError, "qty must be a number"):
            actions.with_inputs(self.SCENARIO, {"qty": "two"})
        with self.assertRaisesRegex(ValueError, "must stay a path"):
            actions.with_inputs(
                {"open": "/{to}", "inputs": {"to": "x"}}, {"to": "/evil.com"}
            )

    def test_the_spec_checks_its_inputs(self) -> None:
        self.assertTrue(store.good_inputs({"code": "A", "qty": 2}))
        for bad in ([], {"bad name": "x"}, {"x": None}):
            self.assertFalse(store.good_inputs(bad))
        problems = store.scenario_action_problems({"open": "/", "inputs": {"a b": 1}})
        self.assertEqual(
            problems, [".inputs must map names (letters, digits, _) to default values"]
        )


class DebugServer(Served):
    def setUp(self) -> None:
        super().setUp()
        write(self.root / "tests" / "test_app.py", APP_TESTS)
        command = [sys.executable, "-m", "unittest", "tests.test_app"]
        self.spec(
            tests=[{"name": "app tests", "command": command}],
            scenarios=[
                {
                    "name": "say",
                    "command": [sys.executable, "-c", "print('{word}')"],
                    "inputs": {"word": "hi"},
                }
            ],
        )

    def test_record_then_read_the_recording(self) -> None:
        status, done = self.call("/api/record", {"index": 0, "focus": "test_two"})
        self.assertEqual(status, 200)
        self.assertEqual(done["recording"]["name"], "tests-0")
        status, found = self.call("/api/recording?name=tests-0")
        self.assertEqual((status, found["steps"]), (200, done["recording"]["steps"]))
        status, overview = self.call("/api/overview")
        self.assertEqual(overview["recordings"][0]["name"], "tests-0")
        status, missing = self.call("/api/recording?name=tests-9")
        self.assertEqual(status, 400)
        status, tests = self.call("/api/tests")
        self.assertEqual(tests["files"][0]["path"], "tests/test_app.py")

    def test_a_scenario_runs_with_the_users_values(self) -> None:
        status, found = self.call(
            "/api/scenario", {"index": 0, "inputs": {"word": "hello"}}
        )
        self.assertEqual(status, 200)
        self.assertIn("hello", found["run"]["output"])
        status, found = self.call(
            "/api/scenario", {"index": 0, "inputs": {"nope": "x"}}
        )
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
