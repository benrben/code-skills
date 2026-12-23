"""Reads tsconfig and jsconfig files the way the TypeScript compiler does."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Optional

from .files import Tree, above, best_key, glob_pattern, joined

CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")
FILE_LISTS = frozenset({"files", "include", "exclude"})
# TypeScript replaces this with the folder of the config that a file belongs to.
CONFIG_DIR = "${configDir}"
FindPackageConfig = Callable[[str, str], Optional[str]]


@dataclass(frozen=True)
class Settings:
    """What one config says about names, with ``extends`` already applied."""

    path: str = ""
    base: str | None = None  # Where a set ``baseUrl`` lets plain names start.
    paths: tuple[tuple[str, tuple[str, ...]], ...] = ()
    conditions: tuple[str, ...] = ("node",)
    missing: tuple[str, ...] = ()  # Packages whose config is not installed.
    references: tuple[str, ...] = ()
    files: frozenset[str] = frozenset()
    include: re.Pattern[str] = re.compile(".*")
    exclude: re.Pattern[str] = re.compile("(?!)")

    def covers(self, source: str) -> bool:
        if source in self.files:
            return True
        return bool(self.include.fullmatch(source)) and not self.exclude.fullmatch(
            source
        )

    def aliased(self, target: str) -> list[str]:
        """Where ``paths`` sends a name, in the order that TypeScript tries."""
        table = dict(self.paths)
        key, part = best_key(list(table), target)
        return [joined(place.replace("*", part)) for place in table.get(key, ())]

    def places(self, target: str) -> list[str]:
        """Where a plain name can live. A path alias wins over ``baseUrl``."""
        based = [] if self.base is None else [joined(self.base, target)]
        return self.aliased(target) or based


class Configs:
    """The config that decides what a name means in each file."""

    def __init__(self, tree: Tree, find_package_config: FindPackageConfig) -> None:
        self.tree = tree
        self.find_package_config = find_package_config
        self._folders: dict[str, str] = {}
        self._loaded: dict[str, Settings] = {}
        self._chosen: dict[str, Settings] = {}

    def settings_for(self, source: str) -> Settings:
        if source not in self._chosen:
            self._chosen[source] = self._choose(source)
        return self._chosen[source]

    def _choose(self, source: str) -> Settings:
        """The closest config that covers the file, else the closest config."""
        near = [
            self._load(path)
            for folder in above(posixpath.dirname(source))
            if (path := self._in_folder(folder))
        ]
        owners = (self._owner(settings, source, set()) for settings in near)
        return next(filter(None, owners), near[0] if near else Settings())

    def _in_folder(self, folder: str) -> str:
        if folder not in self._folders:
            names = (joined(folder, name) for name in CONFIG_NAMES)
            self._folders[folder] = next(filter(self.tree.is_file, names), "")
        return self._folders[folder]

    def _owner(
        self, settings: Settings, source: str, seen: set[str]
    ) -> Settings | None:
        """A config whose files live in the configs it refers to, as in Vite."""
        if settings.path in seen:
            return None
        seen.add(settings.path)
        if settings.covers(source):
            return settings
        parts = (
            self._owner(self._load(path), source, seen) for path in settings.references
        )
        return next(filter(None, parts), None)

    def _load(self, path: str) -> Settings:
        if path not in self._loaded:
            try:
                self._loaded[path] = self._settings(path)
            except (AttributeError, TypeError, ValueError):
                self.tree.report(path)
                self._loaded[path] = Settings(path)
        return self._loaded[path]

    def _settings(self, path: str) -> Settings:
        folder = posixpath.dirname(path)
        merged = self._merged(path, ())
        base = merged.get("baseUrl")
        home, paths = merged.get("paths") or ("", {})
        if base is not None:
            home = base
        data = self.tree.load(path) or {}
        return Settings(
            path=path,
            base=None if base is None else _placed(folder, base),
            paths=tuple(
                (key, tuple(_placed(folder, _located(home, place)) for place in places))
                for key, places in paths.items()
            ),
            conditions=_conditions(merged),
            missing=tuple(merged["missing"]),
            references=tuple(self._references(folder, data.get("references") or [])),
            files=frozenset(_listed(folder, merged, "files")),
            include=_included(folder, merged),
            exclude=_any_of(
                name + "{,/**}" for name in _listed(folder, merged, "exclude")
            ),
        )

    def _references(self, folder: str, listed: list[dict[str, str]]) -> Iterator[str]:
        for item in listed:
            place = joined(folder, item["path"])
            nested = joined(place, "tsconfig.json")
            yield nested if self.tree.is_file(nested) else place

    def _merged(self, path: str, children: tuple[str, ...]) -> dict[str, Any]:
        """The options of a config over those it extends, where later wins. Each
        path stays relative to the config that defines it."""
        data = self.tree.load(path) or {}
        folder = posixpath.dirname(path)
        merged: dict[str, Any] = {}
        parents = data.get("extends") or []
        for name in [parents] if isinstance(parents, str) else parents:
            parent = self._parent(path, name)
            if parent is None:
                merged["missing"] = [*merged.get("missing", ()), f"{path} -> {name}"]
            elif parent and parent not in (path, *children):
                _layer(merged, self._merged(parent, (*children, path)))
        _layer(merged, _own_options(folder, data))
        return merged

    def _parent(self, path: str, name: str) -> str | None:
        """The config that ``extends`` names. A missing project file is a sure gap
        (an empty answer). A package that is not installed may not matter."""
        folder = posixpath.dirname(path)
        if not name.startswith((".", "/")):
            return self.find_package_config(folder, name)
        place = joined(folder, name)
        for found in (place, place + ".json"):
            if self.tree.is_file(found):
                return found
        self.tree.report(f"{path} -> {name}")
        return ""


def _layer(merged: dict[str, Any], options: dict[str, Any]) -> None:
    """``paths`` is replaced whole, so an earlier missing package stops mattering."""
    if "paths" in options:
        merged.pop("missing", None)
    missing = [*merged.get("missing", ()), *options.get("missing", ())]
    merged.update(options)
    merged["missing"] = missing


def _own_options(folder: str, data: dict[str, Any]) -> dict[str, Any]:
    options = data.get("compilerOptions") or {}
    kept = ("customConditions", "moduleResolution")
    found: dict[str, Any] = {key: options[key] for key in kept if key in options}
    if "baseUrl" in options:
        base = options["baseUrl"]
        found["baseUrl"] = None if base is None else _located(folder, base)
    if "paths" in options:
        found["paths"] = (folder, _checked_paths(options["paths"] or {}))
    for key in FILE_LISTS.intersection(data):
        found[key] = [_located(folder, name) for name in data[key]]
    return found


def _conditions(merged: dict[str, Any]) -> tuple[str, ...]:
    """A bundler does not follow what a package offers to Node alone."""
    is_bundler = str(merged.get("moduleResolution")).lower() == "bundler"
    own = tuple(merged.get("customConditions") or ())
    return own if is_bundler else ("node", *own)


def _checked_paths(paths: dict[str, list[str]]) -> dict[str, list[str]]:
    for pattern, places in paths.items():
        if not isinstance(places, list) or pattern.count("*") > 1:
            raise ValueError("invalid paths")
    return paths


def _located(folder: str, name: str) -> str:
    return name if name.startswith(CONFIG_DIR) else joined(folder, name)


def _placed(folder: str, name: str) -> str:
    return joined(name.replace(CONFIG_DIR, folder or "."))


def _listed(folder: str, merged: dict[str, Any], key: str) -> list[str]:
    return [_placed(folder, name) for name in merged.get(key) or ()]


def _included(folder: str, merged: dict[str, Any]) -> re.Pattern[str]:
    """Without ``include`` and ``files``, a config covers all that is below it."""
    if merged.get("include") is None and merged.get("files") is None:
        return _any_of(iter([joined(folder, "**/*")]))
    names = _listed(folder, merged, "include")
    return _any_of(_whole_folder(name, folder) for name in names)


def _whole_folder(name: str, home: str) -> str:
    """``src`` in ``include`` means every file below it, and so does ``.``."""
    is_file = name != home and re.search(r"[.*?]", posixpath.basename(name))
    return name if is_file else joined(name, "**/*")


def _any_of(globs: Iterator[str]) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{glob_pattern(text)})" for text in globs) or "(?!)")
