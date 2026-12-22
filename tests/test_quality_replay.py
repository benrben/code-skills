from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "code-discipline" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import diff_scope  # noqa: E402
import quality_replay  # noqa: E402
import quality_run_tests  # noqa: E402
from gate_tests_native import NativeBuild  # noqa: E402
from quality_config import default_config, default_thresholds  # noqa: E402
from quality_model import FULL, Analysis, GateRun  # noqa: E402


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            *args,
        ],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class CopyCurrentTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.root = base / "project"
        self.dest = base / "copy"
        self.root.mkdir()
        self.dest.mkdir()

    def write(self, relative: str, text: str = "x\n") -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit_project(self) -> None:
        self.write("src/app.py", "VALUE = 1\n")
        self.write("vendor/fixtures/data.json", "{}\n")
        self.write("build/templates/page.html", "<p></p>\n")
        self.write(".gitignore", "*.log\n")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")

    def test_tracked_folders_the_gates_skip_are_still_copied(self) -> None:
        # Tests may read tracked fixtures under vendor/ or build/.
        self.commit_project()
        self.write("ignored.log")
        quality_replay.copy_current(self.root, self.dest)
        self.assertTrue((self.dest / "vendor/fixtures/data.json").is_file())
        self.assertTrue((self.dest / "build/templates/page.html").is_file())
        self.assertTrue((self.dest / "src/app.py").is_file())
        self.assertFalse((self.dest / "ignored.log").exists())

    def test_the_copy_has_the_project_history(self) -> None:
        self.commit_project()
        self.write("src/app.py", "VALUE = 2\n")
        self.write("src/new.py")
        (self.root / "build/templates/page.html").unlink()
        quality_replay.copy_current(self.root, self.dest)
        self.assertEqual(
            git(self.dest, "rev-parse", "HEAD"), git(self.root, "rev-parse", "HEAD")
        )
        self.assertEqual(
            sorted(git(self.dest, "status", "--porcelain").splitlines()),
            [" D build/templates/page.html", " M src/app.py", "?? src/new.py"],
        )
        self.assertEqual(
            (self.dest / "src/app.py").read_text(encoding="utf-8"), "VALUE = 2\n"
        )

    def test_a_copy_outside_git_still_holds_the_files(self) -> None:
        self.write("src/app.py")
        quality_replay.copy_current(self.root, self.dest)
        self.assertTrue((self.dest / "src/app.py").is_file())
        self.assertFalse((self.dest / ".git").exists())

    def test_a_commit_hook_keeps_its_index(self) -> None:
        # Git hands a hook the project's own index and folder.
        self.commit_project()
        self.write("src/app.py", "VALUE = 2\n")
        git(self.root, "add", "-A")
        folder = self.root / ".git"
        hook = {"GIT_DIR": str(folder), "GIT_INDEX_FILE": str(folder / "index")}
        with mock.patch.dict(os.environ, hook):
            quality_replay.copy_current(self.root, self.dest)
        self.assertEqual(git(self.root, "status", "--porcelain"), "M  src/app.py\n")
        self.assertTrue((self.dest / ".git").is_dir())

    def test_links_inside_the_project_are_recreated(self) -> None:
        self.commit_project()
        outside = self.root.parent / "shared.txt"
        outside.write_text("shared\n", encoding="utf-8")
        (self.root / "NOTES.md").symlink_to("src/app.py")
        (self.root / "templates").symlink_to("build/templates")
        (self.root / "gone").symlink_to("never/there")
        (self.root / "shared").symlink_to("../shared.txt")
        quality_replay.copy_current(self.root, self.dest)
        self.assertEqual(os.readlink(self.dest / "NOTES.md"), "src/app.py")
        self.assertTrue((self.dest / "templates/page.html").is_file())
        self.assertTrue((self.dest / "gone").is_symlink())
        self.assertEqual((self.dest / "shared").read_text(), "shared\n")

    def test_a_link_back_into_the_checkout_is_refused(self) -> None:
        self.commit_project()
        for value in (str(self.root / "src/app.py"), "../project/src/app.py"):
            with self.subTest(value=value):
                (self.root / "alias").symlink_to(value)
                with self.assertRaisesRegex(ValueError, "alias"):
                    quality_replay.copy_current(self.root, self.dest)
                (self.root / "alias").unlink()
                shutil.rmtree(self.dest)
                self.dest.mkdir()

    def test_ignored_dependency_folders_are_linked_without_their_caches(self) -> None:
        self.commit_project()
        self.write(".gitignore", "node_modules/\nout/\n")
        self.write("node_modules/leftpad/index.js")
        self.write("node_modules/.cache/results.json")
        self.write("packages/web/node_modules/lib/index.js")
        self.write("out/bundle.js")
        quality_replay.copy_current(self.root, self.dest)
        quality_replay.link_dependencies(self.root, self.dest)
        for name in (
            "node_modules/leftpad/index.js",
            "packages/web/node_modules/lib/index.js",
        ):
            self.assertTrue((self.dest / name).is_file(), name)
        self.assertFalse((self.dest / "node_modules").is_symlink())
        self.assertFalse((self.dest / "node_modules/.cache").exists())
        self.assertFalse((self.dest / "out").exists())
        (self.dest / "node_modules/.cache").mkdir()
        self.assertEqual(
            sorted(p.name for p in (self.root / "node_modules/.cache").iterdir()),
            ["results.json"],
        )

    def test_restoring_never_writes_through_a_link(self) -> None:
        self.write("tests/test_app.py", "old\n")
        self.commit_project()
        shared = self.root.parent / "shared"
        (self.root / "tests").rename(shared)
        (self.root / "tests").symlink_to("../shared")
        changes = diff_scope.local_changes(self.root)
        quality_replay.copy_current(self.root, self.dest)
        with self.assertRaisesRegex(ValueError, "tests/test_app.py"):
            quality_replay.restore_tests(self.root, self.dest, changes)
        self.assertEqual((shared / "test_app.py").read_text(), "old\n")


TEST = """import unittest

from app import value


class T(unittest.TestCase):
    def test_value(self):
        self.assertEqual(value(), 1)
"""
JUNIT = """import sys

import app

app.value()
report = "<testsuite tests='1' failures='0' errors='0' skipped='0'/>"
open("report.xml", "w").write(report)
print("done")
"""


class PriorTestsTests(unittest.TestCase):
    """The replay as the quality loop calls it, on a changed code and test."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.top = Path(directory.name).resolve() / "repo"
        self.top.mkdir()
        self.root = self.top
        self.config = default_config()
        self.config["test"]["command"] = [sys.executable, "-m", "unittest"]

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, test: str = TEST) -> None:
        self.write("app.py", "def value():\n    return 1\n")
        self.write("test_app.py", test)
        git(self.top, "init", "-q")
        git(self.top, "add", "-A")
        git(self.top, "commit", "-qm", "base")

    def change(self, value: int = 1) -> None:
        self.write("app.py", f"def value():\n    return {value} + 0\n")
        self.write("test_app.py", TEST + "\n    def test_more(self):\n        pass\n")

    def check(self) -> GateRun:
        tests = GateRun("tests", "Tests", "pass", "2 tests ran.", seconds=1.0)
        analysis = Analysis("", "", "", FULL, [tests])
        quality_replay.check_prior_tests(
            analysis,
            self.root,
            diff_scope.local_changes(self.root),
            self.config,
            default_thresholds(),
        )
        return tests

    def test_a_pass_reports_how_long_the_replay_took(self) -> None:
        self.commit()
        self.change()
        gate = self.check()
        self.assertEqual(gate.status, "pass", gate.details)
        seconds = gate.measurements["replay"]["seconds"]
        self.assertGreater(seconds, 0)
        self.assertAlmostEqual(gate.seconds or 0, 1.0 + seconds, places=2)
        self.assertRegex(gate.summary, r"^2 tests ran\. .*prior tests.* [\d.]+s\.$")

    def test_a_failure_names_the_base_and_the_first_failing_test(self) -> None:
        self.commit()
        base = git(self.root, "rev-parse", "HEAD").strip()
        self.change(value=2)
        gate = self.check()
        self.assertEqual(gate.status, "fail")
        [item] = gate.items
        self.assertIn(base[:12], item.name)
        self.assertIn("test_value", item.value)
        self.assertIn("exited with code 1", item.value)

    def test_a_replay_that_cannot_start_blocks_only_the_tests_gate(self) -> None:
        self.commit()
        self.change()
        (self.root / "alias").symlink_to(self.root / "app.py")
        gate = self.check()
        self.assertEqual(gate.status, "blocked")
        self.assertIn("could not run", gate.summary)
        self.assertIn("alias", gate.items[0].value)

    def test_counts_come_from_the_configured_report(self) -> None:
        self.commit(JUNIT)
        self.change()
        self.config["test"].update(
            command=[sys.executable, "test_app.py"], junit="report.xml"
        )
        gate = self.check()
        self.assertEqual(gate.status, "pass", gate.details)
        self.assertEqual(gate.measurements["replay"]["executed"], 1)

    def test_a_package_inside_a_larger_repository_is_replayed(self) -> None:
        self.write("shared.txt", "shared\n")
        self.root = self.top / "packages" / "app"
        self.commit(TEST + "        open('../../shared.txt').close()\n")
        self.change(value=2)
        self.assertEqual(self.check().status, "fail")
        self.change()
        gate = self.check()
        self.assertEqual(gate.status, "pass", gate.details)
        self.assertEqual(gate.measurements["replay"]["executed"], 1)

    def test_a_whole_repository_run_compares_a_package_too(self) -> None:
        self.root = self.top / "packages" / "app"
        self.commit()
        self.change()
        whole = diff_scope.repository_changes()
        self.assertTrue(quality_replay.comparison(self.root, whole).base)

    def test_a_native_project_is_built_for_the_replay(self) -> None:
        self.commit(TEST.replace("import value", "import value\n\nopen('built')"))
        self.change()
        built: list[Path] = []

        def build(
            root: Path, command: list[str], folder: Path, *, coverage: bool
        ) -> NativeBuild:
            built.append(root)
            step = (sys.executable, "-c", "open('built', 'w')")
            return NativeBuild(folder, (step,), tuple(command))

        with mock.patch.object(
            quality_run_tests.gate_tests_native, "native_build", build
        ):
            gate = self.check()
        self.assertEqual(gate.status, "pass", gate.details)
        self.assertNotIn(self.root, built)
        self.assertFalse((self.root / "built").exists())


if __name__ == "__main__":
    unittest.main()
