"""Give a file back its own bytes, even when break_it is killed mid-break.

Before a break is written, the original is saved in `.proof/.break-it/`. A guard
process waits beside the run. When the run ends in any way, `kill -9` included,
the guard puts the original back. After a power cut, the next run does it.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterator

SAVED = Path(".proof") / ".break-it"
BUSY = "another --in-place run is working in this project. Wait until it ends."


class Changed(RuntimeError):
    """The file holds neither the original nor the break, so a person must look."""


def sync(path: Path, data: bytes) -> None:
    """Write a file and wait until the disk holds it."""
    with path.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def save(root: Path, path: Path, original: bytes, broken: bytes) -> None:
    """Save what `path` holds and will hold. The note comes last: without it,
    nothing was broken yet."""
    folder = root / SAVED
    folder.mkdir(parents=True, exist_ok=True)
    stat = path.stat()
    sync(folder / "original", original)
    sync(folder / "broken", broken)
    note = {
        "path": path.relative_to(root).as_posix(),
        "times": [stat.st_atime_ns, stat.st_mtime_ns],
    }
    sync(folder / "note.tmp", json.dumps(note).encode())
    os.replace(folder / "note.tmp", folder / "note.json")


def forget(root: Path) -> None:
    """Drop the saved copy, the note first, and `.proof/` when nothing else is in it."""
    folder = root / SAVED
    (folder / "note.json").unlink(missing_ok=True)
    shutil.rmtree(folder, ignore_errors=True)
    if folder.parent.is_dir() and not any(folder.parent.iterdir()):
        folder.parent.rmdir()


def put_back(root: Path) -> str:
    """Undo a break that a killed run left. The path, or "" when there is none."""
    folder = root / SAVED
    if not (folder / "note.json").is_file():
        return ""
    note = json.loads((folder / "note.json").read_text(encoding="utf-8"))
    path = root / note["path"]
    original = (folder / "original").read_bytes()
    now = path.read_bytes() if path.is_file() else None
    if now != original:
        # A run killed in the middle of a write leaves the start of either text.
        texts = (original, (folder / "broken").read_bytes())
        if now is None or not any(text.startswith(now) for text in texts):
            raise Changed(
                f"a killed run left a break in {note['path']}, and the file changed "
                f"after that. The original is {SAVED.as_posix()}/original. Compare "
                f"the two, then delete {SAVED.as_posix()}/."
            )
        path.write_bytes(original)
    os.utime(path, ns=(note["times"][0], note["times"][1]))
    forget(root)
    return "" if now == original else str(note["path"])


@contextlib.contextmanager
def only_run(root: Path, wait: bool = False) -> Iterator[None]:
    """Hold the project folder, so two runs cannot break it at the same time.
    The system lets go of it when the process ends, however it ends."""
    import fcntl

    handle = os.open(root, os.O_RDONLY)
    try:
        try:
            at_once = fcntl.LOCK_EX | fcntl.LOCK_NB
            fcntl.flock(handle, fcntl.LOCK_EX if wait else at_once)
        except BlockingIOError as error:
            raise RuntimeError(BUSY) from error
        yield
    finally:
        os.close(handle)


@contextlib.contextmanager
def guarded(root: Path) -> Iterator[None]:
    """Run the guard beside this process. Its input closes without a word only
    when this process is killed, because the system closes it then."""
    with only_run(root):
        guard = subprocess.Popen(
            [sys.executable, "-B", str(Path(__file__).resolve()), str(root)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            yield
        finally:
            guard.communicate(b"done")


def main() -> None:
    root = Path(sys.argv[1])
    if not sys.stdin.buffer.read():
        with only_run(root, wait=True):
            put_back(root)


if __name__ == "__main__":
    main()
