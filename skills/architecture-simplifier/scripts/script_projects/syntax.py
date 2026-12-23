"""Reads the imports that script text runs, without running it."""

from __future__ import annotations

import re
from collections.abc import Iterator

# A quote that never closes on its line is text, such as the one in "Don't".
STRING = r"""\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"""
COMMENT = r"//[^\n]*|/\*.*?\*/"
# A slash starts a pattern after an operator or ``return``, and divides elsewhere.
_PATTERN = (
    r"(?:(?<=[=(,:\[!&|?{};])|(?<=[=(,:\[!&|?{};]\s)|(?<=return\s))"
    r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/"
)
_NOISE = re.compile(
    rf"(?P<drop>{COMMENT}|{_PATTERN})|{STRING}|`(?:\\.|[^`\\])*`", re.DOTALL
)
_SCRIPT_SYNTAX = re.compile(
    rf"{STRING}"
    r"""|(?:(?<![\w$.])(?:import\b(?!\s*\.)|export\b)\s*"""
    r"""(?:(?P<clause>(?:(?!\b(?:import|export)\b)[^;'"()=])*?)(?<![\w$.])from\s*|\(\s*)?"""
    r"""|\brequire\s*\(\s*)['"](?P<path>[^'"\n]+)['"]""",
    re.DOTALL,
)
_TYPE_NAMES = re.compile(r"\{\s*(?:type\s+[^,{}]+,?\s*)+\}\s*")

# Skip literal segments but scan code inside template substitutions, including nested ones.
_TEMPLATE_PART = re.compile(r"\\.|\$\{|`", re.DOTALL)
_CODE_PART = re.compile(rf"{COMMENT}|{_PATTERN}|{STRING}|[`{{}}]", re.DOTALL)


def without_noise(text: str) -> str:
    """Script text without comments and patterns. Strings stay as they are."""
    return _NOISE.sub(lambda found: " " if found["drop"] else found[0], text)


def _only_types(clause: str) -> bool:
    """``import type X`` and ``import { type X }`` leave nothing at run time."""
    words = clause.split()
    named = words[:1] == ["type"] and words[1:2] not in (["from"], [","])
    return (named and len(words) > 1) or bool(_TYPE_NAMES.fullmatch(clause))


def _ends_expression(symbol: str, depths: list[int]) -> bool:
    if not depths or symbol not in ("{", "}"):
        return False
    depths[-1] += 1 if symbol == "{" else -1
    if depths[-1] >= 0:
        return False
    depths.pop()
    return True


def _template_code(text: str) -> str:
    if "`" not in text:
        return text
    depths: list[int] = []
    chunks = []
    start = offset = 0
    literal = False
    while token := (_TEMPLATE_PART if literal else _CODE_PART).search(text, offset):
        offset = token.end()
        symbol = token.group()
        if literal:
            if symbol.startswith("\\"):
                continue
            if symbol != "`":
                depths.append(0)
            start = offset
            literal = False
        elif symbol == "`" or _ends_expression(symbol, depths):
            chunks.append(text[start : token.start()])
            literal = True
    if literal:  # A backtick that never closes is not a template.
        return text
    return ";".join([*chunks, text[start:]])


def runtime_imports(text: str) -> Iterator[tuple[str, str]]:
    """Every name that the code loads, and whether ``import`` or ``require`` does
    it. An import of types alone loads nothing."""
    for match in _SCRIPT_SYNTAX.finditer(without_noise(_template_code(text))):
        if match["path"] is not None and not _only_types(match["clause"] or ""):
            kind = "require" if match[0].startswith("require") else "import"
            yield match["path"], kind
