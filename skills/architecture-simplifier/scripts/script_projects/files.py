"""The scanned script files, and the JSON files that say how to reach them."""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Optional

from .syntax import COMMENT, STRING

SCRIPT_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
# TypeScript looks for its own files first, so a compiled copy never wins.
_LOOKUP = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")
DECLARATIONS = (".d.ts", ".d.mts", ".d.cts")
# ``./x.js`` names the source ``x.ts`` that the compiler turns into it.
_WRITTEN_AS = {
    ".js": (".ts", ".tsx"),
    ".jsx": (".tsx", ".ts"),
    ".mjs": (".mts",),
    ".cjs": (".cts",),
}
_CODE_SUFFIXES = ("", ".vue", ".svelte", ".astro", ".mdx", *SCRIPT_SUFFIXES)
_GLOB_PART = re.compile(r"\*\*/|\*\*|\*|\?|\{[^{}]*\}|[^*?{]+|\{")
_GLOB_MEANS = {"**/": "(?:[^/]+/)*", "**": ".*", "*": "[^/]*", "?": "[^/]"}

_POSSIBLE = re.compile(r"(?!/|\.\.(?:/|$))(?:[^/\0]{0,250}/)*[^/\0]{0,250}")

# A repository path, ``OUTSIDE`` for something real without scanned code, or None.
Found = Optional[str]
OUTSIDE = ""


def above(folder: str) -> Iterator[str]:
    """A folder and every folder above it, as paths below the repository."""
    while folder:
        yield folder
        folder = posixpath.dirname(folder)
    yield ""


def joined(*parts: str) -> str:
    """A repository path without dots. The repository itself is an empty path."""
    path = posixpath.normpath(posixpath.join(*parts))
    return "" if path == "." else path


def plain_json(text: str) -> str:
    """A tsconfig may hold comments and trailing commas, which JSON refuses."""
    kept = re.sub(
        rf"({STRING})|{COMMENT}", lambda found: found[1] or " ", text, flags=re.DOTALL
    )
    return re.sub(rf"({STRING})|,(?=\s*[}}\]])", lambda found: found[1] or "", kept)


def glob_pattern(text: str) -> str:
    """A glob such as ``packages/*`` or ``src/**/*.ts`` as a regular expression."""

    def meaning(part: str) -> str:
        if len(part) > 1 and part.startswith("{"):
            return f"(?:{'|'.join(map(glob_pattern, part[1:-1].split(',')))})"
        return _GLOB_MEANS.get(part) or re.escape(part)

    return "".join(meaning(found[0]) for found in _GLOB_PART.finditer(text))


def best_key(keys: list[str], target: str) -> tuple[str, str]:
    """The key that names a target, and the text its ``*`` stands for. An exact
    key wins, then the pattern with the longest start."""
    if target in keys:
        return target, ""
    for key in sorted(keys, key=lambda k: -len(k.partition("*")[0])):
        start, star, end = key.partition("*")
        room = len(target) - len(end)
        fits = target.startswith(start) and target.endswith(end)
        if star and fits and room >= len(start):
            return key, target[len(start) : room]
    return "", ""


class Tree:
    """Finds a scanned file for a path, and reads each JSON file once."""

    def __init__(self, files: set[str], root: Path | None, home: str) -> None:
        self.files = files
        self.root = root
        self.home = home
        self.folders = {
            folder for name in files for folder in above(posixpath.dirname(name))
        }
        self.gaps: dict[str, None] = {}  # In the order found, each one once.
        self._read: dict[str, dict[str, Any] | None] = {}

    def path(self, name: str) -> Path | None:
        """The place on disk, or None for a path that leaves the repository. A name
        that no disk accepts, such as a data address, has no place either."""
        if self.root is None or not _POSSIBLE.fullmatch(name):
            return None
        return self.root / name

    def is_file(self, name: str) -> bool:
        path = self.path(name)
        return path is not None and path.is_file()

    def text(self, name: str) -> str:
        """The text of a project file, or nothing without the file."""
        path = self.path(name)
        if path is None or not path.is_file():
            return ""
        return path.read_text(encoding="utf-8", errors="replace")

    def report(self, gap: str) -> None:
        self.gaps[gap] = None

    def load(self, name: str) -> dict[str, Any] | None:
        """A JSON object, or None without the file. A broken file is a gap."""
        if name not in self._read:
            self._read[name] = self._parse(name) if self.is_file(name) else None
        return self._read[name]

    def _parse(self, name: str) -> dict[str, Any]:
        path = self.path(name)
        assert path is not None
        try:
            data = json.loads(plain_json(path.read_text(encoding="utf-8-sig")))
        except (ValueError, OSError, RecursionError):
            data = None
        if isinstance(data, dict):
            return data
        self.report(name)
        return {}

    def file(self, path: str) -> str | None:
        """The scanned file that a path means, with or without its suffix."""
        stem, suffix = posixpath.splitext(path)
        names = [stem + written for written in _WRITTEN_AS.get(suffix, ())]
        names += [path, *(path + suffix for suffix in (*_LOOKUP, *DECLARATIONS))]
        if suffix in _WRITTEN_AS:
            names += [stem + declared for declared in DECLARATIONS]
        return next((name for name in names if name in self.files), None)

    def file_or_index(self, path: str) -> str | None:
        return self.file(path) or self.file(joined(path, "index"))

    def outside(self, path: str) -> str | None:
        """A style sheet, a picture or an installed package has no edge to miss."""
        place = self.path(path)
        if place is None or not place.exists():
            return None
        installed = "node_modules" in path.split("/")
        return OUTSIDE if installed or not holds_code(path) else None


def holds_code(path: str) -> bool:
    return posixpath.splitext(path)[1].lower() in _CODE_SUFFIXES
