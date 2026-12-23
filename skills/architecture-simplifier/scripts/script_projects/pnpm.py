"""Reads the two pnpm files that say which packages are local, without a YAML library."""

from __future__ import annotations

import re

_LIST = re.compile(r"(?m)^packages:[ \t]*(\[[^\]]*\]|(?:[^\n]*\n(?:[ \t#-].*|$))*)")
_ITEM = re.compile(r"""(?m)(?:^\s*-|[\[,])\s*(?:"([^"]*)"|'([^']*)'|([^\s#,\]]+))""")
_IMPORTERS = re.compile(r"(?m)^importers:[ \t]*\n((?:[ \t]+[^\n]*\n|\n)*)")
# In a lockfile the depth says what a line is: an importer, a name or a version.
_LOCKED = re.compile(
    r"""(?m)^(?:  (?P<importer>[^\s:]+):.*|      (?P<name>[^\s:]+):"""
    r"""|        version: (?P<version>\S+).*)$"""
)


def workspace_globs(text: str) -> list[str]:
    """The ``packages`` list of a pnpm-workspace.yaml."""
    found = _LIST.search(text)
    items = _ITEM.finditer(found[1]) if found else ()
    return [name for item in items if (name := item[1] or item[2] or item[3])]


def locked_versions(text: str) -> dict[tuple[str, str], str]:
    """What pnpm chose for each name in each package, by folder and name."""
    chosen: dict[tuple[str, str], str] = {}
    importer = name = ""
    # A newer lockfile holds two documents, each with importers of its own.
    sections = (part[1] for part in _IMPORTERS.finditer(text))
    for line in _LOCKED.finditer("\n".join(sections)):
        if line["importer"]:
            importer = line["importer"].strip("'\"")
        elif line["name"]:
            name = line["name"].strip("'\"")
        else:
            chosen[importer, name] = line["version"].strip("'\"")
    return chosen
