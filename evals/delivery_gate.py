"""Publish a new directory only after independent, host-selected checks pass."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root: Path) -> dict[str, str]:
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("No links in a submission")
        if path.is_dir():
            continue
        if not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("Expected independent regular files")
        files[path.relative_to(root).as_posix()] = digest(path)
    if not files:
        raise ValueError("Nothing to deliver")
    return files


def review(check: Path, folder: Path, timeout: float) -> None:
    outcome = subprocess.run(
        [sys.executable, "-I", "-B", str(check), str(folder)],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if outcome.returncode or outcome.stdout.strip() != b"PASS" or outcome.stderr:
        reason = outcome.stderr.decode("utf-8", "replace").strip()[:500]
        raise ValueError(f"{check.name} rejected submission. {reason}")


def validate_paths(source: Path, out: Path, checks: list[Path]) -> None:
    if out.exists() or out.is_symlink() or out.is_relative_to(source):
        raise ValueError("Use an unused destination outside the source")
    for check in checks:
        if not check.is_file() or check.is_relative_to(source):
            raise ValueError("Use trusted external checkers only")


def check_timeout(timeout: float) -> None:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be finite and positive")


def approval(path: Path | None, files: dict[str, str]) -> None:
    if path is None:
        return
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict) or record.get("accepted") is not True:
        raise ValueError("No affirmative independent review")
    if record.get("files") != files:
        raise ValueError("Review was for a different submission")


def fingerprints(paths: list[Path]) -> list[str]:
    return [digest(p) for p in paths]


def publish(args: argparse.Namespace) -> None:
    check_timeout(args.timeout)
    source = args.source.resolve(strict=True)
    out = args.destination.parent.resolve(strict=True) / args.destination.name
    checks = [c.resolve(strict=True) for c in args.check]
    reviewers = checks + ([args.approval.resolve(strict=True)] if args.approval else [])
    validate_paths(source, out, reviewers)
    original = snapshot(source)
    approval(args.approval, original)
    pinned = fingerprints(reviewers)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "files"
        shutil.copytree(source, stage, symlinks=True)
        if snapshot(stage) != original:
            raise ValueError("Submission changed during staging")
        for check in checks:
            review(check, stage, args.timeout)
            if snapshot(stage) != original or snapshot(source) != original:
                raise ValueError("Submission changed during checks")
            if fingerprints(reviewers) != pinned:
                raise ValueError("Checker changed during checks")
        validate_paths(source, out, reviewers)
        stage.rename(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "source", type=Path, help="directory containing the proposed files"
    )
    parser.add_argument(
        "destination", type=Path, help="new directory for accepted files"
    )
    parser.add_argument("--check", action="append", type=Path, required=True)
    parser.add_argument(
        "--approval", type=Path, help="host-owned review of the submitted files"
    )
    parser.add_argument("--timeout", type=float, default=30)
    try:
        publish(parser.parse_args(argv))
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"BLOCKED {error}")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
