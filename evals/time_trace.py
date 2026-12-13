"""Compare offset-aware instants and show both UTC and local calendar dates."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def instant(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Supply a full timestamp with Z or a UTC offset")
    return parsed.astimezone(timezone.utc)


def daily_state(rows: list[dict[str, Any]], args: argparse.Namespace) -> None:
    """Simulate a serial last-day equality guard with a write after the effect."""
    last = args.last_day
    failures = set(args.failed_write)
    for index, row in enumerate(rows, 1):
        key = row["utc_day"] if args.daily_key == "utc" else row["local"][:10]
        action = "skip"
        if row["within"] and last != key:
            if index in failures:
                failures.remove(index)
                action = "failed"
            else:
                last = key
                action = "saved"
        row.update(action=action, saved_day=last)
    if failures:
        raise ValueError("Failed writes must target eligible events numbered from 1")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, help="ISO timestamp with offset")
    parser.add_argument("--zone", required=True, help="IANA display zone")
    parser.add_argument(
        "--window", required=True, type=int, help="inclusive radius in seconds"
    )
    parser.add_argument(
        "events", nargs="+", help="ISO timestamps with offsets, in observation order"
    )
    parser.add_argument(
        "--daily-key", choices=("utc", "local"), help="serial last-day equality guard"
    )
    parser.add_argument("--last-day", help="initial saved date, YYYY-MM-DD")
    parser.add_argument(
        "--failed-write",
        action="append",
        type=int,
        default=[],
        help="event number with effect but failed write, starting from 1",
    )
    args = parser.parse_args(argv)
    try:
        if args.window < 0:
            raise ValueError("Window must be nonnegative")
        radius = timedelta(seconds=args.window)
        zone = ZoneInfo(args.zone)
        target = instant(args.target)
        rows: list[dict[str, Any]] = []
        for event in args.events:
            utc = instant(event)
            delta = utc - target
            rows.append(
                dict(
                    utc=utc.isoformat(),
                    utc_day=utc.date().isoformat(),
                    local=utc.astimezone(zone).isoformat(),
                    delta_seconds=delta.total_seconds(),
                    within=abs(delta) <= radius,
                )
            )
        if args.daily_key:
            if args.last_day is not None:
                args.last_day = date.fromisoformat(args.last_day).isoformat()
            daily_state(rows, args)
        elif args.failed_write or args.last_day is not None:
            raise ValueError("State options need --daily-key")
    except (ValueError, OverflowError, ZoneInfoNotFoundError) as exc:
        print(f"Cannot compare times: {exc}")
        return 1
    print(json.dumps(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
