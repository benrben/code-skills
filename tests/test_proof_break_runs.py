"""prove-it: how break_it copies a project, runs its tests and stops."""

from __future__ import annotations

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
from test_prove_it_break import FEE, STRONG, Repo, alive, break_it, runner, write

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
        code, out, pid = self.stop_a_break(signal.SIGTERM)
        self.assertEqual(code, 2, out)
        self.assertFalse(alive(pid))


if __name__ == "__main__":
    unittest.main()
