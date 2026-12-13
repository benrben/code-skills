"""Replay one trusted regression suite against two Git revisions. Never edit memory."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Outcomes(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.results = {}

    def startTest(self, test):
        super().startTest(test)
        name = test.id()
        if name in self.results:
            raise ValueError(f"Duplicate test {name}")
        self.results[name] = "incomplete"

    def addSuccess(self, test):
        self.results[test.id()] = "pass"

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.results[test.id()] = "fail"


def run_suite(suite: Path, output: Path) -> None:
    spec = importlib.util.spec_from_file_location("regression", suite)
    if spec is None or spec.loader is None:
        raise ValueError("Expected a Python unittest file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    outcomes = Outcomes()
    unittest.defaultTestLoader.loadTestsFromModule(module).run(outcomes)
    if outcomes.errors or outcomes.skipped or "incomplete" in outcomes.results.values():
        raise ValueError("Incomplete replay, errors or skipped cases")
    output.write_text(json.dumps(outcomes.results), encoding="utf-8")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(
        ["git", "-C", str(root), *args], stderr=subprocess.PIPE
    )


def materialize(root: Path, ref: str, dest: Path) -> str:
    """Export to a unique folder without checking out over local edits."""
    revision = (
        git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        .decode()
        .strip()
    )
    env = {**os.environ, "GIT_INDEX_FILE": str(dest.parent / "index")}
    for args in [
        ["read-tree", revision],
        ["checkout-index", "--all", f"--prefix={dest}{os.sep}"],
    ]:
        subprocess.run(
            ["git", "-C", str(root), *args], env=env, check=True, capture_output=True
        )
    return revision


def measure(root: Path, ref: str, suite: bytes) -> tuple[str, dict[str, str]]:
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        target = base / "source"
        revision = materialize(root, ref, target)
        test = base / "check.py"
        test.write_bytes(suite)
        output = base / "results.json"
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).resolve()),
                "--worker",
                str(test),
                str(output),
            ],
            cwd=base,
            env={**os.environ, "TARGET_ROOT": str(target), "PYTHONPATH": ""},
            capture_output=True,
            timeout=180,
        )
        if result.returncode:
            raise ValueError(
                f"Incomplete suite on {revision}: inspect errors and skips"
            )
        return revision, json.loads(output.read_text(encoding="utf-8"))


def decide(before: dict[str, str], after: dict[str, str], case: str) -> None:
    if before.keys() != after.keys() or before.get(case) != "fail":
        raise ValueError("Need identical test IDs and a reproduced failure")
    if "pass" not in before.values():
        raise ValueError("Include a previously passing control")
    if any(v != "pass" for v in after.values()):
        raise ValueError("Regression or unresolved failure")


def compare(
    root: Path, old: str, new: str, file: Path, case: str, incident: str
) -> dict:
    if not incident.strip():
        raise ValueError("Missing incident ID")
    suite = file.read_bytes()
    prior, before = measure(root, old, suite)
    current, after = measure(root, new, suite)
    if prior == current or file.read_bytes() != suite:
        raise ValueError("Revisions identical or suite changed")
    decide(before, after, case)
    return {
        "incident": incident,
        "case": case,
        "before": prior,
        "after": current,
        "suite_sha256": hashlib.sha256(suite).hexdigest(),
        "baseline": before,
        "candidate": after,
        "status": "proposal_only",
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="compare_incident", description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="Trusted Git checkout"
    )
    parser.add_argument("--suite", type=Path, required=True)
    for key in ("before", "after", "case", "incident"):
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                compare(
                    args.root,
                    args.before,
                    args.after,
                    args.suite,
                    args.case,
                    args.incident,
                ),
                sort_keys=True,
            )
        )
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}))
        return 1


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        run_suite(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(main())
