"""Read-only file graph for a single Python import root."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Sequence

from arch_graph import find_cycles
from arch_imports import PythonImports


def _index(root: Path, source: Path) -> dict[str, str]:
    index: dict[str, str] = {}
    for path in sorted(source.rglob("*")):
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
        visitor.read(path.read_text(encoding="utf-8-sig"))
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


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--src", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(measure(args.root, args.src), sort_keys=True))


if __name__ == "__main__":
    main()
