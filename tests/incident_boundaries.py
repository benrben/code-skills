"""Independent checks for two regressions discovered during release review."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(os.environ["TARGET_ROOT"]) / "skills"
sys.path.insert(0, str(SKILLS / "code-discipline/scripts"))


class Boundary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.child = self.root / "pkg/service.py"
        self.child.parent.mkdir()
        (self.root / "helper.py").write_text("import pkg.service\n")
        (self.root / "pkg/__init__.py").write_text("")

    def cycles(self, back):
        self.child.write_text(back + "\n")
        output = self.root / "graph.json"
        run = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SKILLS / "architecture-simplifier/scripts/arch_analyze.py"),
                "--root",
                str(self.root),
                "--src",
                ".",
                "--no-git",
                "--json",
                str(output),
            ],
            capture_output=True,
            check=True,
        )
        self.assertFalse(run.stderr)
        return json.loads(output.read_text())["metrics"]["cycles"]["now"]

    def test_cycle(self):
        self.assertEqual(self.cycles("import helper"), 1)

    def test_one_way(self):
        self.assertEqual(self.cycles("count=2"), 0)

    def test_typing_only(self):
        self.assertEqual(
            self.cycles(
                "from typing import TYPE_CHECKING\nif TYPE_CHECKING: import helper"
            ),
            0,
        )

    def check_launcher(self, absolute):
        import quality_replay

        entry = self.root / "launch"
        entry.write_text("#!/bin/sh\nexit 0\n")
        entry.chmod(0o755)
        relative = "./launch"
        result = quality_replay.replay_command(
            self.root, {"test": {"command": [str(entry) if absolute else relative]}}
        )
        self.assertEqual(result, [relative])

    def test_absolute(self):
        self.check_launcher(True)

    def test_relative(self):
        self.check_launcher(False)
