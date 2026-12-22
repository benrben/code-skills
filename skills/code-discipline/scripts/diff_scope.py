"""Line-level change sets: which lines an agent added and which lines it removed.

Generic gates judge the change, not the history. ``ChangeSet`` records, per
file, the line numbers that exist in the new version because of the change and
the text of lines the change removed. A repository-wide change set treats
every line as in scope.

Line numbers always refer to the current working-tree file. For ``--commit``
scope the working tree is expected to match the commit, as elsewhere in the
gate.
"""

from __future__ import annotations

import dataclasses
import os
import re
import shutil
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path

from source_files import SOURCE_EXTENSIONS, split_lines

REPOSITORY = "repository"
LOCAL_CHANGES = "local_changes"
COMMIT = "commit"

_GIT_ESCAPE = re.compile(r"\\([0-7]{3}|.)", re.DOTALL)
_GIT_NAMED_ESCAPES = {
    "a": 7,
    "b": 8,
    "t": 9,
    "n": 10,
    "v": 11,
    "f": 12,
    "r": 13,
    '"': 34,
    "\\": 92,
}


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# The user's git settings may drop or rename the a/ and b/ prefixes, or show a
# converted text instead of the file. --relative names files from the checked
# folder and leaves out the rest, so a package inside a larger repository works.
_DIFF = (
    *("diff", "--no-color", "--no-ext-diff", "--no-textconv", "-M", "-U0"),
    *("--src-prefix=a/", "--dst-prefix=b/", "--relative"),
)


@dataclasses.dataclass(frozen=True)
class FileChange:
    """Changes to one file; ``added`` holds new-file line numbers."""

    path: str
    added: frozenset[int] = frozenset()
    removed: tuple[str, ...] = ()
    old_path: str | None = None
    is_new: bool = False
    all_lines: bool = False


@dataclasses.dataclass(frozen=True)
class ChangeSet:
    """The lines a change touched, or the whole repository."""

    kind: str
    base: str | None = None
    files: Mapping[str, FileChange] = dataclasses.field(default_factory=dict)
    deleted: frozenset[str] = frozenset()

    @property
    def incremental(self) -> bool:
        return self.kind != REPOSITORY

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(sorted(self.files))

    def includes(self, path: str) -> bool:
        return not self.incremental or path in self.files

    def is_new_file(self, path: str) -> bool:
        change = self.files.get(path)
        return bool(change and change.is_new)

    def is_added(self, path: str, line: int) -> bool:
        if not self.incremental:
            return True
        change = self.files.get(path)
        if change is None:
            return False
        return change.all_lines or line in change.added

    def touches(self, path: str, start: int, end: int) -> bool:
        """True when any line in ``start..end`` (inclusive) was added or changed."""
        if not self.incremental:
            return True
        change = self.files.get(path)
        if change is None:
            return False
        if change.all_lines:
            return True
        return any(start <= line <= end for line in change.added)

    def added_lines(self, path: str, line_count: int) -> frozenset[int]:
        """Added line numbers, expanding whole-file changes to ``1..line_count``."""
        change = self.files.get(path)
        if not self.incremental or (change is not None and change.all_lines):
            return frozenset(range(1, line_count + 1))
        return change.added if change is not None else frozenset()

    def removed_text(self) -> Iterable[tuple[str, str]]:
        for path, change in self.files.items():
            for line in change.removed:
                yield path, line

    def base_path(self, path: str) -> str:
        change = self.files.get(path)
        return change.old_path if change and change.old_path else path

    def base_text(self, root: Path, path: str) -> str | None:
        """The file's text before the change, or None when it did not exist."""
        if not self.incremental or self.base is None or self.is_new_file(path):
            return None
        return git_show(root, self.base, self.base_path(path))


def repository_changes() -> ChangeSet:
    return ChangeSet(REPOSITORY)


def decode_change_paths(changes: ChangeSet) -> ChangeSet:
    """Decode names from diff headers before mixing in literal untracked names."""
    if not changes.incremental:
        return changes
    files = {
        unquote_git_path(key): dataclasses.replace(
            change,
            path=unquote_git_path(change.path),
            old_path=None
            if change.old_path is None
            else unquote_git_path(change.old_path),
        )
        for key, change in changes.files.items()
    }
    deleted = frozenset(unquote_git_path(path) for path in changes.deleted)
    return dataclasses.replace(changes, files=files, deleted=deleted)


def _changes_from_diff(kind: str, base: str | None, diff: str) -> ChangeSet:
    files = dict(parse_unified_diff(diff))
    deleted = frozenset(path for path, change in files.items() if _deleted(change))
    kept = {path: change for path, change in files.items() if path not in deleted}
    return decode_change_paths(ChangeSet(kind, base, kept, deleted))


def local_changes(root: Path, reference: str = "HEAD") -> ChangeSet:
    """Compare the whole working tree to an explicit Git base."""
    base = _revision(root, reference)
    tree = base or _EMPTY_TREE
    diff = _git(root, [*_DIFF, tree])
    changes = _changes_from_diff(LOCAL_CHANGES, base, diff)
    files = dict(changes.files)
    untracked = _git(root, ["ls-files", "--others", "--exclude-standard", "-z"])
    for raw in untracked.split("\0"):
        if raw:
            path = Path(raw).as_posix()
            files[path] = FileChange(path, is_new=True, all_lines=True)
    return _with_countable_lines(root, dataclasses.replace(changes, files=files))


_LONE_CARRIAGE_RETURN = re.compile(rb"\r(?!\n)")


def _with_countable_lines(root: Path, changes: ChangeSet) -> ChangeSet:
    """Git ends a line only at "\\n". Python and most tools also end one at a
    lone "\\r", so in a file that has one their numbers do not match git's, and
    the whole file counts as changed."""
    files = {
        path: dataclasses.replace(change, all_lines=True)
        if _LONE_CARRIAGE_RETURN.search(_bytes(root / path))
        else change
        for path, change in changes.files.items()
    }
    return dataclasses.replace(changes, files=files)


def _bytes(path: Path) -> bytes:
    """The gates report a file they cannot read; here it changes nothing."""
    try:
        return path.read_bytes()
    except OSError:
        return b""


def _verify_checkout(root: Path, revision: str) -> None:
    """A commit diff and the files being measured must describe the same code."""
    if revision != _revision(root, "HEAD"):
        raise ValueError(
            "Requested commit differs from HEAD. Use a clean worktree at that commit."
        )
    if _git(root, ["diff", "--name-only", "-z", revision, "--"]):
        raise ValueError(
            "The checkout has tracked changes. Use --local-changes or a clean worktree."
        )
    names = _git(root, ["ls-files", "--others", "--exclude-standard", "-z"])
    for name in names.split("\0"):
        if Path(name).suffix.lower() in SOURCE_EXTENSIONS:
            raise ValueError(
                f"Found untracked source {name!r}. Use --local-changes or a clean worktree."
            )


def commit_changes(root: Path, reference: str = "HEAD") -> ChangeSet:
    """The changes introduced by one commit compared with its first parent."""
    revision = _revision(root, reference + "^{commit}")
    if revision is None:
        raise ValueError(f"Git commit does not exist: {reference}")
    _verify_checkout(root, revision)
    parent = _revision(root, f"{revision}^1")
    if parent is None and "\nparent " in _git(root, ["cat-file", "commit", revision]):
        raise ValueError(
            "The parent of this commit is missing from a shallow clone. "
            "Run git fetch --deepen=1 first."
        )
    diff = _git(root, [*_DIFF, parent or _EMPTY_TREE, revision])
    return _with_countable_lines(root, _changes_from_diff(COMMIT, parent, diff))


_DELETED_MARKER = "\0deleted"


def _deleted(change: FileChange) -> bool:
    return change.old_path == _DELETED_MARKER


def parse_unified_diff(text: str) -> Iterable[tuple[str, FileChange]]:
    """Parse ``git diff -U0`` output into per-file changes.

    Deleted files are reported with a marker that the callers drop. Binary
    files are reported as whole-file changes without line details.
    """
    for block in _file_blocks(text):
        change = _parse_block(block)
        if change is not None:
            yield change.path, change


def _file_blocks(text: str) -> Iterable[list[str]]:
    block: list[str] = []
    for line in split_lines(text):
        if line.startswith("diff --git ") and block:
            yield block
            block = []
        block.append(line)
    if block:
        yield block


def _parse_block(lines: list[str]) -> FileChange | None:
    parser = _BlockParser()
    for line in lines:
        parser.feed(line)
    return parser.result()


class _BlockParser:
    """Reads one file's section of ``git diff -U0`` output, line by line."""

    def __init__(self) -> None:
        self.old_path: str | None = None
        self.new_path: str | None = None
        self.rename_from: str | None = None
        self.is_new = False
        self.is_deleted = False
        self.is_binary = False
        self.added: set[int] = set()
        self.removed: list[str] = []
        self.next_line = 0
        self.in_hunk = False

    def feed(self, line: str) -> None:
        if self.in_hunk and line[:1] in {"+", "-", " ", "\\"}:
            self._hunk_line(line)
            return
        hunk = _HUNK.match(line)
        self.in_hunk = hunk is not None
        if hunk:
            self.next_line = int(hunk.group(3))
            return
        for prefix, handle in self._HEADERS:
            if line.startswith(prefix):
                handle(self, line.removeprefix(prefix))
                return

    def _hunk_line(self, line: str) -> None:
        if line.startswith("-"):
            self.removed.append(line[1:])
            return
        if line.startswith("+"):
            self.added.add(self.next_line)
        if line[:1] in {"+", " "}:
            self.next_line += 1

    def _new_file(self, _: str) -> None:
        self.is_new = True

    def _deleted_file(self, _: str) -> None:
        self.is_deleted = True

    def _rename_from(self, value: str) -> None:
        self.rename_from = _strip_quotes(value)

    def _rename_to(self, value: str) -> None:
        self.new_path = _strip_quotes(value)

    def _old_header(self, value: str) -> None:
        self.old_path = _diff_path(value)

    def _new_header(self, value: str) -> None:
        self.new_path = _diff_path(value) or self.new_path

    def _binary(self, _: str) -> None:
        self.is_binary = True

    def _diff_header(self, value: str) -> None:
        if self.new_path is None:
            self.new_path = _header_path("diff --git " + value)

    _HEADERS = (
        ("new file mode", _new_file),
        ("deleted file mode", _deleted_file),
        ("rename from ", _rename_from),
        ("rename to ", _rename_to),
        ("--- ", _old_header),
        ("+++ ", _new_header),
        ("Binary files ", _binary),
        ("diff --git ", _diff_header),
    )

    def result(self) -> FileChange | None:
        path = self.new_path or self.old_path
        if path is None:
            return None
        if self.is_deleted:
            return FileChange(path, old_path=_DELETED_MARKER)
        old_path = self.old_path
        if self.rename_from and self.rename_from != path:
            old_path = self.rename_from
        elif old_path == path:
            old_path = None
        return FileChange(
            path,
            frozenset(self.added),
            tuple(self.removed),
            old_path,
            is_new=self.is_new,
            all_lines=self.is_new or self.is_binary,
        )


def unquote_git_path(value: str) -> str:
    """Decode the inside of one Git C-quoted path exactly once."""
    if "\\" not in value:
        return value
    decoded = bytearray()
    position = 0
    for match in _GIT_ESCAPE.finditer(value):
        decoded += value[position : match.start()].encode()
        decoded += _escape_bytes(match)
        position = match.end()
    decoded += value[position:].encode()
    return decoded.decode("utf-8", errors="replace")


def _escape_bytes(match: re.Match[str]) -> bytes:
    token = match.group(1)
    if len(token) == 3:
        return bytes([int(token, 8)])
    if token in _GIT_NAMED_ESCAPES:
        return bytes([_GIT_NAMED_ESCAPES[token]])
    return match.group(0).encode()


def _strip_quotes(value: str) -> str:
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return value


def _diff_path(value: str) -> str | None:
    value = _strip_quotes(value.rstrip("\t"))
    if value == "/dev/null":
        return None
    if value[:2] in {"a/", "b/"}:
        value = value[2:]
    return value


def _header_path(line: str) -> str | None:
    # A mode-only or binary change may have no +++ header.
    match = re.search(r' ("b/.*"|b/.*)$', line)
    return _diff_path(match.group(1)) if match else None


def git_show(root: Path, revision: str, path: str) -> str | None:
    """The text of ``path``, named from ``root``, at ``revision``."""
    if not shutil.which("git"):
        return None
    result = subprocess.run(
        ["git", "-C", str(root), "show", f"{revision}:./{path}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", errors="replace")


def _revision(root: Path, reference: str) -> str | None:
    if not shutil.which("git"):
        raise ValueError("Git is required for an incremental quality-gate scope.")
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", reference],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _git(root: Path, arguments: list[str]) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"},
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip()
        raise ValueError(message or "Git could not determine the changes.")
    return result.stdout.decode("utf-8", errors="replace")
