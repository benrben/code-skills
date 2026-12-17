"""Folder size gate: one folder holds a limited number of production files.

In repository scope every folder over the limit fails. In an incremental scope
the gate judges the change, not the history: a folder fails when it is over the
limit and the change left it with more files than before. A folder that was
already too full and did not grow passes with a note, so files can always move
out of it step by step.

Entry files, tooling files, and database migrations are not counted, because
the language or a tool fixes their place. A project names its other folders
that must stay flat in ``folder_size.flat``.
"""

from __future__ import annotations

import dataclasses
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

import source_files
from diff_scope import ChangeSet
from gate_types import GateItem, GateOutcome, outcome_for_items, plural

KEY = "folder_size"
TITLE = "Folder size"
METRIC = "source files"
NOUN = "source file"

FIXED_PLACE = (
    "**/__init__.py*",
    "**/__main__.py",
    "**/index.*",
    "**/mod.rs",
    "**/migrations/**",
    "**/alembic/versions/**",
)

Folders = dict[str, set[str]]


@dataclasses.dataclass(frozen=True)
class FolderSize:
    """One folder's file count now and, in incremental scope, before the
    change. ``base_files`` is None in repository scope."""

    folder: str
    files: int
    base_files: int | None = None

    def violates(self, limit: int) -> bool:
        return self.files > limit and (
            self.base_files is None or self.files > self.base_files
        )

    def describe_value(self) -> str:
        if self.base_files is None:
            return str(self.files)
        return f"{self.files} (was {self.base_files})"


def parent(relative: str) -> str:
    return PurePosixPath(relative).parent.as_posix()


def shown(folder: str) -> str:
    return "./" if folder == "." else f"{folder}/"


def counted_files(
    paths: Iterable[str], source_config: Mapping[str, Any], flat: Sequence[str]
) -> Folders:
    """File names by folder, without the files whose place is fixed."""
    includes, excludes, extensions = source_files.source_settings(dict(source_config))
    folders: Folders = defaultdict(set)
    for path in paths:
        if (
            source_files.is_production_candidate(path, includes, excludes, extensions)
            and not source_files.is_tooling_path(path)
            and not source_files.matches_any(path, FIXED_PLACE)
            and not source_files.matches_any(parent(path), flat)
        ):
            folders[parent(path)].add(PurePosixPath(path).name)
    return folders


def paths_before(paths: Iterable[str], changes: ChangeSet) -> set[str]:
    """The same repository's paths before the change."""
    kept = {
        changes.base_path(path)
        for path in {*paths, *changes.files}
        if not changes.is_new_file(path)
    }
    return kept | changes.deleted


def touched_folders(changes: ChangeSet) -> set[str]:
    old = {changes.base_path(path) for path in changes.files}
    return {parent(path) for path in {*changes.files, *old, *changes.deleted}}


def moved_here(folder: str, now: Folders, before: Folders) -> int:
    """Files a new folder took from one other folder, matched by name, so a
    renamed folder is judged as the folder it was."""
    return max(
        (
            len(now[folder] & (names - now.get(other, set())))
            for other, names in before.items()
        ),
        default=0,
    )


def measure_folders(
    now: Folders, before: Folders, changes: ChangeSet
) -> list[FolderSize]:
    """Every folder in scope, fullest first."""
    if changes.incremental:
        sizes = [
            FolderSize(
                folder,
                len(now[folder]),
                len(before.get(folder, ())) or moved_here(folder, now, before),
            )
            for folder in touched_folders(changes) & set(now)
        ]
    else:
        sizes = [FolderSize(folder, len(names)) for folder, names in now.items()]
    return sorted(sizes, key=lambda size: (-size.files, size.folder))


def _summaries(
    failures: int, checked: int, limit: int, incremental: bool
) -> tuple[str, str]:
    most = plural(limit, NOUN)
    if incremental:
        return (
            f"No changed folder crossed or grew past {most} ({checked} checked).",
            f"{failures} of {plural(checked, 'changed folder')} crossed or grew "
            f"past {most}.",
        )
    return (
        f"Folders at or below {most}: {checked} of {checked}.",
        f"Folders over {most}: {failures} of {checked}.",
    )


def evaluate_folder_size(
    root: Path,
    files: Sequence[Path],
    changes: ChangeSet,
    max_files: int,
    source_config: Mapping[str, Any],
    flat: Sequence[str] = (),
) -> GateOutcome:
    """Judge the folders of every production file in the repository."""
    paths = {source_files.normalize_path(path, root) for path in files}
    now = counted_files(paths, source_config, flat)
    before = counted_files(paths_before(paths, changes), source_config, flat)
    sizes = measure_folders(now, before, changes)
    failing = [size for size in sizes if size.violates(max_files)]
    items = [
        GateItem(
            shown(size.folder), None, "", METRIC, size.describe_value(), str(max_files)
        )
        for size in failing
    ]
    passing, failed = _summaries(
        len(failing), len(sizes), max_files, changes.incremental
    )
    outcome = outcome_for_items(
        KEY,
        TITLE,
        items,
        passing,
        failed,
        measurements={"max_files": max_files, "folders_checked": len(sizes)},
    )
    outcome.details.extend(
        f"{shown(size.folder)} is over the limit ({plural(size.files, NOUN)}, limit "
        f"{max_files}) but the change did not add to it."
        for size in sizes
        if size.files > max_files and size not in failing
    )
    return outcome
