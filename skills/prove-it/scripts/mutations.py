"""Small, deliberate breaks of one source line: the cases break_it tries."""

from __future__ import annotations

import io
import re
import tokenize
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Callable, Iterator, Union

FAMILIES = {
    ".py": "py",
    ".rb": "rb",
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"), "js"),
    **dict.fromkeys(
        (".java", ".kt", ".go", ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".swift")
        + (".rs", ".php", ".scala", ".dart"),
        "c",
    ),
}
TEST_PATH = re.compile(
    r"(^|/)(tests?|spec|specs|__tests__|e2e)/|(^|/)test_[^/]*$|_test\.\w+$"
    r"|\.(test|spec)\.\w+$|Tests?\.(java|kt|cs|swift)$"
)
SKIPPED_START = re.compile(
    r"^\s*(#|//|/\*|\*|@|import\b|from\s+\S+\s+import\b|package\b|using\b|require\b)"
)
STRING = re.compile(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`")
COMMENT = {"py": re.compile(r"#.*$"), "rb": re.compile(r"#.*$")}
C_COMMENT = re.compile(r"//.*$")
ALL = ("py", "rb", "js", "c")
Change = Union[str, Callable[["re.Match[str]"], str]]


@dataclass(frozen=True)
class Rule:
    name: str
    pattern: re.Pattern[str]
    change: Change
    families: tuple[str, ...] = ALL


def rule(name: str, pattern: str, change: Change, *families: str) -> Rule:
    return Rule(name, re.compile(pattern), change, families or ALL)


def plus_one(match: re.Match[str]) -> str:
    return str(int(match.group(0)) + 1)


RULES = (
    rule("=== to !==", r"===", "!==", "js"),
    rule("!== to ===", r"!==", "===", "js"),
    rule("== to !=", r"(?<![=!<>])==(?!=)", "!="),
    rule("!= to ==", r"!=(?!=)", "=="),
    rule("<= to <", r" <= ", " < "),
    rule(">= to >", r" >= ", " > "),
    rule("< to <=", r" < ", " <= "),
    rule("> to >=", r" > ", " >= "),
    rule("and to or", r"\band\b", "or", "py", "rb"),
    rule("or to and", r"\bor\b", "and", "py", "rb"),
    rule("&& to ||", r"&&", "||", "js", "c", "rb"),
    rule("|| to &&", r"\|\|", "&&", "js", "c", "rb"),
    rule("True to False", r"\bTrue\b", "False", "py"),
    rule("False to True", r"\bFalse\b", "True", "py"),
    rule("true to false", r"\btrue\b", "false", "js", "c", "rb"),
    rule("false to true", r"\bfalse\b", "true", "js", "c", "rb"),
    rule("drop not", r"\bnot ", "", "py"),
    rule("drop !", r"!(?=[A-Za-z_(])", "", "js", "c"),
    rule("+ to -", r" \+ ", " - "),
    rule("- to +", r" - ", " + "),
    rule("number + 1", r"(?<![\w.])\d+(?![\w.])", plus_one),
    rule("return None", r"(?<=return )(?!None\b)\S.*$", "None", "py"),
    rule("return null", r"(?<=return )(?!null\b|undefined\b)[^;]+", "null", "js"),
    rule("return nil", r"(?<=return )(?!nil\b)\S.*$", "nil", "rb"),
)


@dataclass(frozen=True)
class Mutant:
    path: str
    line: int
    rule: str
    original: str
    mutated: str


def family(path: str) -> str:
    """The rule family for a production source file, or "" to leave it alone."""
    if TEST_PATH.search(path):
        return ""
    return FAMILIES.get(PurePosixPath(path).suffix.lower(), "")


def masked(line: str, kind: str) -> str:
    """The line with string contents and trailing comments blanked, same length."""

    def blank(match: re.Match[str]) -> str:
        return " " * len(match.group(0))

    text = STRING.sub(
        lambda m: m.group(0)[0] + "\0" * (len(m.group(0)) - 2) + m.group(0)[-1], line
    )
    return COMMENT.get(kind, C_COMMENT).sub(blank, text)


def python_text_lines(text: str) -> set[int]:
    """Lines that sit inside a multi-line Python string, such as a docstring."""
    inside: set[int] = set()
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.STRING and token.end[0] > token.start[0]:
                inside.update(range(token.start[0], token.end[0] + 1))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return inside
    return inside


def block_comment_lines(text: str) -> set[int]:
    """Lines inside /* ... */ comments of C-like files."""
    inside: set[int] = set()
    open_comment = False
    for number, line in enumerate(text.splitlines(), 1):
        if open_comment or "/*" in line:
            inside.add(number)
        if "/*" in line and "*/" not in line.split("/*", 1)[1]:
            open_comment = True
        elif "*/" in line:
            open_comment = False
    return inside


def quiet_lines(text: str, kind: str) -> set[int]:
    if kind == "py":
        return python_text_lines(text)
    return block_comment_lines(text) if kind in ("js", "c") else set()


def line_mutants(path: str, number: int, line: str, kind: str) -> Iterator[Mutant]:
    if not line.strip() or SKIPPED_START.match(line):
        return
    visible = masked(line, kind)
    for each in RULES:
        if kind not in each.families:
            continue
        found = each.pattern.search(visible)
        if found is None:
            continue
        start, end = found.span()
        change = each.change
        new = change if isinstance(change, str) else change(found)
        mutated = line[:start] + new + line[end:]
        if mutated != line:
            yield Mutant(path, number, each.name, line, mutated)


def file_mutants(path: str, text: str, lines: list[int], per_line: int) -> list[Mutant]:
    """Up to `per_line` mutants for each changed line of one file."""
    kind = family(path)
    if not kind:
        return []
    rows = text.splitlines()
    quiet = quiet_lines(text, kind)
    found: list[Mutant] = []
    for number in sorted(set(lines)):
        if number in quiet or not 0 < number <= len(rows):
            continue
        made = line_mutants(path, number, rows[number - 1], kind)
        found += [m for _, m in zip(range(per_line), made)]
    return found


def apply(text: str, mutant: Mutant) -> str:
    """The file text with the mutant's line put in place."""
    rows = text.splitlines(keepends=True)
    ending = rows[mutant.line - 1][len(mutant.original) :]
    rows[mutant.line - 1] = mutant.mutated + ending
    return "".join(rows)
