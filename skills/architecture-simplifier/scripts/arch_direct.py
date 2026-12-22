"""Read-only file graph for a single Python import root."""

from __future__ import annotations

import argparse
import json
import tokenize
from collections import Counter
from pathlib import Path
from typing import Sequence

from arch_graph import find_cycles
from arch_imports import PythonImports
from arch_scan import RULE_SKIP_DIRS, walk_code


def _index(root: Path, source: Path) -> dict[str, str]:
    index: dict[str, str] = {}
    for path in walk_code(source, RULE_SKIP_DIRS):
        if path.is_symlink():
            raise ValueError(f"Review link before scanning: {path}")
        if not path.is_file() or path.suffix != ".py":
            continue
        parts = path.relative_to(source).with_suffix("").parts
        key = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        if key in index:
            raise ValueError(f"ambiguous Python module: {key}")
        index[key] = path.relative_to(root).as_posix()
    if not index:
        raise ValueError("No Python files under the supplied source root")
    return index


def measure(root: Path, src: str) -> dict[str, object]:
    root = root.resolve(strict=True)
    source = (root / src).resolve(strict=True)
    source.relative_to(root)
    index = _index(root, source)
    imports: dict[str, list[str]] = {}
    for filename in index.values():
        path = root / filename
        visitor = PythonImports(
            path.relative_to(source).as_posix(), "", index, direct=True
        )
        with tokenize.open(path) as handle:
            visitor.read(handle.read())
        if visitor.failed:
            raise ValueError(f"Cannot parse {filename}")
        imports[filename] = sorted(visitor.files - {filename})
    edges = [(a, b) for a, targets in imports.items() for b in targets]
    counts = Counter(b for _, b in edges)
    return {
        "imports": imports,
        "edge_count": len(edges),
        "incoming": {name: counts[name] for name in imports},
        "components": find_cycles(tuple(imports), edges),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    flags = (
        ("--root", "Repository root directory."),
        ("--src", "The Python import root, inside the repository."),
    )
    for flag, help_text in flags:
        parser.add_argument(flag, required=True, help=help_text)
    args = parser.parse_args(argv)
    try:
        report = measure(Path(args.root), args.src)
    except (OSError, SyntaxError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
