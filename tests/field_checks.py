"""Post-hoc cross-checks for 30 agent repairs, kept separate from scoring."""

import copy
import itertools
import json
import random
import runpy
import statistics
import sys
from pathlib import Path


def expected(n, x):
    if n == 0:
        all_units = sorted({k for a, b in x for k in range(a, b)})
        ranges = []
        for _, values in itertools.groupby(
            enumerate(all_units), key=lambda p: p[1] - p[0]
        ):
            vec = list(values)
            ranges.append((vec[0][1], vec[-1][1] + 1))
        return ranges
    if n == 1:
        return [
            v
            for i, v in enumerate(x)
            if v.casefold() not in [w.casefold() for w in x[:i]]
        ]
    if n == 2:
        return max([0] + [a - b for a, b in itertools.combinations(x, 2)])
    if n == 3:
        return [
            sum(x[i : i + 3]) for i in range(len(x) - 2) if None not in x[i : i + 3]
        ]
    if n == 4:
        return list(dict.fromkeys(reversed(x)))[:3]
    if n == 5:
        return next(
            (i for i, z in enumerate(itertools.accumulate(x), 1) if z <= -10), None
        )
    if n == 6:
        nums = [k for k in x if k is not None]
        return statistics.median(nums) if nums else None
    if n == 7:
        return max(
            [0]
            + [
                sum(1 for _ in values)
                for _, values in itertools.groupby(
                    enumerate(sorted(set(x))), key=lambda p: p[1] - p[0]
                )
            ]
        )
    if n == 8:
        return next(i for i in range(1, len(x) + 2) if i not in x)
    if n == 9:
        return [(v, t) for v in dict(x) if (t := sum(a for k, a in x if k == v))]


def sample(n, r):
    if n == 0:
        return tuple(sorted(r.choices(range(-12, 12), k=2)))
    if n == 1:
        return r.choice(["", "SS", "ẞ", "ss", "ſ", "S", "ß", "Å", "å", "I", "i", "ı"])
    if n == 4:
        return r.choice([0, None, "a", "0", "x", ""])
    if n in (3, 6):
        return r.choice([None, -1, 0, 2, 13])
    if n == 9:
        return (r.choice(["A", "B", "C", "D", "E"]), r.randint(-3, 3))
    return r.randint(-12, 12)


def check(folder: Path):
    """Use only trusted Python files in an isolated test environment."""
    runs = json.loads((folder / "key.json").read_text())
    counts = {}
    for num, meta in runs.items():
        if meta["group"] != 4:
            continue
        n = meta["task"] - 40
        f = runpy.run_path(str(folder / num / "repo/core.py"))["solve"]
        r = random.Random(17630 + n)
        passed = 0
        for _ in range(1000):
            data = [sample(n, r) for k in range(r.randrange(22))]
            ref = copy.deepcopy(data)
            answer = expected(n, ref)
            actual = f(data)
            if actual != answer or data != ref:
                if passed == _:
                    print("difference", num, meta["arm"], ref, answer, actual)
            else:
                passed += 1
        counts[num] = passed
    print(len(counts), sum(counts.values()))
    return len(counts) == 30 and sum(counts.values()) == 30000


if __name__ == "__main__":
    sys.exit(0 if check(Path(sys.argv[1])) else 1)
