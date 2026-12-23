"""Which reported line answers for a changed line.

Many reports name only the first line of a statement that spans several, so a
change further down would escape. The statement's lines come from the report
(Istanbul), from Python's own parser, or from the brackets around the line. A
report that lists every line of a function also lists its comments, which no
test can run.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from gate_comments import LINE_MARKERS, SLASH
from gate_coverage_data import FileCoverage
from gate_shortcuts_handlers import RUBY_EXTENSIONS, mask, noise_of, python_tree

Span = tuple[int, int]

_TYPED = frozenset({".ts", ".tsx", ".mts", ".cts"})
# V8 reports every line of a script; Go reports every line of a block.
_LISTS_EVERY_LINE = _TYPED | {".js", ".jsx", ".mjs", ".cjs", ".go"}
_C_FAMILY = frozenset({".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".m", ".mm"})

_INLINE_COMMENT = re.compile(r"/\*.*?\*/|//.*")
_PUNCTUATION = re.compile(r"[\s{}()\[\];,]*")
# What is left of these lines belongs to the statements inside the block.
_STRUCTURE = re.compile(
    r"[\s{}()\[\];,]*(?:else\b.*|(?:try|do|finally)\s*\{|catch\b[^{]*\{"
    r"|(?:case\b.*|default)\s*:\s*\{?)?"
)
_RUBY_IDLE = re.compile(
    r"\s*(?:#.*|(?:[\s{}()\[\];,]|end\b|else\b|begin\b|ensure\b|rescue\b.*)*)"
)
_PRIMITIVE = r"(?:string|number|boolean|bigint|symbol|unknown|any|never|void|object)"
_TYPE_LINE = re.compile(
    r"(?:export\s+|declare\s+)*(?:interface|type)\s+[\w$]+\b.*"
    r"|import\s+type\b.*"
    r"|(?:readonly\s+)?(?:[\w$]+|\[[^\]]*\]|'[^']*'|\"[^\"]*\")"
    rf"(?:\?:\s.*|:\s[^,(){{}}=]*;|:\s*{_PRIMITIVE}\b[\w\[\]| ]*[;,]?)"
    r"|[\s})\]]*\b(?:as|satisfies)\s+[\w$.<>\[\]|& ]+[;,)]*"
)


def answering_lines(
    path: str, added: frozenset[int], lines: Sequence[str], coverage: FileCoverage
) -> frozenset[int]:
    """``added`` with every line inside a longer statement replaced by the
    line the report has for that statement."""
    suffix = Path(path).suffix.lower()
    missing = {line for line in added - coverage.lines.keys() if line <= len(lines)}
    if suffix == ".py":
        return added | _python_answers(missing, lines, coverage)
    inner = {line for line in missing if not _is_idle(lines[line - 1], suffix)}
    inner -= quiet_lines(path, lines)
    if not inner:
        return added
    if coverage.spans:
        first = _first_lines(coverage.spans)
        return added.union(first[line] for line in inner & first.keys())
    openings = _opening_lines(suffix, "\n".join(lines))
    return added.union(
        *(_reported(openings.get(line, ()), coverage)[:1] for line in inner)
    )


def _is_idle(text: str, suffix: str) -> bool:
    """A line without a value of its own: brackets, ``else {``, or a type."""
    if suffix in RUBY_EXTENSIONS:
        return _RUBY_IDLE.fullmatch(text) is not None
    code = _INLINE_COMMENT.sub("", text).strip()
    typed = suffix in _TYPED and _TYPE_LINE.fullmatch(code)
    return bool(typed or _STRUCTURE.fullmatch(code))


def quiet_lines(path: str, lines: Sequence[str]) -> frozenset[int]:
    """The blank lines and full-line comments of a language with ``//``. A
    comment that never ends is text in a string, so it hides nothing."""
    if LINE_MARKERS.get(Path(path).suffix.lower()) != SLASH:
        return frozenset()
    quiet: set[int] = set()
    open_comment: set[int] = set()
    for number, line in enumerate(lines, start=1):
        text = line.strip()
        if open_comment or text.startswith("/*"):
            open_comment.add(number)
            _, closing, text = text.partition("*/")
            if not closing:
                continue
            quiet |= open_comment - {number}
            open_comment.clear()
        if not text.strip() or text.lstrip().startswith("//"):
            quiet.add(number)
    return frozenset(quiet)


def unrunnable_lines(
    path: str, lines: Sequence[str], coverage: FileCoverage
) -> frozenset[int]:
    """Lines that a report may list although no test can run them. Brackets
    and types count as such only when the report lists lines, not statements."""
    quiet = quiet_lines(path, lines)
    suffix = Path(path).suffix.lower()
    listed = coverage.lines.keys()
    every_line = quiet & listed or listed >= set(range(1, len(lines) + 1))
    if suffix not in _LISTS_EVERY_LINE or not every_line:
        return quiet
    return quiet.union(
        number
        for number, line in enumerate(lines, start=1)
        if _PUNCTUATION.fullmatch(_INLINE_COMMENT.sub("", line))
        or (suffix in _TYPED and _TYPE_LINE.fullmatch(line.strip()))
    )


def _first_lines(spans: Iterable[Span]) -> dict[int, int]:
    """Every line inside a statement -> the innermost statement's first line."""
    first: dict[int, int] = {}
    for start, end in sorted(spans, key=lambda span: (span[0], -span[1])):
        first.update(dict.fromkeys(range(start, end + 1), start))
    return first


def _reported(candidates: Iterable[int], coverage: FileCoverage) -> list[int]:
    return [line for line in candidates if line in coverage.lines]


# --- Python ------------------------------------------------------------------


def _python_spans(tree: ast.Module) -> Iterator[Span]:
    for node in ast.walk(tree):
        if isinstance(node, (ast.stmt, ast.ExceptHandler)):
            yield node.lineno, node.end_lineno or node.lineno
        for decorator in getattr(node, "decorator_list", ()):
            yield decorator.lineno, decorator.end_lineno or decorator.lineno


def _python_answers(
    missing: Iterable[int], lines: Sequence[str], coverage: FileCoverage
) -> frozenset[int]:
    """coverage.py names only a statement's first line. When this interpreter
    cannot parse the file, the nearest reported line above answers."""
    inner = {line for line in missing if lines[line - 1].strip()[:1] not in ("", "#")}
    if not inner:
        return frozenset()
    tree = python_tree("\n".join(lines))
    if tree is None:
        return frozenset(
            max((known for known in coverage.lines if known < line), default=line)
            for line in inner
        )
    first = _first_lines(_python_spans(tree))
    return frozenset(first.get(line, line) for line in inner)


# --- brackets ----------------------------------------------------------------

_BRACKET = re.compile(r"[()\[\]{}\n]")
_OPENS = {")": "(", "]": "[", "}": "{"}
# ``int total(`` ... ``) {`` lists parameters; ``if (`` ... ``) {`` runs code.
_CONTROL = re.compile(r"\b(?:if|for|while|switch|catch)\s*$")
_FUNCTION_BODY = re.compile(r"[^;{}(),?]*\{")


@dataclasses.dataclass
class _Open:
    kind: str
    line: int
    offset: int
    inside: list[int] = dataclasses.field(default_factory=list)


def _opening_lines(suffix: str, text: str) -> dict[int, list[int]]:
    """Each line inside ``(`` or ``[`` brackets -> the lines those brackets
    open on, innermost first. A bracket that nothing closes tells nothing.
    Ruby may report the first element instead of the line with the bracket."""
    ruby = suffix in RUBY_EXTENSIONS
    if not ruby and LINE_MARKERS.get(suffix) != SLASH:
        return {}
    code = mask(text, noise_of(suffix))
    found: dict[int, list[int]] = {}
    for bracket, end in _closed_brackets(code):
        if not _is_signature(suffix, code, bracket, end):
            for line in bracket.inside:
                answers = [bracket.line, *(bracket.inside if ruby else ())]
                found.setdefault(line, []).extend(answers)
    return found


def _closed_brackets(code: str) -> Iterator[tuple[_Open, int]]:
    """Every bracket with the offset after its closing one, inner ones first."""
    stack: list[_Open] = []
    number = 1
    for match in _BRACKET.finditer(code):
        mark = match.group()
        if mark == "\n":
            number += 1
            _enter_line(stack, number)
        elif mark not in _OPENS:
            stack.append(_Open(mark, number, match.start()))
        elif closed := _close(stack, _OPENS[mark]):
            yield closed, match.end()


def _enter_line(stack: Sequence[_Open], number: int) -> None:
    """A ``{`` starts new statements, so nothing outside it holds the line."""
    for bracket in reversed(stack):
        if bracket.kind == "{":
            return
        bracket.inside.append(number)


def _close(stack: list[_Open], kind: str) -> _Open | None:
    """Take the bracket that closes, and the unclosed ones inside it, off the
    stack. A round or square bracket never closes one outside its braces."""
    for index in range(len(stack) - 1, -1, -1):
        if stack[index].kind == kind:
            closed = stack[index]
            del stack[index:]
            return closed
        if stack[index].kind == "{":
            return None
    return None


def _is_signature(suffix: str, code: str, bracket: _Open, end: int) -> bool:
    """gcov lists a C function's first line, but its parameters run nothing."""
    return (
        suffix in _C_FAMILY
        and bracket.kind == "("
        and _FUNCTION_BODY.match(code, end) is not None
        and _CONTROL.search(code, 0, bracket.offset) is None
    )
