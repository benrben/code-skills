from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "code-discipline" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import diff_scope  # noqa: E402
import gate_comments  # noqa: E402
import source_files  # noqa: E402

PYTHON_BLOCK = """import os

# Retry three times because the API drops calls.
# Wait longer after each attempt.
value = os.getcwd()
"""


def added(relative: str, *lines: int) -> diff_scope.ChangeSet:
    change = diff_scope.FileChange(relative, added=frozenset(lines))
    return diff_scope.ChangeSet(diff_scope.LOCAL_CHANGES, files={relative: change})


class GateTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name).resolve()

    def tearDown(self) -> None:
        self._temporary.cleanup()

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def evaluate(self, changes=None, limit: int = 1):
        changes = changes or diff_scope.repository_changes()
        return gate_comments.evaluate_comments(self.root, changes, limit)

    def found(self, relative: str, text: str, changes=None, limit: int = 1):
        self.write(relative, text)
        outcome = self.evaluate(changes, limit)
        return [(item.line, item.metric, item.value) for item in outcome.items]


class CommentBlockTests(GateTestCase):
    def test_a_block_fails_and_names_its_first_line(self) -> None:
        self.write("app/pay.py", PYTHON_BLOCK)
        outcome = self.evaluate()
        self.assertEqual(
            ("fail", "comments", "Comments"),
            (outcome.status, outcome.key, outcome.title),
        )
        item = outcome.items[0]
        self.assertEqual(("app/pay.py", 3), (item.path, item.line))
        self.assertEqual(
            item.describe(),
            "app/pay.py:3: comment block of 2 lines "
            "(limit 1 line; move the reason to the project brain)",
        )
        self.assertEqual(
            outcome.summary,
            "Comment rule broken: 1 comment block over 1 line, "
            "0 missing pointer targets.",
        )
        self.assertEqual(
            outcome.measurements,
            {"files_checked": 1, "comment_blocks": 1, "missing_pointers": 0},
        )

    def test_single_comment_lines_pass(self) -> None:
        self.write("app/pay.py", "import os\n\n# One reason.\nvalue = 1\n# Other.\n")
        outcome = self.evaluate()
        self.assertEqual("pass", outcome.status)
        self.assertEqual(
            outcome.summary,
            "No comment block over 1 line and no missing pointer target in 1 file.",
        )

    def test_a_higher_limit_allows_a_longer_block(self) -> None:
        self.assertEqual(self.found("a.py", PYTHON_BLOCK, limit=2), [])

    def test_the_header_block_and_shebang_are_not_judged(self) -> None:
        text = "#!/usr/bin/env python3\n# Licence line one.\n# Licence line two.\n\nx = 1\n"
        self.assertEqual(self.found("tool.py", text), [])

    def test_a_file_of_comments_only_is_all_header(self) -> None:
        self.assertEqual(
            self.found("old.py", "# Kept for old installers.\n# Empty.\n"), []
        )

    def test_the_php_opening_tag_does_not_end_the_header(self) -> None:
        licence = "<?php\n// Licence line one.\n// Licence line two.\n\n$x = 1;\n"
        self.assertEqual(self.found("a.php", licence), [])
        later = "<?php\n$x = 1;\n// One.\n// Two.\n$y = 2;\n"
        self.assertEqual(self.found("b.php", later)[-1][0], 3)

    def test_newer_spellings_of_known_languages_are_checked(self) -> None:
        text = "x();\n// One.\n// Two.\ny();\n"
        for name in ("a.mts", "a.cts", "a.hh", "a.hxx"):
            with self.subTest(name=name):
                self.assertEqual(self.found(name, text)[-1][0], 2)

    def test_a_directive_is_not_a_comment_line(self) -> None:
        text = "x = 1\n# Reason.\n# type: ignore[misc]\n# fmt: off\ny = 2\n"
        self.assertEqual(self.found("a.py", text), [])

    def test_a_hash_inside_a_python_string_is_not_a_comment(self) -> None:
        text = 'x = 1\nSAMPLE = """\n# title\n# more\n"""\n'
        self.assertEqual(self.found("a.py", text), [])

    def test_python_the_tokenizer_cannot_read_falls_back_to_markers(self) -> None:
        text = "x = (\n# one\n# two\n"
        self.assertEqual(self.found("a.py", text), [(2, "comment block of", "2 lines")])

    def test_files_that_are_not_source_are_not_checked(self) -> None:
        self.write("notes.md", "# a\n# b\n")
        self.write("config.yaml", "a: 1\n# a\n# b\n")
        self.assertEqual(self.evaluate().measurements["files_checked"], 0)


class OtherLanguageTests(GateTestCase):
    def test_slash_comment_block_fails(self) -> None:
        text = "const a = 1;\n  // one\n  // two\n  // three\nconst b = 2;\n"
        self.assertEqual(self.found("a.ts", text), [(2, "comment block of", "3 lines")])

    def test_star_block_comment_fails_and_a_one_line_one_passes(self) -> None:
        text = "int a;\n/* one\n * two\n */\nint b;\n/* short */\nint c;\n"
        self.assertEqual(self.found("a.c", text), [(2, "comment block of", "3 lines")])

    def test_doc_comments_are_not_judged(self) -> None:
        text = (
            "int a;\n/**\n * Adds.\n * @param x left\n */\nint add(int x);\n"
            "/// Line one.\n/// Line two.\nint sub(int x);\n"
        )
        self.assertEqual(self.found("a.h", text), [])

    def test_go_block_above_a_declaration_is_documentation(self) -> None:
        text = (
            "package pay\n\n// Charge bills the card.\n// It retries twice.\n"
            "func Charge() {\n\t// one\n\t// two\n\tx := 1\n}\n// tail one\n// tail two"
        )
        self.assertEqual(
            self.found("pay.go", text),
            [(6, "comment block of", "2 lines"), (10, "comment block of", "2 lines")],
        )

    def test_ruby_block_above_a_method_is_documentation(self) -> None:
        text = "x = 1\n  # Bills the card.\n  # Retries twice.\n  def charge\n  end\n"
        self.assertEqual(self.found("pay.rb", text), [])

    def test_other_line_markers(self) -> None:
        for name, marker in (("a.lua", "--"), ("a.erl", "%"), ("a.f90", "!")):
            with self.subTest(name=name):
                text = f"x = 1\n{marker} one\n{marker} two\ny = 2\n"
                self.assertEqual(
                    self.found(name, text), [(2, "comment block of", "2 lines")]
                )
                (self.root / name).unlink()

    def test_every_source_extension_has_a_marker(self) -> None:
        self.assertEqual(
            set(gate_comments.LINE_MARKERS), set(source_files.SOURCE_EXTENSIONS)
        )


class PointerTests(GateTestCase):
    def test_pointers_to_existing_paths_pass(self) -> None:
        self.write("docs/adr/0007-retry.md", "# Retry\n")
        self.write("examples/retry/run.py", "x = 1\n")
        text = (
            "x = 1\n# Why: docs/adr/0007-retry.md#decision\ny = 2\n"
            "# Example: examples/retry.\nz = 3\n"
        )
        self.assertEqual(self.found("a.py", text), [])

    def test_missing_escaping_and_empty_pointers_fail(self) -> None:
        self.write("a.py", "x = 1\n# Why: docs/adr/none.md\ny = 2\n")
        self.write("b.ts", "let x;\n// Example: ../outside.md\nlet z;\n// Why: #\n")
        outcome = self.evaluate()
        self.assertEqual(
            [(item.path, item.line, item.value) for item in outcome.items],
            [
                ("a.py", 2, "docs/adr/none.md"),
                ("b.ts", 2, "../outside.md"),
                ("b.ts", 4, "#"),
            ],
        )
        self.assertEqual(
            outcome.items[0].describe(),
            "a.py:2: pointer to docs/adr/none.md "
            "(limit a path that exists from the repository root, "
            "or from .brain/ for @brain:)",
        )
        self.assertIn("0 comment blocks over 1 line, 3 missing", outcome.summary)
        self.assertEqual(outcome.measurements["missing_pointers"], 3)

    def test_other_comments_are_not_pointers(self) -> None:
        self.assertIsNone(gate_comments.missing_pointer(self.root, "# Whyever: x"))

    def test_brain_pointers_start_at_the_brain_folder(self) -> None:
        self.write(".brain/decisions/0001-queue.md", "# Queue\n")
        lines = [
            "x = 1",
            "# @brain: decisions/0001-queue.md#rejected-alternatives",
            "x = 2",
            "# @brain: product/none.md",
            "x = 3",
            "# @brain: .brain/decisions/0001-queue.md",
            "x = 4",
            "# @brain: ../README.md",
            "x = 5",
        ]
        self.assertEqual(
            self.found("a.py", "\n".join(lines) + "\n"),
            [
                (4, "pointer to", "product/none.md"),
                (6, "pointer to", ".brain/decisions/0001-queue.md"),
                (8, "pointer to", "../README.md"),
            ],
        )

    def test_retired_pointer_words_are_plain_comments(self) -> None:
        for line in ("# Lesson: none.md", "# Rule: none.md", "# brain: none.md"):
            with self.subTest(line=line):
                self.assertIsNone(gate_comments.missing_pointer(self.root, line))


class ChangeScopeTests(GateTestCase):
    def test_an_old_block_the_change_did_not_touch_passes(self) -> None:
        self.assertEqual(self.found("a.py", PYTHON_BLOCK, added("a.py", 5)), [])

    def test_a_block_the_change_added_a_line_to_fails(self) -> None:
        self.assertEqual(
            self.found("a.py", PYTHON_BLOCK, added("a.py", 4)),
            [(3, "comment block of", "2 lines")],
        )

    def test_an_old_missing_pointer_passes_and_an_added_one_fails(self) -> None:
        text = "x = 1\n# Why: docs/none.md\ny = 2\n"
        self.assertEqual(self.found("a.py", text, added("a.py", 3)), [])
        self.assertEqual(
            self.found("a.py", text, added("a.py", 2)),
            [(2, "pointer to", "docs/none.md")],
        )

    def test_an_unreadable_file_blocks_only_this_gate(self) -> None:
        self.write("a.py", "x = 1\n")
        self.write("b.py", "y = 2\n")
        original = source_files.read_text

        def read_text(path: Path) -> str:
            if path.name == "a.py":
                raise PermissionError(13, "Permission denied")
            return original(path)

        with mock.patch.object(source_files, "read_text", read_text):
            outcome = self.evaluate()
        self.assertEqual(outcome.status, "blocked")
        self.assertIn("a.py", outcome.summary)
        self.assertIn("Could not read a.py: Permission denied", outcome.details)
        self.assertEqual(outcome.measurements["unreadable"], ["a.py"])

    def test_a_real_failure_stays_a_failure_beside_an_unreadable_file(
        self,
    ) -> None:
        self.write("a.py", "x = 1\n")
        self.write("b.py", PYTHON_BLOCK)
        original = source_files.read_text

        def read_text(path: Path) -> str:
            if path.name == "a.py":
                raise FileNotFoundError(2, "No such file or directory")
            return original(path)

        with mock.patch.object(source_files, "read_text", read_text):
            outcome = self.evaluate()
        self.assertEqual(outcome.status, "fail")
        self.assertEqual(outcome.items[0].path, "b.py")
        self.assertEqual(outcome.measurements["unreadable"], ["a.py"])

    def test_files_outside_the_change_are_not_read(self) -> None:
        self.write("other.py", PYTHON_BLOCK)
        outcome = self.evaluate(added("a.py", 1))
        self.assertEqual(("pass", 0), (outcome.status, len(outcome.items)))


if __name__ == "__main__":
    unittest.main()
