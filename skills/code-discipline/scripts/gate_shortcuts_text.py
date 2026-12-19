"""Where a marker sits in a file: documentation and string literals only
describe markers, so the "No shortcuts" gate ignores matches there."""

from __future__ import annotations

import io
import tokenize
from collections.abc import Sequence

# Documentation describes markers; it cannot switch a check off.
PROSE_EXTENSIONS = frozenset({".md", ".markdown", ".rst", ".txt", ".adoc"})


StringSpan = tuple[tuple[int, int], tuple[int, int]]


def python_string_spans(text: str) -> list[StringSpan]:
    """(start, end) row/column spans of every Python string token, including
    multi-line triple-quoted strings. Unreadable source yields no spans."""
    spans: list[StringSpan] = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.STRING or token.type in _FSTRING_TOKENS:
                spans.append((token.start, token.end))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        # A file the tokenizer cannot finish keeps the spans found so far.
        return spans
    return spans


_FSTRING_TOKENS = frozenset(
    getattr(tokenize, name)
    for name in ("FSTRING_MIDDLE", "FSTRING_START", "FSTRING_END")
    if hasattr(tokenize, name)
)


QUOTES = "\"'`"


def inside_quotes(line: str, column: int) -> bool:
    """True when ``column`` sits inside a string that opens and closes on this
    one line. A quote that never closes, or an apostrophe inside a word
    (``it's``, ``1'000``), opens nothing: otherwise prose in a comment or a Rust
    lifetime before a marker would hide it."""
    quote = ""
    escaped = False
    for index, character in enumerate(line[:column]):
        if escaped:
            escaped = False
        elif character == "\\":
            escaped = True
        elif quote:
            quote = "" if character == quote else quote
        elif _opens_string(line, index):
            quote = character
    return bool(quote)


def _opens_string(line: str, index: int) -> bool:
    character = line[index]
    if character not in QUOTES:
        return False
    if character == "'" and index and line[index - 1].isalnum():
        return False
    return _closes_later(line, index)


def _closes_later(line: str, index: int) -> bool:
    """Whether the quote at ``index`` has an unescaped partner later on the line."""
    escaped = False
    for character in line[index + 1 :]:
        if escaped:
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == line[index]:
            return True
    return False


def in_string(spans: Sequence[StringSpan], row: int, column: int) -> bool:
    return any(start <= (row, column) < end for start, end in spans)
