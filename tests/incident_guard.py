"""Replay the independent facts regression with compare_incident.py."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Delivery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.answer = Path(temporary.name) / "answer.json"
        self.answer.write_bytes(b'{"ready":true}')

    def validate(self, reference):
        script = (
            Path(os.environ["TARGET_ROOT"])
            / "skills/agent-response/scripts/verify_delivery.py"
        )
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(script),
                str(self.answer),
                "--facts",
                str(reference),
                "--exact",
            ],
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertIn(result.returncode, (0, 1))
        self.assertFalse(result.stderr)
        return result.returncode

    def test_alias(self):
        path = self.answer.with_name("alias")
        os.link(self.answer, path)
        self.assertEqual(self.validate(path), 1)

    def test_independent(self):
        path = self.answer.with_name("independent")
        path.write_bytes(b'{ "ready": true }')
        self.assertEqual(self.validate(path), 0)

    def test_contradiction(self):
        path = self.answer.with_name("different")
        path.write_bytes(b'{"ready":false}')
        self.assertEqual(self.validate(path), 1)
