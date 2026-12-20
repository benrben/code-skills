"""prove-it: the changed-lines reader, the break rules and break_it.py."""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "prove-it" / "scripts"))
changes = importlib.import_module("changes")
mutations = importlib.import_module("mutations")
break_it = importlib.import_module("break_it")
runner = importlib.import_module("runner")
del sys.path[0]

TEST_COMMAND = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
FEE = "def fee(amount):\n    if amount > 100:\n        return 5\n    return 0\n"
STRONG = (
    "import unittest\nfrom fee import fee\n\n\nclass Fee(unittest.TestCase):\n"
    "    def test_over_limit_pays_five(self):\n        self.assertEqual(fee(101), 5)\n\n"
    "    def test_at_limit_pays_nothing(self):\n        self.assertEqual(fee(100), 0)\n\n"
    "    def test_small_pays_nothing(self):\n        self.assertEqual(fee(50), 0)\n"
)
WEAK = (
    "import unittest\nfrom fee import fee\n\n\nclass Fee(unittest.TestCase):\n"
    "    def test_fee_runs(self):\n        fee(50)\n"
)


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q")
        write(self.root, "README.md", "start\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")

    def run_cli(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = break_it.main(["--root", str(self.root), *args])
        return code, out.getvalue()


class ChangedLines(Repo):
    def test_reads_added_removed_and_kept_rows_with_their_numbers(self) -> None:
        write(self.root, "a.py", "one\ntwo\nthree\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "a")
        write(self.root, "a.py", "one\nTWO\nthree\nfour\n")
        rows = changes.file_diffs(self.root, context=3)["a.py"]
        self.assertEqual(
            rows,
            [
                (" ", 1, 1, "one"),
                ("-", 2, 2, "two"),
                ("+", 3, 2, "TWO"),
                (" ", 3, 3, "three"),
                ("+", 4, 4, "four"),
            ],
        )
        self.assertEqual(changes.changed_lines(self.root), {"a.py": [2, 4]})

    def test_a_removed_line_that_looks_like_a_header_stays_a_row(self) -> None:
        write(self.root, "q.sql", "-- note\nselect 1;\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "sql")
        write(self.root, "q.sql", "select 1;\n")
        self.assertEqual(
            changes.file_diffs(self.root)["q.sql"], [("-", 1, 0, "-- note")]
        )

    def test_new_untracked_files_count_and_unreadable_ones_are_left_out(self) -> None:
        write(self.root, "new.py", "x = 1\ny = 2\n")
        (self.root / "blob.bin").write_bytes(b"\xff\xfe\x00")
        self.assertEqual(changes.changed_lines(self.root), {"new.py": [1, 2]})

    def test_a_deleted_file_is_named_by_its_old_path(self) -> None:
        (self.root / "README.md").unlink()
        rows = changes.file_diffs(self.root)["README.md"]
        self.assertEqual(rows, [("-", 1, 0, "start")])

    def test_a_bad_base_is_an_error_not_an_empty_change(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "no-such-ref|unknown revision"):
            changes.changed_lines(self.root, "no-such-ref")

    def test_quoted_paths_and_missing_newline_notes_are_read(self) -> None:
        text = (
            'diff --git "a/my file.py" "b/my file.py"\n'
            '--- "a/my file.py"\n+++ "b/my file.py"\n'
            "@@ -1 +1 @@\n-old\n+new\n\\ No newline at end of file\n"
        )
        files = changes.DiffReader().feed(text)
        self.assertEqual(
            files, {"my file.py": [("-", 1, 1, "old"), ("+", 2, 1, "new")]}
        )


class BreakRules(unittest.TestCase):
    def mutants(
        self, path: str, text: str, per_line: int = 5
    ) -> list[tuple[int, str, str]]:
        lines = list(range(1, len(text.splitlines()) + 2))
        found = mutations.file_mutants(path, text, lines, per_line)
        return [(m.line, m.rule, m.mutated) for m in found]

    def test_only_production_source_files_are_broken(self) -> None:
        self.assertEqual(mutations.family("src/cart.py"), "py")
        self.assertEqual(mutations.family("web/Cart.TSX"), "js")
        self.assertEqual(mutations.family("tests/test_cart.py"), "")
        self.assertEqual(mutations.family("web/cart.test.ts"), "")
        self.assertEqual(mutations.family("README.md"), "")
        self.assertEqual(mutations.file_mutants("README.md", "a > b\n", [1], 2), [])

    def test_python_rules_respect_the_per_line_cap(self) -> None:
        found = self.mutants("a.py", "if a > b and ok:\n", per_line=2)
        self.assertEqual(
            found,
            [(1, "> to >=", "if a >= b and ok:"), (1, "and to or", "if a > b or ok:")],
        )

    def test_strings_comments_docstrings_and_imports_stay_whole(self) -> None:
        text = (
            "@retry(times=3)\n"
            "def f():\n"
            '    """Return 5 when a > b."""\n'
            '    """\n    x == 3\n    """\n'
            '    label = "a > b"  # 1 > 0\n'
            "    return label\n"
        )
        self.assertEqual(
            self.mutants("a.py", text),
            [(8, "return None", "    return None")],
        )
        self.assertEqual(
            mutations.file_mutants(
                "a.py", "from m import a as b2\nimport os\n", [1, 2], 2
            ),
            [],
        )

    def test_python_that_does_not_tokenize_is_still_read(self) -> None:
        self.assertEqual(mutations.python_text_lines('x = """open\n'), set())
        self.assertEqual(
            self.mutants("a.py", 'x = 1\ny = """\n'), [(1, "number + 1", "x = 2")]
        )

    def test_javascript_rules_and_block_comments(self) -> None:
        text = "/* a > b\n   c > d */\nif (!ok && a === b) {\n  return total;\n}\n"
        self.assertEqual(
            self.mutants("a.js", text, per_line=9),
            [
                (3, "=== to !==", "if (!ok && a !== b) {"),
                (3, "&& to ||", "if (!ok || a === b) {"),
                (3, "drop !", "if (ok && a === b) {"),
                (4, "return null", "  return null;"),
            ],
        )

    def test_one_line_block_comments_end_where_they_close(self) -> None:
        self.assertEqual(mutations.block_comment_lines("/* a */\nx\n"), {1})
        self.assertEqual(mutations.block_comment_lines("x\n/* a */\ny\n"), {2})

    def test_ruby_rules(self) -> None:
        self.assertEqual(
            self.mutants("a.rb", "return true\n"),
            [(1, "true to false", "return false"), (1, "return nil", "return nil")],
        )
        self.assertEqual(mutations.quiet_lines("x\n", "rb"), set())

    def test_lines_outside_the_file_and_blank_lines_are_skipped(self) -> None:
        self.assertEqual(mutations.file_mutants("a.py", "\nx = 1\n", [1, 9], 2), [])

    def test_apply_keeps_the_line_ending(self) -> None:
        mutant = mutations.Mutant("a.py", 2, "x", "b = 1", "b = 2")
        self.assertEqual(
            mutations.apply("a = 0\r\nb = 1\r\n", mutant), "a = 0\r\nb = 2\r\n"
        )


class BreakIt(Repo):
    def project(self, tests: str) -> None:
        write(self.root, "fee.py", FEE)
        write(self.root, "tests/test_fee.py", tests)

    def test_strong_tests_catch_every_break(self) -> None:
        self.project(STRONG)
        code, out = self.run_cli("--", *TEST_COMMAND)
        self.assertEqual(code, 0, out)
        self.assertIn("BREAK_IT=PASS tried=6 missed=0", out)
        self.assertEqual((self.root / "fee.py").read_text(encoding="utf-8"), FEE)

    def test_weak_tests_miss_breaks_and_the_report_names_them(self) -> None:
        self.project(WEAK)
        code, out = self.run_cli("--max", "3", "--", *TEST_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("BREAK_IT=FAIL tried=3 missed=3", out)
        self.assertIn("missed fee.py:2 (> to >=)\n  was: if amount > 100:\n", out)
        self.assertIn("Add a test that fails on it", out)

    def test_json_output_and_in_place_mode_restore_the_file(self) -> None:
        self.project(WEAK)
        before = (self.root / "fee.py").stat().st_mtime_ns
        code, out = self.run_cli(
            "--json", "--in-place", "--max", "1", "--", *TEST_COMMAND
        )
        result = json.loads(out)
        self.assertEqual((code, result["status"], result["tried"]), (1, "FAIL", 1))
        self.assertEqual(result["missed"][0]["mutated"], "    if amount >= 100:")
        self.assertEqual((self.root / "fee.py").read_text(encoding="utf-8"), FEE)
        self.assertEqual((self.root / "fee.py").stat().st_mtime_ns, before)

    def test_nothing_to_break_says_that_nothing_was_checked(self) -> None:
        write(self.root, "README.md", "changed\n")
        code, out = self.run_cli("--", *TEST_COMMAND)
        self.assertEqual(code, 0)
        self.assertIn("BREAK_IT=NONE", out)
        self.assertIn("nothing was checked", out)
        as_json = json.loads(self.run_cli("--json", "--", *TEST_COMMAND)[1])
        self.assertEqual(as_json, {"status": "NONE", "tried": 0, "missed": []})

    def test_red_tests_before_any_break_block_the_check(self) -> None:
        self.project(STRONG.replace("fee(50), 0", "fee(50), 9"))
        code, out = self.run_cli("--", *TEST_COMMAND)
        self.assertEqual(code, 2)
        self.assertIn("BREAK_IT=BLOCKED\nthe tests failed before any break", out)
        self.assertIn("AssertionError", out)

    def test_a_missing_command_or_a_bad_base_blocks_the_check(self) -> None:
        self.assertEqual(self.run_cli()[0], 2)
        self.project(STRONG)
        code, out = self.run_cli("--base", "nope", "--", *TEST_COMMAND)
        self.assertEqual(code, 2)
        self.assertIn("BREAK_IT=BLOCKED", out)

    def test_a_test_run_that_hangs_counts_as_a_timeout(self) -> None:
        command = [sys.executable, "-c", "import time; time.sleep(5)"]
        outcome, output = break_it.run_tests(command, self.root, timeout=1)
        self.assertEqual((outcome, output), ("timeout", "no result after 1 seconds"))

    def test_the_copy_links_ignored_folders_the_tests_need(self) -> None:
        write(self.root, ".gitignore", ".venv/\n.env\n")
        write(self.root, ".venv/marker", "x")
        write(self.root, "config/local/.env", "KEY=1")
        write(self.root, "pkg/sub/deep.py", "x = 1\n")
        work = self.root.parent / "work"
        work.mkdir()
        links = [".venv", "config/local/.env", "pkg/sub/deep.py", "missing"]
        break_it.copy_project(self.root, work, links)
        self.assertTrue((work / ".venv").is_symlink())
        self.assertEqual(os.readlink(work / ".venv"), str(self.root / ".venv"))
        self.assertEqual(
            (work / "config/local/.env").read_text(encoding="utf-8"), "KEY=1"
        )
        self.assertFalse((work / "pkg/sub/deep.py").is_symlink())
        self.assertEqual(
            (work / "pkg/sub/deep.py").read_text(encoding="utf-8"), "x = 1\n"
        )
        self.assertFalse((work / "missing").is_symlink())

    def test_documented_defaults_and_counts_below_one_are_refused(self) -> None:
        args = break_it.parse_args(["--", "run-tests"])
        self.assertEqual((args.max, args.per_line, args.timeout), (30, 2, 300))
        self.assertEqual((args.only, args.link, args.command), ([], [], ["run-tests"]))
        for flag in ("--max", "--per-line", "--timeout"):
            with self.subTest(flag), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    break_it.parse_args([flag, "0"])
                self.assertIn("use a number of 1 or more, not 0", err.getvalue())

    def test_only_limits_the_breaks_to_the_named_paths(self) -> None:
        self.project(STRONG)
        write(self.root, "other/extra.py", "LIMIT = 3\n")
        code, out = self.run_cli("--json", "--only", "other/", "--", *TEST_COMMAND)
        result = json.loads(out)
        self.assertEqual((code, result["status"], result["tried"]), (1, "FAIL", 1))
        self.assertEqual(result["missed"][0]["path"], "other/extra.py")
        self.assertFalse(break_it.chosen("other.py", ["other"]))
        self.assertFalse(break_it.chosen("README.md", []))
        self.assertTrue(break_it.chosen("other/extra.py", ["other"]))


LEAKER = (
    "import subprocess, sys, time\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "open('child.pid', 'w').write(str(child.pid))\n"
    "time.sleep(float(sys.argv[1]))\n"
)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Runner(unittest.TestCase):
    def leave_a_child(self, sleep: str, timeout: int) -> tuple[object, int]:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            code, _ = runner.run([sys.executable, "-c", LEAKER, sleep], folder, timeout)
            pid = int((folder / "child.pid").read_text())
        deadline = time.monotonic() + 5
        while alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        return code, pid

    def test_a_process_the_tests_start_is_stopped_after_they_finish(self) -> None:
        code, pid = self.leave_a_child("0", timeout=30)
        self.assertEqual(code, 0)
        self.assertFalse(alive(pid))

    def test_a_process_the_tests_start_is_stopped_after_a_timeout(self) -> None:
        code, pid = self.leave_a_child("30", timeout=2)
        self.assertIsNone(code)
        self.assertFalse(alive(pid))

    def test_stop_group_says_whether_anything_was_still_running(self) -> None:
        sleeper = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            start_new_session=True,
        )
        self.assertTrue(runner.stop_group(sleeper))
        sleeper.wait()
        self.assertFalse(runner.stop_group(sleeper))
        with mock.patch.object(runner.os, "killpg", None):
            self.assertTrue(runner.stop_group(sleeper))

    def test_without_process_groups_the_command_itself_is_stopped(self) -> None:
        with mock.patch.object(runner.os, "killpg", None):
            code, output = runner.run(
                [sys.executable, "-c", "print('hi')"], Path("."), 30
            )
        self.assertEqual((code, output), (0, "hi\n"))


if __name__ == "__main__":
    unittest.main()
