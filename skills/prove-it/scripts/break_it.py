"""Break the changed code on purpose, one small change at a time, and report
every break that the tests did not catch.

Usage: break_it.py --root . [--base HEAD] -- <test command>

Exit codes: 0 every break was caught (or there was nothing to break),
1 some breaks were missed, 2 blocked (the tests fail before any break,
or the command or the repository cannot be used).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

import changes
import mutations
import runner

DEFAULT_LINKS = (".venv", "venv", "node_modules")
TAIL_LINES = 15


def positive(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError(f"use a number of 1 or more, not {number}")
    return number


def parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = changes.parser(__doc__, "compare the work with this ref")
    parser.add_argument("--max", type=positive, default=30, help="most breaks to try")
    parser.add_argument(
        "--per-line", type=positive, default=2, help="most breaks per line"
    )
    parser.add_argument(
        "--timeout", type=positive, default=300, help="seconds per test run"
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="break only files under this path; give it more than once for more",
    )
    parser.add_argument(
        "--link",
        action="append",
        default=[],
        help="an ignored file or folder the tests need, such as .env",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="break the files in the repository itself instead of a copy",
    )
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="the test command")
    args = parser.parse_args(argv)
    if args.command[:1] == ["--"]:
        args.command = args.command[1:]
    return args


def copy_project(root: Path, work: Path, links: Sequence[str]) -> None:
    """Copy tracked and new files, and link the ignored folders the tests need."""
    listing = changes.git(root, "ls-files", "-z", "-co", "--exclude-standard")
    for name in filter(None, listing.split("\0")):
        source = root / name
        if source.is_file():
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    for name in links:
        source, target = root / name, work / name
        if source.exists() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(source.resolve(), target_is_directory=source.is_dir())


@contextlib.contextmanager
def workspace(root: Path, in_place: bool, links: Sequence[str]) -> Iterator[Path]:
    if in_place:
        yield root
        return
    with tempfile.TemporaryDirectory(prefix="break-it-") as temp:
        work = Path(temp) / root.name
        work.mkdir()
        copy_project(root, work, [*DEFAULT_LINKS, *links])
        yield work


def run_tests(command: Sequence[str], cwd: Path, timeout: int) -> tuple[str, str]:
    """The outcome of one test run ("passed", "failed" or "timeout") and its
    last lines of output."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    code, output = runner.run(command, cwd, timeout, env)
    if code is None:
        return "timeout", f"no result after {timeout} seconds"
    tail = "\n".join(output.splitlines()[-TAIL_LINES:])
    return ("passed" if code == 0 else "failed"), tail


@contextlib.contextmanager
def broken(path: Path, mutant: mutations.Mutant) -> Iterator[None]:
    """Put one mutant in place and always restore the file and its time."""
    text = path.read_text(encoding="utf-8")
    stat = path.stat()
    try:
        path.write_text(mutations.apply(text, mutant), encoding="utf-8")
        # A changed time stops Python from reusing the old compiled file.
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
        yield
    finally:
        path.write_text(text, encoding="utf-8")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))


def chosen(path: str, only: Sequence[str]) -> bool:
    """True when `path` is a source file under one of the `only` paths."""
    if not mutations.family(path):
        return False
    prefixes = [name.rstrip("/") for name in only]
    return not prefixes or any(
        path == name or path.startswith(name + "/") for name in prefixes
    )


def plan(root: Path, args: argparse.Namespace) -> list[mutations.Mutant]:
    found: list[mutations.Mutant] = []
    for path, lines in sorted(changes.changed_lines(root, args.base).items()):
        if chosen(path, args.only):
            text = (root / path).read_text(encoding="utf-8", errors="replace")
            found += mutations.file_mutants(path, text, lines, args.per_line)
    return found[: args.max]


def try_all(
    work: Path, found: list[mutations.Mutant], args: argparse.Namespace
) -> dict[str, Any]:
    outcome, output = run_tests(args.command, work, args.timeout)
    if outcome != "passed":
        reason = f"the tests {outcome} before any break. Last output:\n{output}"
        return {"status": "BLOCKED", "reason": reason}
    missed = []
    for mutant in found:
        with broken(work / mutant.path, mutant):
            outcome, _ = run_tests(args.command, work, args.timeout)
        if outcome == "passed":
            missed.append(asdict(mutant))
    status = "FAIL" if missed else "PASS"
    return {"status": status, "tried": len(found), "missed": missed}


def check(args: argparse.Namespace) -> dict[str, Any]:
    if not args.command:
        return {"status": "BLOCKED", "reason": "give the test command after --"}
    root = Path(args.root).resolve()
    try:
        found = plan(root, args)
        if not found:
            return {"status": "NONE", "tried": 0, "missed": []}
        with workspace(root, args.in_place, args.link) as work:
            return try_all(work, found, args)
    except (RuntimeError, OSError) as error:
        return {"status": "BLOCKED", "reason": str(error)}


def describe(result: dict[str, Any]) -> str:
    status = result["status"]
    if status == "BLOCKED":
        return f"BREAK_IT=BLOCKED\n{result['reason']}"
    if status == "NONE":
        return (
            "BREAK_IT=NONE\nNo changed source lines to break, so nothing was checked."
        )
    missed = result["missed"]
    lines = [f"BREAK_IT={status} tried={result['tried']} missed={len(missed)}"]
    for item in missed:
        lines.append(
            f"missed {item['path']}:{item['line']} ({item['rule']})\n"
            f"  was: {item['original'].strip()}\n  now: {item['mutated'].strip()}"
        )
    if missed:
        lines.append(
            "Each missed break changed the code and every test still passed. "
            "Add a test that fails on it, or say why the change is harmless."
        )
    return "\n".join(lines)


EXIT = {"PASS": 0, "NONE": 0, "FAIL": 1, "BLOCKED": 2}


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    result = check(args)
    print(json.dumps(result, indent=2) if args.json else describe(result))
    return EXIT[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
