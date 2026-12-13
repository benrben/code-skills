"""Check a saved strict JSON object against a closed set of requested keys."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Sequence

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/agent-response/scripts")
)
from verify_delivery import parse

sys.path.pop(0)


def check_keys(answer: Any, keys: list[str]) -> None:
    if (
        len(set(keys)) != len(keys)
        or not isinstance(answer, dict)
        or set(keys) != answer.keys()
    ):
        raise ValueError("expected exactly the requested keys")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "answer", type=Path, help="file containing the saved JSON object"
    )
    parser.add_argument("--keys", nargs="+", required=True)
    args = parser.parse_args(argv)
    try:
        check_keys(parse(args.answer.read_text(encoding="utf-8")), args.keys)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Rejected: {exc}")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
