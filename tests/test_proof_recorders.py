"""prove-it's debugger on paths, test names and tools that need care."""

from __future__ import annotations

import importlib
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_fixtures import SCRIPTS, Project, git, store, write
from test_proof_debug import runtime

sys.path.insert(0, str(SCRIPTS))
recording = importlib.import_module("proof_debug.recording")
del sys.path[0]

NODE_TEST = """import test from "node:test";
import assert from "node:assert/strict";
import { add } from "./calc.mjs";
test("adds", () => {
  assert.equal(add(1, 2), 3);
});
"""


class Focus(unittest.TestCase):
    def test_a_focus_from_the_page_finds_its_test(self) -> None:
        for test, focus in (
            ("test_cart.test_code", "test_cart.test_code[2]"),
            ("test_cart.test_code", "test_code[two words]"),
            ("test_cart.test_code", "tests.a.test_cart.test_code[2]"),
            ("Total.test_x", "shop.test_a.Total.test_x"),
        ):
            with self.subTest(focus):
                self.assertTrue(runtime.matches(test, focus))
        self.assertFalse(runtime.matches("test_cart.test_code", "cart.test_code"))
        self.assertFalse(runtime.matches("", "test_cart.test_code"))


class Paths(Project):
    def test_node_code_in_a_folder_with_a_space_or_accent_is_recorded(self) -> None:
        for name in ("my shop", "caf\u00e9"):
            with self.subTest(name):
                root = self.root / name
                write(
                    root / "calc.mjs",
                    "export function add(a, b) {\n  return a + b;\n}\n",
                )
                write(root / "calc.test.mjs", NODE_TEST)
                git(root, "init", "-q")
                command = ["node", "--test", "calc.test.mjs"]
                spec = {"feature": "demo", "tests": [{"command": command}]}
                store.folder(root, "demo").mkdir(parents=True)
                found = recording.record(root, spec, "tests", 0, "HEAD")["recording"]
                lines = [(step["path"], step["line"]) for step in found["steps"]]
                self.assertIn(("calc.mjs", 2), lines)
                self.assertEqual(found["note"], "")


class Notes(Project):
    def test_a_recording_without_steps_says_why_that_can_be(self) -> None:
        taken = "import sys; sys.settrace(None); import app; app.total()"
        spec = self.spec(tests=[{"command": [sys.executable, "-c", taken]}])
        found = recording.record(self.root, spec, "tests", 0, "HEAD")["recording"]
        self.assertEqual(found["steps"], [])
        self.assertIn("pytest --cov", found["note"])
        self.assertEqual(found["code"], store.code_digest(self.root, spec))
        self.assertEqual(store.runs(self.root, "demo")[0]["code"], found["code"])

    def test_a_broken_recording_is_left_out_of_the_list(self) -> None:
        self.spec()
        place = store.folder(self.root, "demo") / "recordings"
        write(place / "tests-0.json", "{")
        write(place / "tests-1.json", json.dumps({"at": "2026", "steps": [1, 2]}))
        write(place / "tests-2.json", "[]")
        found = recording.summaries(self.root, "demo")
        self.assertEqual(found, [{"at": "2026", "count": 2}])

    def test_a_stopped_recording_is_not_saved_as_a_failure(self) -> None:
        spec = self.spec()
        stopped = recording.proof_actions.runner.Stopped("stop")
        with mock.patch.object(
            recording.proof_actions.runner, "run", side_effect=stopped
        ):
            with self.assertRaises(type(stopped)):
                recording.record(self.root, spec, "tests", 0, "HEAD")
        self.assertEqual(store.runs(self.root, "demo"), [])


if __name__ == "__main__":
    unittest.main()
