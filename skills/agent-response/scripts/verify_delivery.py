#!/usr/bin/env python3
"""Check literal spans, strict JSON and selected facts against independent evidence."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, NoReturn, Sequence


def reject(value: str) -> NoReturn:
    raise ValueError(f"non-finite number: {value}")


def unique(fields: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in fields:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def parse(text: str) -> Any:
    try:
        return json.loads(
            text, object_pairs_hook=unique, parse_constant=reject, parse_float=Decimal
        )
    except InvalidOperation as exc:
        raise ValueError("number is outside the supported decimal range") from exc


def same_value(actual: Any, expected: Any) -> bool:
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(
            same_value(a, b) for a, b in zip(actual, expected)
        )
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(
            same_value(actual[k], expected[k]) for k in actual
        )
    return bool(actual == expected)


def check_fields(actual: Any, expected: Any, exact: bool) -> None:
    if not isinstance(actual, dict) or not isinstance(expected, dict):
        raise ValueError("field comparison needs two objects")
    if not expected and not exact:
        raise ValueError("empty evidence selects no facts")
    if exact and actual.keys() != expected.keys():
        raise ValueError("unexpected or missing fields")
    for key, value in expected.items():
        if key not in actual or not same_value(actual[key], value):
            raise ValueError(f"evidence mismatch: {key}")


def check_text(content: bytes, args: argparse.Namespace) -> None:
    if args.max_words is None and not args.require:
        return
    text = content.decode("utf-8")
    count = len(text.split())
    if not count or (args.max_words is not None and count > args.max_words):
        raise ValueError(f"Word count {count} outside the requested range")
    for phrase in args.require:
        if not phrase.strip() or phrase not in text:
            raise ValueError(f"Missing or blank required text: {phrase!r}")


def validate(args: argparse.Namespace) -> None:
    for reference in [*args.literal, *([args.facts] if args.facts else [])]:
        if args.answer.samefile(reference):
            raise ValueError("answer and reference must be independent files")
    content = args.answer.read_bytes()
    check_text(content, args)
    for source in args.literal:
        literal = source.read_bytes()
        if not literal or literal not in content:
            raise ValueError(f"missing or empty literal: {source}")
    if args.json or args.facts:
        answer = parse(content.decode("utf-8"))
        if args.facts:
            check_fields(
                answer, parse(args.facts.read_text(encoding="utf-8")), args.exact
            )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("answer", type=Path)
    parser.add_argument("--json", action="store_true", help="check strict JSON syntax")
    parser.add_argument(
        "--facts", type=Path, help="compare against an independent JSON object"
    )
    parser.add_argument(
        "--exact", action="store_true", help="require exactly the reference keys"
    )
    parser.add_argument(
        "--literal",
        type=Path,
        action="append",
        default=[],
        help="require exact bytes in delivered text",
    )
    parser.add_argument(
        "--max-words", type=int, help="limit whitespace-separated words"
    )
    parser.add_argument(
        "--require", action="append", default=[], help="required exact text, repeatable"
    )
    args = parser.parse_args(argv)
    if args.exact and not args.facts:
        parser.error("--exact requires --facts")
    if not any(
        (args.json, args.facts, args.literal, args.require, args.max_words is not None)
    ):
        parser.error("choose --json, --facts, --literal, --max-words or --require")
    try:
        validate(args)
    except (OSError, ValueError, RecursionError) as error:
        print(f"Delivery check failed: {error}")
        return 1
    print("Requested delivery checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
