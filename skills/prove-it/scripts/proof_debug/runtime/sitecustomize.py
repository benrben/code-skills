"""Records a Python test run line by line, for the proof workspace's debugger.

The workspace puts this folder first on PYTHONPATH when it records a test.
Python then loads this file when the test starts, and in every Python process
the test starts. It does nothing unless PROOF_RECORD names a folder.

For the files PROOF_RECORD_FILES lists, it keeps each line that ran with its
function, call depth and local values; the lines each test ran; and each
unittest check with the values it compared. When the process ends it writes
them as JSON into the PROOF_RECORD folder.
"""

from __future__ import annotations

import atexit
import functools
import importlib.machinery
import importlib.util
import json
import os
import reprlib
import sys
import threading
import time
import types
from typing import Any, Callable, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
STEP_LIMIT = 4000
VALUES_PER_STEP = 15
# The unittest checks whose values the recording shows.
CHECKS = (
    "assertEqual",
    "assertNotEqual",
    "assertTrue",
    "assertFalse",
    "assertIs",
    "assertIsNot",
    "assertIsNone",
    "assertIsNotNone",
    "assertIn",
    "assertNotIn",
    "assertIsInstance",
    "assertNotIsInstance",
    "assertGreater",
    "assertGreaterEqual",
    "assertLess",
    "assertLessEqual",
    "assertAlmostEqual",
    "assertNotAlmostEqual",
    "assertRegex",
    "assertNotRegex",
    "assertCountEqual",
)
HIDDEN = (types.ModuleType, types.FunctionType, types.BuiltinFunctionType, type)
SHORT = reprlib.Repr()
SHORT.maxstring = SHORT.maxother = 80
SHORT.maxlist = SHORT.maxtuple = SHORT.maxdict = SHORT.maxset = 6
SHORT.maxlevel = 3
Json = dict[str, Any]
Trace = Optional[Callable[..., Any]]


def text(value: Any) -> str:
    """A short repr; a value whose repr fails still gets a line."""
    try:
        return SHORT.repr(value)
    except Exception as error:  # a broken __repr__ must not stop the test
        return f"<{type(value).__name__}: repr failed with {type(error).__name__}>"


def matches(test: str, focus: str) -> bool:
    """A test id is Class.method. The focus may name it, its method or its class,
    or be the page's id: with the module before it, or the [...] of one case."""
    focus = focus.partition("[")[0]
    known = (test, test.rpartition(".")[2], test.partition(".")[0])
    return focus in known or (bool(test) and focus.endswith("." + test))


def test_file(filename: str) -> bool:
    name = os.path.basename(filename)
    return name.startswith("test_") or name.endswith("_test.py")


def failures(result: Any) -> Optional[int]:
    if result is None:
        return None
    found = (result.failures, result.errors, getattr(result, "unexpectedSuccesses", []))
    return sum(len(items) for items in found)


class Recorder:
    """What one process ran in the watched files, kept until it ends."""

    def __init__(self, root: str, files: set[str], focus: str, limit: int) -> None:
        self.root, self.files, self.focus, self.limit = root, files, focus, limit
        self.names: dict[str, Optional[str]] = {}
        self.depths: dict[int, int] = {}
        self.raising: set[int] = set()
        self.steps: list[Json] = []
        self.lines: dict[str, dict[str, set[int]]] = {}
        self.checks: list[Json] = []
        self.tests: list[Json] = []
        self.test = ""
        self.in_unittest = False
        self.in_check = False
        self.truncated = False
        self.started = time.time()

    def relative(self, filename: str) -> Optional[str]:
        """The project path of a watched file, or None for any other file."""
        try:
            return self.names[filename]
        except KeyError:
            real = os.path.realpath(filename)
            found = os.path.relpath(real, self.root) if real in self.files else None
            self.names[filename] = found
            return found

    def place(self, filename: str) -> str:
        real = os.path.realpath(filename)
        inside = real.startswith(os.path.realpath(self.root) + os.sep)
        return os.path.relpath(real, self.root) if inside else filename

    # ---- tests ----

    def begin(self, test: str, name: str) -> None:
        self.test = test
        self.tests.append({"id": test, "name": name, "start": len(self.steps)})

    def end(self, ok: Optional[bool]) -> None:
        if self.tests:
            self.tests[-1].update(end=len(self.steps), ok=ok)
        self.test = ""

    def function_test(self, frame: types.FrameType) -> None:
        """A pytest test is a function named test_ in a test file."""
        code = frame.f_code
        if self.in_unittest or not code.co_name.startswith("test"):
            return
        if not test_file(code.co_filename):
            return
        owner = frame.f_locals.get("self")
        suite = type(owner).__name__ if owner is not None else ""
        suite = suite or os.path.splitext(os.path.basename(code.co_filename))[0]
        self.begin(f"{suite}.{code.co_name}", code.co_name)

    def run_wrapper(self, original: Callable[..., Any]) -> Callable[..., Any]:
        """unittest's TestCase.run, so setUp and tearDown count for the test."""
        recorder = self

        @functools.wraps(original)
        def run(case: Any, result: Any = None) -> Any:
            before = failures(result)
            method = getattr(case, "_testMethodName", "test")
            recorder.begin(f"{type(case).__name__}.{method}", method)
            recorder.in_unittest = True
            try:
                return original(case, result)
            finally:
                recorder.in_unittest = False
                after = failures(result)
                recorder.end(None if before is None else after == before)

        return run

    def check_wrapper(
        self, name: str, original: Callable[..., Any]
    ) -> Callable[..., Any]:
        """One assert method, so the recording shows what it compared."""
        recorder = self

        @functools.wraps(original)
        def check(case: Any, *args: Any, **kwargs: Any) -> Any:
            if recorder.in_check:
                return original(case, *args, **kwargs)
            recorder.in_check = True
            caller = sys._getframe(1)
            error: Optional[BaseException] = None
            try:
                return original(case, *args, **kwargs)
            except BaseException as raised:
                error = raised
                raise
            finally:
                recorder.in_check = False
                recorder.add_check(name, args, caller, error)

        return check

    def add_check(
        self,
        name: str,
        args: tuple[Any, ...],
        caller: types.FrameType,
        error: Optional[BaseException],
    ) -> None:
        self.checks.append(
            {
                "t": self.test,
                "path": self.place(caller.f_code.co_filename),
                "line": caller.f_lineno,
                "method": name,
                "values": [text(value) for value in args[:3]],
                "ok": error is None,
                "message": str(error or "")[:300],
                "step": len(self.steps),
            }
        )

    # ---- tracing ----

    def depth_of(self, frame: Optional[types.FrameType]) -> int:
        """How many watched calls are below this frame, -1 when none."""
        while frame is not None:
            found = self.depths.get(id(frame))
            if found is not None:
                return found
            frame = frame.f_back
        return -1

    def on_call(self, frame: types.FrameType, event: str, arg: Any) -> Trace:
        """The trace for every new frame: notes tests, traces watched code."""
        if event != "call":
            return None
        self.function_test(frame)
        path = self.relative(frame.f_code.co_filename)
        if path is None:
            return None
        self.depths[id(frame)] = self.depth_of(frame.f_back) + 1
        self.step(frame, path, "call", arg)
        return self.on_event

    def on_event(self, frame: types.FrameType, event: str, arg: Any) -> Trace:
        """The trace inside a watched frame: lines, returns and errors."""
        path = self.relative(frame.f_code.co_filename) or ""
        event = self.unwinding(id(frame), event)
        if event in ("line", "return", "exception", "unwind"):
            self.step(frame, path, event, arg)
        if event in ("return", "unwind"):
            self.depths.pop(id(frame), None)
        return self.on_event

    def unwinding(self, frame: int, event: str) -> str:
        """A return right after an error that no line caught is the error leaving."""
        if event == "exception":
            self.raising.add(frame)
        elif event == "line":
            self.raising.discard(frame)
        elif event == "return" and frame in self.raising:
            self.raising.discard(frame)
            return "unwind"
        return event

    def keeps(self) -> bool:
        if self.focus and not matches(self.test, self.focus):
            return False
        if len(self.steps) >= self.limit:
            self.truncated = True
            return False
        return True

    def step(self, frame: types.FrameType, path: str, event: str, arg: Any) -> None:
        line = frame.f_lineno
        if line < 1:
            return
        self.lines.setdefault(self.test, {}).setdefault(path, set()).add(line)
        if not self.keeps():
            return
        item = {
            "t": self.test,
            "path": path,
            "line": line,
            "fn": frame.f_code.co_name,
            "depth": self.depths.get(id(frame), 0),
            "event": event,
            "vars": values(frame),
        }
        if event == "return":
            item["value"] = text(arg)
        elif event == "exception":
            item["value"] = f"{arg[0].__name__}: {text(arg[1])}"
        self.steps.append(item)

    # ---- the result ----

    def result(self) -> Json:
        return {
            "lang": "py",
            "started": self.started,
            "argv": sys.argv[:8],
            "steps": self.steps,
            "lines": {
                test: {path: sorted(lines) for path, lines in paths.items()}
                for test, paths in self.lines.items()
            },
            "checks": self.checks,
            "tests": self.tests,
            "truncated": self.truncated,
        }

    def save(self, folder: str) -> None:
        sys.settrace(None)
        threading.settrace(stop_tracing)
        path = os.path.join(folder, f"py-{os.getpid()}.json")
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(self.result(), stream)


def stop_tracing(frame: types.FrameType, event: str, arg: Any) -> Trace:
    """A trace that traces nothing, for threads that start after the end."""
    return None


def values(frame: types.FrameType) -> dict[str, str]:
    """The frame's own values, without modules, functions and classes."""
    found: dict[str, str] = {}
    for name, value in list(frame.f_locals.items()):
        if name.startswith(("__", ".")) or isinstance(value, HIDDEN):
            continue
        found[name] = text(value)
        if len(found) >= VALUES_PER_STEP:
            break
    return found


def watch_unittest(recorder: Recorder, case: Any = None) -> None:
    """Wrap TestCase.run and its assert methods; a test passes its own class."""
    import unittest

    case = case or unittest.TestCase
    wrapped = {"run": recorder.run_wrapper(case.run)}
    for name in CHECKS:
        original = getattr(case, name, None)
        if original is not None:
            wrapped[name] = recorder.check_wrapper(name, original)
    for name, function in wrapped.items():
        setattr(case, name, function)


def install(environ: dict[str, str]) -> Optional[Recorder]:
    """Start recording when the workspace asked for it."""
    folder = environ.get("PROOF_RECORD")
    if not folder:
        return None
    names = json.loads(environ.get("PROOF_RECORD_FILES", "[]"))
    files = {os.path.realpath(name) for name in names}
    recorder = Recorder(
        environ.get("PROOF_RECORD_ROOT") or os.getcwd(),
        files,
        environ.get("PROOF_RECORD_FOCUS", ""),
        int(environ.get("PROOF_RECORD_STEPS") or STEP_LIMIT),
    )
    watch_unittest(recorder)
    sys.settrace(recorder.on_call)
    threading.settrace(recorder.on_call)
    atexit.register(recorder.save, folder)
    return recorder


def load_hidden_sitecustomize() -> None:
    """This file hides the project's own sitecustomize, so load that one too."""
    sys.path[:] = [entry for entry in sys.path if os.path.abspath(entry or ".") != HERE]
    spec = importlib.machinery.PathFinder.find_spec("sitecustomize", sys.path)
    if spec is None or spec.loader is None or spec.origin == os.path.abspath(__file__):
        return
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)


if __name__ == "sitecustomize":
    load_hidden_sitecustomize()
    RECORDER = install(dict(os.environ))
