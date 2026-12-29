"""prove-it: how break_it copies a project, runs its tests and stops."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_prove_it_break import (
    FEE,
    STRONG,
    WEAK,
    Repo,
    alive,
    break_it,
    runner,
    write,
)

SITE = ".venv/lib/python3.99/site-packages"
USE_SITE = (
    f"import site, sys, unittest; site.addsitedir({SITE!r}); "
    "sys.argv = ['unittest', 'discover', '-s', 'tests']; unittest.main(module=None)"
)


class Copies(Repo):
    """The copy must run the broken code, also when a package is installed."""

    def setUp(self) -> None:
        super().setUp()
        write(self.root, ".gitignore", ".venv/\nnode_modules/\n")
        write(self.root, "src/shop/fee.py", FEE)
        write(self.root, "src/shop/__init__.py", "")
        strong = STRONG.replace("from fee", "from shop.fee")
        write(self.root, "tests/test_fee.py", strong)
        write(self.root, f"{SITE}/other.pth", "import sys\n/elsewhere\n\nvendored\n")
        write(self.root, f"{SITE}/vendored/x.py", "")
        self.command = [sys.executable, "-c", USE_SITE]

    def assert_caught(self) -> None:
        code, out = self.run_cli("--", *self.command)
        self.assertIn("BREAK_IT=PASS tried=6 missed=0", out)
        self.assertEqual(code, 0)

    def test_a_package_installed_from_the_project_is_read_from_the_copy(self) -> None:
        write(self.root, f"{SITE}/__editable__.shop.pth", f"{self.root / 'src'}\n")
        self.assertEqual(break_it.source_paths(self.root, self.root / ".venv"), ["src"])
        self.assert_caught()

    def test_an_install_that_maps_names_to_folders_is_read_too(self) -> None:
        mapping = {"shop": str(self.root / "src" / "shop"), "x": "/elsewhere/x"}
        finder = (
            f"MAPPING: dict[str, str] = {mapping!r}\n"
            "def install():\n    import sys\n"
            f"    sys.path.append({str(self.root / 'src')!r})\n"
        )
        write(self.root, f"{SITE}/__editable___shop_0_1_finder.py", finder)
        write(self.root, f"{SITE}/__editable___bad_finder.py", "MAPPING = {oops}\n")
        write(
            self.root,
            f"{SITE}/__editable__.shop.pth",
            "import __editable___shop_0_1_finder as f; f.install()\n",
        )
        self.assertEqual(break_it.source_paths(self.root, self.root / ".venv"), ["src"])
        self.assert_caught()

    def test_the_users_own_python_path_is_kept(self) -> None:
        with mock.patch.dict(os.environ, {"PYTHONPATH": "/mine"}):
            env = break_it.copy_environment(Path("/work"), ["src", "."])
        self.assertEqual(
            env["PYTHONPATH"].split(os.pathsep), ["/work/src", "/work", "/mine"]
        )
        self.assertEqual(env["UV_NO_SYNC"], "1")
        with mock.patch.dict(os.environ):
            os.environ.pop("PYTHONPATH", None)
            self.assertNotIn("PYTHONPATH", break_it.copy_environment(Path("/w"), []))

    def test_a_workspace_package_links_to_the_copy(self) -> None:
        write(self.root, "packages/lib/index.js", "exports.f = 1;\n")
        write(self.root, "node_modules/left-pad/index.js", "")
        (self.root / "node_modules" / "@shop").mkdir()
        for name in ("lib", "@shop/lib"):
            link = self.root / "node_modules" / name
            link.symlink_to(self.root / "packages" / "lib")
        work = self.root.parent / "work"
        work.mkdir()
        break_it.copy_project(self.root, work, ["node_modules"])
        for name in ("lib", "@shop/lib"):
            self.assertEqual(
                (work / "node_modules" / name).resolve(), work / "packages" / "lib"
            )
        self.assertEqual(
            (work / "node_modules" / "left-pad").resolve(),
            self.root / "node_modules" / "left-pad",
        )


class Runs(unittest.TestCase):
    def test_a_stop_ends_the_command_and_refuses_the_next_one(self) -> None:
        with runner.stops_handled():
            timer = threading.Timer(0.5, runner.stop_running)
            timer.start()
            self.addCleanup(timer.cancel)
            sleep = [sys.executable, "-c", "import time; time.sleep(60)"]
            started = time.monotonic()
            for _ in range(2):
                with self.assertRaises(runner.Stopped):
                    runner.run(sleep, Path("."), 30)
            self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(runner.run(["true"], Path("."), 30), (0, ""))

    def test_an_interrupt_without_handlers_still_ends_the_command(self) -> None:
        started: list[subprocess.Popen[bytes]] = []

        def interrupted(process: subprocess.Popen[bytes], timeout: int) -> int:
            started.append(process)
            raise KeyboardInterrupt

        with mock.patch.object(runner, "wait", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                runner.run(["sleep", "60"], Path("."), 30)
        self.assertIsNotNone(started[0].returncode)

    def test_stops_are_handled_in_the_main_thread_only(self) -> None:
        seen: list[bool] = []

        def other_thread() -> None:
            with runner.stops_handled():
                seen.append(True)

        thread = threading.Thread(target=other_thread)
        thread.start()
        thread.join()
        self.assertEqual(seen, [True])

    def test_a_hangup_the_shell_ignores_stays_ignored(self) -> None:
        before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGHUP, before)
        with runner.stops_handled():
            self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)
            self.assertNotEqual(signal.getsignal(signal.SIGTERM), signal.SIG_DFL)
        self.assertEqual(signal.getsignal(signal.SIGTERM), signal.SIG_DFL)

    def test_a_command_that_reads_input_gets_none(self) -> None:
        read = [sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"]
        self.assertEqual(runner.run(read, Path("."), 10), (0, "''\n"))


SLOW_WHEN_BROKEN = (
    "import os, sys, time\n"
    "sys.path.insert(0, '.')\n"
    "from fee import fee\n"
    "if fee(100) == 0:\n    sys.exit(0)\n"
    "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
    "time.sleep(60)\n"
)


class Stops(Repo):
    """A stop signal, such as a tool's time limit, must not leave a break behind."""

    def stop_a_break(self, number: int, *flags: str) -> tuple[int, str, int]:
        write(self.root, "fee.py", FEE)
        temp = self.root.parent / "temp"
        temp.mkdir(exist_ok=True)
        note = self.root.parent / "pid"
        process = subprocess.Popen(
            [sys.executable, str(Path(break_it.__file__)), "--root", str(self.root)]
            + [*flags, "--", sys.executable, "-c", SLOW_WHEN_BROKEN, str(note)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env={**os.environ, "TMPDIR": str(temp)},
        )
        self.addCleanup(process.kill)
        deadline = time.monotonic() + 20
        while not (note.exists() and note.read_text()):
            self.assertLess(time.monotonic(), deadline, "no break was tried")
            time.sleep(0.02)
        process.send_signal(number)
        out = process.communicate(timeout=20)[0]
        self.assertEqual(list(temp.iterdir()), [])
        return process.returncode, out, int(note.read_text())

    def test_in_place_mode_restores_the_file_and_ends_the_tests(self) -> None:
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(number):
                code, out, pid = self.stop_a_break(number, "--in-place")
                self.assertEqual((self.root / "fee.py").read_text(), FEE)
                self.assertEqual(code, 2, out)
                self.assertIn("BREAK_IT=BLOCKED\nstopped before the end", out)
                self.assertFalse(alive(pid))
                (self.root.parent / "pid").unlink()

    def test_the_copy_is_removed(self) -> None:
        code, out, pid = self.stop_a_break(signal.SIGTERM, "--workers", "1")
        self.assertEqual(code, 2, out)
        self.assertFalse(alive(pid))

    def test_a_stop_ends_every_worker_and_removes_every_copy(self) -> None:
        write(self.root, "fee.py", FEE)
        temp, pids = self.root.parent / "temp", self.root.parent / "pids"
        temp.mkdir()
        pids.mkdir()
        sleep_when_broken = (
            "import os, pathlib, sys, time\n"
            f"if pathlib.Path('fee.py').read_text() != {FEE!r}:\n"
            "    pathlib.Path(sys.argv[1], str(os.getpid())).touch()\n"
            "    time.sleep(60)\n"
        )
        process = subprocess.Popen(
            [sys.executable, str(Path(break_it.__file__)), "--root", str(self.root)]
            + ["--workers", "3", "--", sys.executable, "-c", sleep_when_broken]
            + [str(pids)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env={**os.environ, "TMPDIR": str(temp)},
        )
        self.addCleanup(process.kill)
        deadline = time.monotonic() + 20
        while len(list(pids.iterdir())) < 3:
            self.assertLess(time.monotonic(), deadline, "three breaks never ran")
            time.sleep(0.02)
        process.send_signal(signal.SIGTERM)
        out = process.communicate(timeout=20)[0]
        self.assertEqual((process.returncode, list(temp.iterdir())), (2, []), out)
        self.assertEqual([p.name for p in pids.iterdir() if alive(int(p.name))], [])


# A loop whose "+" turned into "-" never ends.
COUNT = "def count(n):\n    i = 0\n    while i < n:\n        i = i + 1\n    return i\n"
COUNTED = (
    "import unittest\nfrom count import count\n\n\nclass Count(unittest.TestCase):\n"
    "    def test_counts_to_three(self):\n        self.assertEqual(count(3), 3)\n"
)
# Fails when another run holds the same folder, as tests with one fixed port do.
ONE_AT_A_TIME = (
    "import os, sys, time, unittest\nos.mkdir({lock!r})\ntime.sleep(0.3)\n"
    "os.rmdir({lock!r})\nsys.argv = ['unittest', 'discover', '-s', 'tests']\n"
    "unittest.main(module=None)\n"
)


class SideBySide(Repo):
    def result(self, *args: str) -> dict:
        _, out = self.run_cli("--json", *args)
        return json.loads(out)

    def weak_project(self) -> None:
        write(self.root, "fee.py", FEE)
        write(self.root, "tests/test_fee.py", WEAK)

    def test_workers_give_the_result_of_one_worker_in_the_same_order(self) -> None:
        self.weak_project()
        folders = self.root.parent / "folders"
        folders.mkdir()
        record = (
            "import os, pathlib, sys, time, unittest\n"
            f"name = os.getcwd().replace(os.sep, '_')[-90:]\n"
            f"pathlib.Path({str(folders)!r}, name).touch()\ntime.sleep(0.2)\n"
            "sys.argv = ['unittest', 'discover', '-s', 'tests']\n"
            "unittest.main(module=None)\n"
        )
        command = ["--", sys.executable, "-c", record]
        one = self.result("--workers", "1", *command)
        for folder in folders.iterdir():
            folder.unlink()
        four = self.result("--workers", "4", *command)
        self.assertEqual(four, one)
        self.assertGreater(len(one["missed"]), 1)
        self.assertEqual(len(list(folders.iterdir())), 4)

    def test_the_default_is_half_the_processors_at_most_four_and_one_in_place(
        self,
    ) -> None:
        for cpus, workers in ((1, 1), (6, 3), (32, 4), (None, 1)):
            with mock.patch("os.cpu_count", return_value=cpus):
                self.assertEqual(break_it.parse_args(["--", "t"]).workers, workers)
        self.assertEqual(break_it.worker_count(4, in_place=True, breaks=9), 1)
        self.assertEqual(break_it.worker_count(4, in_place=False, breaks=2), 2)

    def test_the_limit_is_five_unbroken_runs_at_least_thirty_seconds(self) -> None:
        self.assertEqual(break_it.limit_for(20.5, 300), 103)
        self.assertEqual(break_it.limit_for(1.0, 300), 30)
        self.assertEqual(break_it.limit_for(100.0, 300), 300)
        self.assertEqual(break_it.limit_for(1.0, 10), 10)

    def test_a_break_over_the_limit_is_caught_counted_and_leaves_no_process(
        self,
    ) -> None:
        write(self.root, "count.py", COUNT)
        write(self.root, "tests/test_count.py", COUNTED)
        pids = self.root.parent / "pids"
        pids.mkdir()
        leave = (
            "import pathlib, subprocess, sys, unittest\n"
            "child = subprocess.Popen([sys.executable, '-c', "
            "'import time; time.sleep(60)'])\n"
            f"pathlib.Path({str(pids)!r}, str(child.pid)).touch()\n"
            "sys.argv = ['unittest', 'discover', '-s', 'tests']\n"
            "unittest.main(module=None)\n"
        )
        with mock.patch.object(break_it, "LIMIT_FLOOR", 2):
            _, out = self.run_cli("--workers", "2", "--", sys.executable, "-c", leave)
        self.assertIn("tried=5 missed=1", out)  # only the other start value
        self.assertRegex(out, r"[1-9] caught because the tests ran over the limit of")
        for pid in pids.iterdir():
            deadline = time.monotonic() + 5
            while alive(int(pid.name)) and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertFalse(alive(int(pid.name)))

    def test_tests_that_cannot_run_side_by_side_run_one_at_a_time(self) -> None:
        self.weak_project()
        command = ONE_AT_A_TIME.format(lock=str(self.root.parent / "lock"))
        one = self.result("--workers", "1", "--", sys.executable, "-c", command)
        four = self.result("--workers", "4", "--", sys.executable, "-c", command)
        self.assertIn("one at a time", four.pop("note"))
        one.pop("note", None)
        self.assertEqual(four, one)


if __name__ == "__main__":
    unittest.main()
