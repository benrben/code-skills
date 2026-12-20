"""Run a test command so that nothing it starts outlives it.

The command runs in its own process group. When it ends or times out, the
whole group is stopped, so a server a test started cannot linger.
"""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Mapping, Optional, Sequence


def stop_group(process: subprocess.Popen[bytes]) -> bool:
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
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log:
        process = subprocess.Popen(
            list(command),
            cwd=cwd,
            env=None if env is None else dict(env),
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            code: Optional[int] = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            code = None
        stop_group(process)
        process.wait()
        log.seek(0)
        return code, log.read()
