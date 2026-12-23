"""Finds the packages of a workspace, and what a name inside one means."""

from __future__ import annotations

import os
import posixpath
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .entries import Entries
from .files import OUTSIDE, Found, Tree, above, glob_pattern, joined
from .pnpm import locked_versions, workspace_globs

DEPENDENCY_FIELDS = (
    "dependencies devDependencies peerDependencies optionalDependencies".split()
)
_PNPM = "pnpm-workspace.yaml"
FOLDER_LINKS = ("file:", "link:", "portal:")
_NODE_MODULES = frozenset(
    "assert async_hooks buffer child_process cluster console constants crypto dgram "
    "diagnostics_channel dns domain events fs http http2 https inspector module net os "
    "path perf_hooks process punycode querystring readline repl stream string_decoder "
    "sys timers tls trace_events tty url util v8 vm wasi worker_threads zlib".split()
)


def split_name(target: str) -> tuple[str, str]:
    """``@scope/name/sub/path`` as the package name and the path inside it."""
    parts = target.split("/")
    size = 2 if target.startswith("@") else 1
    return "/".join(parts[:size]), "/".join(parts[size:])


class Packages:
    """The local package that a name means, seen from the file that imports it."""

    def __init__(self, tree: Tree) -> None:
        self.tree = tree
        self.entries = Entries(tree)
        self._homes: dict[tuple[str, str], str | None] = {}
        self._workspaces: dict[str, dict[str, str]] = {}
        self._locks: dict[str, dict[tuple[str, str], str]] = {}

    def find(self, source: str, target: str, conditions: tuple[str, ...]) -> Found:
        """The file that a package name or a ``#name`` leads to."""
        if target.startswith("#"):
            return self._own_import(source, target, conditions)
        name, inside = split_name(target)
        folder = self.folder(source, name)
        if folder is None:
            return None
        found = self.entries.find(folder, inside, conditions)
        if found is None and not self._in_scan(folder):
            return OUTSIDE
        return found

    def _in_scan(self, folder: str) -> bool:
        home = self.tree.home
        return folder in above(home) or home in above(folder)

    def _own_import(
        self, source: str, target: str, conditions: tuple[str, ...]
    ) -> Found:
        folder = self._closest(source)
        for place in self.entries.own_imports(folder, target, conditions):
            if place.startswith("."):
                found = self.entries.first(folder, [place])
            elif self.is_outside(source, place):
                found = OUTSIDE
            else:
                found = self.find(source, place, conditions)
            if found is not None:
                return found
        return None

    def _manifests(self, source: str) -> Iterator[tuple[str, dict[str, Any]]]:
        """Every package.json above a file, the closest first."""
        for folder in above(posixpath.dirname(source)):
            data = self.tree.load(joined(folder, "package.json"))
            if data is not None:
                yield folder, data

    def _closest(self, source: str) -> str:
        return next((folder for folder, _ in self._manifests(source)), "")

    def folder(self, source: str, name: str) -> str | None:
        """The folder of a local package, or None when the name is not local."""
        key = (posixpath.dirname(source), name)
        if key not in self._homes:
            self._homes[key] = self._home_of(source, name)
        return self._homes[key]

    def _home_of(self, source: str, name: str) -> str | None:
        for folder, data in self._manifests(source):
            if data.get("name") == name and "exports" in data:
                return folder  # A package can import itself by name.
            break
        home, wanted = self._declared(source, name)
        place = self._locked(home, name)
        for prefix in FOLDER_LINKS:
            if place is None and wanted.startswith(prefix):
                place = joined(home, wanted[len(prefix) :])
        if place is not None:
            is_package = self.tree.is_file(joined(place, "package.json"))
            return place if is_package else None
        if wanted.startswith("npm:"):
            return None  # Another package under this name, from the registry.
        return self._member(source, name, wanted)

    def _member(self, source: str, name: str, wanted: str) -> str | None:
        member = self._named(source, name)
        if not wanted and self._is_strict(source):
            return None  # pnpm links only what a package.json asks for.
        if not member or wanted.startswith("workspace:"):
            return member or None
        installed = self._installed(source, name)
        if installed is not None:
            return member if installed == member else None
        manifest = self.tree.load(joined(member, "package.json")) or {}
        return member if _accepts(wanted, str(manifest.get("version", ""))) else None

    def _named(self, source: str, name: str) -> str | None:
        """The workspace package of this name. An empty answer means several."""
        return next(
            (found[name] for found in self._around(source) if name in found), None
        )

    def _is_strict(self, source: str) -> bool:
        folders = above(posixpath.dirname(source))
        return any(self.tree.is_file(joined(top, _PNPM)) for top in folders)

    def _locked(self, home: str, name: str) -> str | None:
        """The folder that pnpm's lockfile links, which no guess from versions can
        beat. A package from a registry has no folder here."""
        for top in above(home):
            if top not in self._locks:
                text = self.tree.text(joined(top, "pnpm-lock.yaml"))
                self._locks[top] = locked_versions(text)
            importer = posixpath.relpath(home or ".", top or ".")
            if found := self._locks[top].get((importer, name)):
                kind, _, place = found.partition("(")[0].rpartition(":")
                if kind == "link":
                    return joined(home, place)
                return joined(top, place) if kind.endswith("file") else "node_modules"
        return None

    def _declared(self, source: str, name: str) -> tuple[str, str]:
        """Which package.json asks for a name, and the version it wants."""
        for folder, data in self._manifests(source):
            for field in DEPENDENCY_FIELDS:
                listed = data.get(field)
                if isinstance(listed, dict) and name in listed:
                    return folder, str(listed[name])
        return "", ""

    def _installed(self, source: str, name: str) -> str | None:
        """Where the installed copy really lives. A workspace links to its source."""
        for folder in above(posixpath.dirname(source)):
            place = self.tree.path(joined(folder, "node_modules", name))
            if place is not None and place.is_dir():
                real = os.path.relpath(os.path.realpath(place), str(self.tree.root))
                return joined(real.replace(os.sep, "/"))
        return None

    def is_known(self, source: str, name: str) -> bool:
        """A name that the workspace itself promises, so a dead end is a gap."""
        if self.folder(source, name) is not None:
            return True
        wanted = self._declared(source, name)[1]
        if wanted.startswith("workspace:"):
            return any(self._around(source))
        return not wanted and self._named(source, name) is not None

    def is_outside(self, source: str, target: str) -> bool:
        """Node's own modules, and packages that are declared or installed."""
        name = split_name(target)[0]
        if ":" in target or name in _NODE_MODULES:
            return True
        if self.is_known(source, name):
            return False
        types = "@types/" + name.lstrip("@").replace("/", "__")
        return bool(
            self._declared(source, name)[1]
            or self._installed(source, name)
            or self._installed(source, types)
        )

    def config(self, folder: str, spelled: str) -> str | None:
        """The config file that ``extends`` takes from a package."""
        name, inside = split_name(spelled)
        source = joined(folder, "tsconfig.json")
        place = self.folder(source, name)
        place = self._installed(source, name) if place is None else place
        if place is None:
            return None
        return self.entries.config(place, inside)

    def _around(self, source: str) -> Iterator[dict[str, str]]:
        """The packages of each workspace that a file belongs to, by name. A folder
        that the workspace leaves out is a project of its own."""
        named = (folder for folder, data in self._manifests(source) if "name" in data)
        own = next(named, None)
        for top in above(posixpath.dirname(source)):
            if top not in self._workspaces:
                self._workspaces[top] = self._members(top)
            members = self._workspaces[top]
            if own in (None, top, *members.values()) and members:
                yield members

    def _members(self, top: str) -> dict[str, str]:
        """Names and folders. A name that two packages claim leads nowhere."""
        patterns = [text.replace("./", "") for text in self._patterns(top)]
        start = self.tree.path(top)
        if not patterns or start is None:
            return {}
        refused = _refused(patterns)
        members: dict[str, str] = {}
        for pattern in patterns:
            for place in _folders(start, joined(pattern).split("/")):
                manifest = joined(place.relative_to(start).as_posix(), "package.json")
                if refused.fullmatch(manifest):
                    continue
                name = (self.tree.load(joined(top, manifest)) or {}).get("name")
                folder = posixpath.dirname(joined(top, manifest))
                if name and members.setdefault(name, folder) != folder:
                    members[name] = ""
        return members

    def _patterns(self, top: str) -> list[str]:
        """The globs of a workspace, from pnpm, npm, yarn or lerna."""
        listed = self.tree.text(joined(top, _PNPM))
        if listed:
            return workspace_globs(listed)
        found = (self.tree.load(joined(top, "package.json")) or {}).get("workspaces")
        if isinstance(found, dict):
            found = found.get("packages")
        if not found:
            found = (self.tree.load(joined(top, "lerna.json")) or {}).get("packages")
        return [str(item) for item in found] if isinstance(found, list) else []


def _refused(patterns: list[str]) -> re.Pattern[str]:
    """The manifests that a pattern such as ``!**/test/**`` leaves out."""
    rules = [
        joined(text[1:], "package.json") for text in patterns if text.startswith("!")
    ]
    return re.compile("|".join(map(glob_pattern, rules)) or "(?!)")


def _folders(folder: Path, parts: list[str]) -> Iterator[Path]:
    """The folders that a glob names."""
    if not parts:
        yield folder
        return
    part, rest = parts[0], parts[1:]
    if part == "**":
        yield from _folders(folder, rest)
        rest = parts
    for child in _children(folder, part):
        yield from _folders(child, rest)


def _children(folder: Path, part: str) -> list[Path]:
    """The matching folders in a folder. Hidden ones need a dot in the pattern."""
    matches = re.compile(glob_pattern(part)).fullmatch
    return [
        child
        for child in sorted(folder.iterdir())
        if matches(child.name)
        and child.name != "node_modules"
        and (part.startswith(".") or not child.name.startswith("."))
        and child.is_dir()
        and not child.is_symlink()
    ]


def _accepts(wanted: str, version: str) -> bool:
    """Whether a version range can mean the local copy, judged by its first number."""
    first = re.match(r"[\^~=v]*(\d+)", wanted)
    own = re.match(r"\d+", version)
    return not (first and own) or first[1] == own[0]
