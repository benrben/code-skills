#!/usr/bin/env python3
"""Style check for plain technical English in Markdown or plain text.

It counts three things a writer can measure: sentences over the word limit,
paragraphs over the sentence limit, and words that have a simpler replacement
in the word list. It is a style check only. It cannot prove that a text
follows ASD-STE100, which also has a dictionary and rules about meaning.

The checker protects front matter, code and verbatim quotations.
"""

from __future__ import annotations

import argparse
import dataclasses
import re
import sys
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path

DEFAULT_MAX_WORDS = 25
DEFAULT_MAX_SENTENCES = 6
DEFAULT_INSTRUCTION_WORDS = 20
WORD_LIST = Path(__file__).resolve().parent.parent / "references" / "words.md"
STDIN = "-"

LONG_SENTENCE = "long sentence"
LONG_PARAGRAPH = "long paragraph"
LISTED_WORD = "word"

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_HEADING = re.compile(r"^\s*#{1,6}\s+")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_QUOTE = re.compile(r"^\s*>\s?")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}[\s:|-]*$")
_INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)[^\n]*?(?<!`)\1(?!`)")
_LINK = re.compile(r"!?\[([^\]\n]*)\]\([^)\n]*\)")
_URL = re.compile(r"https?://\S*[^\s.!?]")
_SENTENCE = re.compile(r"\S.*?(?:[.!?][\"'”’)\]]*(?=\s|$)|$)", re.DOTALL)
_ABBREVIATIONS = (("e.g.", "e.g "), ("i.e.", "i.e "), ("vs.", "vs "))
CODE_WORD = "code"
_QUOTED = re.compile(
    r'"[^"]+"|“[^”]+”|(?<!\w)‘(?:[^’]|’(?=\w))+’(?!\w)|'
    r"(?<!\w)'(?:[^']|'(?=\w))+'(?!\w)"
)
_COMMAND = re.compile(
    r"^(?:please\s+)?(?:add|apply|build|call|change|check|choose|click|close|copy|"
    r"create|delete|do|edit|enter|follow|install|keep|make|move|open|paste|press|"
    r"read|remove|replace|restart|return|run|save|select|set|start|stop|test|turn|"
    r"update|use|verify|write)\b",
    re.IGNORECASE,
)


@dataclasses.dataclass(frozen=True)
class Finding:
    """One style problem and the line where it starts."""

    path: str
    line: int
    kind: str
    message: str

    def describe(self) -> str:
        return f"{self.path}:{self.line}: {self.kind}: {self.message}"


@dataclasses.dataclass(frozen=True)
class Block:
    """One paragraph, heading, list item, or table cell, with its first line."""

    line: int
    text: str


@dataclasses.dataclass(frozen=True)
class Limits:
    max_words: int = DEFAULT_MAX_WORDS
    max_sentences: int = DEFAULT_MAX_SENTENCES
    instruction_words: int = DEFAULT_INSTRUCTION_WORDS

    def for_sentence(self, sentence: str) -> int:
        if _COMMAND.match(sentence.lstrip("*_")):
            return min(self.instruction_words, self.max_words)
        return self.max_words


@dataclasses.dataclass
class FileReport:
    """Counts and findings for one file."""

    path: str
    sentences: int = 0
    words: int = 0
    findings: list[Finding] = dataclasses.field(default_factory=list)

    def count(self, kind: str) -> int:
        return sum(1 for finding in self.findings if finding.kind == kind)

    def summary(self) -> str:
        mean = self.words / self.sentences if self.sentences else 0.0
        return (
            f"{self.path}: {self.count(LONG_SENTENCE)} long of "
            f"{self.sentences} sentences, {self.count(LONG_PARAGRAPH)} long "
            f"paragraphs, {self.count(LISTED_WORD)} listed words, "
            f"{mean:.1f} words per sentence"
        )


def clean_inline(text: str) -> str:
    """Replace inline code and links with what a reader sees as words."""
    text = _INLINE_CODE.sub(CODE_WORD, text)
    text = _LINK.sub(lambda match: match.group(1) or "link", text)
    return _URL.sub("link", text)


class _BlockReader:
    """Collects prose blocks from lines; code and front matter are skipped."""

    def __init__(self, has_front_matter: bool) -> None:
        self.blocks: list[Block] = []
        self._lines: list[str] = []
        self._start = 0
        self._fence = ""
        self._front_matter = has_front_matter
        self._content = 0  # Where the text of the open list item starts.

    def feed(self, number: int, line: str) -> None:
        if self._skipped(number, line):
            return
        if not self._lines and self._is_code(line):
            return
        if not line.strip():
            self.flush()
        elif line.lstrip().startswith("|"):
            self._table_row(number, line)
        elif _HEADING.match(line):
            self._single(number, _HEADING.sub("", line))
        elif item := _LIST_ITEM.match(line):
            self._content = len(item.group().expandtabs(4))
            self._open(number, _LIST_ITEM.sub("", line))
        else:
            self._continue(number, _QUOTE.sub("", line))

    def _is_code(self, line: str) -> bool:
        """Indented code starts four columns past the text of its list item."""
        if not line.strip():
            return False
        expanded = line.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip())
        if indent >= self._content + 4:
            return True
        self._content = min(self._content, indent)
        return False

    def _skipped(self, number: int, line: str) -> bool:
        """True for front matter and fenced code, including their markers."""
        if self._front_matter:
            self._front_matter = number == 1 or line.strip() != "---"
            return True
        fence = _FENCE.match(line)
        if fence is None:
            return bool(self._fence)
        if not self._fence and fence[1].startswith("`") and "`" in fence[2]:
            return False
        self.flush()
        if not self._fence:
            self._fence = fence.group(1)
        elif fence.group(1).startswith(self._fence) and not fence.group(2).strip():
            self._fence = ""
        return True

    def _table_row(self, number: int, line: str) -> None:
        self.flush()
        if _TABLE_RULE.match(line):
            return
        row = _INLINE_CODE.sub(CODE_WORD, line.strip().strip("|"))
        for cell in re.split(r"(?<!\\)\|", row):
            if cell.strip():
                self.blocks.append(Block(number, clean_inline(cell.strip())))

    def _single(self, number: int, text: str) -> None:
        self._open(number, text)
        self.flush()

    def _open(self, number: int, text: str) -> None:
        self.flush()
        self._continue(number, text)

    def _continue(self, number: int, text: str) -> None:
        if not self._lines:
            self._start = number
        self._lines.append(text.strip())

    def flush(self) -> None:
        if self._lines:
            text = clean_inline("\n".join(self._lines))
            self.blocks.append(Block(self._start, text))
        self._lines = []


def prose_blocks(text: str) -> list[Block]:
    """The paragraphs, headings, list items, and table cells of ``text``."""
    lines = text.split("\n")
    front = lines[0].strip() == "---" and any(
        line.strip() == "---" for line in lines[1:]
    )
    reader = _BlockReader(front)
    for number, line in enumerate(lines, start=1):
        reader.feed(number, line)
    reader.flush()
    return reader.blocks


def sentences(block: Block) -> Iterator[tuple[int, str]]:
    """Each sentence of the block with the line where it starts."""
    text = block.text
    for abbreviation, replacement in _ABBREVIATIONS:
        text = text.replace(abbreviation, replacement)
    for match in _SENTENCE.finditer(text):
        line = block.line + text.count("\n", 0, match.start())
        yield line, " ".join(match.group().split())


def word_count(sentence: str) -> int:
    """Words are tokens between spaces that hold a letter or a digit."""
    return sum(1 for token in sentence.split() if any(char.isalnum() for char in token))


def first_table_rows(text: str) -> list[list[str]]:
    """The cells of each row of the first Markdown table, header included."""
    rows: list[list[str]] = []
    for line in text.split("\n"):
        if line.lstrip().startswith("|"):
            if not _TABLE_RULE.match(line):
                rows.append(
                    [cell.strip() for cell in line.strip().strip("|").split("|")]
                )
        elif rows:
            break
    return rows


def load_word_list(path: Path) -> dict[str, str]:
    """The ``| avoid | use |`` rows of the first table in ``path``, without
    its header. Backticks around a word are dropped."""
    words: dict[str, str] = {}
    for row in first_table_rows(path.read_text(encoding="utf-8"))[1:]:
        cells = [cell.strip("`").strip() for cell in row]
        if len(cells) == 2 and all(cells):
            words[cells[0].lower()] = cells[1]
    return words


def _word_pattern(words: Iterable[str]) -> re.Pattern[str] | None:
    longest_first = sorted(words, key=len, reverse=True)
    if not longest_first:
        return None
    choices = "|".join(
        r"\s+".join(re.escape(part) for part in word.split()) for word in longest_first
    )
    return re.compile(rf"(?<![\w-])(?:{choices})(?![\w-])", re.IGNORECASE)


def _sentence_findings(
    path: str, block: Block, limits: Limits, report: FileReport
) -> None:
    count = 0
    for line, sentence in sentences(block):
        count += 1
        words = word_count(sentence)
        report.sentences += 1
        report.words += words
        limit = limits.for_sentence(sentence)
        if words > limit:
            start = " ".join(sentence.split()[:8])
            message = f'{words} words (limit {limit}): "{start} ..."'
            report.findings.append(Finding(path, line, LONG_SENTENCE, message))
    if count > limits.max_sentences:
        message = f"{count} sentences (limit {limits.max_sentences})"
        report.findings.append(Finding(path, block.line, LONG_PARAGRAPH, message))


def _word_findings(
    path: str,
    block: Block,
    words: Mapping[str, str],
    pattern: re.Pattern[str] | None,
    report: FileReport,
) -> None:
    if pattern is None:
        return
    for match in pattern.finditer(block.text):
        line = block.line + block.text.count("\n", 0, match.start())
        found = " ".join(match.group().split())
        message = f'"{found}" -> write "{words[found.lower()]}"'
        report.findings.append(Finding(path, line, LISTED_WORD, message))


def _quote_placeholder(match: re.Match[str]) -> str:
    quoted = match.group()
    end = quoted[-2] if quoted[-2] in ".!?" else ""
    return "quote" + end + "\n" * quoted.count("\n")


def without_quotes(text: str) -> str:
    """Mask quoted paragraphs, including lazy continuations, retaining line numbers."""
    lines = text.split("\n")
    lazy = False
    for idx, line in enumerate(lines):
        if _QUOTE.match(line):
            content = _QUOTE.sub("", line)
            lazy = bool(content.strip()) and not starts_block(content)
        elif not lazy or not line.strip() or starts_block(line):
            lazy = False
            continue
        lines[idx] = ""
    return "\n".join(lines)


def starts_block(line: str) -> bool:
    return bool(
        _FENCE.match(line)
        or _HEADING.match(line)
        or _LIST_ITEM.match(line)
        or line.lstrip().startswith("|")
        or re.fullmatch(r" {0,3}(?:-{3,}|_{3,}|\*{3,})[ \t]*", line)
    )


def check_text(
    path: str, text: str, words: Mapping[str, str], limits: Limits | None = None
) -> FileReport:
    """Every finding in ``text``, ordered by line."""
    limits = limits or Limits()
    report = FileReport(path)
    pattern = _word_pattern(words)
    prose = without_quotes(text)
    for raw in prose_blocks(prose):
        block = Block(raw.line, _QUOTED.sub(_quote_placeholder, raw.text))
        _sentence_findings(path, block, limits, report)
        _word_findings(path, block, words, pattern, report)
    report.findings.sort(key=lambda finding: finding.line)
    return report


def read_input(name: str) -> str:
    if name == STDIN:
        return sys.stdin.read()
    return Path(name).read_text(encoding="utf-8-sig")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Flag long sentences, long paragraphs, and listed words."
    )
    parser.add_argument("files", nargs="+", help="files to check; - reads stdin")
    parser.add_argument("--max-words", type=int, default=DEFAULT_MAX_WORDS)
    parser.add_argument(
        "--instruction-words", type=int, default=DEFAULT_INSTRUCTION_WORDS
    )
    parser.add_argument("--max-sentences", type=int, default=DEFAULT_MAX_SENTENCES)
    parser.add_argument("--words", type=Path, default=WORD_LIST, help="word list")
    parser.add_argument(
        "--summary", action="store_true", help="print one line of counts per file"
    )
    return parser


def main(arguments: Sequence[str] | None = None) -> int:
    """Print the findings; return 1 when there are any, otherwise 0."""
    parser = build_parser()
    options = parser.parse_args(arguments)
    limits = Limits(options.max_words, options.max_sentences, options.instruction_words)
    words = load_word_list(options.words)
    total = 0
    for name in options.files:
        try:
            text = read_input(name)
        except (OSError, UnicodeDecodeError) as error:
            parser.error(f"cannot read {name}: {error}")
        report = check_text(name, text, words, limits)
        total += len(report.findings)
        for line in _report_lines(report, options.summary):
            print(line)
    print(f"STYLE_ITEMS={total}")
    return 1 if total else 0


def _report_lines(report: FileReport, summary: bool) -> list[str]:
    if summary:
        return [report.summary()]
    return [finding.describe() for finding in report.findings]


if __name__ == "__main__":
    raise SystemExit(main())
