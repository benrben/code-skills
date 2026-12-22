"""The "Comments" gate: reasons live in the project brain, not in comment blocks.

It reports two kinds of finding on the lines a change added (every line in
repository scope):

* a comment block: more consecutive full-line comments than the limit;
* a pointer comment whose path does not exist: ``@brain:`` under ``.brain/``,
  ``Why:`` and ``Example:`` under the repository root. The project-brain check
  owns anchors and statuses.

Text that a tool or the language reads is not judged: a shebang, a directive,
a doc comment, and the header block at the top of a file. In Go and Ruby a
block directly above a declaration is its documentation.

The gate matches text. Outside Python it cannot tell a comment marker inside
a multi-line string from a real comment.
"""

from __future__ import annotations

import io
import re
import tokenize
from collections.abc import Iterable, Sequence
from pathlib import Path

import source_files
from diff_scope import ChangeSet
from gate_types import (
    GateItem,
    GateOutcome,
    block_on_unreadable,
    outcome_for_items,
    plural,
)

KEY = "comments"
TITLE = "Comments"
DEFAULT_MAX_BLOCK_LINES = 1

BLOCK_METRIC = "comment block of"
POINTER_METRIC = "pointer to"
BLOCK_ADVICE = "move the reason to the project brain"
POINTER_LIMIT = (
    "a path that exists from the repository root, or from .brain/ for @brain:"
)

SLASH = "//"
_HASH_FILES = (".py", ".pyi", ".rb", ".pl", ".r", ".ex", ".exs", ".gd")
_SLASH_FILES = (
    ".js .jsx .mjs .cjs .ts .tsx .mts .cts .java .kt .kts .go .rs .php .cs .c .h .cc .cpp "
    ".cxx .hpp .hh .hxx .swift .scala .dart .groovy .sol .zig .m .mm .vue .svelte"
).split()
LINE_MARKERS: dict[str, str] = {
    **dict.fromkeys(_HASH_FILES, "#"),
    **dict.fromkeys(_SLASH_FILES, SLASH),
    ".lua": "--",
    ".erl": "%",
    ".f90": "!",
}

_DOC = re.compile(r"^(?:///|//!|/\*\*|/\*!|---|#'|##|#:|!>|!!|%+\s*@)")
_DIRECTIVE_WORDS = (
    r"type:",
    r"noqa\b",
    r"pylint:",
    r"mypy:",
    r"ruff:",
    r"pyright:",
    r"pragma\b",
    r"fmt:",
    r"isort:",
    r"flake8:",
    r"-\*-",
    r"coding[:=]",
    r"frozen_string_literal:",
    r"rubocop:",
    r"shellcheck\b",
    r"eslint\b",
    r"eslint-",
    r"prettier-",
    r"@ts-",
    r"istanbul\b",
    r"c8\b",
    r"go:",
    r"\+build\b",
    r"nolint\b",
    r"NOLINT",
    r"swiftlint:",
    r"region\b",
    r"endregion\b",
    r"SPDX-License-Identifier:",
    r"vim:",
    r"<reference\b",
    r"sourceMappingURL=",
    r"clang-format\b",
    r"cspell:",
    r"@flow\b",
    r"@jsx\b",
)
_DIRECTIVE = re.compile(r"^[#/*!%-]+\s*(?:" + "|".join(_DIRECTIVE_WORDS) + ")")
_POINTER = re.compile(r"^\W*?(@brain|Why|Example):\s*(\S+)")
BRAIN = ".brain"
_DECLARATIONS = {
    ".go": re.compile(r"^(?:func|type|var|const|package)\b"),
    ".rb": re.compile(r"^\s*(?:def|class|module)\b"),
}

Run = tuple[int, int]


def comment_files(root: Path, changes: ChangeSet) -> list[Path]:
    """Source files in scope, production and test alike."""
    return sorted(
        path
        for path in source_files.walk_files(root)
        if path.suffix.lower() in LINE_MARKERS
        and changes.includes(source_files.normalize_path(path, root))
    )


def full_line_comments(relative: str, text: str) -> dict[int, str]:
    """Line number -> stripped line, for every line that is only a comment.
    Python the tokenizer cannot read is scanned by marker, like other files."""
    lines = text.split("\n")
    marker = LINE_MARKERS[Path(relative).suffix.lower()]
    if source_files.language_for(relative) == "Python":
        try:
            return _python_comments(text)
        except (tokenize.TokenError, IndentationError, SyntaxError):
            return _marked_lines(lines, marker)
    found = _marked_lines(lines, marker)
    if marker == SLASH:
        found.update(_block_comments(lines))
    return found


def _python_comments(text: str) -> dict[int, str]:
    """Full-line comments from the tokenizer, which knows a ``#`` inside a
    string is not a comment. Raises when the tokenizer cannot read the file."""
    found: dict[int, str] = {}
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.COMMENT and token.line.lstrip().startswith("#"):
            found[token.start[0]] = token.string
    return found


def _marked_lines(lines: Sequence[str], marker: str) -> dict[int, str]:
    return {
        number: line.strip()
        for number, line in enumerate(lines, start=1)
        if line.strip().startswith(marker)
    }


def _block_comments(lines: Sequence[str]) -> dict[int, str]:
    """Lines of each ``/* ... */`` comment that starts its line. A doc block
    (``/** ... */``) is left out: it is documentation, not a comment block."""
    found: dict[int, str] = {}
    opening: str | None = None
    for number, raw in enumerate(lines, start=1):
        line = raw.strip()
        if opening is None:
            if not line.startswith("/*"):
                continue
            opening = line
            closes = "*/" in line[2:]
        else:
            closes = "*/" in line
        if not _DOC.match(opening):
            found[number] = line
        if closes:
            opening = None
    return found


def is_exempt(number: int, line: str) -> bool:
    """True for a shebang, a doc comment, or a tool directive."""
    if number == 1 and line.startswith("#!"):
        return True
    return bool(_DOC.match(line) or _DIRECTIVE.match(line))


def comment_runs(numbers: Iterable[int]) -> list[Run]:
    """The (first, last) lines of each run of consecutive line numbers."""
    runs: list[Run] = []
    for number in sorted(numbers):
        if runs and number == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], number)
        else:
            runs.append((number, number))
    return runs


def first_code_line(lines: Sequence[str], comments: dict[int, str]) -> int:
    """The first line that is neither blank, a full-line comment, nor PHP's
    opening tag; one past the end when the file has no code."""
    for number, line in enumerate(lines, start=1):
        text = line.strip()
        if text and text.lower() != "<?php" and number not in comments:
            return number
    return len(lines) + 1


def documents_declaration(run: Run, lines: Sequence[str], relative: str) -> bool:
    """True when the run sits directly above a Go or Ruby declaration."""
    pattern = _DECLARATIONS.get(Path(relative).suffix.lower())
    if pattern is None or run[1] >= len(lines):
        return False
    return bool(pattern.match(lines[run[1]]))


# @brain: decisions/0001-comments-gate.md
def judged_runs(relative: str, text: str) -> tuple[list[Run], dict[int, str]]:
    """Comment runs the gate judges, and the judged comment lines by number.
    The header before the first code line and declaration docs are left out."""
    lines = text.split("\n")
    comments = full_line_comments(relative, text)
    judged = {
        number: line for number, line in comments.items() if not is_exempt(number, line)
    }
    code_starts = first_code_line(lines, comments)
    runs = [
        run
        for run in comment_runs(judged)
        if run[0] > code_starts and not documents_declaration(run, lines, relative)
    ]
    return runs, judged


def missing_pointer(root: Path, line: str) -> str | None:
    """The path a pointer comment names when nothing exists there; None for
    other comments and for paths that exist. ``@brain:`` paths start at
    ``.brain/`` and must stay inside it."""
    match = _POINTER.match(line)
    if match is None:
        return None
    word, written = match.groups()
    target = written.rstrip(".,;:)").split("#", 1)[0]
    if not target:
        return written
    base = root / BRAIN if word == "@brain" else root
    candidate = base / target
    try:
        candidate.resolve().relative_to(base.resolve())
    except ValueError:
        return target
    return None if candidate.exists() else target


def file_items(
    root: Path, relative: str, text: str, changes: ChangeSet, max_block_lines: int
) -> list[GateItem]:
    """Findings for one file, limited to runs and pointers on added lines."""
    runs, judged = judged_runs(relative, text)
    items = [
        _block_item(relative, run, max_block_lines)
        for run in runs
        if run[1] - run[0] + 1 > max_block_lines
        and changes.touches(relative, run[0], run[1])
    ]
    for number in sorted(judged):
        if not changes.is_added(relative, number):
            continue
        target = missing_pointer(root, judged[number])
        if target is not None:
            items.append(
                GateItem(relative, number, "", POINTER_METRIC, target, POINTER_LIMIT)
            )
    return sorted(items, key=lambda item: item.line or 0)


def _block_item(relative: str, run: Run, max_block_lines: int) -> GateItem:
    length = run[1] - run[0] + 1
    limit = f"{plural(max_block_lines, 'line')}; {BLOCK_ADVICE}"
    return GateItem(relative, run[0], "", BLOCK_METRIC, plural(length, "line"), limit)


def evaluate_comments(
    root: Path, changes: ChangeSet, max_block_lines: int = DEFAULT_MAX_BLOCK_LINES
) -> GateOutcome:
    """Fail on any comment block over the limit or any missing pointer path."""
    files = comment_files(root, changes)
    items: list[GateItem] = []
    unreadable: list[tuple[str, str]] = []
    for path in files:
        relative = source_files.normalize_path(path, root)
        try:
            text = source_files.read_text(path)
        except OSError as error:
            unreadable.append((relative, error.strerror or str(error)))
            continue
        items.extend(file_items(root, relative, text, changes, max_block_lines))
    blocks = sum(1 for item in items if item.metric == BLOCK_METRIC)
    pointers = len(items) - blocks
    limit = plural(max_block_lines, "line")
    outcome = outcome_for_items(
        KEY,
        TITLE,
        items,
        f"No comment block over {limit} and no missing pointer target in "
        f"{plural(len(files), 'file')}.",
        f"Comment rule broken: {plural(blocks, 'comment block')} over {limit}, "
        f"{plural(pointers, 'missing pointer target')}.",
        measurements={
            "files_checked": len(files),
            "comment_blocks": blocks,
            "missing_pointers": pointers,
        },
    )
    if unreadable:
        block_on_unreadable(outcome, unreadable, "file")
    return outcome
