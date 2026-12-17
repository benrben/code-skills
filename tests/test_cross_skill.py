"""Cross-skill controls, metamorphic checks and real release exercises."""

from __future__ import annotations

import importlib
import itertools
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/code-discipline/scripts"
for folder in [ROOT / "tests", *ROOT.glob("skills/*/scripts")]:
    sys.path.insert(0, str(folder))
fixture = importlib.import_module("quality_repo_fixture")
brain = importlib.import_module("brain_check")
scan = importlib.import_module("arch_scan")
graph = importlib.import_module("arch_graph")
delivery = importlib.import_module("verify_delivery")
handoff = importlib.import_module("verify_handoff")
replay = importlib.import_module("quality_replay")


def write(path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(text, encoding="utf-8")


def project(base):
    root = fixture.make_python_repository(base / "project")
    fixture.write_test_config(root)
    for folder in brain.FOLDERS:
        write(root / ".brain" / folder / "INDEX.md", "# Index\n")
    fixture.git(root, "add", ".brain")
    fixture.git(root, "commit", "-qm", "index memory")
    return root


class Sandbox(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = project(self.base)
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.base / "cache")})
        env.start()
        self.addCleanup(env.stop)

    def cli(self, script, *args):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                str(script),
                "--root",
                str(self.root),
                *map(str, args),
            ],
            text=True,
            capture_output=True,
            timeout=120,
        )

    def publish(self, folder, name, text):
        path = self.root / ".brain" / folder / name
        write(path, text)
        index = path.parent / "INDEX.md"
        write(index, index.read_text() + f"- [{name}]({name})\n")
        return path


class MemoryTests(Sandbox):
    def test_all_scope_orders(self):
        path = self.publish("product", "limits.md", "")
        head = "# Limits\nStatus: Active\nSource: Owner\n"
        files = ["calc.py", "tests/test_calc.py", "tests/__init__.py"]
        for order in itertools.permutations(files):
            write(path, head + "Applies to: " + ", ".join(order))
            self.assertEqual(brain.check(self.root), [])
            for item in files:
                self.assertEqual(
                    brain.relevant(self.root, item), [("product/limits.md", item, item)]
                )
            write(path, head + "".join(f"Applies to: {name}\n" for name in order))
            self.assertTrue(brain.check(self.root))
            with self.assertRaises(ValueError):
                brain.relevant(self.root, "calc.py")
        with self.assertRaises(ValueError):
            brain.scope_patterns("Applies to: a,,b")
        self.assertTrue(brain.stale_scope_findings(self.root, "Applies to: ", "test"))

    def test_reverse_and_forward_relations(self):
        suffix = "\n## Rejected Alternatives\nKeeping both conflicts.\n"
        old = self.publish(
            "decisions",
            "0001-old.md",
            "Status: Superseded\nSuperseded by: [New](0002-new.md)" + suffix,
        )
        new = self.publish("decisions", "0002-new.md", "")
        for reverse in [
            "",
            "none",
            "0099",
            "0001,0001",
            "0001\nSupersedes: 0001",
            "0002",
        ]:
            write(new, f"Status: Active\nSupersedes: {reverse}" + suffix)
            self.assertTrue(brain.check(self.root), reverse)
        write(new, "Status: Active\nSupersedes: 0001" + suffix)
        self.assertFalse(brain.check(self.root))
        write(old, "Status: Active" + suffix)
        self.assertTrue(brain.check(self.root))
        write(old, "Status: Active\nSuperseded by: 0002-new.md" + suffix)
        self.assertTrue(brain.check(self.root))


class DeliveryTests(Sandbox):
    def test_aliases_and_independent_reference(self):
        answer = self.base / "answer"
        facts = self.base / "facts"
        write(answer, '{"ready":true}')
        write(facts, '{"ready":true}')
        hard = self.base / "linked"
        os.link(answer, hard)
        soft = self.base / "soft"
        soft.symlink_to(answer)
        for path in [answer, hard, soft]:
            for key in ["--facts", "--literal"]:
                with mock.patch("builtins.print"):
                    self.assertEqual(delivery.main([str(answer), key, str(path)]), 1)
        with mock.patch("builtins.print"):
            self.assertEqual(
                delivery.main([str(answer), "--facts", str(facts), "--exact"]), 0
            )


class GraphTests(Sandbox):
    def test_approval_invalidation(self):
        a = self.root / "src/a/a.py"
        b = self.root / "src/b/b.py"
        write(a, "from b import b\n")
        write(b, "from a import a\n")

        def current():
            result = graph.build_report_data(
                self.root, scan.scan_repository(self.root), use_git=False
            )
            return result["cuts"][0]["id"]

        script = ROOT / "skills/architecture-simplifier/scripts/arch_analyze.py"
        original = current()
        self.assertEqual(original, current())

        def check(*ids):
            args = [arg for item in ids for arg in ("--check-cut", item)]
            return self.cli(script, "--no-git", *args).returncode

        self.assertEqual(check(original), 0)
        self.assertEqual(check("C1"), 1)
        write(a, a.read_text() + "x=1\n")
        self.assertNotEqual(original, current())
        self.assertEqual(check(current(), original), 1)
        write(a, "from b import b\n")
        self.assertEqual(original, current())
        write(self.root / "tsconfig.json", "{}")
        self.assertNotEqual(original, current())
        write(self.root / "src/other.rs", "fn main() {}")
        self.assertEqual(check(current()), 1)


class ReplayTests(Sandbox):
    def run_gate(self, *options):
        result = self.cli(SCRIPTS / "quality_loop.py", "--no-install", *options)
        state = json.loads((self.root / ".quality/quality-gate-state.json").read_text())
        tests = next(g for g in state["gates"] if g["key"] == "tests")
        return result.returncode, tests["measurements"].get("replay")

    def test_equal_count_and_name_weakening(self):
        tests = self.root / "tests/test_calc.py"
        original = (
            fixture.TESTS
            + "\n    def test_zero(self):\n        self.assertEqual(add(120,-120),0)\n"
        )
        write(tests, original)
        fixture.git(self.root, "commit", "-qam", "protect zero")
        self.assertEqual(self.run_gate()[0], 0)
        candidate = original.replace(
            "assertEqual(add(120", "assertGreaterEqual(add(120"
        )
        write(tests, candidate)
        write(
            self.root / "calc.py",
            fixture.CALC.replace("return a + b", "return (a + b) or 1"),
        )
        for mode in [[], ["--local-changes"]]:
            code, proof = self.run_gate(*mode)
            self.assertEqual((code, proof["status"]), (1, "fail"))
            self.assertEqual(tests.read_text(), candidate)
        fixture.git(self.root, "commit", "-qam", "regression")
        self.assertEqual(self.run_gate("--commit", "HEAD")[1]["status"], "fail")
        write(self.root / "notes.md", "Unrelated local edit")
        self.assertEqual(self.run_gate()[1]["status"], "fail")

    def test_preserved_behavior_and_untracked_test(self):
        write(
            self.root / "calc.py",
            fixture.CALC.replace("return a + b", "return sum((a,b))"),
        )
        write(self.root / "tests/test_extra.py", fixture.TESTS)
        code, proof = self.run_gate("--local-changes")
        self.assertEqual((code, proof["executed"], proof["status"]), (0, 2, "pass"))

    def test_copy_boundaries(self):
        (self.root / "alias.py").symlink_to(self.root / "calc.py")
        with self.assertRaises(ValueError):
            replay.copy_current(self.root, self.base / "other")
        with self.assertRaises(ValueError):
            replay.replay_command(
                self.root, {"test": {"command": ["python", str(self.root / "a.py")]}}
            )
        self.assertEqual(
            replay.replay_command(
                self.root, {"test": {"command": [".venv/bin/python"]}}
            )[0],
            str(self.root / ".venv/bin/python"),
        )
        with (
            mock.patch.object(replay, "project_test_command", return_value=None),
            self.assertRaises(ValueError),
        ):
            replay.replay_command(self.root, {})


class ReleaseTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.files = [self.base / name for name in ("contract", "facts", "answer")]
        self.prepare()

    def prepare(self, **overrides):
        stamp = handoff.snapshot(self.root)
        spec = {
            **stamp,
            "goal": "Keep addition stable",
            "max_cycles": 0,
            "cases": ["sign", "sum"],
        }
        answer = {
            **stamp,
            "goal": spec["goal"],
            "cases": {"sign": True, "sum": True},
            "verified_count": 2,
            "ready": True,
            "cycles": 0,
            "disabled": [],
            **overrides,
        }
        self.spec = spec
        self.claim = answer
        for path, record in zip(self.files, [spec, answer, answer]):
            write(path, json.dumps(record))

    def verify(self):
        return handoff.verify(self.root, ROOT / "skills", *self.files)

    def test_complete_and_false_consensus(self):
        report = self.verify()
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["verified_count"], 2)
        self.prepare(verified_count=3)
        with self.assertRaisesRegex(ValueError, "verified_count"):
            self.verify()
        self.prepare()
        write(self.files[1], "{}")
        with self.assertRaisesRegex(ValueError, "agent-response"):
            self.verify()

    def test_stale_source_partial_graph_and_memory(self):
        write(self.root / "x.rs", "fn main() {}")
        with self.assertRaisesRegex(ValueError, "Stale contract"):
            self.verify()
        self.prepare()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.verify()
        self.publish(
            "product",
            "stale.md",
            "Status: Active\nSource: owner.md\nSource SHA256: " + "0" * 64,
        )
        self.prepare()
        with self.assertRaisesRegex(ValueError, "warnings"):
            self.verify()

    def test_claim_types_and_limits(self):
        for k, v in dict(
            ready=1,
            verified_count=True,
            cycles=False,
            disabled=None,
            cases={"sum": True},
            goal="other",
            revision="old",
        ).items():
            with self.subTest(k=k), self.assertRaises(ValueError):
                handoff.check_claim({**self.claim, k: v}, self.spec, self.claim)
        stamp = handoff.snapshot(self.root)
        for k, v in dict(goal=" ", max_cycles=True, cases=["a", "a"]).items():
            write(self.files[0], json.dumps({**self.spec, k: v}))
            with self.assertRaises(ValueError):
                handoff.contract_for(self.files[0], stamp)
        for text in ['{"x":1,"x":2}', "[]"]:
            write(self.files[0], text)
            with self.assertRaises(ValueError):
                handoff.read_object(self.files[0])

    def test_real_evidence_change_during_test_run(self):
        path = self.root / "tests/test_calc.py"
        write(
            path,
            fixture.TESTS
            + "\n        from pathlib import Path\n"
            + f"        Path({str(self.files[1])!r}).write_text('{{}}')\n",
        )
        self.prepare()
        with self.assertRaisesRegex(ValueError, "Evidence changed"):
            self.verify()

    def test_nested_source_root_and_cycle_budget(self):
        write(self.root / "src/aa/p.py", "from bb import q\n")
        write(self.root / "src/bb/q.py", "from aa import p\n")
        self.prepare()
        with self.assertRaisesRegex(ValueError, "Cycle limit"):
            self.verify()

    def test_unverified_claim_and_aliases(self):
        with self.assertRaisesRegex(ValueError, "release fields"):
            handoff.check_claim({**self.claim, "deployed": True}, self.spec, self.claim)
        with self.assertRaisesRegex(ValueError, "alias"):
            handoff.evidence_hashes([self.files[1], self.files[1]])

    def test_live_evidence_drift(self):
        def mutate(*_args):
            write(self.files[1], "{}")
            return self.claim

        with (
            mock.patch.object(handoff, "quality", side_effect=mutate),
            self.assertRaisesRegex(ValueError, "Evidence changed"),
        ):
            self.verify()

    def test_cli(self):
        script = SCRIPTS / "verify_handoff.py"
        self.assertEqual(self.cli(script, "--snapshot").returncode, 0)
        self.assertEqual(self.cli(script).returncode, 1)
        result = self.cli(
            script,
            "--contract",
            self.files[0],
            "--answer",
            self.files[2],
            "--facts",
            self.files[1],
        )
        self.assertEqual(result.returncode, 0, result.stdout)
