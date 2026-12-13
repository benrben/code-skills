"""Check delivery against independent facts, including ambiguous JSON and stale scope."""

import contextlib
import importlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/agent-response/scripts")
)
verify = importlib.import_module("verify_delivery")


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name) / "response"
        self.reference = Path(temp.name) / "evidence"

    def result(self, content, *flags):
        self.output.write_bytes(content.encode())
        with contextlib.redirect_stdout(io.StringIO()):
            return verify.main([str(self.output), *flags])

    def test_strict(self):
        for bad in ('{"x":[{"a":2,"a":0}]}', '{"x":1,}', "NaN", "-Infinity"):
            self.assertEqual(self.result(bad, "--json"), 1)
        self.assertEqual(self.result("null", "--json"), 0)

    def test_claims(self):
        facts = '{"run":{"scope":"r2","passed":1},"limits":["browser",false,1.2]}'
        self.reference.write_text(facts)
        flags = ["--facts", str(self.reference)]
        for wrong in [
            facts.replace("r2", "r1"),
            facts.replace("false", "0"),
            facts.replace("browser", "offline"),
            "[]",
            "{}",
        ]:
            self.assertEqual(self.result(wrong, *flags), 1)
        extra = facts[:-1] + ',"other":3}'
        self.assertEqual(self.result(extra, *flags), 0)
        self.assertEqual(self.result(extra, *flags, "--exact"), 1)
        self.assertEqual(self.result(facts, *flags, "--exact"), 0)

    def test_exact_line_endings(self):
        self.reference.write_bytes(b"May fail.\r\n")
        flags = ["--literal", str(self.reference)]
        self.assertEqual(self.result("May fail.\n", *flags), 1)
        self.assertEqual(self.result("> May fail.\r\n", *flags), 0)

    def test_invalid_request(self):
        for flags in [[], ["--exact"]]:
            with (
                self.assertRaises(SystemExit),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.result("x", *flags)
