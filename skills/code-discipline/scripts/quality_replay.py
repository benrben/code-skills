"""Replay the base tests against a disposable copy of the current implementation."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import diff_scope
import gate_tests
import source_files
from diff_scope import ChangeSet
from gate_types import PASS, GateItem
from quality_commands import project_execution_env, run_command
from quality_config import DEFAULT_TEST_TIMEOUT
from quality_model import FULL, Analysis, GateRun
from quality_run_tests import project_test_command


def comparison(root: Path, changes: ChangeSet) -> ChangeSet:
    if changes.incremental or not (root / ".git").exists():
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
        if path.is_symlink():
            raise ValueError(f"replay needs a regular file: {path.relative_to(root)}")
        if not path.is_file():
            continue
        target = dest / path.relative_to(root)
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(path, target)


def _share_history(root: Path, dest: Path) -> None:
    """Make ``dest`` a clone that borrows the project's objects and starts at
    its HEAD. Without git the copy simply has no history."""
    clone = subprocess.run(
        ["git", "clone", "--shared", "--no-checkout", "-q", str(root), str(dest)],
        capture_output=True,
        check=False,
    )
    if clone.returncode == 0:
        subprocess.run(
            ["git", "-C", str(dest), "reset", "-q"], capture_output=True, check=False
        )


def restore_tests(root: Path, dest: Path, changes: ChangeSet) -> None:
    names = set(changes.paths) | changes.deleted
    for name in names:
        if source_files.is_test_path(name):
            (dest / name).unlink(missing_ok=True)
    for name in names:
        prior = changes.base_path(name)
        if changes.is_new_file(name) or not source_files.is_test_path(prior):
            continue
        blob = subprocess.check_output(
            ["git", "show", f"{changes.base}:{prior}"], cwd=root
        )
        target = dest / prior
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(blob)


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
    command = replay_command(root, config)
    timeout = int(config["test"].get("timeout_seconds") or DEFAULT_TEST_TIMEOUT)
    with tempfile.TemporaryDirectory(prefix="prior-suite-") as directory:
        dest = Path(directory)
        if dest.resolve().is_relative_to(root):
            raise ValueError("Set TMPDIR outside the checkout for replay")
        copy_current(root, dest)
        restore_tests(root, dest, changes)
        env = project_execution_env(
            {
                "PATH": replay_path(root, dest),
                "PYTHONPATH": "",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PWD": str(dest),
            }
        )
        run = run_command(command, dest, timeout, env)
    execution = gate_tests.parse_test_execution(run.output)
    result = gate_tests.evaluate_tests(run, execution, thresholds)
    return GateRun.from_outcome(result, None)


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
    previous = replay(root, delta, config, thresholds)
    gate.measurements["replay"] = {
        "base": delta.base,
        "status": previous.status,
        "executed": previous.measurements.get("executed"),
    }
    gate.details.append(f"Prior tests at {delta.base}: {previous.summary}")
    if previous.status != PASS:
        gate.status = previous.status
        gate.summary = "Prior tests did not pass against current code. Explain every changed behavior before certification."
        gate.items.append(
            GateItem("", None, "prior tests", "result", previous.status, "pass")
        )
        gate.details.extend(previous.details)
