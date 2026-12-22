"""Bind certifications to repository inputs and keep trusted counts across attempts."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import source_files
from diff_scope import ChangeSet
from gate_types import BLOCKED, FAIL, PASS, GateItem
from quality_model import Analysis, GateRun, write_json_atomic

HEAD = "HEAD"
# In the cache mirror this key names the project, with 0 as its count.
PROJECT_PREFIX = "project:"
CHANGED_NAMES = 3


def revision(root: Path) -> str:
    """HEAD of the repository that holds ``root``; "" outside Git."""
    return _git_line(root, "rev-parse", "--verify", HEAD)


def _git_line(root: Path, *arguments: str) -> str:
    """The first line git prints; "" when it fails or is not installed."""
    if not shutil.which("git"):
        return ""
    result = subprocess.run(["git", *arguments], cwd=root, capture_output=True)
    lines = result.stdout.decode(errors="replace").splitlines()
    return lines[0].strip() if result.returncode == 0 and lines else ""


def input_digests(root: Path, policy: list[Path], outputs: set[Path]) -> dict[str, str]:
    """One digest per file the certification depends on, and the revision."""
    paths = set(source_files.walk_files(root)).difference(outputs)
    paths.update(p for p in policy if p.is_file())
    digests = {str(path): file_digest(path) for path in sorted(paths)}
    return {HEAD: revision(root), **digests}


def file_digest(path: Path) -> str:
    """Content, mode, inode and times. A file nobody may read still counts:
    the gates that need its text report it themselves."""
    try:
        info = path.stat()
    except OSError:
        return "missing"
    stamp = (info.st_mode, info.st_ctime_ns, info.st_mtime_ns, info.st_ino)
    digest = hashlib.sha256(repr(stamp).encode())
    try:
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(131072), b""):
                digest.update(block)
    except OSError:
        digest.update(b"unreadable")
    return digest.hexdigest()


def combined(digests: dict[str, str]) -> str:
    text = json.dumps(sorted(digests.items()))
    return hashlib.sha256(text.encode()).hexdigest()


def fingerprint(root: Path, policy: list[Path], outputs: set[Path]) -> str:
    return combined(input_digests(root, policy, outputs))


def changed_inputs(root: Path, before: dict[str, str], after: dict[str, str]) -> str:
    """The first changed inputs, named from ``root``."""
    names = [
        name.replace(f"{root}/", "", 1)
        for name in sorted(before.keys() | after.keys())
        if before.get(name) != after.get(name)
    ]
    more = len(names) - CHANGED_NAMES
    text = ", ".join(names[:CHANGED_NAMES])
    return f"{text} and {more} more" if more > 0 else text


def suite_key(scope: str, config: dict[str, Any]) -> str:
    command = config.get("test", {}).get("command")
    return scope + ":" + hashlib.sha256(json.dumps(command).encode()).hexdigest()


def state_directory(root: Path) -> Path:
    """A checkout has one ledger and lock, independent of cache and output choices."""
    marker = root.resolve() / ".git"
    if marker.is_file():
        folder = _git_line(root, "rev-parse", "--absolute-git-dir")
        if not folder:
            raise ValueError(f"Git cannot read the repository that {marker} names")
        return Path(folder) / "quality-loop"
    return (marker if marker.is_dir() else root.resolve() / ".quality") / "quality-loop"


def declarations(name: str, text: str) -> set[str]:
    """Static named cases, without importing the project or running test discovery."""
    if name.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            return set()
        return python_cases(tree.body, name)
    pattern = CASE_PATTERNS.get(Path(name).suffix)
    return (
        {f"{name}::{case}" for case in re.findall(pattern, text, re.M)}
        if pattern
        else set()
    )


CASE_PATTERNS = {
    **dict.fromkeys(
        (".js", ".jsx", ".ts", ".tsx", ".cjs", ".mjs"),
        r"""^[ \t]*(?:it|test)\s*\(\s*["']([^"'\n]+)["']""",
    ),
    ".go": r"^func\s+(Test\w+)\(",
    ".rs": r"^[ \t]*#\[test\]\s*(?:async\s+)?fn\s+(\w+)\(",
}


def python_cases(nodes: list[ast.stmt], prefix: str) -> set[str]:
    result = set()
    for node in nodes:
        if isinstance(node, ast.ClassDef):
            result.update(python_cases(node.body, f"{prefix}::{node.name}"))
        elif isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ) and node.name.startswith("test"):
            result.add(f"{prefix}::{node.name}")
    return result


def current_cases(root: Path) -> set[str]:
    names = set()
    for path in source_files.walk_files(root):
        rel = path.relative_to(root).as_posix()
        if source_files.is_test_path(rel) and path.suffix in CASE_PATTERNS.keys() | {
            ".py"
        }:
            names.update(declarations(rel, source_files.read_text(path)))
    return names


def base_cases(root: Path, changes: ChangeSet) -> set[str]:
    names = set()
    for rel in set(changes.paths) | changes.deleted:
        if source_files.is_test_path(changes.base_path(rel)):
            names.update(
                declarations(changes.base_path(rel), changes.base_text(root, rel) or "")
            )
    return names


def checked_counts(data: Any) -> dict[str, int]:
    if not isinstance(data, dict) or any(
        type(v) is not int or v < 0 for v in data.values()
    ):
        raise ValueError("Invalid test-count ledger")
    return dict(data)


def checked_cases(data: Any) -> dict[str, list[str]]:
    if not isinstance(data, dict):
        raise ValueError("Invalid test identities")
    for cases in data.values():
        if not isinstance(cases, list) or not all(
            isinstance(case, str) for case in cases
        ):
            raise ValueError("Invalid test identities")
    return dict(data)


def read_ledger(path: Path, *keys: str) -> Any:
    """The JSON in ``path``, or its values at ``keys``; a damaged ledger is an
    error that names the file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [data[key] for key in keys] if keys else data
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(f"Damaged test-count ledger {path}: {error!r}") from error


def project_key(root: Path) -> str:
    """Names the project by its first commit, so another project that later
    lives at the same path does not inherit its counts."""
    return PROJECT_PREFIX + _git_line(root, "rev-list", "--max-parents=0", HEAD)


def suite(key: str) -> str:
    return "suite:" + key.partition(":")[2]


class Evidence:
    """Authoritative per-worktree history with a backward-compatible cache mirror."""

    def __init__(self, path: Path, root: Path, previous: dict[str, Any] | None):
        self.path = path
        self.root = root
        self.store = state_directory(root) / "verified.json"
        self.counts: dict[str, int] = {}
        self.cases: dict[str, list[str]] = {}
        mirrored = checked_counts(read_ledger(path)) if path.is_file() else {}
        if self.store.exists():
            counts, cases = read_ledger(self.store, "verified_counts", "verified_cases")
            self.counts = checked_counts(counts)
            self.cases = checked_cases(cases)
            return
        self.counts = self._own_counts(mirrored)
        if previous and previous.get("root") == str(root):
            self._restore(previous.get("baselines") or {})

    def _own_counts(self, mirrored: dict[str, int]) -> dict[str, int]:
        """The mirror's counts unless it names another project. A mirror from
        an older version names none."""
        projects = {key for key in mirrored if key.startswith(PROJECT_PREFIX)}
        if projects and project_key(self.root) not in projects:
            return {}
        return {key: n for key, n in mirrored.items() if key not in projects}

    def write_mirror(self, notes: list[str]) -> None:
        """The mirror is a convenience: a cache nobody may write is noted."""
        try:
            write_json_atomic(self.path, {**self.counts, project_key(self.root): 0})
        except OSError as error:
            notes.append(f"Could not update the test-count copy: {error}")

    def _restore(self, saved: dict[str, Any]) -> None:
        if "verified_counts" in saved:
            for key, count in checked_counts(saved["verified_counts"]).items():
                self.counts[key] = max(count, self.counts.get(key, 0))
            self.cases = checked_cases(saved.get("verified_cases", {}))
        elif isinstance(saved.get("tests_executed"), int):
            self.counts[saved["tests_scope"]] = saved["tests_executed"]

    def previous(self, key: str) -> dict[str, Any]:
        scope, _, command = key.partition(":")
        count = self.counts.get(suite(key), self.counts.get(key))
        if count is None:
            count = max(
                (
                    value
                    for name, value in self.counts.items()
                    if name.endswith(":" + command)
                ),
                default=self.counts.get(scope),
            )
        return {
            "schema_version": 2,
            "baselines": {"tests_scope": scope, "tests_executed": count},
        }

    def check_cases(
        self, analysis: Analysis, key: str, changes: ChangeSet, approved: bool
    ) -> None:
        gate = next(
            (g for g in analysis.gates if g.key == "tests" and g.status == PASS), None
        )
        if gate is None:
            return
        cases = current_cases(self.root)
        previous = set(self.cases.get(suite(key), []))
        if not approved:
            removed = sorted((previous | base_cases(self.root, changes)) - cases)
            if removed:
                gate.status = FAIL
                gate.summary = f"Missing test cases ({len(removed)}). Check renames or request approval before removal."
                for case in removed:
                    path, _, name = case.partition("::")
                    gate.items.append(
                        GateItem(
                            path,
                            None,
                            name,
                            "test case",
                            "missing",
                            "retain or approve removal",
                        )
                    )
        if analysis.passed:
            self.cases[suite(key)] = sorted(cases)

    def finish(
        self,
        analysis: Analysis,
        key: str,
        before: dict[str, str],
        after: dict[str, str],
        changes: ChangeSet,
        approved: bool,
    ) -> None:
        analysis.inputs_sha256 = combined(before)
        if before != after:
            analysis.gates.append(
                GateRun.not_run(
                    "inputs",
                    BLOCKED,
                    "INPUT_CHANGED_DURING_RUN: rerun on stable inputs. Changed: "
                    f"{changed_inputs(self.root, before, after)}. If the run itself "
                    "writes a file, ignore it in Git or write it somewhere else.",
                )
            )
        else:
            self.check_cases(analysis, key, changes, approved)
        count = analysis.baselines.get("tests_executed")
        if analysis.passed and isinstance(count, int) and suite(key) in self.cases:
            self.counts[key] = count
            self.counts[suite(key)] = count
            self.counts.pop(key.partition(":")[0], None)
            write_json_atomic(self.store, self.snapshot())
            self.write_mirror(analysis.notes)
        analysis.baselines = {**self.previous(key)["baselines"], **self.snapshot()}

    def snapshot(self) -> dict[str, Any]:
        return {"verified_counts": self.counts, "verified_cases": self.cases}
