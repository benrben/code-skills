"""The proof records of a project, kept under .proof/<feature>/.

Each feature folder holds proof.json (what to show), runs.jsonl (every test
run), review.json and verdict.json (the developer's review) and shots/.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import changes
import proof_diagram

PROOF_DIR = ".proof"
MODES = ("ui", "api", "full", "script")
NEEDS = {
    "ui": ("after_url",),
    "api": ("api_base",),
    "full": ("after_url", "api_base"),
    "script": (),
}
WHOLE_FILE = 100_000
# A file whose rows are all added is new; all removed is deleted.
ONLY_KIND: dict[tuple[str, ...], str] = {("+",): "added", ("-",): "deleted"}
SCENARIO_ACTIONS = ("open", "request", "command")
INPUT_NAME = re.compile(r"^\w{1,40}$")
FEATURE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SHOT = re.compile(r"^[\w.-]+\.(png|jpe?g|gif|webp)$", re.I)
# Python tracebacks, then "path:line" as most other tools print it.
LOCATIONS = (
    re.compile(r'File "([^"]+)", line (\d+)'),
    re.compile(r"([\w./\\-]+\.\w+):(\d+)(?::\d+)?"),
)
Json = dict[str, Any]


def folder(root: Path, feature: str) -> Path:
    if not FEATURE.match(feature):
        raise ValueError(f"feature names use a-z, 0-9, '.', '_' and '-': {feature!r}")
    return root / PROOF_DIR / feature


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def web_address(value: Any) -> bool:
    parsed = urlparse(value if isinstance(value, str) else "")
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def test_problems(tests: Any, key: str = "tests") -> list[str]:
    if not isinstance(tests, list) or not tests:
        return [key + " must list at least one {name, command}"]
    problems = []
    for index, test in enumerate(tests):
        command = test.get("command") if isinstance(test, dict) else None
        if not isinstance(command, list) or not command:
            problems.append(f"{key}[{index}].command must be a list of words")
        elif not all(isinstance(word, str) for word in command):
            problems.append(f"{key}[{index}].command must hold only strings")
    return problems


def test_names(tests: Any) -> list[str]:
    """The name each test run is saved under: its name, or else its command."""
    names = []
    for test in tests if isinstance(tests, list) else []:
        command = test.get("command") if isinstance(test, dict) else None
        if isinstance(command, list) and all(isinstance(w, str) for w in command):
            names.append(str(test.get("name", " ".join(command))))
    return names


def request_problems(requests: Any) -> list[str]:
    if not isinstance(requests, list):
        return ["requests must be a list"]
    return [
        f"requests[{index}] needs a method and a path that starts with /"
        for index, item in enumerate(requests)
        if not isinstance(item, dict)
        or not isinstance(item.get("method"), str)
        or not str(item.get("path", "")).startswith("/")
    ]


def good_inputs(inputs: Any) -> bool:
    """Scenario inputs: {name: default}, each default a string or a number."""
    if not isinstance(inputs, dict):
        return False
    return all(
        INPUT_NAME.match(str(name)) and isinstance(value, (str, int, float))
        for name, value in inputs.items()
    )


def scenario_action_problems(item: Json) -> list[str]:
    rules = [
        (
            len([key for key in SCENARIO_ACTIONS if key in item]) > 1,
            " takes one of open, request or command",
        ),
        (
            "open" in item and not str(item["open"]).startswith("/"),
            ".open must be a path that starts with /",
        ),
        (
            "request" in item and bool(request_problems([item["request"]])),
            ".request needs a method and a path that starts with /",
        ),
        (
            "command" in item and bool(test_problems([item], "command")),
            ".command must be a list of words",
        ),
        (
            "inputs" in item and not good_inputs(item["inputs"]),
            ".inputs must map names (letters, digits, _) to default values",
        ),
    ]
    return [text for broken, text in rules if broken]


def scenario_link_problems(item: Json, spec: Json) -> list[str]:
    check = item.get("check", {})
    test = check.get("test") if isinstance(check, dict) else None
    ids = [node.get("id") for node in (spec.get("diagram") or {}).get("nodes", [])]
    rules = [
        (
            bool(check) and test not in test_names(spec.get("tests")),
            ".check.test must name one of the tests",
        ),
        ("node" in item and item["node"] not in ids, ".node must name a diagram box"),
    ]
    return [text for broken, text in rules if broken]


def scenario_problems(index: int, item: Any, spec: Json) -> list[str]:
    where = f"scenarios[{index}]"
    if not isinstance(item, dict) or not isinstance(item.get("name"), str):
        return [f"{where} needs a name"]
    found = scenario_action_problems(item) + scenario_link_problems(item, spec)
    return [where + text for text in found]


def scenarios_problems(spec: Json) -> list[str]:
    items = spec.get("scenarios", [])
    if not isinstance(items, list):
        return ["scenarios must be a list"]
    return [
        text
        for i, item in enumerate(items)
        for text in scenario_problems(i, item, spec)
    ]


def problems(spec: Any) -> list[str]:
    """What is wrong with a proof.json, in words the agent can act on."""
    if not isinstance(spec, dict):
        return ["proof.json must hold a JSON object"]
    mode = spec.get("mode")
    if mode not in MODES:
        return [f"mode must be one of {', '.join(MODES)}"]
    found = [
        f"{key} must be an http or https address"
        for key in (*NEEDS[mode], "before_url")
        if (key in NEEDS[mode] or spec.get(key)) and not web_address(spec.get(key))
    ]
    found += test_problems(spec.get("tests"))
    if mode == "script":
        found += test_problems(spec.get("commands"), "commands")
    found += request_problems(spec.get("requests", []))
    names = test_names(spec.get("tests"))
    found += proof_diagram.problems(spec.get("diagram"), names)
    return found if found else scenarios_problems(spec)


def load(root: Path, feature: str) -> Json:
    path = folder(root, feature) / "proof.json"
    spec = read_json(path, None)
    if spec is None:
        raise FileNotFoundError(f"no proof spec at {path}")
    found = problems(spec) or proof_diagram.missing_files(root, spec.get("diagram"))
    if found:
        raise ValueError("; ".join(found))
    spec["feature"] = feature
    return dict(spec)


def runs(root: Path, feature: str) -> list[Json]:
    path = folder(root, feature) / "runs.jsonl"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def record_run(root: Path, feature: str, run: Json) -> Json:
    entry = {**run, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    path = folder(root, feature) / "runs.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry) + "\n")
    return entry


def summary(root: Path, feature: str) -> Json:
    spec = read_json(folder(root, feature) / "proof.json", {})
    spec = spec if isinstance(spec, dict) else {}
    last = (runs(root, feature) or [{}])[-1]
    return {
        "feature": feature,
        "mode": spec.get("mode", "?"),
        "summary": spec.get("summary", ""),
        "verdict": read_json(folder(root, feature) / "verdict.json", {}).get("status"),
        "last_run": last.get("outcome"),
    }


def proofs(root: Path) -> list[Json]:
    """Every proven feature, newest change first."""
    base = root / PROOF_DIR
    names = [path.parent for path in base.glob("*/proof.json")] if base.is_dir() else []
    names.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return [summary(root, path.name) for path in names if FEATURE.match(path.name)]


def shots(root: Path, feature: str) -> list[str]:
    path = folder(root, feature) / "shots"
    if not path.is_dir():
        return []
    return sorted(item.name for item in path.iterdir() if SHOT.match(item.name))


def shot_path(root: Path, feature: str, name: str) -> Optional[Path]:
    path = folder(root, feature) / "shots" / name
    return path if SHOT.match(name) and path.is_file() else None


def file_view(path: str, rows: list[changes.Row]) -> Json:
    kinds = [row[0] for row in rows]
    status = ONLY_KIND.get(tuple(sorted(set(kinds))), "modified")
    digest = hashlib.sha1(json.dumps(rows).encode("utf-8")).hexdigest()[:16]
    return {
        "path": path,
        "status": status,
        "added": kinds.count("+"),
        "removed": kinds.count("-"),
        "digest": digest,
        "rows": [list(row) for row in rows],
    }


def code_view(root: Path, base: str) -> list[Json]:
    """Each changed file, whole, with its rows for the code panel."""
    diffs = changes.file_diffs(root, base, context=WHOLE_FILE)
    return [
        file_view(path, rows)
        for path, rows in sorted(diffs.items())
        if not path.startswith(PROOF_DIR + "/")
    ]


def git_info(root: Path, base: str) -> Json:
    """The branch and what the change is compared with, for the header."""
    try:
        branch = changes.git(root, "rev-parse", "--abbrev-ref", "HEAD").strip()
    except RuntimeError:
        branch = ""
    return {"branch": branch, "base": "last commit" if base == "HEAD" else base}


def failing_lines(output: str, root: Path, paths: list[str]) -> dict[str, list[int]]:
    """Changed-file lines that the test output names, such as a traceback."""
    wanted = set(paths)
    found: dict[str, set[int]] = {}
    for pattern in LOCATIONS:
        for name, line in pattern.findall(output):
            relative = relative_name(name, root)
            if relative in wanted:
                found.setdefault(relative, set()).add(int(line))
    return {path: sorted(lines) for path, lines in found.items()}


def relative_name(name: str, root: Path) -> str:
    path = Path(name.replace("\\", "/"))
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return ""


def trace(root: Path, spec: Json, since: int) -> Json:
    """Trace events after line `since` of the file the app writes in full mode."""
    name = spec.get("trace")
    path = (root / name).resolve() if isinstance(name, str) else None
    if path is None or root.resolve() not in path.parents or not path.is_file():
        return {"events": [], "next": since, "missing": name}
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    events = []
    for line in lines[since:]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            events.append({"layer": "?", "name": line[:200], "ok": False})
    return {"events": events, "next": len(lines)}
