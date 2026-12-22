"""Resolve static imports against source files without importing the project."""

from __future__ import annotations

import ast
import functools
import glob
import json
import os
import posixpath
import re
import sys
import sysconfig
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

ROOT_MARKERS = "pyproject.toml setup.py setup.cfg requirements.txt manage.py".split()
MODULE_SUFFIXES = (".py", ".pyi", ".pyx", ".so", ".pyd", ".*.so", ".*.pyd")
IMPORT_ERRORS = "ImportError ModuleNotFoundError Exception BaseException".split()
Match = tuple[str, str]  # The dotted name below the scan root, and the file.
NO_MATCH: Match = ("", "")


@functools.lru_cache(maxsize=None)
def in_standard_library(name: str) -> bool:
    """Whether Python itself ships this module, so a local folder is not meant."""
    if name.partition(".")[0] in sys.builtin_module_names:
        return True
    home = Path(sysconfig.get_path("stdlib"))
    path = home.joinpath(*name.split("."))
    built = home / "lib-dynload"
    return (
        path.with_suffix(".py").is_file()
        or (path / "__init__.py").is_file()
        or any(built.glob(f"{name}.*"))
    )


def _above(folder: str) -> Iterator[str]:
    """A folder and every folder above it, as paths below the repository."""
    while folder:
        yield folder
        folder = posixpath.dirname(folder)
    yield ""


class PythonNames:
    """Finds the scanned file that a Python import names.

    An absolute import starts at an import root: a folder that Python can have
    on its path. A package is never one, so ``import logging`` inside a package
    that holds its own ``logging/`` still means the standard library."""

    def __init__(self, root: Path, base: Path, paths: list[Path]) -> None:
        self.root = root
        self.home = "" if base == root else base.relative_to(root).as_posix()
        names = [p.relative_to(root).as_posix() for p in paths if p.suffix == ".py"]
        self.files = set(names)
        scanned = {p.parent.relative_to(root).as_posix().strip(".") for p in paths}
        self.folders = {above for folder in scanned for above in _above(folder)}
        folders = {posixpath.dirname(name) for name in names}
        self.roots = {top for folder in folders for top in self._import_roots(folder)}
        self.unresolved: list[str] = []

    def _is_package(self, folder: str) -> bool:
        return (self.root / folder / "__init__.py").is_file()

    def _import_roots(self, folder: str) -> Iterator[str]:
        child = ""
        for current in _above(folder):
            if not current or (
                not self._is_package(current) and self._is_import_root(current, child)
            ):
                yield current
            child = current

    def _is_import_root(self, folder: str, child: str) -> bool:
        """Folders at or above the scan root count. A folder below it needs a
        sign: a package inside, a project file, or the name ``src``."""
        if folder == self.home or self.home.startswith(folder + "/"):
            return True
        if child and self._is_package(child):
            return True
        return posixpath.basename(folder) == "src" or any(
            (self.root / folder / marker).is_file() for marker in ROOT_MARKERS
        )

    def _file(self, folder: str, name: str) -> str:
        path = posixpath.join(folder, *name.split(".")).rstrip("/")
        for found in (posixpath.join(path, "__init__.py"), path + ".py"):
            if found in self.files:
                return found
        return ""

    def _dotted(self, path: str) -> str:
        """A repository path as a dotted name below the scan root."""
        inside = path[len(self.home) + 1 :] if self.home else path
        return (
            inside.removesuffix(".py")
            .removesuffix("__init__")
            .strip("/")
            .replace("/", ".")
        )

    def _match(self, path: str) -> Match:
        return self._dotted(path), path[len(self.home) + 1 :] if self.home else path

    def find(self, rel: str, spelled: str, *, optional: bool = False) -> Match:
        """What an import in the scanned file ``rel`` means. A local name that
        leads nowhere is recorded, so the scan never reads as complete."""
        source = posixpath.join(self.home, rel)
        name = spelled.lstrip(".")
        level = len(spelled) - len(name)
        if level:
            found, missing = self._relative(source, level, name)
        else:
            found, missing = self._absolute(source, name)
        if missing and not optional:
            self.unresolved.append(f"{rel} -> {spelled}")
        return found

    def member(self, rel: str, spelled: str) -> Match:
        """A name after ``from x import``: a module when a file says so."""
        source = posixpath.join(self.home, rel)
        name = spelled.lstrip(".")
        level = len(spelled) - len(name)
        if level:
            return self._relative(source, level, name)[0]
        hit = self._hit(source, name)
        return self._match(hit) if hit else NO_MATCH

    def _relative(self, source: str, level: int, name: str) -> tuple[Match, bool]:
        parts = posixpath.dirname(source).split("/")
        if level - 1 > len(parts):
            return NO_MATCH, True
        folder = "/".join(parts[: len(parts) - level + 1])
        hit = self._file(folder, name)
        if hit:
            return self._match(hit), False
        path = posixpath.join(folder, *name.split(".")).rstrip("/")
        if path in self.folders and path.startswith(self.home):
            return (self._dotted(path), ""), False
        return NO_MATCH, not self._on_disk(path)

    def _near(self, source: str) -> list[str]:
        """The import roots around a file, the closest first."""
        return [
            folder
            for folder in _above(posixpath.dirname(source))
            if folder in self.roots
        ]

    def _means_library(self, source: str, name: str) -> bool:
        """Only a file right beside a script comes before the standard library."""
        folder = posixpath.dirname(source)
        beside = posixpath.join(folder, name + ".py") in self.files
        return in_standard_library(name) and not (beside and folder in self.roots)

    def _hit(self, source: str, name: str) -> str:
        """The file for an absolute name, or nothing when two roots offer one."""
        if self._means_library(source, name):
            return ""
        near = self._near(source)
        for top in near:
            if hit := self._file(top, name):
                return hit
        far = {self._file(top, name) for top in self.roots - set(near)}
        far = {hit for hit in far if "." in name or hit.endswith("/__init__.py")}
        return far.pop() if len(far) == 1 else ""

    def _absolute(self, source: str, name: str) -> tuple[Match, bool]:
        hit = self._hit(source, name)
        if hit:
            return self._match(hit), False
        if in_standard_library(name):
            return NO_MATCH, False
        first = name.partition(".")[0]
        for top in self._near(source):
            package = posixpath.join(top, first)
            if package in self.folders or self._is_package(package):
                return self._inside(top, package, name)
        return NO_MATCH, False

    def _inside(self, top: str, package: str, name: str) -> tuple[Match, bool]:
        """A name in a local folder that no scanned file answers. A folder
        without ``__init__.py`` can share its name with a library, so only a
        real package makes the gap certain."""
        path = posixpath.join(top, *name.split("."))
        missing = self._is_package(package) and not self._on_disk(path)
        if self.home and not path.startswith(self.home + "/"):
            return NO_MATCH, missing
        return (self._dotted(path), ""), missing

    def _on_disk(self, path: str) -> bool:
        """A module can exist outside the scan: a test, a stub or a compiled file."""
        full = self.root / path
        name = glob.escape(full.name)
        beside = (full.parent.glob(name + suffix) for suffix in MODULE_SUFFIXES)
        return full.is_dir() or any(map(any, beside))


class PythonImports(ast.NodeVisitor):
    def __init__(
        self,
        relative: str,
        package: str,
        index: dict[str, str],
        *,
        direct: bool = False,
        names: PythonNames | None = None,
    ):
        self.direct = direct
        self.names = names
        self.relative = relative
        self.optional = 0  # Inside a try block that expects a missing module.
        self.tree: ast.Module | None = None
        self.parents = Path(relative).parent.parts
        self.package = package
        self.index = index
        self.targets: list[str] = []  # Dotted names, and below them the files.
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
            with warnings.catch_warnings():
                warnings.simplefilter(
                    "ignore"
                )  # The project's own style is no news here.
                self.tree = ast.parse(text)
            self.visit(self.tree)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            self.failed = True

    def generic_visit(self, node: ast.AST) -> None:
        """An expression holds no imports, only names. A sum of a thousand parts
        nests deeper than Python can recurse, so its names are read in a loop."""
        if not isinstance(node, ast.expr):
            super().generic_visit(node)
            return
        for child in ast.walk(node):
            if isinstance(child, (ast.Name, ast.arg)):
                self.visit(child)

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

    def visit_Try(self, node: ast.Try) -> None:
        guarded = any(map(_expects_missing_module, node.handlers))
        self.optional += guarded
        for child in node.body:
            self.visit(child)
        self.optional -= guarded
        for part in (*node.handlers, *node.orelse, *node.finalbody):
            self.visit(part)

    def _record(self, name: str) -> None:
        if self.names is not None:
            optional = self.optional > 0
            self._keep(*self.names.find(self.relative, name, optional=optional))
            return
        if name not in self.index:
            name = name.removeprefix(self.package + ".")
        self._keep(name, self.index.get(name, ""))

    def _keep(self, name: str, found: str) -> None:
        if name:
            self.targets.append(name)
        if found:
            self.files.add(found)
        if not self.depth:
            if name:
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
        spelled = "." * node.level + (node.module or "")
        if self.names is not None:
            self._record(spelled)
        elif module is None:
            return
        elif not self.direct:
            self._record(module)
        for alias in node.names:
            self._bind_flag(module, alias)
            if self.names is not None:
                member = f"{spelled}{'.' if node.module else ''}{alias.name}"
                self._keep(*self.names.member(self.relative, member))
            else:
                self._record_member(module or "", alias.name, bool(node.module))

    def _bind_flag(self, module: str | None, alias: ast.alias) -> None:
        name = alias.asname or alias.name
        self._rebind(name)
        if alias.name == "TYPE_CHECKING" and module in ("typing", "typing_extensions"):
            self.flags[name] = False

    def _record_member(self, module: str, name: str, explicit: bool) -> None:
        member = f"{module}.{name}".lstrip(".")
        if self.direct:
            self._record(member if member in self.index else module)
        elif not explicit or member.removeprefix(self.package + ".") in self.index:
            self._record(member)


def _expects_missing_module(handler: ast.ExceptHandler) -> bool:
    caught = handler.type
    if caught is None:
        return True
    names = caught.elts if isinstance(caught, ast.Tuple) else [caught]
    return any(isinstance(n, ast.Name) and n.id in IMPORT_ERRORS for n in names)


SCRIPT_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
# A quote that never closes on its line is text, such as the one in "Don't".
_STRING = r"""\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"""
_COMMENT = r"//[^\n]*|/\*.*?\*/"
# A slash starts a pattern after an operator or ``return``, and divides elsewhere.
_PATTERN = (
    r"(?:(?<=[=(,:\[!&|?{};])|(?<=[=(,:\[!&|?{};]\s)|(?<=return\s))"
    r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/"
)
_NOISE = re.compile(
    rf"(?P<drop>{_COMMENT}|{_PATTERN})|{_STRING}|`(?:\\.|[^`\\])*`", re.DOTALL
)
_SCRIPT_SYNTAX = re.compile(
    rf"{_STRING}"
    r"""|(?:(?<![\w$.])(?:import\b(?!\s*\.)|export\b)\s*"""
    r"""(?:(?P<clause>(?:(?!\b(?:import|export)\b)[^;'"()=])*?)(?<![\w$.])from\s*|\(\s*)?"""
    r"""|\brequire\s*\(\s*)['"](?P<path>[^'"\n]+)['"]""",
    re.DOTALL,
)
_TYPE_NAMES = re.compile(r"\{\s*(?:type\s+[^,{}]+,?\s*)+\}\s*")

# Skip literal segments but scan code inside template substitutions, including nested ones.
_TEMPLATE_PART = re.compile(r"\\.|\$\{|`", re.DOTALL)
_CODE_PART = re.compile(rf"{_COMMENT}|{_PATTERN}|{_STRING}|[`{{}}]", re.DOTALL)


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


def plain_json(text: str) -> str:
    """A tsconfig may hold comments and trailing commas, which JSON refuses."""
    kept = re.sub(
        rf"({_STRING})|{_COMMENT}", lambda found: found[1] or " ", text, flags=re.DOTALL
    )
    return re.sub(rf"({_STRING})|,(?=\s*[}}\]])", lambda found: found[1] or "", kept)


def nested_configs(root: Path, base: Path, paths: set[str]) -> list[str]:
    above = {folder for name in paths for folder in (base / name).parents}
    found = (d / "tsconfig.json" for d in above if root in d.parents)
    return sorted(cfg.relative_to(root).as_posix() for cfg in found if cfg.is_file())


def _resolve_script(source: str, target: str, paths: set[str]) -> str | None:
    if not target.startswith(("./", "../")):
        return None
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
    if path in paths:
        return path
    stem, ext = posixpath.splitext(path)
    candidates = [path + suffix for suffix in SCRIPT_SUFFIXES]
    candidates.extend(f"{path}/index{suffix}" for suffix in SCRIPT_SUFFIXES)
    if ext in (".js", ".jsx", ".mjs", ".cjs"):
        candidates.extend(stem + suffix for suffix in (".ts", ".tsx", ".mts", ".cts"))
    return next((name for name in candidates if name in paths), None)


@dataclass
class ScriptResolver:
    paths: set[str]
    aliases: dict[str, list[str]] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    resolved: int = 0
    base: Path | None = None
    bare: str | None = None  # Where a set ``baseUrl`` lets plain names start.

    def configure(self, root: Path, base: Path) -> None:
        self.base = base
        self.unresolved.extend(nested_configs(root, base, self.paths))
        cfg = root / "tsconfig.json"
        if not cfg.is_file() or not self.paths:
            return
        try:
            data = json.loads(plain_json(cfg.read_text(encoding="utf-8-sig")))
            if "extends" in data:
                self.unresolved.append("tsconfig.json extends")
            options = data.get("compilerOptions", {})
            prefix = root / options.get("baseUrl", ".")
            if "baseUrl" in options:
                self.bare = os.path.relpath(prefix, base).replace(os.sep, "/")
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
            room = len(target) - len(end)
            if star and room >= len(start) and target.startswith(start):
                if target.endswith(end):
                    part = target[len(start) : room]
                    return [v.replace("*", part) for v in self.aliases[key]]
        return []

    def _places(self, target: str) -> list[str]:
        """Where a target can live. A path alias wins over ``baseUrl``."""
        if target.startswith(("./", "../")):
            return [target]
        aliased = ["./" + name for name in self.candidates(target)]
        return aliased or ([f"./{self.bare}/{target}"] if self.bare is not None else [])

    def resolve(self, rel: str, spelled: str) -> str | None:
        target = spelled.partition("?")[0]
        source = rel if target.startswith(("./", "../")) else ""
        places = self._places(target)
        for place in places:
            if found := _resolve_script(source, place, self.paths):
                self.resolved += 1
                return found
        if self.candidates(target) or target.startswith(("./", "../", "@/", "~/", "#")):
            if not any(self._is_asset(source, place) for place in places):
                self.unresolved.append(f"{rel} -> {spelled}")
        return None

    def _is_asset(self, source: str, place: str) -> bool:
        """A style sheet or a picture on disk holds no imports to follow."""
        path = posixpath.normpath(posixpath.join(posixpath.dirname(source), place))
        suffix = posixpath.splitext(path)[1].lower()
        if self.base is None or suffix in ("", ".vue", ".svelte", *SCRIPT_SUFFIXES):
            return False
        return (self.base / path).is_file()

    def imports(self, text: str, rel: str) -> tuple[list[str], set[str]]:
        targets = []
        files = set()
        for match in _SCRIPT_SYNTAX.finditer(without_noise(_template_code(text))):
            target = match["path"]
            if target is None or _only_types(match["clause"] or ""):
                continue
            resolved = self.resolve(rel, target)
            if resolved:
                files.add(resolved)
                if "/" in resolved:
                    targets.append(resolved.rsplit(".", 1)[0])
            elif target.startswith(("./", "../")):
                targets.append(target)
        return targets, files
