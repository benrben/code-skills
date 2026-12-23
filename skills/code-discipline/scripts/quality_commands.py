"""Run project commands the way the quality loop needs them.

Every project command runs from the repository root with an environment that
keeps package managers offline, so a check never restores or upgrades the
project's dependencies. A command that runs too long is stopped together with
every process it started.
"""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
import time
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from gate_types import CommandRun, Runner

# The tail of a command's output that is kept. Large enough for Go's JSON
# test events, whose counts need every line.
OUTPUT_LIMIT = 4_000_000
STOP_GRACE_SECONDS = 2
# How often a running command is checked for an exited main process.
POLL_SECONDS = 0.5

OFFLINE_ENVIRONMENT = {
    "UV_NO_SYNC": "1",
    "UV_OFFLINE": "1",
    "PIP_NO_INDEX": "1",
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    "NPM_CONFIG_OFFLINE": "true",
    "YARN_ENABLE_NETWORK": "0",
    "BUNDLE_FROZEN": "true",
    "COMPOSER_DISABLE_NETWORK": "1",
    "CARGO_NET_OFFLINE": "true",
    "DOTNET_NOLOGO": "1",
    "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
    "GOPROXY": "off",
    "GOSUMDB": "off",
    "GOTOOLCHAIN": "local",
}

# Git hands a hook its repository's place. A command that works in another
# folder must not inherit them, or it changes the hook's repository instead.
GIT_PLACE_VARIABLES = frozenset(
    {
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_DIR",
        "GIT_GRAFT_FILE",
        "GIT_INDEX_FILE",
        "GIT_NAMESPACE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_PREFIX",
        "GIT_QUARANTINE_PATH",
        "GIT_SHALLOW_FILE",
        "GIT_WORK_TREE",
    }
)


def environment_without(names: Collection[str]) -> dict[str, str]:
    """The inherited environment except ``names``."""
    return {key: value for key, value in os.environ.items() if key not in names}


def project_execution_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Variables that stop common package managers from restoring dependencies,
    with ``extra`` applied last."""
    return {**OFFLINE_ENVIRONMENT, **(extra or {})}


def command_list(value: Any) -> list[str] | None:
    """A configured command (shell-style text or an argument array), or None
    when it is empty. Raises ValueError for any other shape."""
    if value is None or value == "" or value == []:
        return None
    if isinstance(value, str):
        return shlex.split(value)
    if isinstance(value, list) and all(
        isinstance(part, (str, int, float)) for part in value
    ):
        return [str(part) for part in value]
    raise ValueError("a command must be text or an array of arguments")


def run_command(
    command: Sequence[str],
    root: Path,
    timeout_seconds: int,
    env: Mapping[str, str] | None = None,
    *,
    without: Collection[str] = (),
) -> CommandRun:
    """Run ``command`` in ``root`` with ``env`` over the inherited environment,
    which loses the variables ``without`` names. The command reads no input.

    Exit 124 means it timed out (the whole process tree is stopped); 127
    means it could not start."""
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            list(command),
            cwd=root,
            env={**environment_without(without), **(env or {})},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            **_process_group_options(),
        )
    except OSError as error:
        return CommandRun(tuple(command), 127, str(error), _since(started))
    try:
        output, returncode, timed_out = _wait(
            process, started + max(1, timeout_seconds)
        )
    except BaseException:
        stop_process_tree(process)
        raise
    return CommandRun(
        tuple(command), returncode, _tail(output), _since(started), timed_out
    )


def _wait(process: subprocess.Popen[str], deadline: float) -> tuple[str, int, bool]:
    """The output, exit code and whether it timed out. A command whose own
    process has exited but whose output pipe a leftover process still holds
    is finished: its leftovers are stopped instead of waited for."""
    while True:
        step = min(POLL_SECONDS, deadline - time.monotonic())
        try:
            output, _ = process.communicate(timeout=max(0.01, step))
            return output or "", process.returncode, False
        except subprocess.TimeoutExpired as expired:
            if process.poll() is not None:
                return stop_process_tree(process, expired), process.returncode, False
            if time.monotonic() >= deadline:
                return stop_process_tree(process, expired), 124, True


def stop_process_tree(
    process: subprocess.Popen[str],
    expired: subprocess.TimeoutExpired | None = None,
) -> str:
    """Stop a command and every descendant; return the output captured so far.

    ``expired`` is the timeout that interrupted the wait, which holds what was
    read before it. Every step is bounded: a process that left the group and
    still holds the output pipe cannot keep the gate waiting."""
    captured = _partial_output(expired, "")
    if process.poll() is None:
        _signal_tree(process, signal.SIGTERM)
    finished, captured = _drain(process, captured)
    if finished:
        return captured
    _signal_tree(process, getattr(signal, "SIGKILL", signal.SIGTERM))
    finished, captured = _drain(process, captured)
    if not finished:
        _abandon(process)
    return captured


def _drain(process: subprocess.Popen[str], captured: str) -> tuple[bool, str]:
    """Whether the output pipe closed within the grace time, and the output."""
    try:
        output, _ = process.communicate(timeout=STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired as expired:
        return False, _partial_output(expired, captured)
    return True, output or ""


def _partial_output(expired: subprocess.TimeoutExpired | None, captured: str) -> str:
    """What a timed-out wait had read, or ``captured`` when it says nothing."""
    output = expired.output if expired is not None else None
    if isinstance(output, bytes):
        return output.decode(errors="replace")
    return output or captured


def _abandon(process: subprocess.Popen[str]) -> None:
    """Stop reading a pipe that a process outside the group keeps open.
    The stopped process itself is collected by ``subprocess`` later."""
    if process.stdout is not None:
        process.stdout.close()


def runner_for(root: Path) -> Runner:
    """The runner every gate uses: commands run in ``root``, offline. A Git
    hook's own repository variables stay out: a test that makes a temporary
    repository would write to the user's index and branch instead."""

    def run(
        command: Sequence[str],
        timeout_seconds: int,
        env: Mapping[str, str] | None = None,
    ) -> CommandRun:
        return run_command(
            command,
            root,
            timeout_seconds,
            project_execution_env(env),
            without=GIT_PLACE_VARIABLES,
        )

    return run


def _process_group_options() -> dict[str, Any]:
    if os.name == "nt":
        windows_subprocess: Any = subprocess
        return {"creationflags": int(windows_subprocess.CREATE_NEW_PROCESS_GROUP)}
    return {"start_new_session": True}


def _signal_tree(process: subprocess.Popen[str], signal_number: int) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return
    try:
        os.killpg(process.pid, signal_number)
    except ProcessLookupError:
        # The group already exited between the poll and the signal.
        return
    except PermissionError:
        # macOS refuses to signal a group whose only member has exited and
        # not been collected yet: there is nothing left to stop.
        return


def _tail(output: str | None) -> str:
    return (output or "")[-OUTPUT_LIMIT:]


def _since(started: float) -> float:
    return time.monotonic() - started
