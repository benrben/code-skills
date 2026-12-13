"""Bind certifications to repository inputs and keep trusted counts across attempts."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import source_files
from gate_types import BLOCKED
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
        content = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(131072), b""):
                content.update(block)
        digest.update(content.digest())
    return digest.hexdigest()


def suite_key(scope: str, config: dict[str, Any]) -> str:
    command = config.get("test", {}).get("command")
    return scope + ":" + hashlib.sha256(json.dumps(command).encode()).hexdigest()


class Evidence:
    """Keep the latest report independent of the stable per-repository count ledger."""

    def __init__(self, path: Path, root: Path, previous: dict[str, Any] | None):
        self.path = path
        self.counts: dict[str, int] = {}
        if path.exists():
            self.counts = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(self.counts, dict) or any(
                type(v) is not int or v < 0 for v in self.counts.values()
            ):
                raise ValueError("Invalid test-count ledger")
        elif previous and previous.get("root") == str(root):
            self._restore(previous.get("baselines") or {})

    def _restore(self, saved: dict[str, Any]) -> None:
        if "verified_counts" in saved:
            self.counts = dict(saved["verified_counts"])
        elif "tests_executed" in saved:
            self.counts[saved["tests_scope"]] = saved["tests_executed"]

    def previous(self, key: str) -> dict[str, Any]:
        scope = key.split(":")[0]
        count = self.counts.get(key, self.counts.get(scope))
        return {
            "schema_version": 2,
            "baselines": {"tests_scope": scope, "tests_executed": count},
        }

    def finish(self, analysis: Analysis, key: str, before: str, after: str) -> None:
        analysis.inputs_sha256 = before
        if before != after:
            analysis.gates.append(
                GateRun.not_run(
                    "inputs",
                    BLOCKED,
                    "INPUT_CHANGED_DURING_RUN: rerun on stable inputs.",
                )
            )
        count = analysis.baselines.get("tests_executed")
        scope = key.split(":")[0]
        if analysis.passed and isinstance(count, int):
            self.counts[key] = count
            self.counts.pop(scope, None)
            write_json_atomic(self.path, self.counts)
        analysis.baselines = self.previous(key)["baselines"]
        analysis.baselines["verified_counts"] = self.counts
