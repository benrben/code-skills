"""Check the length and repository citations of a standalone Markdown handoff."""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Sequence


def check_locator(path: Path, key: str) -> None:
    text = path.read_text(encoding="utf-8-sig")
    lines = re.fullmatch(r"L([0-9]+)(?:-L([0-9]+))?", key)
    if lines:
        first, last = int(lines[1]), int(lines[2] or lines[1])
        if 1 <= first <= last <= len(text.splitlines()):
            return
    elif key and re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", text):
        return
    raise ValueError(f"Unknown locator {key!r} in {path.name}")


def citation(root: Path, note: Path, name: str, key: str) -> Path:
    if Path(name).is_absolute():
        raise ValueError("Use a path relative to the repository")
    source = (root / name).resolve(strict=True)
    source.relative_to(root)
    if not source.is_file() or note.samefile(source):
        raise ValueError(f"Expected a separate source file: {name}")
    check_locator(source, key)
    return source


def validate(args: argparse.Namespace) -> int:
    root = args.root.resolve(strict=True)
    text = args.note.read_text(encoding="utf-8")
    words = len(text.split())
    if args.max_words is not None and words > args.max_words:
        raise ValueError(f"{words} words exceed the limit of {args.max_words}")
    matches = re.findall(r"`([^`#\n]+)#([^`\n]*)`", text)
    files = (citation(root, args.note, name, key) for name, key in matches)
    sources = {(info.st_dev, info.st_ino) for info in (path.stat() for path in files)}
    if args.min_sources < 1 or len(sources) < args.min_sources:
        raise ValueError(
            f"Check source count: {len(sources)} for {args.min_sources} required"
        )
    return len(sources)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("note", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--min-sources", type=int, default=2)
    parser.add_argument("--max-words", type=int)
    try:
        count = validate(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Handoff check failed: {error}")
        return 1
    print(f"Checked locators in {count} files. Verify meaning against each source.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
