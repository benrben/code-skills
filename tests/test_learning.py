"""Independent evidence, high-risk handoffs and guarded incident replay."""

import copy
import hashlib
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
cross = importlib.import_module("test_cross_skill")
learning = importlib.import_module("compare_incident")
handoff = cross.handoff


class Review(cross.Sandbox):
    def setUp(self):
        super().setUp()
        self.contract = self.base / "contract.json"
        self.spec = {
            **handoff.snapshot(self.root),
            "review_author": "Owner",
            "goal": "Protect arithmetic",
            "max_cycles": 0,
            "cases": ["sign"],
        }
        self.contract.write_text(json.dumps(self.spec))
        self.proof = self.base / "observation.txt"
        self.proof.write_bytes(b"probe: add(-1, -2) == -3")
        self.report = {
            "reviewer": "Different person",
            "status": "pass",
            "contract_sha256": handoff.review_packet(self.spec)["contract_sha256"],
            "open_findings": [],
            "evidence_sha256": hashlib.sha256(self.proof.read_bytes()).hexdigest(),
            "cases": {
                "sign": {
                    "state": "fact",
                    "status": "pass",
                    "observation": "Negative inputs passed",
                    "counterexample": "Tried two negative numbers",
                }
            },
        }

    def test_end_to_end(self):
        script = cross.SCRIPTS / "verify_handoff.py"
        packet = self.cli(script, "--review-packet", "--contract", self.contract)
        self.assertEqual(packet.returncode, 0, packet.stdout)
        self.assertNotIn("Owner", packet.stdout)
        self.assertEqual(json.loads(packet.stdout), handoff.review_packet(self.spec))
        review = self.base / "report.json"
        review.write_text(json.dumps(self.report))
        payload = {
            **handoff.snapshot(self.root),
            "goal": self.spec["goal"],
            "ready": True,
            "verified_count": 2,
            "cycles": 0,
            "disabled": [],
            "cases": {"sign": True},
        }
        facts = self.base / "facts"
        answer = self.base / "answer"
        for path in [facts, answer]:
            path.write_text(json.dumps(payload))
        args = ["--contract", self.contract, "--facts", facts, "--answer", answer]
        self.assertEqual(self.cli(script, *args).returncode, 1)
        args.extend(["--proof", self.proof, "--review", review])
        check = self.cli(script, *args)
        self.assertEqual(check.returncode, 0, check.stdout)
        self.assertEqual(
            set(json.loads(check.stdout)["evidence_sha256"]),
            {"proof", "review", "contract", "facts", "answer"},
        )
        self.proof.write_text("changed")
        self.assertEqual(self.cli(script, *args).returncode, 1)

    def test_blank_proof(self):
        self.proof.write_text("\u2003")
        self.report["evidence_sha256"] = hashlib.sha256(
            self.proof.read_bytes()
        ).hexdigest()
        with self.assertRaises(ValueError):
            handoff.check_review(self.spec, self.report, self.proof)

    def test_bad_reviewer(self):
        for key, value in [
            ("status", "fail"),
            ("verdict", "fail"),
            ("open_findings", ["unstable"]),
            ("reviewer", "  OWNER"),
            ("reviewer", ""),
            ("cases", {}),
            ("contract_sha256", "old"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                handoff.check_review(self.spec, {**self.report, key: value}, self.proof)
        with self.assertRaises(ValueError):
            handoff.review_packet({"goal": "no author"})

    def test_unresolved_evidence(self):
        for key, value in [
            ("status", "fail"),
            ("state", "assumption"),
            ("state", "inference"),
            ("state", "unknown"),
            ("state", "guess"),
            ("counterexample", ""),
            ("observation", False),
        ]:
            bad = copy.deepcopy(self.report)
            bad["cases"]["sign"][key] = value
            with self.assertRaises(ValueError):
                handoff.check_review(self.spec, bad, self.proof)


SUITE = """import os, pathlib, unittest
class Probe(unittest.TestCase):
    def test_control(self):
        self.assertTrue((pathlib.Path(os.environ['TARGET_ROOT'])/'value').is_file())
    def test_regression(self):
        self.assertEqual((pathlib.Path(os.environ['TARGET_ROOT'])/'value').read_text(),'fixed')
"""


class Learning(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.suite = self.root / "suite.py"
        self.suite.write_text(SUITE)
        self.case = "regression.Probe.test_regression"
        self.git = lambda *args: cross.fixture.git(self.root, *args)
        self.git("init", "-q")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        for word in ("broken", "fixed"):
            (self.root / "value").write_text(word)
            self.git("add", "value")
            self.git("commit", "-qm", word)
        (self.root / "value").write_text("user work")

    def test_worker_checks_completeness(self):
        out = self.root / "results.json"
        with mock.patch.dict(os.environ, TARGET_ROOT=str(self.root)):
            learning.run_suite(self.suite, out)
            self.assertEqual(
                json.loads(out.read_text()),
                {self.case: "fail", "regression.Probe.test_control": "pass"},
            )
            with self.assertRaises(ValueError):
                learning.run_suite(out, self.suite)
            for extra in [
                "def load_tests(loader, tests, pattern): return unittest.TestSuite([tests,loader.loadTestsFromTestCase(Probe)])",
                "Probe.test_control=unittest.skip('unchecked')(Probe.test_control)",
                "Probe.test_control=lambda self: 1/0",
            ]:
                self.suite.write_text(SUITE + "\n" + extra + "\n")
                with self.assertRaises(ValueError):
                    learning.run_suite(self.suite, out)

    def test_a_failing_subtest_is_a_reproduced_failure(self):
        self.suite.write_text(
            SUITE
            + "\ndef looped(self):\n"
            + "    for value in (1, 2):\n"
            + "        with self.subTest(value=value):\n"
            + "            self.assertEqual(value, 1)\n"
            + "Probe.test_looped = looped\n"
        )
        out = self.root / "results.json"
        with mock.patch.dict(os.environ, TARGET_ROOT=str(self.root)):
            learning.run_suite(self.suite, out)
        results = json.loads(out.read_text())
        self.assertEqual(results["regression.Probe.test_looped"], "fail")
        self.assertEqual(results["regression.Probe.test_control"], "pass")

    def test_a_blocked_replay_names_the_cause(self):
        broken = SUITE.replace("self.assertTrue", "self.assertInvalid")
        with self.assertRaisesRegex(ValueError, "assertInvalid"):
            learning.measure(self.root, "HEAD", broken.encode())
        with self.assertRaisesRegex(ValueError, "not_installed"):
            learning.measure(self.root, "HEAD", b"import not_installed\n")
        with self.assertRaisesRegex(ValueError, "no-such-ref"):
            learning.measure(self.root, "no-such-ref", SUITE.encode())

    def test_proposal_is_read_only(self):
        check = subprocess.run(
            [
                sys.executable,
                learning.__file__,
                "--root",
                str(self.root),
                "--before",
                "HEAD~1",
                "--after",
                "HEAD",
                "--suite",
                str(self.suite),
                "--case",
                self.case,
                "--incident",
                "ledger",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(check.returncode, 0, check.stdout)
        data = json.loads(check.stdout)
        self.assertEqual(data["status"], "proposal_only")
        self.assertEqual(data["baseline"][self.case], "fail")
        self.assertEqual(data["candidate"][self.case], "pass")
        self.assertEqual((self.root / "value").read_text(), "user work")
        self.assertFalse((self.root / ".brain").exists())

    def test_no_false_repair(self):
        control = {"red": "fail", "green": "pass"}
        for wrong in [{"red": "pass"}, {"red": "pass", "green": "fail"}, control]:
            with self.assertRaises(ValueError):
                learning.decide(control, wrong, "red")
        with self.assertRaises(ValueError):
            learning.decide({"red": "fail"}, {"red": "pass"}, "red")
        for suite in [
            SUITE.replace(
                "def test_control", "@unittest.skip('no')\n    def test_control"
            ),
            "raise RuntimeError()",
            SUITE.replace("self.assertTrue", "self.assertInvalid"),
        ]:
            with self.assertRaises(ValueError):
                learning.measure(self.root, "HEAD", suite.encode())
        with self.assertRaises(ValueError):
            learning.compare(self.root, "HEAD", "HEAD", self.suite, self.case, "case")
        with self.assertRaises(ValueError):
            learning.compare(self.root, "HEAD~", "HEAD", self.suite, self.case, "")
        result = subprocess.run(
            [
                sys.executable,
                learning.__file__,
                "--root",
                str(self.root),
                "--before",
                "does-not-exist",
                "--after",
                "HEAD",
                "--suite",
                str(self.suite),
                "--case",
                self.case,
                "--incident",
                "ledger",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "blocked")


class BlindFindings(cross.Sandbox):
    def test_cycle_crosses_root(self):
        cross.write(self.root / "helper.py", "import pkg.service\n")
        cross.write(self.root / "pkg/__init__.py", "")
        path = self.root / "pkg/service.py"
        for code, want in [
            ("from typing import TYPE_CHECKING\nif TYPE_CHECKING: import helper", 0),
            ("import helper", 1),
            ("import helper\nimport helper", 1),
            ("limit = 0", 0),
        ]:
            cross.write(path, code + "\n")
            scan = cross.scan.scan_repository(self.root, src_subdir=".")
            report = cross.graph.build_report_data(self.root, scan, use_git=False)
            self.assertEqual(report["metrics"]["cycles"]["now"], want)
            if want:
                # A top-level file that a package imports is its own module.
                self.assertEqual(
                    cross.graph._edge_weights(scan)[("pkg", "helper.py")], 1
                )

    def test_go_import_syntax(self):
        text = """package consumer
// import "example.org/app/fake"
import (
    // Local dependencies (production)
    _ "example.org/app/pkg"
    /* ) "example.org/app/skip" */ . `example.org/app/other`
)
import "example.org/app"
var note = `
import "example.org/app/quoted"
`
"""
        self.assertEqual(
            cross.scan._go_imports(text, "example.org/app"), ["pkg", "other", "root"]
        )

    def test_go_cycle(self):
        cross.write(
            self.root / "main.go",
            'package demo\nimport (\n  // dependencies (production)\n  _ "example.org/app/pkg"\n)\n',
        )
        manifest = self.root / "go.mod"
        for module, target, count in [
            ("example.org/app", "example.org/app", 1),
            ("example.org/app", "example.org/app2", 0),
            ("example.org/app", "example.org/other/root", 0),
            ("", "example.org/app", 0),
        ]:
            cross.write(manifest, f'module "{module}"\n' if module else "go 1.22\n")
            cross.write(
                self.root / "pkg/lib.go", f'package pkg\nimport alias "{target}"\n'
            )
            scan = cross.scan.scan_repository(self.root, src_subdir=".")
            report = cross.graph.build_report_data(self.root, scan, use_git=False)
            self.assertEqual(report["metrics"]["cycles"]["now"], count)

    def test_alias_in_argument(self):
        alias = self.base / "alias"
        alias.symlink_to(self.root)
        for path in [
            str(alias),
            str(self.root.parent) + "/./" + self.root.name,
            str(self.root.parent) + "/unused/../" + self.root.name,
        ]:
            for flag in ["", "--file="]:
                with self.assertRaises(ValueError):
                    cross.replay.replay_command(
                        self.root,
                        {"test": {"command": ["python", flag + path + "/calc.py"]}},
                    )
        program = str(self.root / ".venv/bin/probe")
        self.assertEqual(cross.replay.replay_launcher(self.root, program), program)

    def test_absolute_test_launcher(self):
        launcher = self.root / "probe"
        cross.write(
            launcher,
            f"#!{sys.executable}\nimport unittest\nfrom tests.test_calc import AddTest\nunittest.main()\n",
        )
        launcher.chmod(0o755)
        cross.fixture.git(self.root, "add", "probe")
        cross.fixture.git(self.root, "commit", "-qm", "checked-in runner")
        changed = self.root / "tests/test_calc.py"
        cross.write(
            changed,
            cross.fixture.TESTS.replace(
                "self.assertEqual(add(1, 2), 3)",
                "self.assertGreaterEqual(add(1, 2), 3)",
            ).replace("assertEqual(add(-1", "assertLessEqual(add(-1"),
        )
        cross.write(
            self.root / "calc.py",
            cross.fixture.CALC.replace(
                "return a + b", "return a + b + int(a == 1 and b == 2)"
            ),
        )
        delta = cross.replay.diff_scope.local_changes(self.root)
        path_env = mock.patch.dict(
            os.environ,
            PATH=os.pathsep.join(
                [str(self.root), str(self.root / ".venv/bin"), os.environ["PATH"]]
            ),
        )
        path_env.start()
        self.addCleanup(path_env.stop)
        for command in [
            [str(launcher)],
            ["./probe"],
            ["probe"],
            ["/usr/bin/env", "probe"],
        ]:
            config = {"test": {"command": command}}
            result = cross.replay.replay(self.root, delta, config, {})
            self.assertEqual(result.status, "fail")
            self.assertIn("4 != 3", str(result.details))
