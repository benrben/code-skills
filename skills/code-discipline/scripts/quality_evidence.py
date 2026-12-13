"""Bind certifications to repository inputs and keep trusted counts across attempts."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import source_files
from diff_scope import ChangeSet
from gate_types import BLOCKED, FAIL, PASS, GateItem
from quality_model import Analysis, GateRun, write_json_atomic


def revision(root: Path) -> str:
    if not (root / ".git").exists():
        return ""
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "HEAD"], cwd=root, capture_output=True
    )
    return result.stdout.decode().strip()


def fingerprint(root: Path, policy: list[Path], outputs: set[Path]) -> str:
    paths = set(source_files.walk_files(root)).difference(outputs)
    paths.update(p for p in policy if p.is_file())
    digest = hashlib.sha256(revision(root).encode())
    for path in sorted(paths):
        digest.update(str(path).encode(errors="surrogateescape") + b"\0")
        info = path.stat()
        stamp = (info.st_mode, info.st_ctime_ns, info.st_mtime_ns, info.st_ino)
        digest.update(repr(stamp).encode())
        content = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(131072), b""):
                content.update(block)
        digest.update(content.digest())
    return digest.hexdigest()


def suite_key(scope: str, config: dict[str, Any]) -> str:
    command = config.get("test", {}).get("command")
    return scope + ":" + hashlib.sha256(json.dumps(command).encode()).hexdigest()


def state_directory(root: Path) -> Path:
    """A checkout has one ledger and lock, independent of cache and output choices."""
    marker = root.resolve() / ".git"
    if marker.is_file():
        folder = subprocess.check_output(
            ["git", "rev-parse", "--absolute-git-dir"], cwd=root, text=True
        )
        return Path(folder.rstrip("\n")) / "quality-loop"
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
        if self.path.is_file():
            self.counts = checked_counts(json.loads(path.read_text(encoding="utf-8")))
        if self.store.exists():
            data = json.loads(self.store.read_text(encoding="utf-8"))
            self.counts = checked_counts(data["verified_counts"])
            self.cases = checked_cases(data["verified_cases"])
        elif previous and previous.get("root") == str(root):
            self._restore(previous.get("baselines") or {})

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
        before: str,
        after: str,
        changes: ChangeSet,
        approved: bool,
    ) -> None:
        analysis.inputs_sha256 = before
        if before != after:
            analysis.gates.append(
                GateRun.not_run(
                    "inputs",
                    BLOCKED,
                    "INPUT_CHANGED_DURING_RUN: rerun on stable inputs.",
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
            write_json_atomic(self.path, self.counts)
        analysis.baselines = {**self.previous(key)["baselines"], **self.snapshot()}

    def snapshot(self) -> dict[str, Any]:
        return {"verified_counts": self.counts, "verified_cases": self.cases}
