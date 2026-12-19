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
    for qualified, filename in list(index.items()):
        if qualified.startswith("src."):
            index.setdefault(qualified[4:], filename)
    return index


class PythonImports(ast.NodeVisitor):
    def __init__(
        self,
        relative: str,
        package: str,
        index: dict[str, str],
        *,
        direct: bool = False,
    ):
        self.direct = direct
        self.parents = Path(relative).parent.parts
        self.package = package
        self.index = index
        self.targets: list[str] = []
        self.files: set[str] = set()
        # Imports inside a function run when it is called, not when the module loads.
        self.load_targets: set[str] = set()
        self.load_files: set[str] = set()
        self.depth = 0
        self.failed = False
        self.flags: dict[str, bool] = {"TYPE_CHECKING": False}
        self.typing_names = {"typing"}

    def read(self, text: str) -> None:
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            self.failed = True
            return
        self.visit(tree)

    def _guard(self, test: ast.expr) -> bool | None:
        """Resolve typing aliases and negation without executing application code."""
        if isinstance(test, ast.BoolOp):
            return self._compound(test)
        if isinstance(test, ast.Constant) and isinstance(test.value, bool):
            return test.value
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            value = self._guard(test.operand)
            return None if value is None else not value
        if isinstance(test, ast.Name):
            return self.flags.get(test.id)
        return self._typing_flag(test)

    def _compound(self, test: ast.BoolOp) -> bool | None:
        decisive = isinstance(test.op, ast.Or)
        values = {self._guard(term) for term in test.values}
        if decisive in values:
            return decisive
        return None if None in values else not decisive

    def _typing_flag(self, test: ast.expr) -> bool | None:
        if isinstance(test, ast.Attribute) and isinstance(test.value, ast.Name):
            if test.attr == "TYPE_CHECKING" and test.value.id in self.typing_names:
                return False
        return None

    def _rebind(self, name: str) -> None:
        self.flags.pop(name, None)
        self.typing_names.discard(name)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self._rebind(node.id)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.generic_visit(node)
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, bool):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.flags[target.id] = node.value.value

    def visit_FunctionDef(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> None:
        flags, modules = self.flags.copy(), self.typing_names.copy()
        deferred = not isinstance(node, ast.ClassDef)
        self.depth += deferred
        self.generic_visit(node)
        self.depth -= deferred
        self.flags, self.typing_names = flags, modules
        self._rebind(node.name)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def visit_arg(self, node: ast.arg) -> None:
        self._rebind(node.arg)

    def visit_If(self, node: ast.If) -> None:
        value = self._guard(node.test)
        if value is None:
            flags, modules = self.flags.copy(), self.typing_names.copy()
            for child in node.body:
                self.visit(child)
            left, imports = self.flags, self.typing_names
            self.flags, self.typing_names = flags, modules
            for child in node.orelse:
                self.visit(child)
            self.flags = {k: v for k, v in left.items() if self.flags.get(k) == v}
            self.typing_names.intersection_update(imports)
            return
        for child in node.body if value else node.orelse:
            self.visit(child)

    def _record(self, name: str) -> None:
        if name not in self.index:
            name = name.removeprefix(self.package + ".")
        self.targets.append(name)
        found = self.index.get(name)
        if found:
            self.files.add(found)
        if not self.depth:
            self.load_targets.add(name)
            if found:
                self.load_files.add(found)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            name = alias.asname or alias.name.split(".")[0]
            self._rebind(name)
            if alias.name in ("typing", "typing_extensions"):
                self.typing_names.add(name)
            self._record(alias.name)

    def _module_name(self, node: ast.ImportFrom) -> str | None:
        module = node.module or ""
        if node.level:
            keep = len(self.parents) - node.level + 1
            if keep < 0:
                return None
            module = ".".join((*self.parents[:keep], module)).rstrip(".")
        return module

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = self._module_name(node)
        if module is None:
            return
        if not self.direct:
            self._record(module)
        for alias in node.names:
            name = alias.asname or alias.name
            self._rebind(name)
            if (
                module in ("typing", "typing_extensions")
                and alias.name == "TYPE_CHECKING"
            ):
                self.flags[name] = False
            self._record_member(module, alias.name, bool(node.module))

    def _record_member(self, module: str, name: str, explicit: bool) -> None:
        member = f"{module}.{name}".lstrip(".")
        if self.direct:
            self._record(member if member in self.index else module)
        elif not explicit or member.removeprefix(self.package + ".") in self.index:
            self._record(member)


SCRIPT_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
_SCRIPT_SYNTAX = re.compile(
    r"""//[^\n]*|/\*.*?\*/"""
    r"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`"""
    r"""|(?:\b(?:import|export)\s+(?!type\b)(?:[^;'"]*?\bfrom\s*)?"""
    r"""|\brequire\s*\(\s*)['"](?P<path>[^'"\n]+)['"]""",
    re.DOTALL,
)


# Skip literal segments but scan code inside template substitutions, including nested ones.
_TEMPLATE_PART = re.compile(r"\\.|\$\{|`", re.DOTALL)
_CODE_PART = re.compile(
    r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[`{}]""", re.DOTALL
)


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
    if not literal:
        chunks.append(text[start:])
    return ";".join(chunks)


def nested_configs(root: Path, base: Path, paths: set[str]) -> list[str]:
    folders = set()
    for name in paths:
        for folder in (base / name).parents:
            if folder == root or folder in folders:
                break
            folders.add(folder)
    return sorted(
        (d / "tsconfig.json").relative_to(root).as_posix()
        for d in folders
        if (d / "tsconfig.json").is_file()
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
        self.unresolved.extend(nested_configs(root, base, self.paths))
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
        for match in _SCRIPT_SYNTAX.finditer(_template_code(text)):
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
