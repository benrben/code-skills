"""The lines a change touched, read from git, for break_it and the proof workspace."""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path
from typing import Optional

HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
# One row of a diff: kind ("+", "-" or " "), old line, new line, text.
Row = tuple[str, int, int, str]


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
        text=True,
    )
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or f"git {args[0]} failed")
    return done.stdout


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
        for line in text.splitlines():
            if line.startswith("diff --git"):
                self.rows, self.in_header = None, True
            elif not (self.header(line) or self.hunk(line)):
                self.body(line)
        return self.files


def new_file_rows(root: Path, path: str) -> list[Row]:
    try:
        text = (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return [("+", 0, number, line) for number, line in enumerate(text.splitlines(), 1)]


def untracked(root: Path) -> list[str]:
    listing = git(root, "ls-files", "-z", "--others", "--exclude-standard")
    return [name for name in listing.split("\0") if name]


def file_diffs(
    root: Path, base: str = "HEAD", context: int = 0
) -> dict[str, list[Row]]:
    """Rows per changed file, against `base`, with new untracked files added."""
    text = git(root, "diff", "--no-color", "--no-ext-diff", f"-U{context}", base, "--")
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
