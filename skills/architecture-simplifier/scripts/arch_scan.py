"""Source discovery, import parsing, abstractness, flag-arg, and folder checks."""

from __future__ import annotations

import dataclasses
import hashlib
import os
import pathlib
import re
from collections import Counter
from collections.abc import Iterable

from arch_imports import SCRIPT_SUFFIXES, PythonImports, python_index, ScriptResolver

OTHER_SOURCE = frozenset(
    ".rs .java .kt .kts .swift .cs .php .rb .c .cpp .cc .cxx .h .hpp .scala .dart "
    ".lua .ex .exs .clj .vue .svelte .m .mm .jl .zig .hs .fs .r".split()
)

SOURCE_EXTS = frozenset({".py", ".go", *SCRIPT_SUFFIXES})
SKIP_DIRS = frozenset(
    ".git .venv venv node_modules __pycache__ dist build .agents .claude "
    ".quality .mypy_cache .ruff_cache tests test spec __tests__ vendor".split()
)
GRAB_BAG_NAMES = frozenset(
    {"utils", "util", "helpers", "helper", "common", "shared", "misc", "managers"}
)

_RAW_PATTERNS = {
    "py": r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.,\s]+))",
    "js": r"""(?:import\s+.*?\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]""",
    "fwd": r"^\s*(?:return\s+[\w.]+\([^)]*\)|export\s+\*?\s*(?:\{[^}]*\})?\s*from\s+)",
    "cls": r"^\s*(?:export\s+)?(?:abstract\s+)?(?:class|interface)\s+\w+",
    "abs": (
        r"^\s*(?:export\s+)?(?:abstract\s+class|interface)\s+\w+|"
        r"^\s*class\s+\w+\([^)]*\b(?:ABC|Protocol)\b"
    ),
    "fn": r"^\s*(?:async\s+)?def\s+(\w+)\(([^)]*)\)|function\s+(\w+)\(([^)]*)\)",
    "flag": r"(?::\s*bool(?:ean)?\b|=\s*(?:True|False|true|false)\b)",
}
RX = {k: re.compile(v) for k, v in _RAW_PATTERNS.items()}
PY_IMPORT_RE = RX["py"]
JS_IMPORT_RE = RX["js"]
FORWARD_RE = RX["fwd"]
CLASS_RE = RX["cls"]
ABSTRACT_RE = RX["abs"]
FUNC_DEF_RE = RX["fn"]
BOOL_FLAG_RE = RX["flag"]


@dataclasses.dataclass(frozen=True)
class SourceFile:
    rel_path: str
    module: str
    imports: tuple[str, ...]
    deep_imports: int
    deep_import_targets: tuple[str, ...]
    code_lines: int
    forward_lines: int
    classes: int
    abstracts: int
    flag_funcs: int
    flag_func_names: tuple[str, ...]
    file_imports: tuple[str, ...]
    parse_error: bool
    sha256: str = ""
    # Imports that run only inside a function: they cannot break loading.
    late_imports: tuple[str, ...] = ()
    late_file_imports: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class _ImportFacts:
    targets: tuple[str, ...]
    load_targets: frozenset[str]
    files: frozenset[str]
    load_files: frozenset[str]
    anchored: bool


@dataclasses.dataclass(frozen=True)
class FolderSmell:
    path: str
    kind: str
    detail: str


@dataclasses.dataclass(frozen=True)
class ScanResult:
    source_root: str
    files: tuple[SourceFile, ...]
    modules: tuple[str, ...]
    folder_smells: tuple[FolderSmell, ...]
    unsupported: dict[str, int]
    unresolved: tuple[str, ...] = ()
    resolved: int = 0


def scan_repository(root: pathlib.Path, src_subdir: str = "") -> ScanResult:
    """Scan a repository or source root and extract module-level facts."""
    resolved_root = root.resolve()
    base = _resolve_source_root(resolved_root, src_subdir)
    rel_base = (
        "." if base == resolved_root else base.relative_to(resolved_root).as_posix()
    )
    candidates = sorted(_iter_source_files(base))
    unsupported = Counter(
        p.suffix.lower() for p in candidates if p.suffix.lower() in OTHER_SOURCE
    )
    raw_paths = [p for p in candidates if p.suffix.lower() in SOURCE_EXTS]
    index = python_index(base, raw_paths)
    scripts = {
        p.relative_to(base).as_posix()
        for p in raw_paths
        if p.suffix.lower() in SCRIPT_SUFFIXES
    }
    resolver = ScriptResolver(scripts)
    resolver.configure(resolved_root, base)
    go_module = _go_module(base)
    parsed = [_parse_file(base, path, index, resolver, go_module) for path in raw_paths]
    owners = _owners(parsed)
    module_set = set(owners.values())
    files = tuple(_assign(source, facts, owners, module_set) for source, facts in parsed)
    smells = tuple(_find_folder_smells(base, raw_paths))
    return ScanResult(
        source_root=rel_base,
        files=files,
        modules=tuple(sorted(module_set)),
        folder_smells=smells,
        unsupported=dict(unsupported),
        unresolved=tuple(resolver.unresolved),
        resolved=resolver.resolved,
    )


def _resolve_source_root(root: pathlib.Path, src_subdir: str) -> pathlib.Path:
    if src_subdir:
        return (root / src_subdir).resolve()
    candidate = root / "src"
    base = candidate.resolve() if candidate.is_dir() else root.resolve()
    return _unwrap_single_package(base)


def _unwrap_single_package(base: pathlib.Path) -> pathlib.Path:
    for _ in range(2):
        child = _sole_package_dir(base)
        if child is None:
            break
        base = child
    return base


def _sole_package_dir(base: pathlib.Path) -> pathlib.Path | None:
    entries = list(base.iterdir())
    if any(
        p.is_file() and p.suffix.lower() in SOURCE_EXTS | OTHER_SOURCE for p in entries
    ):
        return None
    dirs = [
        p
        for p in entries
        if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP_DIRS
    ]
    return dirs[0] if len(dirs) == 1 else None


def _iter_source_files(base: pathlib.Path) -> Iterable[pathlib.Path]:
    for path in base.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SOURCE_EXTS | OTHER_SOURCE:
            continue
        rel_parts = path.relative_to(base).parts
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel_parts[:-1]):
            continue
        if _is_test_filename(path.name):
            continue
        yield path


RULE_SKIP_DIRS = frozenset(
    "node_modules __pycache__ venv dist build vendor site-packages".split()
)
RULE_NAME_WORDS = ("layer", "architecture", "boundar")
MAX_LAYER_RULES = 10
MAX_RULE_BYTES = 512_000


def find_layer_rules(root: pathlib.Path) -> tuple[str, ...]:
    """Files where the project states its own layer order, so a cycle it allows
    on purpose is read before it is reported as a defect. Each file needs two
    signals: a rule file's name and rule content."""
    found = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in RULE_SKIP_DIRS)
        for name in sorted(names):
            path = pathlib.Path(folder) / name
            if _states_layers(path):
                found.append(path.relative_to(root).as_posix())
                if len(found) >= MAX_LAYER_RULES:
                    return tuple(found)
    return tuple(found)


def _rule_kind(name: str) -> tuple[str, ...]:
    """The words a file of this name must hold to state layer rules, or () if none."""
    lower = name.lower()
    if lower == ".importlinter":
        return ("layers",)
    if lower in ("setup.cfg", "pyproject.toml", "tox.ini"):
        return ("importlinter", "layers")
    if lower.startswith(".dependency-cruiser"):
        return ("forbidden",)
    is_test = _is_test_filename(lower) and pathlib.PurePosixPath(lower).suffix in SOURCE_EXTS
    if is_test and any(word in lower for word in RULE_NAME_WORDS):
        return ("import", "layer")
    return ()


def _states_layers(path: pathlib.Path) -> bool:
    words = _rule_kind(path.name)
    if not words or not path.is_file() or path.stat().st_size > MAX_RULE_BYTES:
        return False
    text = path.read_text(encoding="utf-8", errors="replace").lower()
    return all(word in text for word in words)


def _is_test_filename(name: str) -> bool:
    lower = name.lower()
    return (
        lower.startswith("test_")
        or lower.endswith("_test.py")
        or lower.endswith("_test.go")
        or ".test." in lower
        or ".spec." in lower
    )


def top_folder(rel: str) -> str:
    """The module a file belongs to by place: its first folder, or ``root``."""
    return rel.split("/", 1)[0] if "/" in rel else "root"


def _owners(parsed: list[tuple[SourceFile, _ImportFacts]]) -> dict[str, str]:
    """A top-level file that a package imports is shared code, not part of the
    entry layer, so it becomes a module of its own (named by its file)."""
    owners = {source.rel_path: top_folder(source.rel_path) for source, _ in parsed}
    shared = {
        target
        for source, facts in parsed
        if owners[source.rel_path] != "root"
        for target in facts.files
        if owners.get(target) == "root"
    }
    owners.update((rel, rel) for rel in shared)
    return owners


def _read_imports(
    rel: str,
    text: str,
    context: tuple[str, dict[str, str], ScriptResolver, str],
) -> tuple[_ImportFacts, bool]:
    package, index, scripts, go_module = context
    ext = pathlib.PurePosixPath(rel).suffix.lower()
    if ext == ".py":
        reader = PythonImports(rel, package, index)
        reader.read(text)
        facts = _ImportFacts(tuple(reader.targets), frozenset(reader.load_targets),
                             frozenset(reader.files), frozenset(reader.load_files), True)
        return facts, reader.failed
    if ext == ".go":
        targets, files = _go_imports(text, go_module), set()
    else:
        targets, files = scripts.imports(text, rel)
    # Under a go.mod, Go paths start at the module. Without one, and for
    # unresolved script paths, the module name can sit anywhere in the path.
    anchored = ext == ".go" and bool(go_module)
    return _ImportFacts(tuple(targets), frozenset(targets), frozenset(files),
                        frozenset(files), anchored), False


def _parse_file(
    base: pathlib.Path,
    path: pathlib.Path,
    index: dict[str, str],
    scripts: ScriptResolver,
    go_module: str = "",
) -> tuple[SourceFile, _ImportFacts]:
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace")
    rel = path.relative_to(base).as_posix()
    facts, failed = _read_imports(rel, text, (base.name, index, scripts, go_module))
    code_lines, forward_lines = _count_lines(text)
    classes, abstracts, flag_names = _count_design_signals(text)
    source = SourceFile(
        rel_path=rel,
        module="",
        imports=(),
        deep_imports=0,
        deep_import_targets=(),
        code_lines=code_lines,
        forward_lines=forward_lines,
        classes=classes,
        abstracts=abstracts,
        flag_funcs=len(flag_names),
        flag_func_names=tuple(flag_names),
        file_imports=tuple(sorted(facts.files - {rel})),
        parse_error=failed,
        sha256=hashlib.sha256(data).hexdigest(),
    )
    return source, facts


def _assign(
    source: SourceFile,
    facts: _ImportFacts,
    owners: dict[str, str],
    module_set: set[str],
) -> SourceFile:
    """Name the file's module and the modules it imports, at load time or later."""
    mod = owners[source.rel_path]

    def modules(targets: Iterable[str], files: Iterable[str]) -> tuple[set[str], list[str]]:
        found, deep = _extract_module_imports(targets, mod, module_set, facts.anchored)
        found.update(owners.get(target, top_folder(target)) for target in files)
        found.discard(mod)
        return found, deep

    imports, deep_targets = modules(facts.targets, facts.files)
    loaded, _ = modules(facts.load_targets, facts.load_files)
    return dataclasses.replace(
        source,
        module=mod,
        imports=tuple(sorted(imports)),
        deep_imports=len(deep_targets),
        deep_import_targets=tuple(deep_targets),
        late_imports=tuple(sorted(imports - loaded)),
        late_file_imports=tuple(sorted(facts.files - facts.load_files - {source.rel_path})),
    )


def _extract_module_imports(
    raw_targets: Iterable[str],
    current_module: str,
    module_set: set[str],
    anchored: bool = False,
) -> tuple[set[str], list[str]]:
    found: set[str] = set()
    deep_targets: list[str] = []
    for target in raw_targets:
        resolved, extra_depth = _match_module(target, module_set, anchored)
        if resolved and resolved != current_module:
            found.add(resolved)
            if extra_depth >= 2:
                deep_targets.append(target)
    return found, deep_targets


def _go_module(base: pathlib.Path) -> str:
    manifest = base / "go.mod"
    if not manifest.is_file():
        return ""
    data = manifest.read_text(encoding="utf-8", errors="replace")
    name = re.search(r'(?m)^\s*module\s+["`]?([^"\s`]+)', data)
    return name.group(1) if name else ""


# Consume comments and quoted strings as units so punctuation inside them
# cannot close an import group or introduce a fake declaration.
_GO_TOKEN = re.compile(
    r'//[^\n]*|/\*[\s\S]*?\*/|`[^`]*`|"(?:\\.|[^"\\])*"|\w+|[().]'
)


def _go_group(tokens: Iterable[str]) -> list[str]:
    paths = []
    for item in tokens:
        if item == ")":
            break
        if item.startswith(('"', "`")):
            paths.append(item[1:-1])
    return paths


def _go_paths(text: str) -> list[str]:
    tokens = (m[0] for m in _GO_TOKEN.finditer(text) if not m[0].startswith("/"))
    paths = []
    for token in tokens:
        if token != "import":
            continue
        target = next(tokens, "")
        if target == "(":
            paths.extend(_go_group(tokens))
        else:
            if not target.startswith(('"', "`")):
                target = next(tokens, "")
            paths.append(target[1:-1])
    return paths


def _go_imports(text: str, module: str) -> list[str]:
    """Keep only the declared module when its go.mod is in the scan root."""
    targets = _go_paths(text)
    if not module:
        return targets
    return [
        "root" if target == module else target.removeprefix(module + "/")
        for target in targets
        if target == module or target.startswith(module + "/")
    ]


def _match_module(
    target: str, module_set: set[str], anchored: bool = False
) -> tuple[str | None, int]:
    """An anchored name (a Python import, a Go path under its go.mod) is local
    only when it starts with a module: ``alembic.runtime`` is not ``runtime``."""
    cleaned = target.lstrip("./")
    tokens = [tok for tok in re.split(r"[/.:\s]+", cleaned) if tok]
    for idx, token in enumerate(tokens[:1] if anchored else tokens):
        if token in module_set:
            return token, len(tokens) - idx - 1
    return None, 0


def _count_lines(text: str) -> tuple[int, int]:
    code = 0
    forward = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "//", "/*", "*")):
            continue
        code += 1
        if (
            PY_IMPORT_RE.match(line)
            or JS_IMPORT_RE.search(line)
            or FORWARD_RE.match(line)
        ):
            forward += 1
    return code, forward


def _has_flag_smell(params: str) -> bool:
    """Flag >=2 positional bool params or >=3 total bool params (ignore 2 kw-only options)."""
    positional = 0
    total = 0
    in_kwonly = False
    for raw in params.split(","):
        part = raw.strip()
        if part == "*":
            in_kwonly = True
            continue
        if BOOL_FLAG_RE.search(part):
            total += 1
            if not in_kwonly:
                positional += 1
    return positional >= 2 or total >= 3


def _count_design_signals(text: str) -> tuple[int, int, list[str]]:
    classes = 0
    abstracts = 0
    flag_names: list[str] = []
    for line in text.splitlines():
        if CLASS_RE.match(line):
            classes += 1
            if ABSTRACT_RE.match(line):
                abstracts += 1
        func_match = FUNC_DEF_RE.match(line)
        if func_match:
            name = func_match.group(1) or func_match.group(3) or "fn"
            params = func_match.group(2) or func_match.group(4) or ""
            if _has_flag_smell(params):
                flag_names.append(name)
    return classes, abstracts, flag_names


def _find_folder_smells(
    base: pathlib.Path, paths: list[pathlib.Path]
) -> list[FolderSmell]:
    counts: dict[str, int] = {}
    smells: list[FolderSmell] = []
    seen_bags: set[str] = set()
    seen_deep: set[str] = set()

    for path in paths:
        rel = path.relative_to(base)
        folder = rel.parent.as_posix()
        counts[folder] = counts.get(folder, 0) + 1
        depth = len(rel.parts) - 1
        if depth > 4 and folder not in seen_deep:
            seen_deep.add(folder)
            smells.append(FolderSmell(folder, "deep_tree", f"depth {depth} (>4)"))
        for idx, part in enumerate(rel.parts[:-1]):
            bag_path = "/".join(rel.parts[: idx + 1])
            if part.lower() in GRAB_BAG_NAMES and bag_path not in seen_bags:
                seen_bags.add(bag_path)
                smells.append(
                    FolderSmell(bag_path, "grab_bag", f"grab-bag folder '{part}'")
                )

    for folder, count in sorted(counts.items()):
        if count > 10:
            smells.append(FolderSmell(folder, "crowded", f"{count} files (>10)"))
    return smells
