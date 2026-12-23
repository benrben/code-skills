"""Find error handlers that swallow errors without a trace.

A silent handler hides a failure: the program carries on as if nothing went
wrong and no test or log shows why. Detection is static and per language
family: Python uses its own parser, Ruby and the brace languages use
regular expressions over the text with comments and strings blanked out.
"""

from __future__ import annotations

import ast
import dataclasses
import io
import re
import tokenize
import warnings
from collections.abc import Iterable, Sequence

PYTHON_EXTENSIONS = frozenset({".py", ".pyi"})
RUBY_EXTENSIONS = frozenset({".rb"})
GO_EXTENSIONS = frozenset({".go"})


@dataclasses.dataclass(frozen=True)
class SilentHandler:
    """A handler that swallows errors; lines are 1-based and inclusive."""

    kind: str
    start_line: int
    end_line: int


def silent_handlers(text: str, extension: str) -> list[SilentHandler]:
    """Silent handlers in one source file, chosen by its extension."""
    suffix = extension.lower()
    if suffix in PYTHON_EXTENSIONS:
        handlers = python_silent_handlers(text)
    elif suffix in RUBY_EXTENSIONS:
        handlers = ruby_silent_handlers(text)
    else:
        handlers = brace_silent_handlers(text, suffix)
    if suffix in GO_EXTENSIONS:
        handlers.extend(go_discarded_errors(text))
    if not handlers:
        return []
    comments = comments_by_line(text, suffix)
    undocumented = [
        handler for handler in handlers if not is_documented(handler, comments)
    ]
    return sorted(undocumented, key=lambda handler: handler.start_line)


# A comment of three or more words inside the handler gives the reason the
# error is ignored. That is the skill's rule: never swallow an error
# without a documented reason.
# A tool directive (``type: ignore[misc]``, ``pylint: disable=x``) is not a
# reason, so it is removed before the words are counted.
_COMMENT_STARTS = {"#": re.compile(r"#"), "/": re.compile(r"//|/\*|\*/")}
_REASON_WORDS = re.compile(r"^\s*\w+\W+\w+\W+\w+")
# Commented-out code, such as ``// console.log(e);``, explains nothing.
_ONLY_A_CALL = re.compile(
    r"\s*(?:(?:await|return|throw|raise|new)\s+)*[\w$.]*[\w$]\(.*\)\s*;?\s*"
)
_DIRECTIVE = re.compile(
    r"""^\s*(?:
        (?:type|pylint|pyright|mypy|ruff|isort|fmt|pragma|rubocop|nosec|noqa|nolint|lint)
            (?::\s*|=|\b)[^\s#]*
        | NOLINT\S*
        | eslint-\S+(?:\s+[\w@/-]+(?:\s*,\s*[\w@/-]+)*)?
        | @ts-\S+
        | (?:prettier|biome|deno-lint|jshint|jscs)\S*
        | (?:istanbul|c8|v8)\s+ignore(?:\s+[\w-]+)?
    )""",
    re.VERBOSE | re.IGNORECASE,
)


def has_reason(comment: str) -> bool:
    """Three or more words that are neither a directive nor a bare call."""
    for part in _COMMENT_STARTS[comment[0]].split(comment)[1:]:
        words = _DIRECTIVE.sub("", part, count=1)
        if _REASON_WORDS.search(words) and not _ONLY_A_CALL.fullmatch(words):
            return True
    return False


def comments_by_line(text: str, suffix: str) -> dict[int, list[str]]:
    """Line number to the comments on it. A comment mark inside a string, as in
    a URL, starts no comment."""
    found: dict[int, list[str]] = {}
    for number, comment in _comments(text, suffix):
        mark = "#" if comment.startswith("#") else "//"
        for offset, line in enumerate(comment.split("\n")):
            marked = line if offset == 0 else mark + line
            found.setdefault(number + offset, []).append(marked)
    return found


def _comments(text: str, suffix: str) -> Iterable[tuple[int, str]]:
    if suffix in PYTHON_EXTENSIONS:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        for token in tokens:
            if token.type == tokenize.COMMENT:
                yield token.start[0], token.string
        return
    for match in noise_of(suffix).finditer(text):
        if match.group().startswith(("#", "//", "/*")):
            yield line_at(text, match.start()), match.group()


def is_documented(handler: SilentHandler, comments: dict[int, list[str]]) -> bool:
    return any(
        has_reason(comment)
        for number in range(handler.start_line, handler.end_line + 1)
        for comment in comments.get(number, ())
    )


# --- Python ---------------------------------------------------------------


def python_tree(text: str) -> ast.Module | None:
    """The parsed module, or None when this interpreter cannot read it: a
    syntax error, syntax newer than this Python, or a generated expression too
    long for the parser."""
    try:
        with warnings.catch_warnings():
            # Invalid escape sequences warn on parse; they are not our concern.
            warnings.simplefilter("ignore")
            return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        # The callers name the file and block the gate, or read it another way.
        return None


def python_silent_handlers(text: str) -> list[SilentHandler]:
    """``except`` blocks whose body does nothing, and ``with suppress(...)``
    blocks. A file the parser cannot read yields nothing; the gate then blocks."""
    tree = python_tree(text)
    if tree is None:
        return []
    handlers: list[SilentHandler] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and all(
            _does_nothing(statement) for statement in node.body
        ):
            handlers.append(
                SilentHandler(_except_label(node), node.lineno, _end_line(node))
            )
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            handlers.extend(_suppressions(node))
    return handlers


def _does_nothing(statement: ast.stmt) -> bool:
    """``pass``, ``...``, any bare constant, ``continue``, ``break``, or a
    ``return`` without a value."""
    if isinstance(statement, (ast.Pass, ast.Continue, ast.Break)):
        return True
    if isinstance(statement, ast.Return):
        value = statement.value
        return value is None or (
            isinstance(value, ast.Constant) and value.value is None
        )
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


def _suppressions(node: ast.With | ast.AsyncWith) -> list[SilentHandler]:
    """``with suppress(...)`` is ``except ...: pass`` spelled differently.
    Only the ``with`` header counts as the handler, not the guarded body."""
    header_end = max(node.lineno, node.body[0].lineno - 1)
    return [
        SilentHandler(f"with {ast.unparse(item.context_expr)}", node.lineno, header_end)
        for item in node.items
        if _is_suppress_call(item.context_expr)
    ]


_BROAD_ERRORS = frozenset({"Exception", "BaseException"})


def _is_suppress_call(expression: ast.expr) -> bool:
    """``suppress()`` of a broad error. Naming one specific error, such as
    ``suppress(FileNotFoundError)`` around cleanup, is a visible decision."""
    if not isinstance(expression, ast.Call) or not _suppresses_broadly(expression):
        return False
    function = expression.func
    if isinstance(function, ast.Name):
        return function.id == "suppress"
    return (
        isinstance(function, ast.Attribute)
        and function.attr == "suppress"
        and isinstance(function.value, ast.Name)
        and function.value.id == "contextlib"
    )


def _suppresses_broadly(call: ast.Call) -> bool:
    if not call.args:
        return True
    return any(
        isinstance(argument, ast.Name)
        and argument.id in _BROAD_ERRORS
        or isinstance(argument, ast.Attribute)
        and argument.attr in _BROAD_ERRORS
        for argument in call.args
    )


def _except_label(node: ast.ExceptHandler) -> str:
    if node.type is None:
        return "except"
    return f"except {ast.unparse(node.type)}"


def _end_line(node: ast.ExceptHandler) -> int:
    return node.end_lineno if node.end_lineno is not None else node.lineno


# --- masking --------------------------------------------------------------

_SLASH_COMMENTS = r"//[^\n]*|/\*.*?\*/"
_HASH_COMMENTS = r"#[^\n]*"
_QUOTED = r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"
_RUST_QUOTED = r"\"(?:\\.|[^\"\\])*\"|'(?:\\[^\n']+|[^\\'\n])'"
_TEMPLATE = r"`(?:\\.|[^`\\])*`"

_BRACE_NOISE = re.compile("|".join((_SLASH_COMMENTS, _QUOTED, _TEMPLATE)), re.S)
_NOISE_BY_EXTENSION = {
    ".go": re.compile(rf"{_SLASH_COMMENTS}|{_QUOTED}|`[^`]*`", re.S),
    ".rs": re.compile(rf"{_SLASH_COMMENTS}|{_RUST_QUOTED}", re.S),
    ".php": re.compile(rf"{_SLASH_COMMENTS}|#(?!\[)[^\n]*|{_QUOTED}|{_TEMPLATE}", re.S),
}
_HASH_NOISE = re.compile("|".join((_HASH_COMMENTS, _QUOTED)))


def mask(text: str, noise: re.Pattern[str]) -> str:
    """Blank comments and string contents, keeping every newline and offset
    so positions in the masked text match the original."""
    return noise.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), text)


def _without_comments(text: str, noise: re.Pattern[str]) -> str:
    """Like ``mask``, but strings stay readable."""

    def blank(match: re.Match[str]) -> str:
        found = match.group()
        if not found.startswith(("//", "/*", "#")):
            return found
        return re.sub(r"[^\n]", " ", found)

    return noise.sub(blank, text)


def brace_noise(suffix: str) -> re.Pattern[str]:
    """Comments and strings of a brace language. A Go raw string has no
    escapes. In Rust a lone apostrophe starts a lifetime (``&'a str``),
    and in PHP ``#`` also starts a comment."""
    return _NOISE_BY_EXTENSION.get(suffix, _BRACE_NOISE)


def noise_of(suffix: str) -> re.Pattern[str]:
    """Comments and strings of a brace language or of Ruby."""
    return _HASH_NOISE if suffix in RUBY_EXTENSIONS else brace_noise(suffix)


def line_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


# --- brace languages -----------------------------------------------------

# ``catch`` blocks (Java, Kotlin, C#, PHP, Swift, JS/TS, Dart, C++) and Go
# error checks, including ``if err := f(); err != nil {`` and ``nil != err``.
# ``.catch(`` is a promise method and is handled separately.
_GO_ERROR = r"(?:\be|[\w.]*[eE]rr(?:or)?)"
_BRACE_HANDLER = re.compile(
    r"(?P<catch>(?<![.\w$])catch\b)[^{};]{0,300}\{"
    r"|(?P<check>\bif\s+(?:[^{};\n]*;\s*)?"
    rf"(?:{_GO_ERROR}\s*!=\s*nil|nil\s*!=\s*{_GO_ERROR})\s*\{{)"
)
# A statement that drops the error: a bare return, or ``void error;``.
_NOTHING = r"(?:return\s*(?:null|nil|undefined|\"\"|'')?|void\s+[\w$]+)"
_NOTHING_BODY = re.compile(rf"\s*(?:{_NOTHING}\s*)?;?\s*")
# The callback may be async and its parameter list may carry TypeScript types.
_PROMISE_CATCH = re.compile(
    r"\.catch\(\s*(?:async\s+)?(?:"
    r"(?:\([^)]*\)|[\w$]+)\s*=>\s*"
    rf"(?:\{{\s*(?:{_NOTHING}\s*;?\s*)?\}}|null|undefined)"
    rf"|function\s*[\w$]*\s*\([^)]*\)\s*\{{\s*(?:{_NOTHING}\s*;?\s*)?\}}"
    r")\s*\)"
)


def brace_silent_handlers(text: str, suffix: str) -> list[SilentHandler]:
    """Empty ``catch``/``if err != nil`` blocks, blocks that only return
    nothing, and promise ``.catch`` callbacks that drop the error."""
    masked = mask(text, brace_noise(suffix))
    named = _go_named_errors(masked) if suffix in GO_EXTENSIONS else []
    code = _without_comments(text, brace_noise(suffix))
    handlers = list(_empty_blocks(code, masked, named))
    for match in _PROMISE_CATCH.finditer(masked):
        if not _PROMISE_CATCH.match(code, match.start()):
            continue  # the callback returns a string, which is masked
        handlers.append(
            SilentHandler(
                ".catch()", line_at(text, match.start()), line_at(text, match.end())
            )
        )
    return handlers


_GO_FUNCTION = re.compile(r"\bfunc\b(?:[^{}]|\{\})*\{")
_GO_NAMED_ERROR = re.compile(r"(\w+)\s+error\s*\)\s*\{$")
# (start, end, the name of the function's error result or "")
GoFunction = tuple[int, int, str]


def _go_named_errors(masked: str) -> list[GoFunction]:
    functions: list[GoFunction] = []
    for match in _GO_FUNCTION.finditer(masked):
        named = _GO_NAMED_ERROR.search(match.group())
        end = matching_brace(masked, match.end() - 1)
        functions.append((match.start(), end, named.group(1) if named else ""))
    return functions


def _passes_named_error_on(
    match: re.Match[str], body: str, functions: Sequence[GoFunction]
) -> bool:
    """A bare Go ``return`` hands back the named error result that was tested."""
    enclosing = [name for start, end, name in functions if start < match.start() < end]
    if not enclosing or not enclosing[-1] or body.strip(" \t\n;") != "return":
        return False
    return re.search(rf"\b{enclosing[-1]}\b", match.group()) is not None


def _empty_blocks(
    text: str, masked: str, functions: Sequence[GoFunction]
) -> Iterable[SilentHandler]:
    for match in _BRACE_HANDLER.finditer(masked):
        close = matching_brace(masked, match.end() - 1)
        if close < 0:
            continue
        body = text[match.end() : close]
        if not _NOTHING_BODY.fullmatch(body):
            continue
        if _passes_named_error_on(match, body, functions):
            continue
        kind = "catch" if match.group("catch") else "error check"
        yield SilentHandler(kind, line_at(text, match.start()), line_at(text, close))


def matching_brace(text: str, open_index: int) -> int:
    """Index of the brace closing the one at ``open_index``, or -1."""
    depth = 0
    for index in range(open_index, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


_DISCARDED_ERROR = re.compile(r"^[ \t]*_\s*=\s*err\b", re.M)


def go_discarded_errors(text: str) -> list[SilentHandler]:
    """Go ``_ = err``: the error is assigned away on purpose."""
    masked = mask(text, _BRACE_NOISE)
    return [
        SilentHandler("_ = err", line, line)
        for line in (
            line_at(text, match.start()) for match in _DISCARDED_ERROR.finditer(masked)
        )
    ]


# --- Ruby -----------------------------------------------------------------

_RESCUE = re.compile(r"(?:^|;)\s*rescue\b[^;\n]*")
_RESCUE_THEN_NOTHING = re.compile(r";\s*(?:end|nil)\b")
_RESCUE_MODIFIER = re.compile(r"[^\s;]\s+rescue\s+nil\b")
_NOTHING_LINE = frozenset({"end", "nil"})


def ruby_silent_handlers(text: str) -> list[SilentHandler]:
    """``rescue`` clauses followed directly by ``end`` or ``nil`` (on the
    same line after ``;`` or on the next code line), and ``x rescue nil``."""
    lines = mask(text, _HASH_NOISE).split("\n")
    handlers: list[SilentHandler] = []
    for index, line in enumerate(lines):
        if _RESCUE_MODIFIER.search(line):
            handlers.append(SilentHandler("rescue nil", index + 1, index + 1))
        for match in _RESCUE.finditer(line):
            end = _rescue_end(lines, index, line[match.end() :])
            if end is not None:
                handlers.append(SilentHandler("rescue", index + 1, end))
    return handlers


def _rescue_end(lines: list[str], index: int, tail: str) -> int | None:
    """The last line of a silent rescue starting on ``lines[index]``."""
    if _RESCUE_THEN_NOTHING.match(tail):
        return index + 1
    if tail.strip():
        return None
    following = _next_code_line(lines, index + 1)
    if following is None or lines[following].strip() not in _NOTHING_LINE:
        return None
    return following + 1


def _next_code_line(lines: list[str], start: int) -> int | None:
    for index in range(start, len(lines)):
        if lines[index].strip():
            return index
    return None
