"""Host-side checks for the IDs and edges in a submitted graph."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, NoReturn, Sequence

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "skills/architecture-simplifier/scripts"),
)
from arch_direct import measure

sys.path.pop(0)


def distinct_counts(graph: dict[str, list[str]]) -> dict[str, int]:
    """Count other reachable nodes once each, including on cyclic graphs."""
    counts = {}
    for origin in graph:
        seen = {origin}
        stack = [origin]
        while stack:
            for target in graph[stack.pop()]:
                if target not in seen:
                    seen.add(target)
                    stack.append(target)
        counts[origin] = len(seen) - 1
    return counts


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate field")
    return obj


def _invalid(value: str) -> NoReturn:
    raise ValueError(f"invalid JSON constant: {value}")


def _members(values: object, allowed: set[str], nested: bool) -> None:
    if not isinstance(values, list):
        raise ValueError("expected a list")
    for item in values:
        if nested and isinstance(item, list):
            _members(item, allowed, True)
        elif not isinstance(item, str) or item not in allowed:
            raise ValueError(f"unexpected path or directed edge: {item!r}")


def check(args: argparse.Namespace, imports: dict[str, list[str]]) -> None:
    data = json.loads(
        args.check.read_text(encoding="utf-8"),
        object_pairs_hook=_unique,
        parse_constant=_invalid,
    )
    if (
        not isinstance(data, dict)
        or set(args.keys) != data.keys()
        or len(args.keys) != len(data)
    ):
        raise ValueError("expected exactly the requested keys")
    if set(args.files) & set(args.edges):
        raise ValueError("choose one check per field")
    if not set(args.files + args.edges) <= data.keys():
        raise ValueError("unknown field to check")
    paths = set(imports)
    pairs = {f"{src}>{dst}" for src, deps in imports.items() for dst in deps}
    for name in args.files:
        _members(data[name], paths, True)
    for name in args.edges:
        _members(data[name], pairs, False)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--src", required=True)
    parser.add_argument("--relative-to", choices=("root", "src"), default="root")
    outputs = parser.add_mutually_exclusive_group()
    outputs.add_argument(
        "--distinct-counts",
        action="store_true",
        help="include counts of other reachable nodes per file",
    )
    outputs.add_argument("--check", type=Path, help="saved JSON object to verify")
    parser.add_argument("--keys", nargs="+", help="exact requested field names")
    parser.add_argument(
        "--files", nargs="+", default=[], help="fields with lists of file IDs"
    )
    parser.add_argument(
        "--edges", nargs="+", default=[], help="fields with importer>dependency lists"
    )
    args = parser.parse_args(argv)
    if bool(args.check) != bool(args.keys) or (
        (args.files or args.edges) and not args.check
    ):
        parser.error("use --check and --keys together for validation")
    try:
        root = args.root.resolve(strict=True)
        source = (root / args.src).resolve(strict=True)
        source.relative_to(root)
        if args.relative_to == "src":
            root = source
        report: dict[str, Any] = measure(root, str(source))
        if args.check:
            check(args, report["imports"])
            print(
                "Keys and selected identifiers verified. Check completeness separately."
            )
        else:
            if args.distinct_counts:
                report["distinct_counts"] = distinct_counts(report["imports"])
            print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
