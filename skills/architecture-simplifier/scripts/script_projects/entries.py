"""Follows a package.json to the source file behind its public names."""

from __future__ import annotations

import posixpath
import re
from typing import Any

from .files import (
    DECLARATIONS,
    OUTSIDE,
    Found,
    Tree,
    above,
    best_key,
    holds_code,
    joined,
)

# What TypeScript follows for a name, in the order that the package lists them.
STANDARD = ("types", "default")
# Fields of a package without ``exports``. ``source`` names the source outright.
MAIN_FIELDS = ("source", "types", "typings", "main", "module")
OUTPUT_FOLDERS = frozenset(
    "dist build lib out output es esm cjs umd mjs commonjs module modern legacy types "
    "typings declarations dts".split()
)
_FORMAT = r"cjs|mjs|esm|es|umd|iife|min|modern|module|legacy|legacy-esm|prod|production"
_STEM = re.compile(rf"(?:\.(?:{_FORMAT}))*(?:\.d)?\.[cm]?[jt]sx?$")


def _leaves(value: Any, conditions: tuple[str, ...] | None) -> list[str]:
    """The files that a target can mean. No conditions means that all are open."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [leaf for item in value for leaf in _leaves(item, conditions)]
    if not isinstance(value, dict):
        return []
    return [
        leaf
        for key, item in value.items()
        if _is_open(key, conditions)
        for leaf in _leaves(item, conditions)
    ]


def _is_open(key: str, conditions: tuple[str, ...] | None) -> bool:
    return conditions is None or key in conditions or key.startswith("types@")


def _chosen(
    table: dict[str, Any], target: str, conditions: tuple[str, ...]
) -> tuple[list[str], list[str]]:
    """What a name means under the usual conditions, and under any other. A target
    names its file in full, so one without a suffix leads nowhere."""
    key, part = best_key(list(table), target)
    usual = _leaves(table.get(key), (*STANDARD, *conditions))
    others = [leaf for leaf in _leaves(table.get(key), None) if leaf not in usual]
    first, second = (
        [
            leaf.replace("*", part)
            for leaf in leaves
            if not leaf.startswith(".")
            or posixpath.splitext(leaf.replace("*", part))[1]
        ]
        for leaves in (usual, others)
    )
    return first, second


class Entries:
    def __init__(self, tree: Tree) -> None:
        self.tree = tree

    def _manifest(self, folder: str) -> dict[str, Any]:
        return self.tree.load(joined(folder, "package.json")) or {}

    def _exports(self, folder: str) -> dict[str, Any]:
        """``exports`` by subpath, also when it only describes the package itself."""
        found = self._manifest(folder).get("exports")
        if found is None:
            return {}
        if isinstance(found, dict) and any(key.startswith(".") for key in found):
            return found
        return {".": found}

    def find(self, folder: str, inside: str, conditions: tuple[str, ...]) -> Found:
        """The source of ``package`` or ``package/inside``."""
        exports = self._exports(folder)
        if not exports:
            return self.path(folder, inside) if inside else self.main(folder)
        name = joined(".", inside)
        usual, others = _chosen(exports, f"./{name}" if name else ".", conditions)
        found = self.first(folder, usual)
        if found is None:
            found = self._listed(folder, others)
        if found is None and usual and not inside:
            return self._index(folder)
        return found

    def main(self, folder: str) -> Found:
        """The file behind the package's own name when it has no ``exports``."""
        data = self._manifest(folder)
        listed = [data[key] for key in MAIN_FIELDS if isinstance(data.get(key), str)]
        found = self.first(folder, listed)
        if found is None and listed:
            return self._index(folder)
        return found or self.tree.file(joined(folder, "index"))

    def _index(self, folder: str) -> str | None:
        places = (joined(folder, "src/index"), joined(folder, "index"))
        return next(filter(None, map(self.tree.file, places)), None)

    def path(self, folder: str, inside: str) -> Found:
        """A plain path below a folder: a file, a nested package or an index."""
        place = joined(folder, inside)
        found = self.tree.file(place)
        if found is None and self.tree.is_file(joined(place, "package.json")):
            found = self.main(place)
        if found is None:
            found = self.tree.file(joined(place, "index")) or self._from_dist(place)
        return self.tree.outside(place) if found is None else found

    def _from_dist(self, place: str) -> str | None:
        """``dist`` holds nothing but build output, also when a path names it."""
        for folder in above(posixpath.dirname(place)):
            if self.tree.is_file(joined(folder, "package.json")):
                inside = posixpath.relpath(place, folder or ".")
                is_built = inside.startswith("dist/")
                return self._built_from(folder, inside) if is_built else None
        return None

    def own_imports(
        self, folder: str, target: str, conditions: tuple[str, ...]
    ) -> list[str]:
        """What a ``#name`` means in the package.json of the importing file."""
        table = self._manifest(folder).get("imports")
        usual, _ = _chosen(table if isinstance(table, dict) else {}, target, conditions)
        return [place for place in usual if not place.startswith("#")]

    def _listed(self, folder: str, targets: list[str]) -> str | None:
        found = (self.tree.file(joined(folder, target)) for target in targets)
        return next(filter(None, found), None)

    def first(self, folder: str, targets: list[str]) -> Found:
        """The first target with a source. A declaration file only fills in."""
        declared: str | None = None
        for target in targets:
            found = self.tree.file(joined(folder, target))
            found = found or self._built_from(folder, target)
            if found and not found.endswith(DECLARATIONS):
                return found
            declared = declared or found
        if declared is None and any(not holds_code(target) for target in targets):
            return OUTSIDE
        return declared

    def _built_from(self, folder: str, target: str) -> str | None:
        """The source of a build output that is not scanned: ``dist/esm/x.js`` can
        come from ``src/x.ts`` or ``x.ts``."""
        parts = joined(_STEM.sub("", target)).split("/")
        while parts:
            for home in ("src", ""):
                found = self.tree.file_or_index(joined(folder, home, *parts))
                if found and not found.endswith(DECLARATIONS):
                    return found
            if parts[0] not in OUTPUT_FOLDERS:
                return None
            parts = parts[1:]
        return None

    def config(self, folder: str, inside: str) -> str | None:
        """The config file that a package offers under a name."""
        name = f"./{inside}" if inside else "."
        usual, others = _chosen(self._exports(folder), name, ())
        own = self._manifest(folder).get("tsconfig")
        listed = [*usual, *others, own if isinstance(own, str) else ""]
        plain = [inside, inside + ".json", joined(inside, "tsconfig.json")]
        places = (joined(folder, place) for place in [*listed, *plain] if place)
        return next(filter(self.tree.is_file, places), None)
