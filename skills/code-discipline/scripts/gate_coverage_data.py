"""The one shape every coverage report reader produces, and which source
lines could appear in it.

``gate_coverage_readers`` and the format modules beside it (such as
``gate_coverage_gcov``) parse report text into ``RawCoverage`` keyed by the
path the report wrote; the coverage gate only ever sees ``CoverageData``
keyed by repo-relative POSIX paths. A file that only declares types has no
line a test could run, so its absence from a report means nothing.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from collections.abc import Iterator, Sequence
from pathlib import Path

from gate_shortcuts_handlers import brace_noise, mask, python_tree


@dataclasses.dataclass
class FileCoverage:
    """Line hit counts and per-line branch outcomes (covered, total).

    ``outcomes`` names each branch outcome (line -> outcome id -> hits) for
    formats that identify outcomes, so merging the reports of two processes
    unions the outcomes they took. Formats that only give counts per line
    (Cobertura, JaCoCo) merge with ``max``: a lower bound when two runs took
    different sides of one condition.
    """

    lines: dict[int, int] = dataclasses.field(default_factory=dict)
    branches: dict[int, tuple[int, int]] = dataclasses.field(default_factory=dict)
    outcomes: dict[int, dict[str, int]] = dataclasses.field(default_factory=dict)

    def add_line(self, line: int, hits: int) -> None:
        self.lines[line] = max(self.lines.get(line, 0), hits)

    def add_branches(self, line: int, covered: int, total: int) -> None:
        """Record anonymous outcome counts; the best evidence per line wins."""
        old_covered, old_total = self.branches.get(line, (0, 0))
        self.branches[line] = (max(old_covered, covered), max(old_total, total))

    def add_outcome(self, line: int, outcome: str, hits: int) -> None:
        """Record one named outcome; the same outcome seen twice is one."""
        named = self.outcomes.setdefault(line, {})
        named[outcome] = max(named.get(outcome, 0), hits)
        taken = sum(1 for count in named.values() if count > 0)
        self.branches[line] = (taken, len(named))

    def merge(self, other: FileCoverage) -> None:
        """Combine two reports of one file, keeping the best evidence per line."""
        for line, hits in other.lines.items():
            self.add_line(line, hits)
        for line, (covered, total) in other.branches.items():
            if line not in other.outcomes:
                self.add_branches(line, covered, total)
        for line, named in other.outcomes.items():
            for outcome, hits in named.items():
                self.add_outcome(line, outcome, hits)


# Report path as written by the tool -> coverage of that file.
RawCoverage = dict[str, FileCoverage]
# Repo-relative POSIX path -> coverage of that file.
CoverageData = dict[str, FileCoverage]


class CoverageReportError(ValueError):
    """The report is missing or cannot be parsed."""


def file_coverage(raw: RawCoverage, path: str) -> FileCoverage:
    """The entry for ``path``, created empty on first use."""
    return raw.setdefault(path, FileCoverage())


# --- files without executable code -------------------------------------------

_BODY = r"\{[^{}=]*\}"
_ANNOTATION = r"@(?!interface\b)[\w.]+(?:\s*\((?:[^()]|\([^()]*\))*\))?"
_WORDS = r"(?:[\w-]+\s+)*"
# A line of a TypeScript type that goes on after an operator or before one.
_TYPE_LINES = r"(?:(?:(?<=[=|&,<(\[?:])[ \t]*\n|\n\s*(?=[|&?:>)\]}]))[^\n;]*)*"
_SCRIPT = (
    r"\{[^{}]*\}",
    rf"import\b(?!\s*\()[^;\n]*;?|{_WORDS}interface\s[^;=~]*?~"
    rf"|(?:export\s+)?(?:declare\s+)?type[ \t]+\w[^\n;]*{_TYPE_LINES};?"
    r"|export\s+(?:type\s+)?(?:\*(?:\s+as\s+\w+)?|~)(?:\s*from\b)?[ \t]*;?"
    r"|declare\s+(?:global|module|namespace)[^~\n]*~|(?:export\s+)?declare[ \t]+\w[^\n;]*;?|;",
)
# For each language: what to fold away first (written as "~"), then the
# declarations no coverage tool reports. A file is free of code only when these
# account for all of its text, so anything unknown counts as code.
_DECLARATIONS: dict[str, tuple[str, str]] = {
    **dict.fromkeys((".ts", ".tsx", ".mts", ".cts"), _SCRIPT),
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs"), _SCRIPT),
    ".java": (
        _ANNOTATION,
        rf"~|(?:package|import)\s[^;]*;|{_WORDS}@?interface\s[^{{}}=]*{_BODY}",
    ),
    ".kt": (
        _ANNOTATION,
        rf"~|(?:package|import)\s[^\n]*|{_WORDS}typealias\s[^\n]*"
        rf"|{_WORDS}interface\s[^{{}}=\n]*(?:{_BODY})?",
    ),
    ".cs": (
        r"\{\s*(?:(?:get|set|init)\s*;\s*)+\}|^[ \t]*\[[^\]]*\]",
        rf"~|using\s[^;=(]*;|namespace\s[^;{{}}]*[;{{]|\}}"
        rf"|{_WORDS}interface\s[^{{}}=]*{_BODY}|{_WORDS}enum\s[^{{}}]*\{{[^{{}}]*\}}",
    ),
    ".php": (
        r"<\?php\b|declare\s*\([^)]*\)\s*;",
        rf"~|(?:namespace|use)\s[^;{{}}=]*;|interface\s[^{{}}=]*{_BODY}",
    ),
    ".swift": (
        _ANNOTATION + r"|\{\s*(?:(?:get|set|async|throws)\s*)+\}",
        rf"~|import\s[^\n]*|{_WORDS}protocol\s[^{{}}=]*{_BODY}",
    ),
}
# Go and Rust tools report only what is inside a function, and a Rust macro may
# write functions.
_FUNCTION_BODIES = {
    ".go": re.compile(r"\bfunc\b[^{}]*\{"),
    ".rs": re.compile(r"\bfn\b[^;{]*\{|\w!\s*[\[({]"),
}


def holds_code(path: str, text: str) -> bool:
    """False only for a file that surely has nothing for a test to run."""
    suffix = Path(path).suffix.lower()
    if suffix == ".pyi":
        return False
    if suffix == ".py":
        tree = python_tree(text)
        return tree is None or not all(map(_is_docstring, tree.body))
    masked = mask(text, brace_noise(suffix))
    if suffix in _FUNCTION_BODIES:
        return _FUNCTION_BODIES[suffix].search(masked) is not None
    if suffix not in _DECLARATIONS:
        return True
    return bool(_undeclared(masked, *_DECLARATIONS[suffix]))


def _undeclared(text: str, folded: str, declared: str) -> str:
    """What is left of ``text`` once every declaration is taken out, working
    outwards from the innermost braces."""
    before = ""
    while text != before:
        before = text
        text = re.sub(folded, "~", text, flags=re.MULTILINE)
    while text != (shorter := re.sub(rf"^\s*(?:{declared})", "", text)):
        text = shorter
    return text.strip()


# --- Python statements -------------------------------------------------------


def _is_docstring(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)


def _statement_spans(tree: ast.Module) -> Iterator[tuple[int, int]]:
    for node in ast.walk(tree):
        if isinstance(node, (ast.stmt, ast.ExceptHandler)):
            yield node.lineno, node.end_lineno or node.lineno
        for decorator in getattr(node, "decorator_list", ()):
            yield decorator.lineno, decorator.end_lineno or decorator.lineno


def reported_python_lines(
    added: frozenset[int], lines: Sequence[str], coverage: FileCoverage
) -> frozenset[int]:
    """``added`` with every line inside a longer statement replaced by the
    line the report has for it: coverage.py names only a statement's first."""
    inner = {
        line
        for line in added - coverage.lines.keys()
        if line <= len(lines) and lines[line - 1].strip()[:1] not in ("", "#")
    }
    if not inner:
        return added
    tree = python_tree("\n".join(lines))
    if tree is None:
        return added.union(_reported_before(line, coverage) for line in inner)
    first: dict[int, int] = {}
    for start, end in sorted(_statement_spans(tree), key=lambda s: s[0] - s[1]):
        first.update(dict.fromkeys(range(start, end + 1), start))
    return added.union(first.get(line, line) for line in inner)


def _reported_before(line: int, coverage: FileCoverage) -> int:
    """The nearest reported line above ``line``, when its statement is unknown."""
    return max((known for known in coverage.lines if known < line), default=line)
