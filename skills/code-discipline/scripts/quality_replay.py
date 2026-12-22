"""Replay the base tests against a disposable copy of the current implementation."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import diff_scope
import source_files
from diff_scope import ChangeSet
from gate_coverage_recipes import CoverageTools
from gate_types import BLOCKED, PASS, CommandRun, GateItem, Runner, ToolPython
from quality_commands import (
    GIT_PLACE_VARIABLES,
    environment_without,
    project_execution_env,
    run_command,
)
from quality_model import FULL, Analysis, GateRun
from quality_run_tests import (
    TestRunRequest,
    project_test_command,
    run_without_coverage,
)
from quality_tools import ToolSet

# Folders of installed packages that a copy without ignored files would miss.
DEPENDENCY_FOLDERS = frozenset({".venv", "node_modules", "vendor", "venv"})
CACHE_ENTRIES = frozenset({".cache", ".vite", ".vite-temp", ".vitest"})
FAILING_TEST = re.compile(
    r"^\s*(?:(?:FAIL|FAILED|ERROR|not ok|--- FAIL)\b|[✕✖●]).*$", re.MULTILINE
)


def comparison(root: Path, changes: ChangeSet) -> ChangeSet:
    if changes.incremental or source_files.git_listed_files(root) is None:
        return changes
    local = diff_scope.local_changes(root)
    if not local.base or paired_changes(local):
        return local
    return diff_scope.local_changes(root, "HEAD^1")


def paired_changes(changes: ChangeSet) -> bool:
    tests = implementation = False
    for name in set(changes.paths) | changes.deleted:
        if source_files.is_test_path(name) or source_files.is_test_path(
            changes.base_path(name)
        ):
            tests = True
        elif Path(name).suffix.lower() in source_files.SOURCE_EXTENSIONS:
            implementation = True
    return tests and implementation


def copy_current(root: Path, dest: Path) -> None:
    """Copy the files the tests may need into the empty ``dest``.

    In Git that is every tracked and untracked non-ignored file, even under
    folders the gates skip, such as vendor/ or build/. The copy also gets the
    project's history, so tests that call git see the same commits. Outside
    Git it is the gates' own file walk."""
    listed = source_files.git_listed_files(root)
    if listed is None:
        paths = list(source_files.walk_files(root))
    else:
        _share_history(root, dest)
        paths = [root / relative for relative in listed]
    for path in paths:
        target = dest / path.relative_to(root)
        if path.is_symlink():
            target.parent.mkdir(exist_ok=True, parents=True)
            _copy_link(root, path, target)
        elif path.is_file() and not _behind_link(root, path):
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(path, target)


def _behind_link(root: Path, path: Path) -> bool:
    """Git still lists the files of a folder that a link has replaced."""
    folders = path.relative_to(root).parents
    return any((root / folder).is_symlink() for folder in list(folders)[:-1])


def _copy_link(root: Path, path: Path, target: Path) -> None:
    """Recreate one symbolic link in the copy. A link that would lead the tests
    back into the checkout is refused: they must read the copy."""
    value = os.readlink(path)
    leads_to = Path(os.path.normpath(path.parent.relative_to(root) / value))
    if not leads_to.is_absolute() and leads_to.parts[:1] != ("..",):
        os.symlink(value, target)
        return
    actual = Path(os.path.realpath(path))
    if actual.is_relative_to(os.path.realpath(root)):
        raise ValueError(
            f"{path.relative_to(root)} links to {value}, back into the checkout; "
            "use a relative link that stays inside the project"
        )
    os.symlink(actual, target)


def _share_history(root: Path, dest: Path) -> None:
    """Make ``dest`` a clone that borrows the project's objects and starts at
    its HEAD. Without git the copy simply has no history."""
    environment = environment_without(GIT_PLACE_VARIABLES)
    clone = subprocess.run(
        ["git", "clone", "--shared", "--no-checkout", "-q", str(root), str(dest)],
        env=environment,
        capture_output=True,
        check=False,
    )
    if clone.returncode == 0:
        subprocess.run(
            ["git", "-C", str(dest), "reset", "-q"],
            env=environment,
            capture_output=True,
            check=False,
        )


def link_dependencies(root: Path, dest: Path) -> None:
    """Link the entries of ignored dependency folders into the copy.

    Only the folders ``DEPENDENCY_FOLDERS`` names are linked. Each is a real
    folder in the copy that holds one link per entry, so what a tool adds to it,
    such as ``node_modules/.cache``, stays in the copy."""
    ignored = source_files.git_ls_files(
        root, "-o", "-i", "--exclude-standard", "--directory"
    )
    for name in ignored or ():
        folder = root / name
        if folder.name in DEPENDENCY_FOLDERS and folder.is_dir():
            (dest / name).mkdir(parents=True, exist_ok=True)
            for entry in folder.iterdir():
                if entry.name not in CACHE_ENTRIES:
                    os.symlink(entry, dest / name / entry.name)


def restore_tests(root: Path, dest: Path, changes: ChangeSet) -> None:
    names = set(changes.paths) | changes.deleted
    for name in names:
        if source_files.is_test_path(name):
            _place_in_copy(dest, name).unlink(missing_ok=True)
    for name in names:
        prior = changes.base_path(name)
        if changes.is_new_file(name) or not source_files.is_test_path(prior):
            continue
        blob = subprocess.check_output(
            ["git", "show", f"{changes.base}:./{prior}"], cwd=root
        )
        target = _place_in_copy(dest, prior)
        target.parent.mkdir(exist_ok=True, parents=True)
        target.unlink(missing_ok=True)
        target.write_bytes(blob)


def _place_in_copy(dest: Path, name: str) -> Path:
    """``name`` in the copy; ValueError when a linked folder leads out of it."""
    place = dest / name
    if not Path(os.path.realpath(place.parent)).is_relative_to(os.path.realpath(dest)):
        raise ValueError(f"{name} is behind a link that leaves the project")
    return place


def replay_launcher(root: Path, program: str) -> str:
    """Execute project launchers from the replay copy, retaining the environment."""
    path = Path(program)
    if path.parts[:1] in ((".venv",), ("venv",)):
        return str(root / path)
    resolved = Path(shutil.which(program) or program)
    if not resolved.is_absolute():
        return program
    actual = resolved.resolve()
    if not actual.is_relative_to(root.resolve()):
        return program
    relative = actual.relative_to(root.resolve())
    if relative.parts[:1] in ((".venv",), ("venv",)):
        return program
    return "./" + relative.as_posix()


def checkout_path(root: Path, value: str) -> bool:
    """Check resolved arguments, including --flag=/path and path aliases."""
    if str(root) in value:
        return True
    path = Path(value.partition("=")[2] if "=" in value else value)
    return path.is_absolute() and path.resolve().is_relative_to(root.resolve())


def replay_path(root: Path, dest: Path) -> str:
    """Resolve nested tools such as env runner against the disposable copy."""
    entries = []
    for entry in os.get_exec_path():
        path = Path(entry)
        if path.is_absolute() and path.resolve().is_relative_to(root.resolve()):
            local = path.resolve().relative_to(root.resolve())
            if local.parts[:1] not in ((".venv",), ("venv",)):
                entry = str(dest / local)
        entries.append(entry)
    return os.pathsep.join(entries)


def replay_command(root: Path, config: dict[str, Any]) -> list[str]:
    command = project_test_command(root, config)
    if not command:
        raise ValueError("Replay has no test command")
    command[0] = replay_launcher(root, command[0])
    if any(checkout_path(root, arg) for arg in command[1:]):
        raise ValueError("Replay needs project-relative test paths")
    return command


def replay(
    root: Path, changes: ChangeSet, config: dict[str, Any], thresholds: dict[str, Any]
) -> GateRun:
    """Run the prior tests in a copy of the whole repository that holds
    ``root``, from the folder that matches ``root``."""
    started = time.monotonic()
    command = replay_command(root, config)
    top = repository_top(root)
    with tempfile.TemporaryDirectory(prefix="prior-suite-") as directory:
        dest = Path(directory).resolve()
        if dest.is_relative_to(top):
            raise ValueError("Set TMPDIR outside the checkout for replay")
        copy_current(top, dest)
        link_dependencies(top, dest)
        place = dest / root.relative_to(top)
        restore_tests(root, place, changes)
        with tempfile.TemporaryDirectory(prefix="prior-build-") as build:
            request = TestRunRequest(
                place,
                config,
                thresholds,
                ToolSet(ToolPython(), CoverageTools()),
                replay_runner(root, place),
                Path(build),
                (),
            )
            outcome = run_without_coverage(request, command)
    return GateRun.from_outcome(outcome, round(time.monotonic() - started, 3))


def repository_top(root: Path) -> Path:
    """The top folder of the Git repository that holds ``root``."""
    prefix = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--show-prefix"],
        env=environment_without(GIT_PLACE_VARIABLES),
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    depth = len(Path(prefix).parts)
    return root.parents[depth - 1] if depth else root


def replay_runner(root: Path, place: Path) -> Runner:
    """Runs commands in the copy with the normal test environment, except the
    variables that would lead a tool back to the checkout."""
    base = {
        "PATH": replay_path(root, place),
        "PYTHONPATH": "",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PWD": str(place),
    }

    def run(
        command: Sequence[str],
        timeout_seconds: int,
        env: Mapping[str, str] | None = None,
    ) -> CommandRun:
        return run_command(
            command,
            place,
            timeout_seconds,
            project_execution_env({**base, **(env or {})}),
            without=GIT_PLACE_VARIABLES,
        )

    return run


def blocked_replay(error: Exception) -> GateRun:
    return GateRun.not_run("tests", BLOCKED, str(error) or type(error).__name__)


def failure_text(previous: GateRun) -> str:
    """The replay's result in one line: its summary and the first failing test."""
    found = FAILING_TEST.search("\n".join(previous.details))
    first = f" First failure: {found.group().strip()}" if found else ""
    return f"{previous.status}: {previous.summary}{first}"


def check_prior_tests(
    analysis: Analysis,
    root: Path,
    changes: ChangeSet,
    config: dict[str, Any],
    thresholds: dict[str, Any],
) -> None:
    if analysis.mode != FULL:
        return
    gate = next(
        (g for g in analysis.gates if g.key == "tests" and g.status == PASS), None
    )
    if gate is None:
        return
    delta = comparison(root, changes)
    if not delta.base or not paired_changes(delta):
        return
    try:
        previous = replay(root, delta, config, thresholds)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        previous = blocked_replay(error)
    record_replay(gate, previous, delta.base)


def record_replay(gate: GateRun, previous: GateRun, base: str) -> None:
    """Add the replay's result and duration to the tests gate."""
    seconds = previous.seconds or 0.0
    gate.seconds = round((gate.seconds or 0.0) + seconds, 3)
    gate.measurements["replay"] = {
        "base": base,
        "status": previous.status,
        "executed": previous.measurements.get("executed"),
        "seconds": seconds,
    }
    gate.details.append(f"Prior tests at {base}: {previous.summary}")
    if previous.status == PASS:
        gate.summary += (
            f" The prior tests also passed against this code in {seconds:.1f}s."
        )
        return
    gate.status = previous.status
    gate.summary = (
        "Prior tests could not run against current code."
        if previous.status == BLOCKED
        else "Prior tests did not pass against current code. "
        "Explain every changed behavior before certification."
    )
    gate.items.append(
        GateItem(
            "",
            None,
            f"prior tests at {base[:12]}",
            "result",
            failure_text(previous),
            "pass",
        )
    )
    gate.details.extend(previous.details)
