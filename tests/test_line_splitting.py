"""Gates count source lines as git, coverage tools and lizard do: at "\\n" only.

``str.splitlines()`` also splits at a form feed, a vertical tab, U+0085,
U+2028 and U+2029, so every line number after one drifted by one.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "code-discipline" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import diff_scope  # noqa: E402
import gate_complexity_lizard  # noqa: E402
import gate_coverage  # noqa: E402
import gate_dead_code  # noqa: E402
import gate_duplication_tokens  # noqa: E402
import source_files  # noqa: E402

FORM_FEED = "\x0c"


class SplitLinesTests(unittest.TestCase):
    def test_splits_at_newlines_only(self) -> None:
        split = source_files.split_lines
        self.assertEqual(split(f"a{FORM_FEED}b\nc\r\nd"), [f"a{FORM_FEED}b", "c", "d"])
        self.assertEqual(split("a\u2028b\x85c\n"), ["a\u2028b\x85c"])
        self.assertEqual(split(""), [])
        self.assertEqual(split("a\n\n"), ["a", ""])
        self.assertEqual(split("a\rb"), ["a\rb"])

    def test_line_count_agrees_with_the_file_reader(self) -> None:
        text = f"a{FORM_FEED}\nb\u2028\nc\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x.c"
            path.write_bytes(text.encode("utf-8"))
            self.assertEqual(source_files.physical_line_count(path), 3)
        self.assertEqual(source_files.text_line_count(text), 3)


class GateLineNumberTests(unittest.TestCase):
    def test_diff_line_numbers_survive_a_form_feed_in_an_added_line(self) -> None:
        diff = (
            "diff --git a/src/a.py b/src/a.py\n"
            "--- a/src/a.py\n+++ b/src/a.py\n"
            "@@ -0,0 +1,3 @@\n"
            f"+x = 1\n+{FORM_FEED}\n+y = 2\n"
            "@@ -9,0 +13 @@\n+z = 3\n"
        )
        changes = dict(diff_scope.parse_unified_diff(diff))
        self.assertEqual(changes["src/a.py"].added, frozenset({1, 2, 3, 13}))

    def test_dead_code_reads_the_definition_line_git_names(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.py").write_text(f"x = 1{FORM_FEED}\ndef f():\n    pass\n")
            lines = gate_dead_code._FileLines(root).get("a.py")
        self.assertEqual(lines[1], "def f():")

    def test_duplication_numbers_indented_lines_like_git(self) -> None:
        text = f"x = 1{FORM_FEED}\n    y = 2\n"
        self.assertEqual(gate_duplication_tokens.indented_lines(text), frozenset({2}))

    def test_complexity_finds_the_owner_line_lizard_names(self) -> None:
        text = f"class A:{FORM_FEED}\n    def f(self):\n        pass\n"
        outline = gate_complexity_lizard.SourceOutline.of("a.py", text)
        self.assertEqual(outline.owner(2), "class A:")

    def test_coverage_reads_the_added_line_git_names(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "m.py"
            # Line 2 is code; a split at the form feed would put a comment there.
            path.write_text(f"a = 1{FORM_FEED}# note\nb = 2\n", encoding="utf-8")
            changes = diff_scope.ChangeSet(
                diff_scope.LOCAL_CHANGES,
                "base",
                {"m.py": diff_scope.FileChange("m.py", frozenset({2}))},
                frozenset(),
            )
            collected = gate_coverage.collect_scopes(root, [path], changes, {}, ())
        self.assertEqual(collected.not_measured, ["m.py"])


if __name__ == "__main__":
    unittest.main()
