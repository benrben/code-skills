"""prove-it: an --in-place run never leaves a break behind, even after kill -9."""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import Callable
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_prove_it_break import FEE, STRONG, TEST_COMMAND, Repo, break_it, write

guard = break_it.guard
BROKEN = FEE.replace(">", ">=")
SLOW_WHEN_BROKEN = (
    "import os, sys, time\n"
    "sys.path.insert(0, '.')\n"
    "from fee import fee\n"
    "if fee(100) == 0:\n    sys.exit(0)\n"
    "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
    "time.sleep(60)\n"
)


class InPlace(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.fee = write(self.root, "fee.py", FEE)
        write(self.root, "tests/test_fee.py", STRONG)

    def wait_for(self, ready: Callable[[], bool], message: str) -> None:
        deadline = time.monotonic() + 20
        while not ready():
            self.assertLess(time.monotonic(), deadline, message)
            time.sleep(0.02)

    def start_a_break(self) -> tuple[subprocess.Popen[bytes], int]:
        """A real run that waits inside a break, and the process of its tests."""
        note = self.root.parent / "pid"
        run = subprocess.Popen(
            [sys.executable, str(Path(break_it.__file__)), "--root", str(self.root)]
            + ["--in-place", "--", sys.executable, "-c", SLOW_WHEN_BROKEN, str(note)],
            stdout=subprocess.DEVNULL,
            start_new_session=True,
        )

        def end() -> None:
            # The run first, so it starts no more tests. Its guard outlives it and
            # may still be writing: the folder can be removed only after that.
            run.kill()
            run.wait()
            if note.exists():
                os.kill(int(note.read_text()), signal.SIGKILL)
            self.wait_for(lambda: not (self.root / ".proof").exists(), "still broken")

        self.addCleanup(end)
        self.wait_for(lambda: note.exists() and bool(note.read_text()), "no break")
        return run, int(note.read_text())

    def leave_a_break(self, holds: str = BROKEN) -> None:
        """What a run leaves when the power goes: the guard is gone too."""
        guard.save(self.root, self.fee, FEE.encode(), BROKEN.encode())
        self.fee.write_text(holds, encoding="utf-8")

    def test_kill_9_gives_the_file_back_at_once(self) -> None:
        before = self.fee.stat().st_mtime_ns
        run, _ = self.start_a_break()
        self.assertNotEqual(self.fee.read_text(encoding="utf-8"), FEE)
        # A closed terminal or a tool's limit ends the whole group, not one process.
        os.killpg(run.pid, signal.SIGKILL)
        run.wait()
        self.wait_for(lambda: not (self.root / ".proof").exists(), "still broken")
        self.assertEqual(self.fee.read_text(encoding="utf-8"), FEE)
        self.assertEqual(self.fee.stat().st_mtime_ns, before)

    def test_a_second_run_waits_its_turn(self) -> None:
        self.start_a_break()
        for flags in ([], ["--in-place"]):
            with self.subTest(flags):
                code, out = self.run_cli(*flags, "--", *TEST_COMMAND)
                self.assertEqual(code, 2)
                self.assertIn("BREAK_IT=BLOCKED\nanother --in-place run", out)

    def test_two_runs_that_start_together_do_not_share_the_project(self) -> None:
        with guard.only_run(self.root):
            code, out = self.run_cli("--in-place", "--", *TEST_COMMAND)
        self.assertEqual(code, 2)
        self.assertIn("another --in-place run", out)

    def test_the_next_run_undoes_what_a_power_cut_left(self) -> None:
        for holds in (BROKEN, BROKEN[:20], ""):
            with self.subTest(holds):
                self.leave_a_break(holds)
                code, out = self.run_cli("--", *TEST_COMMAND)
                self.assertEqual(code, 0, out)
                self.assertIn("Restored fee.py, which a killed run", out)
                self.assertEqual(self.fee.read_text(encoding="utf-8"), FEE)
                self.assertFalse((self.root / ".proof").exists())
        self.leave_a_break()
        out = self.run_cli("--json", "--in-place", "--", *TEST_COMMAND)[1]
        self.assertEqual(json.loads(out)["restored"], "fee.py")

    def test_a_break_that_was_never_written_is_only_forgotten(self) -> None:
        os.utime(self.fee, ns=(1_000_000_000, 2_000_000_000))
        self.leave_a_break()
        guard.put_back(self.root)
        times = self.fee.stat()
        self.assertEqual((times.st_atime, times.st_mtime), (1, 2))
        guard.forget(self.root)
        self.leave_a_break(FEE)
        self.assertNotIn("Restored", self.run_cli("--", *TEST_COMMAND)[1])
        self.leave_a_break(FEE)
        (self.root / guard.SAVED / "note.json").unlink()
        self.assertEqual(guard.put_back(self.root), "")

    def test_an_edit_after_the_break_is_never_overwritten(self) -> None:
        edited = BROKEN + "\nNEW = 1\n"
        self.leave_a_break(edited)
        code, out = self.run_cli("--", *TEST_COMMAND)
        self.assertEqual(code, 2)
        self.assertIn("The original is .proof/.break-it/original", out)
        self.assertEqual(self.fee.read_text(encoding="utf-8"), edited)
        saved = self.root / guard.SAVED / "original"
        self.assertEqual(saved.read_text(encoding="utf-8"), FEE)
        self.fee.unlink()
        self.assertEqual(self.run_cli("--", *TEST_COMMAND)[0], 2)
        self.assertFalse(self.fee.exists())

    def test_a_clean_run_leaves_nothing_and_keeps_the_proofs(self) -> None:
        code, out = self.run_cli("--in-place", "--", *TEST_COMMAND)
        self.assertEqual(code, 0, out)
        self.assertFalse((self.root / ".proof").exists())
        proof = write(self.root, ".proof/cart/proof.json", "{}")
        code, out = self.run_cli("--in-place", "--", *TEST_COMMAND)
        self.assertEqual(code, 0, out)
        self.assertTrue(proof.is_file())
        self.assertFalse((self.root / guard.SAVED).exists())

    def test_the_guard_waits_for_a_run_that_came_first(self) -> None:
        self.leave_a_break()
        with guard.only_run(self.root):
            process = subprocess.Popen(
                [sys.executable, guard.__file__, str(self.root)],
                stdin=subprocess.DEVNULL,
            )
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(timeout=1)
            self.assertEqual(self.fee.read_text(encoding="utf-8"), BROKEN)
        self.assertEqual(process.wait(timeout=20), 0)
        self.assertEqual(self.fee.read_text(encoding="utf-8"), FEE)

    def test_the_guard_acts_only_when_its_run_was_killed(self) -> None:
        for said, holds in ((b"done", BROKEN), (b"", FEE)):
            with self.subTest(said):
                self.leave_a_break()
                stdin = io.TextIOWrapper(io.BytesIO(said))
                with mock.patch.object(sys, "stdin", stdin):
                    with mock.patch.object(sys, "argv", ["guard", str(self.root)]):
                        guard.main()
                self.assertEqual(self.fee.read_text(encoding="utf-8"), holds)


if __name__ == "__main__":
    unittest.main()
