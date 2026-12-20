"""What each test checks, read from the changed test files.

For Python it reads the code: each test function or method, its docstring or
first comment, and each assert in it. For JavaScript it reads the lines: each
test("name") or it("name"), the comment above it, and the assert and expect
lines under it.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any, Union

import changes
import proof_store

# Test files: in a tests/ or spec/ folder, or named *_test.*, *.test.*, *.spec.* or test_*.
TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|spec)/|(_test|\.test|\.spec)\.|(^|/)test_"
)
SCRIPT = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")
NAMED = r"""\s*\(\s*(['"`])((?:\\.|(?!\1).)*)\1"""
SCRIPT_TEST = re.compile(r"^\s*(?:test|it)(?:\.only|\.skip|\.todo)?" + NAMED)
SCRIPT_SUITE = re.compile(r"^\s*(?:describe|suite)(?:\.only|\.skip)?" + NAMED)
SCRIPT_CHECK = re.compile(r"\b(?:assert(?:\.\w+)?|expect)\s*\(")
SCRIPT_COMMENT = re.compile(r"^\s*(?://|/?\*+)\s?(.*?)\s*(?:\*/)?$")
TEXT_LIMIT = 160
Json = dict[str, Any]
Function = Union[ast.FunctionDef, ast.AsyncFunctionDef]


def test_functions(body: list[ast.stmt]) -> list[Function]:
    return [
        node
        for node in body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test")
    ]


def about(node: Function, lines: list[str]) -> str:
    """The docstring's first line, or else a comment above the first statement."""
    doc = ast.get_docstring(node)
    if doc:
        return doc.strip().splitlines()[0]
    for text in lines[node.lineno : node.body[0].lineno - 1]:
        if text.strip().startswith("#"):
            return text.strip().lstrip("#").strip()
    return ""


def is_check(node: ast.AST) -> bool:
    if isinstance(node, ast.Assert):
        return True
    if not isinstance(node, ast.Call):
        return False
    called = node.func
    name = (
        called.attr if isinstance(called, ast.Attribute) else getattr(called, "id", "")
    )
    return name.startswith("assert") or name == "raises"


def python_checks(node: Function, lines: list[str]) -> list[Json]:
    numbers = sorted(
        {
            part.lineno
            for part in ast.walk(node)
            if isinstance(part, (ast.stmt, ast.expr)) and is_check(part)
        }
    )
    return [{"line": n, "text": lines[n - 1].strip()[:TEXT_LIMIT]} for n in numbers]


def python_test(node: Function, suite: str, lines: list[str]) -> Json:
    return {
        "id": f"{suite}.{node.name}",
        "name": node.name,
        "suite": suite,
        "line": node.lineno,
        "about": about(node, lines),
        "checks": python_checks(node, lines),
    }


def python_tests(source: str, path: str) -> list[Json]:
    """Test methods of classes, then test functions, as unittest and pytest name them."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    lines = source.splitlines()
    found = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            found += [
                python_test(item, node.name, lines)
                for item in test_functions(node.body)
            ]
    stem = Path(path).stem
    return found + [
        python_test(node, stem, lines) for node in test_functions(tree.body)
    ]


def comment_above(lines: list[str], number: int) -> str:
    above = lines[number - 2] if number > 1 else ""
    found = (
        SCRIPT_COMMENT.match(above)
        if above.strip().startswith(("//", "/*", "*"))
        else None
    )
    return found.group(1) if found else ""


def script_tests(source: str) -> list[Json]:
    """test("name") and it("name") blocks, with the check lines that follow each."""
    lines = source.splitlines()
    found: list[Json] = []
    suite = ""
    for number, text in enumerate(lines, 1):
        named = SCRIPT_SUITE.match(text)
        if named:
            suite = named.group(2)
            continue
        named = SCRIPT_TEST.match(text)
        if named:
            name = named.group(2)
            found.append(
                {
                    "id": f"{suite}.{name}" if suite else name,
                    "name": name,
                    "suite": suite,
                    "line": number,
                    "about": comment_above(lines, number),
                    "checks": [],
                }
            )
        elif found and SCRIPT_CHECK.search(text):
            found[-1]["checks"].append(
                {"line": number, "text": text.strip()[:TEXT_LIMIT]}
            )
    return found


def facts(root: Path, path: str) -> list[Json]:
    try:
        source = (root / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return python_tests(source, path) if path.endswith(".py") else script_tests(source)


def test_files(root: Path, base: str) -> list[Json]:
    """Each changed test file with the tests in it and what each one checks."""
    found = []
    for path in sorted(changes.changed_lines(root, base)):
        if path.startswith(proof_store.PROOF_DIR + "/") or not TEST_PATH.search(path):
            continue
        if path.endswith((".py",) + SCRIPT):
            tests = facts(root, path)
            if tests:
                found.append({"path": path, "tests": tests})
    return found
