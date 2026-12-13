"""Pin independent evaluation inputs and both skill trees before running any pair."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Sequence


def fingerprint(folder: Path) -> str:
    digest = hashlib.sha256()
    count = 0
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Remove links from the evaluation copy")
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        relative = path.relative_to(folder).as_posix()
        digest.update(
            relative.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest()
        )
        count += 1
    if not count:
        raise ValueError(f"No files to evaluate in {folder}")
    return digest.hexdigest()


def run(args: argparse.Namespace) -> None:
    receipt = args.receipt.resolve()
    trees = [args.cases.resolve(), args.baseline.resolve(), args.candidate.resolve()]
    if any(receipt.is_relative_to(path) for path in trees):
        raise ValueError("Keep the receipt outside all inputs")
    if any(
        x.is_relative_to(y)
        for i, x in enumerate(trees)
        for j, y in enumerate(trees)
        if i != j
    ):
        raise ValueError("Use three independent input directories")
    snapshot = dict(zip(("cases", "baseline", "candidate"), map(fingerprint, trees)))
    if snapshot["baseline"] == snapshot["candidate"]:
        raise ValueError("No change between arms")
    if args.action == "seal":
        with receipt.open("x", encoding="utf-8") as out:
            json.dump(snapshot, out, sort_keys=True)
    elif json.loads(receipt.read_text(encoding="utf-8")) != snapshot:
        raise ValueError("Evaluation inputs changed since sealing")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seal", "check"])
    for name in ("cases", "baseline", "candidate", "receipt"):
        parser.add_argument(name, type=Path)
    try:
        run(parser.parse_args(argv))
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Holdout check failed: {exc}")
        return 1
    print("Input hashes recorded or matched. Keep evaluation outputs separate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
