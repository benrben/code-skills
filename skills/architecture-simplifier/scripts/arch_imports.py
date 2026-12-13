"""Resolve static imports against source files without importing the project."""

from __future__ import annotations

import ast
import json
import os
from dataclasses import dataclass, field
import posixpath
import re
from pathlib import Path


def python_index(base: Path, paths: list[Path]) -> dict[str, str]:
    index: dict[str, str] = {}
    for path in paths:
        if path.suffix.lower() != ".py":
            continue
        relative = path.relative_to(base)
        parts = relative.with_suffix("").parts
        name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        index[name] = relative.as_posix()
    return index


class PythonImports(ast.NodeVisitor):
    def __init__(self, relative: str, package: str, index: dict[str, str]):
        self.parents = Path(relative).parent.parts
        self.package = package
        self.index = index
        self.targets: list[str] = []
        self.files: set[str] = set()
        self.failed = False

    def read(self, text: str) -> None:
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            self.failed = True
            return
        self.visit(tree)

    def visit_If(self, node: ast.If) -> None:
        test = node.test
        if isinstance(test, ast.Attribute) and isinstance(test.value, ast.Name):
            name = f"{test.value.id}.{test.attr}"
        else:
            name = test.id if isinstance(test, ast.Name) else ""
        if name in ("TYPE_CHECKING", "typing.TYPE_CHECKING"):
            for child in node.orelse:
                self.visit(child)
        else:
            self.generic_visit(node)

    def _record(self, name: str) -> None:
        if name not in self.index:
            name = name.removeprefix(self.package + ".")
        self.targets.append(name)
        if name in self.index:
            self.files.add(self.index[name])

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._record(alias.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        if node.level:
            keep = len(self.parents) - node.level + 1
            if keep < 0:
                return
            module = ".".join((*self.parents[:keep], module)).rstrip(".")
        self._record(module)
        for alias in node.names:
            member = f"{module}.{alias.name}".lstrip(".")
            if not node.module or member.removeprefix(self.package + ".") in self.index:
                self._record(member)


SCRIPT_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
_SCRIPT_SYNTAX = re.compile(
    r"""//[^\n]*|/\*.*?\*/"""
    r"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`"""
    r"""|(?:\b(?:import|export)\s+(?!type\b)(?:[^;'"]*?\bfrom\s*)?"""
    r"""|\brequire\s*\(\s*)['"](?P<path>[^'"\n]+)['"]""",
    re.DOTALL,
)


def _resolve_script(source: str, target: str, paths: set[str]) -> str | None:
    if not target.startswith(("./", "../")):
        return None
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
    if path in paths:
        return path
    stem, ext = posixpath.splitext(path)
    candidates = [path + suffix for suffix in SCRIPT_SUFFIXES]
    candidates.extend(f"{path}/index{suffix}" for suffix in SCRIPT_SUFFIXES)
    if ext in (".js", ".mjs", ".cjs"):
        candidates.extend(stem + suffix for suffix in (".ts", ".tsx", ".mts", ".cts"))
    return next((name for name in candidates if name in paths), None)


@dataclass
class ScriptResolver:
    paths: set[str]
    aliases: dict[str, list[str]] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    resolved: int = 0

    def configure(self, root: Path, base: Path) -> None:
        cfg = root / "tsconfig.json"
        if not cfg.is_file() or not self.paths:
            return
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            if "extends" in data:
                self.unresolved.append("tsconfig.json extends")
            options = data.get("compilerOptions", {})
            prefix = root / options.get("baseUrl", ".")
            for pattern, values in options.get("paths", {}).items():
                if not isinstance(values, list) or pattern.count("*") > 1:
                    raise ValueError("invalid paths")
                self.aliases[pattern] = [
                    os.path.relpath(prefix / v, base).replace(os.sep, "/")
                    for v in values
                ]
        except (AttributeError, ValueError, TypeError, OSError):
            self.unresolved.append("tsconfig.json")

    def candidates(self, target: str) -> list[str]:
        if target in self.aliases:
            return self.aliases[target]
        for key in sorted(self.aliases, key=lambda k: -len(k.partition("*")[0])):
            start, star, end = key.partition("*")
            if (
                star
                and target.startswith(start)
                and target.endswith(end)
                and len(target) >= len(start) + len(end)
            ):
                part = target[len(start) : len(target) - len(end)]
                return [v.replace("*", part) for v in self.aliases[key]]
        return []

    def resolve(self, rel: str, target: str) -> str | None:
        relpath = target.startswith(("./", "../"))
        candidates = [target] if relpath else self.candidates(target)
        for name in candidates:
            found = _resolve_script(
                rel if relpath else "", name if relpath else "./" + name, self.paths
            )
            if found:
                self.resolved += 1
                return found
        if candidates or target.startswith(("@/", "~/", "#")):
            self.unresolved.append(f"{rel} -> {target}")
        return None

    def imports(self, text: str, rel: str) -> tuple[list[str], set[str]]:
        targets = []
        files = set()
        for match in _SCRIPT_SYNTAX.finditer(text):
            target = match.group("path")
            if target is None:
                continue
            resolved = self.resolve(rel, target)
            if resolved:
                files.add(resolved)
                targets.append(
                    resolved.rsplit(".", 1)[0] if "/" in resolved else "root"
                )
            elif target.startswith(("./", "../")):
                targets.append(target)
        return targets, files
