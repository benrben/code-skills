"""Run a test command so that nothing it starts outlives it.

The command runs in its own process group. When it ends, times out or the
user stops this program, the whole group is stopped, so a server a test
started cannot linger.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import tempfile
import threading
from pathlib import Path
from types import FrameType
from typing import Callable, Iterator, Mapping, Optional, Sequence

Process = subprocess.Popen


class Stopped(Exception):
    """A stop signal ended the command, so its result means nothing."""


class State:
    """What runs now, and whether a stop signal came."""

    def __init__(self) -> None:
        self.stopping = False
        self.running: set[Process[bytes]] = set()
        self.stopped: set[Process[bytes]] = set()


STATE = State()


def stop_group(process: Process[bytes]) -> bool:
    """Stop the command and everything it started; False when all had ended."""
    killpg = getattr(os, "killpg", None)
    if killpg is None:
        process.kill()
        return True
    try:
        killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return False
    return True


def stop_running() -> None:
    """End every command that runs now, and refuse new ones."""
    STATE.stopping = True
    for process in list(STATE.running):
        STATE.stopped.add(process)
        stop_group(process)


def stop_signals() -> list[int]:
    """The signals that ask a program to stop. nohup ignores a hangup: keep that."""
    hangup = getattr(signal, "SIGHUP", None)
    found = [signal.SIGINT, signal.SIGTERM]
    if hangup is not None and signal.getsignal(hangup) != signal.SIG_IGN:
        found.append(hangup)
    return [int(number) for number in found]


@contextlib.contextmanager
def stops_handled(then: Optional[Callable[[], None]] = None) -> Iterator[None]:
    """Turn a stop signal into an orderly end: the command stops, `run` raises
    Stopped, and the caller cleans up as after any other error.

    A program started with & in a shell inherits an ignored SIGINT, so the
    handlers are set even then. Only the main thread can set them.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def handler(number: int, frame: Optional[FrameType]) -> None:
        first = not STATE.stopping
        stop_running()
        if first and then is not None:
            then()

    before = {number: signal.signal(number, handler) for number in stop_signals()}
    try:
        yield
    finally:
        for number, old in before.items():
            signal.signal(number, old or signal.SIG_DFL)
        STATE.stopping = False


def wait(process: Process[bytes], timeout: int) -> Optional[int]:
    """The exit code, or None after a timeout."""
    try:
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return None  # The caller reports this as a timeout and ends the group.


def wait_until_gone(timeout: int = 5) -> None:
    """Wait for the stopped commands, so none is left when this program ends."""
    for process in list(STATE.running):
        wait(process, timeout)


def finish(process: Process[bytes], timeout: int) -> Optional[int]:
    """Wait for the command, then end all it left behind, whatever happens."""
    STATE.running.add(process)
    try:
        if STATE.stopping:
            stop_running()
        code = wait(process, timeout)
    finally:
        stop_group(process)
        process.wait()
        STATE.running.discard(process)
    if process in STATE.stopped:
        STATE.stopped.discard(process)
        raise Stopped("the command was stopped")
    return code


def run(
    command: Sequence[str],
    cwd: Path,
    timeout: int,
    env: Optional[Mapping[str, str]] = None,
) -> tuple[Optional[int], str]:
    """The exit code (None after a timeout) and the combined output.

    Output goes to a file, not a pipe: a process the command leaves behind
    would hold a pipe open and make a finished run look like a timeout.
    """
    if STATE.stopping:
        raise Stopped("a stop was asked for")
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log:
        process = subprocess.Popen(
            list(command),
            cwd=cwd,
            env=None if env is None else dict(env),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        code = finish(process, timeout)
        log.seek(0)
        return code, log.read()
