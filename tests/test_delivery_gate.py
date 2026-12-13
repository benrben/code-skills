"""Exercise the host publication boundary, including stale or empty reviews."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import delivery_gate as gate

sys.path.pop(0)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "candidate"
        self.src.mkdir()
        self.answer = self.src / "answer"
        self.answer.write_text("ok")
        self.out = self.root / "published"
        self.validator = self.root / "review.py"
        self.validator.write_text("""import sys
from pathlib import Path
if (Path(sys.argv[1]) / 'answer').read_text() == 'ok':
    print('PASS')
""")

    def run_gate(self, *extra, expected=1):
        argv = [
            str(self.src),
            str(self.out),
            "--check",
            str(self.validator),
            *map(str, extra),
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(gate.main(argv), expected)

    def test_every_check_required(self):
        other = self.root / "second.py"
        for body in [
            "pass",
            'print("FAIL")',
            'print("PASS");raise SystemExit(1)',
            'print("PASS\\nPASS")',
            'print("PASS");print("error",file=__import__("sys").stderr)',
        ]:
            other.write_text(body)
            self.run_gate("--check", other)
            self.assertFalse(self.out.exists())
        other.write_text('print("PASS")')
        self.run_gate("--check", other, expected=0)
        self.answer.write_text("later")
        self.run_gate()
        self.assertEqual((self.out / "answer").read_text(), "ok")

    def test_missing_timeout_and_no_overwrite(self):
        self.answer.write_text("bad")
        self.run_gate()
        self.answer.write_text("ok")
        self.validator.write_text("import time; time.sleep(3)")
        self.run_gate("--timeout", "0.04")
        self.run_gate("--timeout", "-1")
        self.run_gate("--timeout", "nan")
        self.validator.unlink()
        self.run_gate()
        self.assertFalse(self.out.exists())

    def test_no_mutation(self):
        for name in [
            'Path(sys.argv[1])/"answer"',
            repr(str(self.answer)),
            repr(str(self.validator)),
        ]:
            self.validator.write_text(
                f'import sys\nfrom pathlib import Path\nPath({name}).write_text("new")\nprint("PASS")'
            )
            self.run_gate()
            self.assertFalse(self.out.exists())

    def test_scope(self):
        self.out = self.src / "nested"
        self.run_gate()
        self.out = self.root / "published"
        self.validator = self.src / "hook.py"
        self.validator.write_text('print("PASS")')
        self.run_gate()
        self.validator.unlink()
        self.validator = self.root / "review.py"
        link = self.src / "other"
        link.symlink_to(self.answer)
        self.run_gate()
        link.unlink()
        self.answer.unlink()
        self.run_gate()
        self.assertFalse(self.out.exists())

    def test_external_approval_matches_the_exact_submission(self):
        import json

        record = self.root / "review.json"
        current = gate.snapshot(self.src)
        for value in [
            {},
            {"accepted": 1, "files": current},
            {"accepted": True, "files": {"answer": "old"}},
            {"accepted": False, "files": current},
        ]:
            record.write_text(json.dumps(value))
            self.run_gate("--approval", record)
            self.assertFalse(self.out.exists())
        record.write_text(json.dumps({"accepted": True, "files": current}))
        self.run_gate("--approval", record, expected=0)
        self.assertEqual((self.out / "answer").read_text(), "ok")
