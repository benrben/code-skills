"""Runs that must not certify, and failures that must end in a clear message."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

TESTS = Path(__file__).resolve().parent
for path in (TESTS, TESTS.parent / "skills/code-discipline/scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import quality_evidence  # noqa: E402
import quality_loop  # noqa: E402
import quality_state_fixture as fx  # noqa: E402
from gate_types import FAIL, NOT_APPLICABLE, OFF, GateItem  # noqa: E402
from quality_repo_fixture import git  # noqa: E402
from quality_state_fixture import quality_model  # noqa: E402
from quality_state_fixture import quality_report as report  # noqa: E402
from test_quality_loop import LoopTestCase  # noqa: E402

ENGINE = """
import os
from pathlib import Path
from quality_model import FAST, FULL, PARTIAL, Analysis, GateRun

def run_analysis(root, config, thresholds, *, changes, selection, fast, **options):
    (root / "engine-ran").with_suffix(".log").write_text(os.urandom(8).hex())
    mode = PARTIAL if selection else FAST if fast else FULL
    gate = GateRun.not_run("secrets", "pass", "engine ran")
    return Analysis(str(root), "now", "scope", mode, [gate])
"""


class StatusTests(unittest.TestCase):
    def test_an_unchanged_scope_is_neither_pass_nor_ready(self) -> None:
        for mode in (quality_model.FULL, quality_model.FAST):
            with self.subTest(mode=mode):
                value = fx.analysis(mode=mode)
                value.nothing_changed = True
                self.assertEqual(value.status, "nothing_changed")
                self.assertFalse(value.passed or value.ready_for_full)
                state = fx.state(value)
                restored = quality_model.analysis_from_state(state)
                self.assertEqual(restored.status, "nothing_changed")
                lines = report.report_lines(state)
                self.assertIn("QUALITY_LOOP=NOTHING_CHANGED", lines)
                self.assertIn(report.NOTHING_CHANGED_LINE, lines)
                self.assertIn("  python3 quality_loop.py --root .", lines)

    def test_an_unchanged_scope_still_reports_a_failure(self) -> None:
        value = fx.analysis(fx.with_gate(fx.gate("tests", FAIL)))
        value.nothing_changed = True
        self.assertEqual(value.status, "fail")

    def test_a_run_needs_one_gate_that_really_passed(self) -> None:
        gates = [fx.gate("project_checks", NOT_APPLICABLE), fx.gate("tests", OFF)]
        for mode in (quality_model.FULL, quality_model.FAST):
            self.assertEqual(fx.analysis(gates, mode=mode).status, "fail")
        lines = report.report_lines(fx.state(fx.analysis(gates)))
        self.assertIn(report.NOTHING_MEASURED_LINE, lines)
        self.assertNotIn(report.RERUN_LINE, lines)
        gates.append(fx.gate("secrets"))
        self.assertEqual(fx.analysis(gates).status, "pass")

    def test_a_repository_level_item_keeps_its_name(self) -> None:
        item = GateItem("", None, "prior tests at abc", "result", "fail: 1", "pass")
        broken = fx.gate("tests", FAIL, "no", items=[item])
        lines = report.report_lines(fx.state(fx.analysis(fx.with_gate(broken))))
        expected = "prior tests at abc: result fail: 1 (limit pass)"
        self.assertIn(f"  1. {expected}", lines)
        self.assertIn(f"  {expected}", lines)


class EngineTestCase(LoopTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.engine = self.base / "engine.py"
        self.engine.write_text(ENGINE, encoding="utf-8")
        (self.root / ".gitignore").write_text(".quality/\n*.log\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "ignore logs")

    def fast_loop(self, *arguments: str) -> tuple[int, str, str]:
        return self.loop("--gate-script", str(self.engine), *arguments)

    def state(self) -> dict[str, Any]:
        path = self.root / ".quality" / "quality-gate-state.json"
        value: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return value


class ScopeTests(EngineTestCase):
    def test_a_clean_tree_never_certifies(self) -> None:
        for flags in ((), ("--fast",)):
            code, out, _ = self.fast_loop("--local-changes", *flags)
            self.assertEqual(code, 1)
            self.assertIn("QUALITY_LOOP=NOTHING_CHANGED", out)
            self.assertNotIn("READY_FOR_FULL", out)
        self.assertEqual(self.fast_loop()[0], 0)

    def test_the_loops_own_files_are_not_a_change(self) -> None:
        """Without an ignore rule, the first run leaves untracked files. In a
        package of a larger repository the ledger is one of them."""
        package = self.root / "pkg"
        package.mkdir()
        (package / "calc.py").write_text("A = 1\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("*.log\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "add a package")
        self.root = package
        for _ in range(2):
            code, out, _ = self.fast_loop("--local-changes")
            self.assertEqual(code, 1)
            self.assertIn("QUALITY_LOOP=NOTHING_CHANGED", out)

    def test_a_selected_check_says_that_nothing_changed(self) -> None:
        code, out, _ = self.fast_loop("--local-changes", "--secrets")
        self.assertEqual(code, 0)
        self.assertIn("Note: Nothing changed in this scope", out)

    def test_a_deletion_is_a_change(self) -> None:
        (self.root / "calc.py").unlink()
        self.assertIn("QUALITY_LOOP=PASS", self.fast_loop("--local-changes")[1])

    def test_an_empty_commit_reference_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            self.fast_loop("--commit", "")


class InputTests(EngineTestCase):
    def test_a_file_the_run_writes_is_named(self) -> None:
        (self.root / ".gitignore").write_text(".quality/\n", encoding="utf-8")
        code, out, _ = self.fast_loop()
        self.assertEqual(code, 1)
        self.assertIn("INPUT_CHANGED_DURING_RUN", out)
        self.assertIn("engine-ran.log", out)

    def test_an_unreadable_file_does_not_stop_the_run(self) -> None:
        locked = self.root / "locked.bin"
        locked.write_text("x", encoding="utf-8")
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o600)
        self.assertEqual(self.fast_loop()[0], 0)

    def test_many_changed_files_are_cut(self) -> None:
        before = {str(self.root / f"f{number}"): "a" for number in range(5)}
        text = quality_evidence.changed_inputs(self.root, before, {})
        self.assertEqual(text, "f0, f1, f2 and 2 more")
        text = quality_evidence.changed_inputs(self.root, {"HEAD": "a"}, {"HEAD": "b"})
        self.assertEqual(text, "HEAD")

    def test_a_file_that_vanishes_has_a_digest(self) -> None:
        self.assertEqual(quality_evidence.file_digest(self.root / "no"), "missing")


class StoppedRunTests(EngineTestCase):
    def test_a_read_only_report_folder_stops_before_the_gates(self) -> None:
        with mock.patch.object(quality_loop.os, "access", return_value=False):
            code, _, err = self.fast_loop()
        self.assertEqual(code, 2)
        self.assertIn("error: cannot write the report", err)
        self.assertFalse((self.root / "engine-ran.log").exists())

    def test_a_report_path_that_is_a_folder_is_refused(self) -> None:
        code, _, err = self.fast_loop("--html", ".")
        self.assertEqual(code, 2)
        self.assertIn("is a folder", err)

    def test_a_lock_folder_that_cannot_exist_is_an_error(self) -> None:
        (self.root / ".git/quality-loop").write_text("", encoding="utf-8")
        code, _, err = self.fast_loop()
        self.assertEqual(code, 2)
        self.assertIn("error: ", err)

    def test_a_git_file_that_points_nowhere_is_an_error(self) -> None:
        (self.root / ".git").rename(self.base / "moved")
        (self.root / ".git").write_text("gitdir: /no/such/place\n", encoding="utf-8")
        code, _, err = self.fast_loop()
        self.assertEqual(code, 2)
        self.assertIn("Git cannot read", err)

    def test_a_cache_nobody_may_write_is_only_noted(self) -> None:
        (self.base / "cache").write_text("", encoding="utf-8")
        counted = ENGINE.replace("[gate])", '[gate], baselines={"tests_executed": 2})')
        self.engine.write_text(counted, encoding="utf-8")
        with mock.patch.object(
            quality_evidence.Evidence,
            "check_cases",
            lambda self, _, key, *rest: self.cases.update(
                {quality_evidence.suite(key): []}
            ),
        ):
            code, out, _ = self.fast_loop()
        self.assertEqual(code, 0, out)
        self.assertIn("Note: Could not update the test-count copy", out)


class PlaceTests(unittest.TestCase):
    def test_an_empty_cache_variable_means_the_default(self) -> None:
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": ""}):
            folder = quality_loop.default_artifact_dir(Path("/repo"))
        self.assertTrue(folder.is_relative_to(Path.home() / ".cache"))

    def test_a_closed_terminal_stops_the_run_unless_ignored(self) -> None:
        numbers = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
        saved = {number: signal.getsignal(number) for number in numbers}
        try:
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
            quality_loop.install_interrupt_handlers()
            self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)
            signal.signal(signal.SIGHUP, signal.SIG_DFL)
            quality_loop.install_interrupt_handlers()
            self.assertIs(
                signal.getsignal(signal.SIGHUP), quality_loop.raise_keyboard_interrupt
            )
        finally:
            for number, handler in saved.items():
                signal.signal(number, handler)


class MirrorTests(unittest.TestCase):
    """The copy of the test counts in the user's cache."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "repo"
        self.mirror = Path(directory.name) / "counts.json"
        self.create("one")

    def create(self, message: str) -> None:
        self.root.mkdir()
        git(self.root, "init", "-q")
        who = ("-c", "user.name=T", "-c", "user.email=t@example.com")
        git(self.root, *who, "commit", "-q", "--allow-empty", "-m", message)

    def counts(self) -> dict[str, int]:
        return quality_evidence.Evidence(self.mirror, self.root, None).counts

    def test_counts_follow_the_project_and_not_its_path(self) -> None:
        evidence = quality_evidence.Evidence(self.mirror, self.root, None)
        evidence.counts = {"commit:key": 4}
        evidence.write_mirror([])
        self.assertEqual(self.counts(), {"commit:key": 4})
        subprocess.run(["rm", "-rf", str(self.root)], check=True)
        self.create("another project")
        self.assertEqual(self.counts(), {})

    def test_an_older_copy_without_a_project_still_counts(self) -> None:
        self.mirror.write_text('{"commit:key": 4}', encoding="utf-8")
        self.assertEqual(self.counts(), {"commit:key": 4})

    def test_a_damaged_ledger_is_named(self) -> None:
        self.mirror.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "counts.json"):
            self.counts()
        self.mirror.unlink()
        store = self.root / ".git/quality-loop/verified.json"
        store.parent.mkdir()
        for text in ("[]", "{}"):
            store.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "verified.json"):
                self.counts()

    def test_a_package_has_the_revision_of_its_repository(self) -> None:
        package = self.root / "packages"
        package.mkdir()
        self.assertEqual(
            quality_evidence.revision(package), quality_evidence.revision(self.root)
        )
        self.assertTrue(quality_evidence.revision(package))


if __name__ == "__main__":
    unittest.main()
