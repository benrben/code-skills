"""Small integration probes for the stress suite and persisted evidence."""

import contextlib
import importlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
cases = importlib.import_module("stress_cases")
evidence = importlib.import_module("quality_evidence")
imports = importlib.import_module("arch_imports")


class RegressionTests(unittest.TestCase):
    def check_group(self, func, size):
        start = len(cases.rows)
        with contextlib.redirect_stdout(io.StringIO()):
            cases.run_group(func)
        results = cases.rows[start:]
        self.assertEqual(len(results), size)
        self.assertEqual([r for r in results if r["result"] != "pass"], [])

    def test_memory(self):
        self.check_group(cases.memory, 13)

    def test_delivery(self):
        self.check_group(cases.delivery, 13)

    def test_graphs(self):
        self.check_group(cases.graphs, 12)

    def test_replaced_regression(self):
        self.check_group(cases.mutation, 2)

    def test_first_commit_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = cases.repo(Path(tmp))
            tests = root / "tests/test_calc.py"
            cases.put(tests, cases.TESTS.replace("test_negative", "test_tomorrow"))
            cases.git(root, "add", "tests/test_calc.py")
            cases.git(root, "commit", "-qm", "replace case")
            self.assertEqual(cases.invoke(root, "--commit", "HEAD"), 1)
            state = json.loads((root / ".quality/quality-gate-state.json").read_text())
            gate = next(g for g in state["gates"] if g["key"] == "tests")
            self.assertEqual(gate["status"], "fail")
            self.assertEqual(gate["items"][0]["path"], "tests/test_calc.py")
            self.assertEqual(gate["items"][0]["name"], "AddTest::test_negative")
            self.assertIn("AddTest::test_negative", str(state["issues"]))

    def test_named_cases(self):
        for path, text, name in [
            ("t.py", "class C:\n async def test_ok(self): pass", "C::test_ok"),
            ("t.ts", 'it("keeps prices", () => {})', "keeps prices"),
            ("t.go", "func TestKeep(t *testing.T) {}", "TestKeep"),
            ("t.rs", "#[test]\nfn check() {}", "check"),
        ]:
            with self.subTest(path=path):
                self.assertEqual(
                    evidence.declarations(path, text), {path + "::" + name}
                )
        self.assertFalse(evidence.declarations("t.py", "def test_invalid("))
        self.assertFalse(evidence.declarations("t.txt", "test('invalid')"))

    def test_worktree_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = cases.repo(Path(tmp))
            linked = Path(tmp) / "copy"
            cases.git(root, "worktree", "add", "--detach", str(linked))
            store = evidence.state_directory(linked)
            self.assertNotEqual(store, evidence.state_directory(root))
            self.assertEqual(store.parent.parent, root.resolve() / ".git/worktrees")

    def test_recover_test_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            saved = {
                "verified_counts": {"local:key": 10},
                "verified_cases": {"suite:key": ["x"]},
            }
            previous = {"root": str(root), "baselines": saved}
            record = evidence.Evidence(root / "cache", root, previous)
            self.assertEqual(
                record.previous("commit:key")["baselines"]["tests_executed"], 10
            )
            self.assertEqual(record.cases, saved["verified_cases"])
            record.store.parent.mkdir(parents=True)
            for corrupt in (None, {"k": [1]}, {"k": "bad"}):
                saved["verified_cases"] = corrupt
                record.store.write_text(json.dumps(saved))
                with self.assertRaises(ValueError):
                    evidence.Evidence(root / "cache", root, None)

    def test_invalid_successor(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertIsNone(cases.bc.successor_path(folder, []))
            self.assertIsNone(cases.bc.successor_path(folder, ["../other.md"]))
            self.assertIsNone(cases.bc.successor_path(folder, ["not-markdown.txt"]))

    def test_shadowed_names(self):
        visitor = imports.PythonImports("code.py", "", {})
        visitor.read("""
from ...outside import unreachable
import typing_extensions as t
from typing import TYPE_CHECKING as T
def f(T):
    if T: import parameter
if T: import impossible
if not t.TYPE_CHECKING: import runtime
if other:
    T = True
if T: import possible
else: import alternative
""")
        self.assertNotIn("outside", visitor.targets)
        self.assertNotIn("impossible", visitor.targets)
        self.assertTrue(
            {"parameter", "runtime", "possible", "alternative"}.issubset(
                visitor.targets
            )
        )

    def test_nested_template_expression(self):
        resolver = imports.ScriptResolver({"a.js", "b.js"})
        code = r"""const label = `require('./b') \${require('./b')} ${{x:`inner ${require('./a')}`}.x}`;"""
        self.assertEqual(resolver.imports(code, "root.js")[1], {"a.js"})
