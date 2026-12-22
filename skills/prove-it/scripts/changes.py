"""The lines a change touched, read from git, for break_it and the proof workspace."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Iterable, Optional

HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
# One row of a diff: kind ("+", "-" or " "), old line, new line, text.
Row = tuple[str, int, int, str]
PROOF_DIR = ".proof"
# New files a run or a tool writes, which say nothing about the code.
MADE_BY_RUNS = re.compile(
    r"(^|/)(__pycache__|test-results|coverage|htmlcov|\.pytest_cache)/"
    r"|\.(log|jsonl|pyc|db|sqlite3?|xml)$|(^|/)\.coverage"
)


def parser(doc: str, base_help: str) -> argparse.ArgumentParser:
    """A command-line parser with the --root and --base options both tools use."""
    made = argparse.ArgumentParser(description=doc.split("\n\n")[0])
    made.add_argument(
        "--root", default=".", help="the project folder, a git repository"
    )
    made.add_argument("--base", default="HEAD", help=base_help)
    return made


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "core.quotepath=off", "-C", str(root), *args],
        capture_output=True,
    )
    if done.returncode:
        reason = decode(done.stderr).strip().splitlines()
        raise RuntimeError(reason[0] if reason else f"git {args[0]} failed")
    return decode(done.stdout)


def decode(data: bytes) -> str:
    """Text that keeps bytes that are not UTF-8, so they can be written back."""
    return data.decode("utf-8", errors="surrogateescape")


def encode(text: str) -> bytes:
    return text.encode("utf-8", errors="surrogateescape")


def split_lines(text: str) -> list[str]:
    """The lines as git counts them: only a newline ends one."""
    lines = text.split("\n")
    if not lines[-1]:
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def read_source(path: Path) -> Optional[str]:
    """The text of a file, or None when it is binary or cannot be read."""
    try:
        data = path.read_bytes()
    except OSError:
        return None  # Callers treat an unreadable file like a binary one.
    return None if b"\0" in data else decode(data)


def diff_base(root: Path, base: str) -> str:
    """The ref to compare with: before the first commit, an empty tree."""
    git(root, "rev-parse", "--git-dir")
    if base != "HEAD":
        return base
    try:
        git(root, "rev-parse", "--verify", "--quiet", "HEAD")
    except RuntimeError:
        return git(root, "hash-object", "-t", "tree", os.devnull).strip()
    return base


def check_base(root: Path, base: str) -> None:
    """Raise a one-line reason when the code cannot be compared with `base`."""
    ref = diff_base(root, base)
    try:
        git(root, "rev-parse", "--verify", ref + "^{tree}")
    except RuntimeError as error:
        raise RuntimeError(f"git knows no commit or branch called {base!r}") from error


def unquote(name: str) -> str:
    return name[1:-1] if len(name) > 1 and name[0] == name[-1] == '"' else name


def side_path(header: str) -> Optional[str]:
    """The path on one side of a diff, or None for /dev/null."""
    name = unquote(header[4:].rstrip("\t"))
    if name == "/dev/null":
        return None
    return name[2:] if name[:2] in ("a/", "b/") else name


class DiffReader:
    """Turns `git diff` text into rows per file."""

    def __init__(self) -> None:
        self.files: dict[str, list[Row]] = {}
        self.old_path: Optional[str] = None
        self.rows: Optional[list[Row]] = None
        self.in_header = False
        self.old = self.new = 0

    def header(self, line: str) -> bool:
        """Read a file header; a removed line that starts with "-- " is not one."""
        if not self.in_header:
            return False
        if line.startswith("--- "):
            self.old_path = side_path(line)
            return True
        if line.startswith("+++ "):
            path = side_path(line) or self.old_path or ""
            self.rows = self.files.setdefault(path, [])
            return True
        return False

    def hunk(self, line: str) -> bool:
        match = HUNK.match(line)
        if match:
            self.old, self.new = int(match.group(1)), int(match.group(2))
            self.in_header = False
        return bool(match)

    def body(self, line: str) -> None:
        kind = line[:1]
        if self.rows is None or kind not in "+- " or not line:
            return
        self.rows.append((kind, self.old, self.new, line[1:]))
        self.old += kind != "+"
        self.new += kind != "-"

    def feed(self, text: str) -> dict[str, list[Row]]:
        for line in split_lines(text):
            if line.startswith("diff --git"):
                self.rows, self.in_header = None, True
            elif not (self.header(line) or self.hunk(line)):
                self.body(line)
        return self.files


def new_file_rows(root: Path, path: str) -> list[Row]:
    lines = split_lines(read_source(root / path) or "")
    return [("+", 0, number, line) for number, line in enumerate(lines, 1)]


def names(listing: str) -> list[str]:
    return [name for name in listing.split("\0") if name]


def untracked(root: Path) -> list[str]:
    return names(git(root, "ls-files", "-z", "--others", "--exclude-standard"))


def file_diffs(
    root: Path, base: str = "HEAD", context: int = 0
) -> dict[str, list[Row]]:
    """Rows per changed file, against `base`, with new untracked files added.

    Paths start at `root`, also when it is a subfolder of the repository, and
    the user's own diff settings do not change them.
    """
    options = ("--no-color", "--no-ext-diff", "--no-textconv", "--relative")
    prefixes = ("--src-prefix=a/", "--dst-prefix=b/", f"-U{context}")
    text = git(root, "diff", *options, *prefixes, diff_base(root, base), "--")
    files = DiffReader().feed(text)
    for path in untracked(root):
        files[path] = new_file_rows(root, path)
    return {path: rows for path, rows in files.items() if rows}


def changed_lines(root: Path, base: str = "HEAD") -> dict[str, list[int]]:
    """The new-side line numbers each change added, per file."""
    added = {
        path: [new for kind, _, new, _ in rows if kind == "+"]
        for path, rows in file_diffs(root, base).items()
    }
    return {path: lines for path, lines in added.items() if lines}


def blob(path: Path) -> str:
    """The id git gives this content, so a commit does not change it."""
    try:
        data = (
            os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
        )
    except OSError:
        return "gone"
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def code_digest(root: Path, made: Iterable[str] = ()) -> str:
    """One id for the code as it is now, committed or not.

    It leaves out the proof records, the files in `made` that the tests or the
    app write, and new files that look like the output of a run.
    """
    content = {}
    for entry in names(git(root, "ls-files", "-s", "-z")):
        facts, _, path = entry.partition("\t")
        content[path] = facts.split()[1]
    edited = names(git(root, "diff-files", "--name-only", "--relative", "-z"))
    fresh = [path for path in untracked(root) if not MADE_BY_RUNS.search(path)]
    content.update({path: blob(root / path) for path in edited + fresh})
    skipped = set(made)
    kept = [
        f"{path}\0{content[path]}"
        for path in sorted(content)
        if path not in skipped and not path.startswith(PROOF_DIR + "/")
    ]
    return hashlib.sha1(encode("\n".join(kept))).hexdigest()[:16]
