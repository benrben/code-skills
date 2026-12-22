from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "agent-response" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import style_check  # noqa: E402

WORDS = {"utilize": "use", "in order to": "to"}
LONG = " ".join(["word"] * 26) + "."
SHORT = "Run the tests."


def kinds(report: style_check.FileReport) -> list[str]:
    return [finding.kind for finding in report.findings]


class ProseBlockTests(unittest.TestCase):
    def blocks(self, text: str) -> list[tuple[int, str]]:
        return [(block.line, block.text) for block in style_check.prose_blocks(text)]

    def test_front_matter_and_fenced_code_are_not_prose(self) -> None:
        text = "---\nname: x\n---\nIntro line.\n```js\nconst a = 1;\n```\nAfter."
        self.assertEqual(self.blocks(text), [(4, "Intro line."), (8, "After.")])

    def test_a_fence_closes_only_on_its_own_marker(self) -> None:
        text = "~~~\n```\nstill code\n~~~\nProse."
        self.assertEqual(self.blocks(text), [(5, "Prose.")])

    def test_headings_list_items_and_quotes_are_separate_blocks(self) -> None:
        text = "# Title\nFirst line\nsecond line.\n\n- one\n  more\n2. two\n> quoted"
        self.assertEqual(
            self.blocks(text),
            [
                (1, "Title"),
                (2, "First line\nsecond line."),
                (5, "one\nmore"),
                (7, "two\nquoted"),
            ],
        )

    def test_text_inside_a_spaced_list_is_prose_and_its_code_is_not(self) -> None:
        text = (
            "- one\n\n    - nested\n\n          code = 1\n\n"
            "1. step\n\n    more prose\n\nPlain.\n\n    code = 2\n"
        )
        self.assertEqual(
            self.blocks(text),
            [(1, "one"), (3, "nested"), (7, "step"), (9, "more prose"), (11, "Plain.")],
        )

    def test_table_cells_are_blocks_and_the_rule_row_is_skipped(self) -> None:
        text = "| Gate | Meaning |\n| --- | :-- |\n| Tests |  |\n"
        self.assertEqual(self.blocks(text), [(1, "Gate"), (1, "Meaning"), (3, "Tests")])

    def test_inline_code_links_and_urls_become_words(self) -> None:
        text = "Run `a b c` then [read this](http://x.test/a b) or ![](i.png) https://y.test/z."
        self.assertEqual(
            self.blocks(text), [(1, "Run code then read this or link link.")]
        )


class SentenceTests(unittest.TestCase):
    def test_sentences_carry_their_line_and_keep_abbreviations_whole(self) -> None:
        block = style_check.Block(10, 'One, e.g. this.\nTwo is "quoted." Three')
        self.assertEqual(
            list(style_check.sentences(block)),
            [(10, "One, e.g this."), (11, 'Two is "quoted."'), (11, "Three")],
        )

    def test_word_count_ignores_punctuation_tokens(self) -> None:
        self.assertEqual(style_check.word_count("Run it - now, v3.5 !"), 4)


class WordListTests(unittest.TestCase):
    def test_only_the_first_table_is_read(self) -> None:
        text = (
            "Intro.\n| Do not write | Write |\n| --- | --- |\n| `Utilize` | use |\n"
            "| alone |\n| | empty |\n\n| Keep | Other |\n| --- | --- |\n| check | test |\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "words.md"
            path.write_text(text, encoding="utf-8")
            self.assertEqual(style_check.load_word_list(path), {"utilize": "use"})

    def test_the_shipped_word_list_loads(self) -> None:
        words = style_check.load_word_list(style_check.WORD_LIST)
        self.assertEqual(words["in order to"], "to")
        self.assertNotIn("check", words)
        self.assertGreaterEqual(len(words), 30)


class CheckTextTests(unittest.TestCase):
    def test_clean_text_has_counts_and_no_findings(self) -> None:
        report = style_check.check_text("a.md", f"{SHORT} {SHORT}", WORDS)
        self.assertEqual(report.findings, [])
        self.assertEqual((report.sentences, report.words), (2, 6))
        self.assertIn("0 long of 2 sentences", report.summary())
        self.assertIn("3.0 words per sentence", report.summary())

    def test_an_empty_text_reports_zero_words_per_sentence(self) -> None:
        report = style_check.check_text("a.md", "", {})
        self.assertIn("0.0 words per sentence", report.summary())

    def test_a_sentence_at_the_limit_passes_and_one_over_fails(self) -> None:
        at_limit = " ".join(["word"] * 25) + "."
        self.assertEqual(style_check.check_text("a.md", at_limit, {}).findings, [])
        report = style_check.check_text("a.md", f"{SHORT}\n{LONG}", {})
        self.assertEqual(kinds(report), [style_check.LONG_SENTENCE])
        finding = report.findings[0]
        self.assertEqual(finding.line, 2)
        self.assertIn("26 words (limit 25)", finding.message)
        self.assertEqual(
            finding.describe(), f"a.md:2: long sentence: {finding.message}"
        )

    def test_a_paragraph_over_the_sentence_limit_fails(self) -> None:
        limits = style_check.Limits(max_words=25, max_sentences=2)
        report = style_check.check_text("a.md", "One. Two.\n\nA. B. C.", {}, limits)
        self.assertEqual(kinds(report), [style_check.LONG_PARAGRAPH])
        self.assertEqual(report.findings[0].line, 3)
        self.assertEqual(report.findings[0].message, "3 sentences (limit 2)")

    def test_listed_words_are_found_as_whole_words_on_their_line(self) -> None:
        text = "We Utilize it.\nDo it in order\nto win. A utilizer and re-utilize pass."
        report = style_check.check_text("a.md", text, WORDS)
        self.assertEqual(
            [(finding.line, finding.message) for finding in report.findings],
            [(1, '"Utilize" -> write "use"'), (2, '"in order to" -> write "to"')],
        )

    def test_listed_words_inside_code_are_ignored(self) -> None:
        report = style_check.check_text("a.md", "Call `utilize` now.", WORDS)
        self.assertEqual(report.findings, [])


class CommandTests(unittest.TestCase):
    def run_main(self, *arguments: str, stdin: str = "") -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            with mock.patch.object(sys, "stdin", io.StringIO(stdin)):
                code = style_check.main(list(arguments))
        return code, output.getvalue()

    def test_clean_stdin_exits_zero(self) -> None:
        code, output = self.run_main("-", stdin=SHORT)
        self.assertEqual((code, output), (0, "STYLE_ITEMS=0\n"))

    def test_findings_exit_one_and_are_listed(self) -> None:
        code, output = self.run_main("-", "--max-words", "2", stdin=SHORT)
        self.assertEqual(code, 1)
        self.assertIn("-:1: long sentence: 3 words (limit 2)", output)
        self.assertTrue(output.endswith("STYLE_ITEMS=1\n"))

    def test_summary_prints_one_line_per_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "note.md"
            path.write_text("We utilize it.\n", encoding="utf-8")
            code, output = self.run_main(str(path), "--summary")
        self.assertEqual(code, 1)
        self.assertIn("note.md: 0 long of 1 sentences", output)
        self.assertIn("1 listed words", output)

    def test_an_unreadable_file_is_an_error_and_not_a_finding(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            latin = Path(directory) / "latin.md"
            latin.write_bytes(b"caf\xe9\n")
            for path in (Path(directory) / "gone.md", latin):
                with self.subTest(path=path.name):
                    with contextlib.redirect_stderr(io.StringIO()) as errors:
                        with self.assertRaises(SystemExit) as stopped:
                            self.run_main(str(path))
                    self.assertEqual(stopped.exception.code, 2)
                    self.assertIn(f"cannot read {path}", errors.getvalue())

    def test_a_byte_order_mark_does_not_expose_front_matter(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "note.md"
            path.write_bytes(b"\xef\xbb\xbf---\ntext: utilize\n---\nHi.\n")
            self.assertEqual(self.run_main(str(path)), (0, "STYLE_ITEMS=0\n"))

    def test_the_script_runs_as_a_program(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "style_check.py"), "-"],
            input=SHORT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual((result.returncode, result.stdout), (0, "STYLE_ITEMS=0\n"))


if __name__ == "__main__":
    unittest.main()
