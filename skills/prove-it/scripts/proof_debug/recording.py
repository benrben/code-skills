"""Record a saved test or command, so the workspace can play it back.

The run gets three more settings. PYTHONPATH starts with runtime/, whose
sitecustomize.py records Python. NODE_OPTIONS loads runtime/record.mjs,
which records Node.js. PROOF_RECORD names a folder where each recorded
process writes its own file. This module joins those files into one
recording and keeps it under .proof/<feature>/recordings/.
"""

from __future__ import annotations

import bisect
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

import changes
import proof_actions
import proof_store

RUNTIME = Path(__file__).resolve().parent / "runtime"
PYTHON = (".py",)
SCRIPT = (".js", ".mjs", ".cjs")
SOURCES = ("tests", "commands", "scenarios")
NAME = re.compile(r"^(tests|commands|scenarios)-\d{1,4}$")
STEP_LIMIT = 6000
NOTHING = (
    "Nothing was recorded. Python records when it starts without -I or -E; "
    "Node.js needs version 20.6 or newer."
)
NO_STEPS = (
    "No changed line was recorded. The test may not run the changed code, or a "
    "coverage tool took over the recorder: try without it, such as without "
    "pytest --cov."
)
Json = dict[str, Any]


def watched(root: Path, base: str) -> list[str]:
    """The changed Python and JavaScript files: the code a recording follows."""
    return sorted(
        path
        for path in changes.changed_lines(root, base)
        if path.endswith(PYTHON + SCRIPT)
        and not path.startswith(proof_store.PROOF_DIR + "/")
    )


def joined(first: str, rest: str, between: str) -> str:
    return between.join(part for part in (first, rest) if part)


def environment(root: Path, files: list[str], out: str, focus: str) -> dict[str, str]:
    """The test's environment, with the recorders switched on."""
    env = dict(os.environ)
    env.update(
        PROOF_RECORD=out,
        PROOF_RECORD_ROOT=str(root.resolve()),
        PROOF_RECORD_FILES=json.dumps([str((root / name).resolve()) for name in files]),
        PROOF_RECORD_FOCUS=focus,
    )
    if any(name.endswith(PYTHON) for name in files):
        env["PYTHONPATH"] = joined(str(RUNTIME), env.get("PYTHONPATH", ""), os.pathsep)
    if any(name.endswith(SCRIPT) for name in files):
        loader = "--import=" + (RUNTIME / "record.mjs").as_uri()
        env["NODE_OPTIONS"] = joined(loader, env.get("NODE_OPTIONS", ""), " ")
    return env


def json_lines(path: Path) -> list[Json]:
    if not path.is_file():
        return []
    found = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            found.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a process killed mid-write leaves half a line
    return found


def node_tests(steps: list[Json], checks: list[Json]) -> list[Json]:
    """Each test a Node process ran, in order, from the steps and checks."""
    spans: dict[str, list[int]] = {}
    for index, step in enumerate(steps):
        if step["t"]:
            spans.setdefault(step["t"], [index, index])[1] = index
    for check in checks:
        spans.setdefault(check["t"], [check["step"], check["step"]])
    tests = []
    for name, (start, last) in spans.items():
        if not name:
            continue
        results = [check["ok"] for check in checks if check["t"] == name]
        ok = all(results) if results else None
        tests.append(
            {"id": name, "name": name, "start": start, "end": last + 1, "ok": ok}
        )
    return sorted(tests, key=lambda item: item["start"])


Lines = dict[str, dict[str, set[int]]]


def add_lines(lines: Lines, test: str, path: str, numbers: Any) -> None:
    lines.setdefault(test, {}).setdefault(path, set()).update(numbers)


def sorted_lines(lines: Lines) -> dict[str, dict[str, list[int]]]:
    return {t: {p: sorted(n) for p, n in paths.items()} for t, paths in lines.items()}


def of_kind(items: list[Json], kind: str) -> list[Json]:
    """The items of one kind, without the kind: steps, checks or lines."""
    found = [item for item in items if item.get("k") == kind]
    for item in found:
        item.pop("k")
    return found


def node_part(main: Path) -> Json:
    """One Node process: what its main thread and its helper thread wrote."""
    pid = main.name.split("-")[1]
    items = json_lines(main) + json_lines(main.with_name(f"node-{pid}-steps.jsonl"))
    start = next((item for item in items if item.get("k") == "start"), {})
    truncated = any(item.get("k") == "truncated" for item in items)
    steps = sorted(of_kind(items, "step"), key=lambda item: item["seq"])
    order = [step.pop("seq") for step in steps]
    checks = of_kind(items, "check")
    for check in checks:
        check["step"] = bisect.bisect_left(order, check.pop("seq"))
    lines: Lines = {}
    for item in of_kind(items, "cov"):
        add_lines(lines, item["t"], item["path"], [item["line"]])
    return {
        "lang": "js",
        "started": start.get("started", 0),
        "argv": start.get("argv", []),
        "steps": steps,
        "checks": sorted(checks, key=lambda item: item["step"]),
        "lines": sorted_lines(lines),
        "tests": node_tests(steps, checks),
        "truncated": truncated,
    }


def parts(folder: Path) -> list[Json]:
    """Every recorded process, the first to start first."""
    found = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in folder.glob("py-*.json")
    ]
    found += [node_part(path) for path in folder.glob("node-*-main.jsonl")]
    return sorted(found, key=lambda part: part["started"])


def merge(found: list[Json]) -> Json:
    """One recording from many processes, played one after another."""
    steps: list[Json] = []
    checks: list[Json] = []
    tests: list[Json] = []
    lines: Lines = {}
    for part in found:
        offset = len(steps)
        steps += part["steps"]
        checks += [dict(check, step=check["step"] + offset) for check in part["checks"]]
        tests += [shifted(test, offset) for test in part["tests"]]
        for test, paths in part["lines"].items():
            for path, numbers in paths.items():
                add_lines(lines, test, path, numbers)
    cut = len(steps) > STEP_LIMIT or any(part["truncated"] for part in found)
    return {
        "steps": steps[:STEP_LIMIT],
        "checks": checks,
        "tests": tests,
        "lines": sorted_lines(lines),
        "truncated": cut,
        "languages": sorted({part["lang"] for part in found}),
    }


def shifted(test: Json, offset: int) -> Json:
    moved = dict(test, start=test["start"] + offset)
    if moved.get("end") is not None:
        moved["end"] += offset
    return moved


def folder(root: Path, feature: str) -> Path:
    return proof_store.folder(root, feature) / "recordings"


def record(
    root: Path,
    spec: Json,
    source: str,
    index: int,
    base: str,
    focus: str = "",
    inputs: Any = None,
) -> Json:
    """Run one saved test or command with the recorders on, and keep what they saw."""
    if source not in SOURCES:
        raise ValueError(f"record one of: {', '.join(SOURCES)}")
    item = proof_actions.saved(spec, source, index)
    if source == "scenarios":
        item = proof_actions.with_inputs(item, inputs)
    if "command" not in item:
        raise ValueError("only a test, a command or a command scenario can be recorded")
    files = watched(root, base)
    if not files:
        raise ValueError("no changed Python or JavaScript file to follow")
    code = proof_store.code_digest(root, spec)
    with tempfile.TemporaryDirectory(prefix="proof-record-") as out:
        run = proof_actions.execute(
            root, item, base, environment(root, files, out, focus)
        )
        found = parts(Path(out))
    if source == "tests":
        run = proof_store.record_run(root, spec["feature"], {**run, "code": code})
    joined_parts = merge(found)
    missing = NO_STEPS if found else NOTHING
    recording = {
        **joined_parts,
        "name": f"{source}-{index}",
        "title": run["test"],
        "focus": focus,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "outcome": run["outcome"],
        "code": code,
        "files": files,
        "note": "" if joined_parts["steps"] else missing,
    }
    target = folder(root, spec["feature"])
    target.mkdir(parents=True, exist_ok=True)
    (target / (recording["name"] + ".json")).write_text(
        json.dumps(recording), encoding="utf-8"
    )
    return {"recording": recording, "run": run}


def load(root: Path, feature: str, name: str) -> Json:
    if not NAME.match(name):
        raise ValueError(f"no recording called {name!r}")
    path = folder(root, feature) / (name + ".json")
    if not path.is_file():
        raise FileNotFoundError(f"no recording called {name!r} yet")
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


def summaries(root: Path, feature: str) -> list[Json]:
    """Every recording without its steps: enough for the checks and the code view."""
    found = []
    place = folder(root, feature)
    for path in sorted(place.glob("*.json")) if place.is_dir() else []:
        if NAME.match(path.stem):
            data = proof_store.saved_object(path)
            if data:
                data["count"] = len(data.pop("steps", []))
                found.append(data)
    return sorted(found, key=lambda item: item["at"], reverse=True)
