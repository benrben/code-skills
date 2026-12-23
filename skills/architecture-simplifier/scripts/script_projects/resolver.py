"""Finds the scanned file that a JavaScript or TypeScript import names."""

from __future__ import annotations

import posixpath
from pathlib import Path

from .configs import Configs, Settings
from .files import Found, Tree, joined
from .packages import Packages, split_name
from .syntax import runtime_imports

RELATIVE = ("./", "../")
# Names that no published package can have, so they always mean this project.
LOCAL_NAMES = ("@/", "~/", "#")


def _is_relative(target: str) -> bool:
    return target in (".", "..") or target.startswith(RELATIVE)


class ScriptResolver:
    def __init__(self, paths: set[str]) -> None:
        self.paths = paths
        self.resolved = 0
        self._connect(Tree(paths, None, ""))

    def configure(self, root: Path, base: Path) -> None:
        """Read the project's own rules for names, and list the broken ones."""
        home = joined(base.relative_to(root).as_posix())
        self._connect(Tree({joined(home, name) for name in self.paths}, root, home))
        for name in sorted(self.tree.files):
            self.configs.settings_for(name)

    def _connect(self, tree: Tree) -> None:
        self.tree = tree
        self.packages = Packages(tree)
        self.configs = Configs(tree, self.packages.config)

    @property
    def unresolved(self) -> list[str]:
        return list(self.tree.gaps)

    def _find(self, source: str, target: str, kind: str) -> Found:
        if _is_relative(target):
            return self.packages.entries.path(posixpath.dirname(source), target)
        settings = self.configs.settings_for(source)
        for place in settings.places(target):
            found = self.packages.entries.path("", place)
            if found is not None:
                return found
        return self.packages.find(source, target, (kind, *settings.conditions))

    def _report(self, rel: str, spelled: str, target: str) -> None:
        """A local name that leads nowhere is a gap. An outside package is not."""
        source = joined(self.tree.home, rel)
        gap = f"{rel} -> {spelled}"
        if _is_relative(target):
            if "node_modules" not in target.split("/"):
                self.tree.report(gap)
            return
        settings = self.configs.settings_for(source)
        if target.startswith(LOCAL_NAMES):
            self.tree.report(gap)
        elif self.packages.is_outside(source, target):
            return
        elif self._is_local(source, target, settings):
            self.tree.report(gap)
        else:
            for missing in settings.missing:
                self.tree.report(missing)

    def _is_local(self, source: str, target: str, settings: Settings) -> bool:
        """An alias, a workspace package, or a name in a scanned base folder."""
        name = split_name(target)[0]
        if settings.aliased(target) or self.packages.is_known(source, name):
            return True
        base = settings.base
        first = target.partition("/")[0]
        return base is not None and joined(base, first) in self.tree.folders

    def resolve(self, rel: str, spelled: str, kind: str) -> str | None:
        target = spelled.partition("?")[0]
        found = self._find(joined(self.tree.home, rel), target, kind)
        if found:
            self.resolved += 1
            return found[len(self.tree.home) + 1 :] if self.tree.home else found
        if found is None:
            self._report(rel, spelled, target)
        return None

    def imports(self, text: str, rel: str) -> tuple[list[str], set[str]]:
        """The names that place an import in a module, and the files it reaches."""
        targets = []
        files = set()
        for target, kind in runtime_imports(text):
            resolved = self.resolve(rel, target, kind)
            if resolved:
                files.add(resolved)
                if "/" in resolved and self._shows_its_path(rel, target):
                    targets.append(resolved.rsplit(".", 1)[0])
            elif _is_relative(target) and "node_modules" not in target:
                targets.append(target)
        return targets, files

    def _shows_its_path(self, rel: str, target: str) -> bool:
        """A package name hides the path behind it, so it is never a deep import."""
        if _is_relative(target):
            return True
        source = joined(self.tree.home, rel)
        return bool(self.configs.settings_for(source).places(target))
