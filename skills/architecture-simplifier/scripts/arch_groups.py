#!/usr/bin/env python3
"""Suggest sub-folders for a crowded folder from how its files connect.

Four kinds of connection count: one file imports the other, the same files
import both, both change in the same commits, and both names start alike.
A suggestion is a lead. Read the files before you move them.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from itertools import combinations
from pathlib import Path

from arch_scan import ScanResult, scan_repository

IMPORTS = "imports"
USERS = "same users"
COMMITS = "same commits"
NAMES = "names"
# Names only break ties: alike names often sit in unrelated files.
WEIGHTS = {IMPORTS: 1.0, COMMITS: 0.8, USERS: 0.6, NAMES: 0.3}

DEFAULT_LIMIT = 10
SHOWN_GROUPS = 5
MIN_SCORE = 0.3
MIN_SHARED = 0.5
MIN_SHARED_COMMITS = 3
MAX_COMMITS = 500
MAX_FILES_PER_COMMIT = 30
MIN_HUB_USERS = 6
HUB_SHARE = 0.2
ENTRY_FILES = ("__init__", "index")

Pair = tuple[str, str]
Links = dict[Pair, dict[str, float]]
Imports = Mapping[str, Iterable[str]]


@dataclass(frozen=True)
class Group:
    """Files that belong together, and how many pairs each connection links."""

    name: str
    centre: str
    files: tuple[str, ...]
    links: dict[str, int]


@dataclass(frozen=True)
class FolderPlan:
    """What would move out of one folder, and what would stay in it."""

    folder: str
    count: int
    groups: tuple[Group, ...]
    shared: tuple[str, ...]
    loose: tuple[str, ...]


def pair(left: str, right: str) -> Pair:
    return (left, right) if left < right else (right, left)


def name_words(path: str) -> list[str]:
    stem = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", Path(path).stem)
    return [word for word in re.split(r"[^A-Za-z0-9]+", stem.lower()) if word]


def file_imports(root: Path, scan: ScanResult, folder: str) -> dict[str, set[str]]:
    """Each file's local imports. Python files in a folder that is no package
    import their neighbours by bare name, so that folder is also read alone."""
    found = {source.rel_path: set(source.file_imports) for source in scan.files}
    home = Path(scan.source_root) / folder
    if folder != "." and not (root / home / "__init__.py").is_file():
        prefix = Path(folder)
        for source in scan_repository(root, home.as_posix()).files:
            path = (prefix / source.rel_path).as_posix()
            near = {(prefix / target).as_posix() for target in source.file_imports}
            found.setdefault(path, set()).update(near)
    return found


def importers(imports: Imports) -> dict[str, set[str]]:
    users: dict[str, set[str]] = defaultdict(set)
    for source, targets in imports.items():
        for target in targets:
            users[target].add(source)
    return users


def import_links(imports: Imports, files: set[str]) -> dict[Pair, float]:
    return {
        pair(source, target): 1.0
        for source in files
        for target in imports.get(source, ())
        if target in files and target != source
    }


def user_links(users: Mapping[str, set[str]], files: set[str]) -> dict[Pair, float]:
    links = {}
    for left, right in combinations(sorted(files), 2):
        both = users.get(left, set()) & users.get(right, set())
        either = users.get(left, set()) | users.get(right, set())
        if len(both) >= 2 and len(both) / len(either) >= MIN_SHARED:
            links[(left, right)] = len(both) / len(either)
    return links


def commit_links(commits: Iterable[set[str]], files: set[str]) -> dict[Pair, float]:
    """Pairs that change together. A sweeping commit says nothing about a pair."""
    single: Counter[str] = Counter()
    shared: Counter[Pair] = Counter()
    for commit in commits:
        touched = sorted(commit & files)
        if len(commit) <= MAX_FILES_PER_COMMIT:
            single.update(touched)
            shared.update(combinations(touched, 2))
    ratios = {
        (left, right): count / min(single[left], single[right])
        for (left, right), count in shared.items()
        if count >= MIN_SHARED_COMMITS
    }
    return {key: ratio for key, ratio in ratios.items() if ratio >= MIN_SHARED}


def name_links(files: set[str]) -> dict[Pair, float]:
    """Pairs whose names start with the same word, unless most files share it."""
    words = {path: name_words(path) for path in files}
    first = Counter(found[0] for found in words.values() if found)
    links = {}
    for left, right in combinations(sorted(files), 2):
        alike = 0
        for ours, theirs in zip(words[left], words[right]):
            if ours != theirs:
                break
            alike += 1
        common = alike == 1 and first[words[left][0]] > len(files) / 2
        if alike and not common:
            links[(left, right)] = min(1.0, alike / 2)
    return links


def combine(kinds: Mapping[str, Mapping[Pair, float]]) -> Links:
    links: Links = defaultdict(dict)
    for kind, found in kinds.items():
        for key, strength in found.items():
            links[key][kind] = strength
    return links


def merge_files(files: set[str], links: Links, limit: int) -> list[set[str]]:
    """Join the two best connected groups until none fit the limit or connect."""
    groups = {path: {path} for path in files}
    scores = {
        key: sum(WEIGHTS[kind] * strength for kind, strength in kinds.items())
        for key, kinds in links.items()
    }
    while True:
        ranked = [
            (score / (len(groups[left]) * len(groups[right])) ** 0.75, left, right)
            for (left, right), score in scores.items()
            if len(groups[left]) + len(groups[right]) <= limit
        ]
        best = max(ranked, default=(0.0, "", ""))
        if best[0] < MIN_SCORE:
            return list(groups.values())
        _, keep, gone = best
        groups[keep] |= groups.pop(gone)
        scores = _redirect(scores, gone, keep)


def _redirect(scores: dict[Pair, float], gone: str, keep: str) -> dict[Pair, float]:
    moved: dict[Pair, float] = defaultdict(float)
    for (left, right), score in scores.items():
        left = keep if left == gone else left
        right = keep if right == gone else right
        if left != right:
            moved[pair(left, right)] += score
    return moved


def topic(files: set[str], siblings: set[str]) -> str:
    """The word most files of a group share and few of the other files use."""
    inside = Counter(word for path in files for word in set(name_words(path)))
    outside = Counter(
        word for path in siblings - files for word in set(name_words(path))
    )
    others = max(1, len(siblings - files))
    ranked = [
        (count / len(files) - outside[word] / others, word)
        for word, count in inside.items()
        if count > 1 and count / len(files) >= MIN_SHARED
    ]
    best = max(ranked, default=(0.0, ""))
    return best[1] if best[0] >= MIN_SHARED else ""


def describe(files: set[str], links: Links, siblings: set[str]) -> Group:
    """Name a group, find its best connected file, and count its connections."""
    counts: Counter[str] = Counter()
    weight: Counter[str] = Counter()
    for key in combinations(sorted(files), 2):
        for kind in links.get(key, {}):
            counts[kind] += 1
            weight.update(key)
    return Group(
        name=topic(files, siblings),
        centre=max(sorted(files), key=lambda path: weight[path]),
        files=tuple(sorted(files)),
        links={kind: counts[kind] for kind in WEIGHTS if counts[kind]},
    )


def plan_files(
    folder: str,
    every: set[str],
    imports: Imports,
    commits: Iterable[set[str]],
    limit: int,
) -> FolderPlan:
    """Group ``every`` file of a folder. Files most others use stay shared."""
    users = importers(imports)
    busy = max(MIN_HUB_USERS, len(every) * HUB_SHARE)
    members = {path for path in every if Path(path).stem not in ENTRY_FILES}
    shared = {path for path in members if len(users.get(path, set()) & every) >= busy}
    files = members - shared
    links = combine(
        {
            IMPORTS: import_links(imports, files),
            USERS: user_links(users, files),
            COMMITS: commit_links(commits, files),
            NAMES: name_links(files),
        }
    )
    merged = merge_files(files, links, limit)
    groups = [describe(found, links, files) for found in merged if len(found) > 1]
    groups.sort(key=lambda group: (-len(group.files), group.files))
    loose = files - {path for group in groups for path in group.files}
    return FolderPlan(
        folder, len(every), tuple(groups), tuple(sorted(shared)), tuple(sorted(loose))
    )


def plan_folder(
    root: Path, scan: ScanResult, folder: str, limit: int, use_git: bool = True
) -> FolderPlan:
    """Group the files directly in ``folder``, a path relative to the scan root."""
    every = {f.rel_path for f in scan.files if _parent(f.rel_path) == folder}
    commits = read_commits(root, scan.source_root, folder) if use_git else []
    return plan_files(folder, every, file_imports(root, scan, folder), commits, limit)


def _parent(path: str) -> str:
    return Path(path).parent.as_posix()


def read_commits(root: Path, source_root: str, folder: str) -> list[set[str]]:
    """The files of each recent commit that touched the folder, by scan path."""
    target = (Path(source_root) / folder).as_posix()
    command = ["git", "-c", "core.quotePath=false", "log", "-n", str(MAX_COMMITS)]
    command += ["--no-merges", "--name-only", "--relative", "--full-diff"]
    command += ["--pretty=format:%x00", "--", target]
    try:
        done = subprocess.run(command, cwd=root, capture_output=True, encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    prefix = "" if source_root == "." else f"{source_root}/"
    return [
        {
            line[len(prefix) :] if line.startswith(prefix) else f"../{line}"
            for line in found
        }
        for block in done.stdout.split("\0")
        if (found := [line for line in block.splitlines() if line])
    ]


def crowded_folders(scan: ScanResult, limit: int) -> list[str]:
    counts = Counter(_parent(source.rel_path) for source in scan.files)
    return sorted(
        (folder for folder, count in counts.items() if count > limit),
        key=lambda folder: (-counts[folder], folder),
    )


def scan_for(root: Path, src: str, folder: str) -> tuple[ScanResult, str]:
    """Scan so that ``folder``, relative to the repository, is inside the scope."""
    scan = scan_repository(root, src)
    if not folder:
        return scan, ""
    target = (root / folder).resolve()
    if not _holds(root, target):
        raise ValueError(f"{folder} is outside {root}")
    if not _holds(root / scan.source_root, target):
        scan = scan_repository(root, ".")
    return scan, target.relative_to((root / scan.source_root).resolve()).as_posix()


def _holds(base: Path, target: Path) -> bool:
    base = base.resolve()
    return base == target or base in target.parents


def label(group: Group, groups: Sequence[Group]) -> str:
    """The shared word, plus the best connected file when the word is not enough."""
    around = f"around {Path(group.centre).name}"
    if not group.name:
        return around
    alone = sum(other.name == group.name for other in groups) == 1
    return group.name if alone else f"{group.name}, {around}"


def summary(plan: FolderPlan) -> str:
    """One line for the audit report, or nothing when no files connect."""
    names = [f"{label(g, plan.groups)} ({len(g.files)})" for g in plan.groups]
    more = f" and {len(names) - SHOWN_GROUPS} more" if len(names) > SHOWN_GROUPS else ""
    return ", ".join(names[:SHOWN_GROUPS]) + more


def render(plan: FolderPlan, source_root: str, limit: int) -> list[str]:
    where = (Path(source_root) / plan.folder).as_posix()
    if not plan.count:
        return [f"{where}/: no Python, JavaScript, TypeScript or Go files to group"]
    stay = plan.count - sum(len(group.files) for group in plan.groups)
    lines = [
        f"{where}/: {plan.count} files (limit {limit}), "
        f"{len(plan.groups)} suggested groups, {stay} files stay"
    ]
    for group in plan.groups:
        why = ", ".join(f"{kind} {count}" for kind, count in group.links.items())
        title = label(group, plan.groups)
        lines.append(f"  {title}: {len(group.files)} files ({why})")
        lines.append(f"    {_names(group.files)}")
    if plan.shared:
        lines.append(f"  used by many files here: {_names(plan.shared)}")
    if plan.loose:
        lines.append(f"  no clear group: {_names(plan.loose)}")
    return lines


def _names(files: Iterable[str]) -> str:
    return " ".join(Path(path).name for path in files)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="arch_groups", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--src", default="", help="Optional source subdirectory.")
    parser.add_argument("--folder", default="", help="One folder to group.")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--json", action="store_true", help="Print JSON instead.")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.limit < 2:
        parser.error("--limit must be at least 2")
    if not (root / args.folder).is_dir():
        parser.error(f"{args.folder} is not a folder in {root}")
    try:
        scan, folder = scan_for(root, args.src, args.folder)
    except ValueError as error:
        parser.error(str(error))
    folders = [folder] if args.folder else crowded_folders(scan, args.limit)
    plans = [plan_folder(root, scan, name, args.limit) for name in folders]
    if args.json:
        print(json.dumps([asdict(plan) for plan in plans], indent=2))
        return 0
    for plan in plans:
        print("\n".join(render(plan, scan.source_root, args.limit)))
    print(f"ARCH_GROUPS={sum(len(plan.groups) for plan in plans)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
