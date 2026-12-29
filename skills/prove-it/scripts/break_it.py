"""Break the changed code on purpose, one small change at a time, and report
every break that the tests did not catch.

Usage: break_it.py --root . [--base HEAD] [--workers N] -- <test command>

Breaks are tried side by side, each worker in its own copy of the project.
A break whose tests run far longer than the unbroken ones counts as caught.

Exit codes: 0 every break was caught (or there was nothing to break),
1 some breaks were missed, 2 blocked (the tests fail before any break,
the command or the repository cannot be used, or a stop signal came).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import json
import math
import os
import queue
import re
import shutil
import sys
import tempfile
import time
from concurrent import futures
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional, Sequence

import changes
import mutations
import runner
from in_place import guard

DEFAULT_LINKS = (".venv", "venv", "node_modules")
TAIL_LINES = 15
# A break gets this many times the unbroken run, and never less than the floor.
LIMIT_TIMES = 5
LIMIT_FLOOR = 30
MOST_WORKERS = 4
ONE_AT_A_TIME = (
    "The tests failed when run side by side and passed alone, so the breaks "
    "ran one at a time."
)
# Where a package installed with "pip install -e" says its folders are.
MAPPING = re.compile(r"^MAPPING[^=]*= *(\{.*\})\s*$", re.M)
SITE_FOLDERS = ("lib/python*/site-packages", "Lib/site-packages")
MISSED_ALL = (
    "Every break was missed. If the tests are strong, they may run an "
    "installed copy of the code: try --in-place."
)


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
        "--timeout", type=positive, default=300, help="most seconds per test run"
    )
    parser.add_argument(
        "--workers",
        type=positive,
        default=max(1, min(MOST_WORKERS, (os.cpu_count() or 1) // 2)),
        help="breaks tried side by side; --in-place always uses 1",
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
    for name in changes.names(listing):
        source = root / name
        if source.is_file():
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    for name in links:
        source, target = root / name, work / name
        if source.exists() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            link(source, target, root, work)


def holds_packages(source: Path, package: bool) -> bool:
    """True for node_modules, and for a folder of scoped packages inside it."""
    named = source.name == "node_modules" or (package and source.name.startswith("@"))
    return named and source.is_dir() and not source.is_symlink()


def link(
    source: Path, target: Path, root: Path, work: Path, package: bool = False
) -> None:
    """Link one ignored file or folder into the copy.

    A `package` in node_modules may be a link to a folder of the project. It
    must lead to the copy, or the tests would run the code that is not broken.
    """
    if holds_packages(source, package):
        target.mkdir()
        for entry in source.iterdir():
            link(entry, target / entry.name, root, work, package=True)
        return
    inside = project_folder(source, root) if package and source.is_symlink() else None
    if inside and "node_modules" not in Path(inside).parts:
        target.symlink_to(work / inside, target_is_directory=True)
    else:
        target.symlink_to(source.resolve(), target_is_directory=source.is_dir())


def project_folder(path: Path, root: Path) -> Optional[str]:
    """The path from `root`, or None when it leads outside the project."""
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return None  # The path is outside the project, which callers expect.


def mapped_folders(text: str) -> list[Path]:
    """The folders to search for the packages an editable install maps."""
    found = []
    for listed in MAPPING.findall(text):
        try:
            packages = ast.literal_eval(listed)
        except (ValueError, SyntaxError):
            continue  # Text that only looks like a mapping names no folder.
        for name, path in packages.items():
            found.append(Path(path).parents[name.count(".")])
    return found


def listed_folders(text: str) -> list[Path]:
    """The folders a .pth file adds, without its import lines."""
    lines = [line.strip() for line in changes.split_lines(text)]
    return [Path(line) for line in lines if Path(line).is_absolute()]


def installed(site: Path) -> list[Path]:
    """The folders that the editable installs in one site-packages lead to."""
    kinds = (("*.pth", listed_folders), ("__editable__*.py", mapped_folders))
    return [
        folder
        for pattern, folders in kinds
        for path in site.glob(pattern)
        for folder in folders(changes.read_source(path) or "")
    ]


def source_paths(root: Path, folder: Path) -> list[str]:
    """Project folders that the packages in a virtual environment lead to."""
    own = folder.resolve()
    found: set[Optional[str]] = set()
    for name in SITE_FOLDERS:
        for site in folder.glob(name):
            outside = [f for f in installed(site) if own not in (f, *f.parents)]
            found.update(project_folder(path, root) for path in outside)
    return sorted(path for path in found if path is not None)


def copy_environment(work: Path, paths: Sequence[str]) -> dict[str, str]:
    """The settings that make the tests run the code in the copy.

    `uv run` would reinstall the project from the copy into the user's own
    environment, so it must not sync here.
    """
    env = {**os.environ, "UV_NO_SYNC": "1"}
    places = [str(work / path) for path in paths] + [env.get("PYTHONPATH", "")]
    joined = os.pathsep.join(place for place in places if place)
    return {**env, "PYTHONPATH": joined} if joined else env


@contextlib.contextmanager
def workspace(
    root: Path, in_place: bool, links: Sequence[str]
) -> Iterator[tuple[Path, Mapping[str, str]]]:
    """The folder to break files in, and the environment for the tests there."""
    if in_place:
        with guard.guarded(root):
            yield root, os.environ
        return
    every = [*DEFAULT_LINKS, *links]
    with tempfile.TemporaryDirectory(prefix="break-it-") as temp:
        work = Path(temp).resolve() / root.name
        work.mkdir()
        copy_project(root, work, every)
        paths = [path for name in every for path in source_paths(root, root / name)]
        yield work, copy_environment(work, paths)


@contextlib.contextmanager
def workspaces(
    root: Path, args: argparse.Namespace, count: int
) -> Iterator[list[tuple[Path, Mapping[str, str]]]]:
    """One workspace for each worker."""
    if count == 0:
        yield []
        return
    with workspace(root, args.in_place, args.link) as first:
        with workspaces(root, args, count - 1) as rest:
            yield [first, *rest]


def run_tests(
    command: Sequence[str],
    cwd: Path,
    timeout: int,
    env: Optional[Mapping[str, str]] = None,
) -> tuple[str, str]:
    """The outcome of one test run ("passed", "failed" or "timeout") and its
    last lines of output."""
    settings = {**(os.environ if env is None else env), "PYTHONDONTWRITEBYTECODE": "1"}
    code, output = runner.run(command, cwd, timeout, settings)
    if code is None:
        return "timeout", f"no result after {timeout} seconds"
    tail = "\n".join(output.splitlines()[-TAIL_LINES:])
    return ("passed" if code == 0 else "failed"), tail


@contextlib.contextmanager
def broken(work: Path, mutant: mutations.Mutant, in_place: bool) -> Iterator[None]:
    """Put one mutant in place and always restore the file's bytes and time."""
    path = work / mutant.path
    before = path.read_bytes()
    stat = path.stat()
    after = changes.encode(mutations.apply(changes.decode(before), mutant))
    if in_place:
        guard.save(work, path, before, after)
    try:
        path.write_bytes(after)
        # A changed time stops Python from reusing the old compiled file.
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
        yield
    finally:
        path.write_bytes(before)
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        if in_place:
            guard.forget(work)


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
            text = changes.read_source(root / path) or ""
            found += mutations.file_mutants(path, text, lines, args.per_line)
    return found


Slot = tuple[Path, Mapping[str, str]]


def worker_count(workers: int, in_place: bool, breaks: int) -> int:
    return 1 if in_place else max(1, min(workers, breaks))


def limit_for(seconds: float, timeout: int) -> int:
    """The seconds one break may take, from the time of an unbroken run."""
    return min(timeout, max(LIMIT_FLOOR, math.ceil(LIMIT_TIMES * seconds)))


def side_by_side(tasks: Sequence[Callable[[], Any]], workers: int) -> list[Any]:
    """The results of the tasks, `workers` at a time, in the given order."""
    if workers == 1:
        return [task() for task in tasks]
    with futures.ThreadPoolExecutor(max_workers=workers) as pool:
        running = [pool.submit(task) for task in tasks]
        wait_until_one_fails(running)
    raise_first_error(running)
    return [future.result() for future in running]


def wait_until_one_fails(running: Sequence["futures.Future[Any]"]) -> None:
    """Wait for every task, or cancel the rest as soon as one raises."""
    waiting = set(running)
    while waiting:
        # A wait with an end lets the main thread handle a stop signal.
        done, waiting = futures.wait(waiting, timeout=0.2)
        if any(future.exception() for future in done):
            for future in waiting:
                future.cancel()
            return


def raise_first_error(running: Sequence["futures.Future[Any]"]) -> None:
    """Raise the error of the first task, in the given order, that has one."""
    for future in running:
        if not future.cancelled() and future.exception():
            future.result()


def unbroken(slot: Slot, args: argparse.Namespace) -> tuple[str, str, float]:
    """The outcome, last output and seconds of one run without a break."""
    work, env = slot
    began = time.monotonic()
    outcome, output = run_tests(args.command, work, args.timeout, env)
    return outcome, output, time.monotonic() - began


def first_runs(
    slots: Sequence[Slot], args: argparse.Namespace
) -> tuple[list[Slot], float, str]:
    """The slots to use, the seconds of the slowest unbroken run, and why the
    tests cannot be run ("" when they can).

    Every worker runs the tests at once, so the time includes their load, and
    tests that disturb each other are found before they can look like catches.
    """
    runs = side_by_side(
        [functools.partial(unbroken, slot, args) for slot in slots], len(slots)
    )
    if len(slots) > 1 and any(outcome != "passed" for outcome, _, _ in runs):
        slots, runs = slots[:1], [unbroken(slots[0], args)]
    for outcome, output, _ in runs:
        if outcome != "passed":
            reason = f"the tests {outcome} before any break. Last output:\n{output}"
            return list(slots), 0.0, reason
    return list(slots), max(seconds for _, _, seconds in runs), ""


def try_one(
    free: "queue.Queue[Slot]",
    mutant: mutations.Mutant,
    args: argparse.Namespace,
    limit: int,
) -> str:
    """The outcome of the tests with one break, in a copy no other run uses."""
    work, env = free.get()
    try:
        with broken(work, mutant, args.in_place):
            return run_tests(args.command, work, limit, env)[0]
    finally:
        free.put((work, env))


def try_each(
    slots: Sequence[Slot],
    found: Sequence[mutations.Mutant],
    args: argparse.Namespace,
    limit: int,
) -> list[str]:
    """The outcome of every break, one worker for each slot."""
    free: "queue.Queue[Slot]" = queue.Queue()
    for slot in slots:
        free.put(slot)
    tasks = [functools.partial(try_one, free, m, args, limit) for m in found]
    return side_by_side(tasks, len(slots))


def notes_for(one_at_a_time: bool, all_missed: bool) -> list[str]:
    """What the reader should know about how far to trust the result."""
    notes = [ONE_AT_A_TIME] if one_at_a_time else []
    if all_missed:
        notes.append(MISSED_ALL)
    return notes


def summary(
    found: Sequence[mutations.Mutant], outcomes: Sequence[str], limit: int
) -> dict[str, Any]:
    """The counts and missed breaks of the tried ones."""
    missed = [asdict(m) for m, how in zip(found, outcomes) if how == "passed"]
    status = "FAIL" if missed else "PASS"
    result: dict[str, Any] = {"status": status, "tried": len(found), "missed": missed}
    if "timeout" in outcomes:
        result.update(timed_out=outcomes.count("timeout"), limit=limit)
    return result


def try_all(
    slots: Sequence[Slot],
    found: list[mutations.Mutant],
    args: argparse.Namespace,
) -> dict[str, Any]:
    used, seconds, reason = first_runs(slots, args)
    if reason:
        return {"status": "BLOCKED", "reason": reason}
    limit = limit_for(seconds, args.timeout)
    result = summary(found, try_each(used, found, args, limit), limit)
    all_missed = len(result["missed"]) == len(found) and not args.in_place
    notes = notes_for(len(used) < len(slots), all_missed)
    if notes:
        result["note"] = "\n".join(notes)
    return result


def recovered(root: Path) -> str:
    """The file that a killed --in-place run left broken, now put back."""
    if not (root / guard.SAVED).is_dir():
        return ""
    with guard.only_run(root):
        return guard.put_back(root)


def check(args: argparse.Namespace) -> dict[str, Any]:
    if not args.command:
        return {"status": "BLOCKED", "reason": "give the test command after --"}
    root = Path(args.root).resolve()
    try:
        restored = recovered(root)
        result = break_all(root, args)
    except runner.Stopped:
        reason = "stopped before the end. Every file is as it was."
        return {"status": "BLOCKED", "reason": reason}
    except (RuntimeError, OSError) as error:
        return {"status": "BLOCKED", "reason": str(error)}
    return {**result, "restored": restored} if restored else result


def break_all(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    found = plan(root, args)
    if not found:
        return {"status": "NONE", "tried": 0, "missed": []}
    tried = found[: args.max]
    count = worker_count(args.workers, args.in_place, len(tried))
    with workspaces(root, args, count) as slots:
        result = try_all(slots, tried, args)
    if "tried" in result and len(found) > args.max:
        result["skipped"] = len(found) - args.max
    return result


def describe(result: dict[str, Any]) -> str:
    status = result["status"]
    if status == "BLOCKED":
        return f"BREAK_IT=BLOCKED\n{result['reason']}"
    if status == "NONE":
        return (
            "BREAK_IT=NONE\n"
            "No changed source lines to break, so nothing was checked.\n"
            "For committed work, give --base <the commit before the change>."
        )
    missed, skipped = result["missed"], result.get("skipped", 0)
    lines = [f"BREAK_IT={status} tried={result['tried']} missed={len(missed)}"]
    if skipped:
        lines[0] += f" skipped={skipped}"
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
    if "timed_out" in result:
        lines.append(
            f"{result['timed_out']} caught because the tests ran over the limit of "
            f"{result['limit']} seconds."
        )
    if "note" in result:
        lines.append(result["note"])
    if skipped:
        lines.append(
            f"{skipped} more breaks were not tried. Raise --max, or use --only."
        )
    return "\n".join(lines)


def printable(text: str) -> str:
    """The text without bytes that are not UTF-8, which print would refuse."""
    return text.encode("utf-8", errors="replace").decode("utf-8")


EXIT = {"PASS": 0, "NONE": 0, "FAIL": 1, "BLOCKED": 2}


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    with runner.stops_handled():
        result = check(args)
    print(json.dumps(result, indent=2) if args.json else printable(describe(result)))
    if "restored" in result and not args.json:
        print(f"Restored {result['restored']}, which a killed run had left broken.")
    return EXIT[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
