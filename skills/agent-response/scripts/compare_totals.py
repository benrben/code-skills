"""Compare additive totals and find the first strict reversal under substitutions."""

from __future__ import annotations

import argparse
from decimal import Decimal, DecimalException, Inexact, localcontext
from typing import Sequence

Row = tuple[int, Decimal, Decimal]


def row(fields: Sequence[str]) -> Row:
    count = int(fields[0])
    a, b = map(Decimal, fields[1:])
    if count < 0 or not a.is_finite() or not b.is_finite():
        raise ValueError("Use nonnegative counts and finite measurements")
    return count, a, b


def totals(rows: list[Row]) -> tuple[Decimal, Decimal]:
    a = sum((n * x for n, x, _ in rows), Decimal(0))
    b = sum((n * y for n, _, y in rows), Decimal(0))
    if a - b != sum(n * (x - y) for n, x, y in rows):
        raise ValueError("Inconsistent weighted difference")
    return a, b


def show(n: int, a: Decimal, b: Decimal) -> None:
    print(f"replacements={n} A={a} B={b} A-B={a - b}")


def compare(rows: list[Row], swap: list[int] | None) -> None:
    a, b = totals(rows)
    show(0, a, b)
    if swap is None:
        return
    i, j = swap
    if i == j or not (1 <= i <= len(rows) and 1 <= j <= len(rows)):
        raise ValueError("Choose distinct rows numbered from 1")
    count, x, y = rows[i - 1]
    dest, u, v = rows[j - 1]
    delta = (u - x) - (v - y)
    if (a - b) * (a - b + count * delta) >= 0:
        print("No strict reversal within the available count")
        return
    first = int(abs(a - b) // abs(delta)) + 1
    for n in (first - 1, first):
        changed = rows.copy()
        changed[i - 1] = (count - n, x, y)
        changed[j - 1] = (dest + n, u, v)
        show(n, *totals(changed))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--row", nargs=3, action="append", required=True, metavar=("COUNT", "A", "B")
    )
    parser.add_argument("--replace", nargs=2, type=int, metavar=("FROM", "TO"))
    args = parser.parse_args(argv)
    try:
        with localcontext() as ctx:
            ctx.prec = 80
            ctx.traps[Inexact] = True
            compare([row(r) for r in args.row], args.replace)
    except (ValueError, DecimalException) as error:
        print(f"Cannot compare: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
