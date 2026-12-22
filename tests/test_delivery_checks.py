"""Verify saved answers against independently chosen constraints and sources."""

import contextlib
import importlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for name in ("project-brain", "agent-response"):
    sys.path.insert(0, str(ROOT / "skills" / name / "scripts"))
comparison = importlib.import_module("compare_totals")
delivery = importlib.import_module("verify_delivery")
handoff = importlib.import_module("check_handoff")
del sys.path[:2]


class DeliveryChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.path = self.base / "note.md"
        (self.repo / "read me.md").write_text("# Truth\nMore.\n")
        (self.repo / "worker.py").write_text("def ready():\n    return True\n")

    def check(self, text, *args):
        self.path.write_text(text, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            return delivery.main([str(self.path), *args])

    def note(self, body, *args):
        self.path.write_text(body, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            return handoff.main([str(self.path), "--root", str(self.repo), *args])

    def test_text_constraints(self):
        args = ["--max-words", "3", "--require", "קובץ", "--require", "Auto pick"]
        self.assertEqual(self.check("קובץ\nAuto pick", *args), 0)
        self.assertEqual(self.check("קובץ עם Auto pick", *args), 1)
        self.assertEqual(self.check("קובץ auto pick", *args), 1)
        self.assertEqual(self.check("Auto pick", *args), 1)
        self.assertEqual(self.check("a", "--require", " "), 1)
        self.assertEqual(self.check(" ", "--max-words", "5"), 1)
        self.assertEqual(self.check("a", "--max-words", "0"), 1)
        self.assertEqual(self.check("a", "--require", "a"), 0)
        self.assertEqual(self.check("{}", "--json", "--max-words", "1"), 0)

    def test_sources_are_distinct_and_usable(self):
        good = "`worker.py#ready` and `read me.md#Truth`"
        self.assertEqual(self.note(good, "--max-words", "4"), 0)
        self.assertEqual(self.note(good, "--max-words", "3"), 1)
        self.assertEqual(self.note("`worker.py#L2`", "--min-sources", "1"), 0)
        self.assertEqual(self.note("`worker.py#ready` `worker.py#L1`"), 1)
        self.assertEqual(self.note(good, "--min-sources", "0"), 1)
        self.assertEqual(self.note(good, "--max-words", "0"), 1)
        self.assertEqual(self.note("no citations"), 1)

    def test_invalid_locator(self):
        for locator in [
            "worker.py#L0",
            "worker.py#L3",
            "worker.py#read",
            "worker.py#not_real",
            "read me.md#Missing",
            "missing#L1",
            "worker.py#",
            "worker.py#L-1",
        ]:
            with self.subTest(locator=locator):
                self.assertEqual(
                    self.note("`" + locator + "`", "--min-sources", "1"), 1
                )

    def test_a_line_range_is_a_locator(self):
        for locator, code in {"L1-L2": 0, "L2-L2": 0, "L2-L1": 1, "L1-L3": 1}.items():
            with self.subTest(locator=locator):
                note = f"`worker.py#{locator}`"
                self.assertEqual(self.note(note, "--min-sources", "1"), code)

    def test_escape_and_self_citation(self):
        (self.repo / "link.md").symlink_to(self.path)
        for path in [
            "../note.md",
            "link.md",
            str(self.path),
            str(self.repo / "worker.py"),
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.note(f"`{path}#L1`", "--min-sources", "1"), 1)
        self.path = self.repo / "own.md"
        self.assertEqual(self.note("`own.md#L1`", "--min-sources", "1"), 1)

    def test_hard_links_are_one_source(self):
        os.link(self.repo / "worker.py", self.repo / "alias.py")
        self.assertEqual(self.note("`worker.py#ready` `alias.py#L2`"), 1)

    def test_empty_reference_cannot_approve_arbitrary_facts(self):
        ref = self.base / "facts.json"
        ref.write_text("{}")
        self.assertEqual(self.check('{"count": 91}', "--facts", str(ref)), 1)
        self.assertEqual(self.check("{}", "--facts", str(ref), "--exact"), 0)


class ComparisonTests(unittest.TestCase):
    def compare(self, *args, expected=0):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(comparison.main(list(args)), expected)
        return stream.getvalue().splitlines()

    def test_strict_reversal_skips_equality_and_retains_fixed_rows(self):
        rows = "--row 4 0.2 0.1 --row 0 0.1 0.2 --row 1 12 12".split()
        self.assertEqual(
            self.compare(*rows, "--replace", "1", "2"),
            [
                "replacements=0 A=12.8 B=12.4 A-B=0.4",
                "replacements=2 A=12.6 B=12.6 A-B=0.0",
                "replacements=3 A=12.5 B=12.7 A-B=-0.2",
            ],
        )
        self.assertEqual(self.compare(*rows), ["replacements=0 A=12.8 B=12.4 A-B=0.4"])

    def test_reverse_direction_and_no_crossing(self):
        rows = "--row 1 1 3 --row 0 4 1 --replace 1 2".split()
        self.assertEqual(self.compare(*rows)[-1], "replacements=1 A=4 B=1 A-B=3")
        for a, b in [("1", "1"), ("2", "2"), ("1", "4")]:
            args = "--row 1 1 3 --row 0".split()
            result = self.compare(*args, a, b, "--replace", "1", "2")
            self.assertIn("No strict reversal", result[-1])

    def test_invalid_and_unrepresentable_inputs(self):
        for fields in [
            "-1 2 3",
            "0.5 1 1",
            "1 NaN 4",
            "1 1 Infinity",
            "1 bad 1",
            "1 1e200 1",
            "1 2 3 --replace 1 1",
            "1 1 1 --replace 0 2",
            "1 1 1 --replace 1 2",
        ]:
            with self.subTest(fields=fields):
                self.compare("--row", *fields.split(), expected=1)
