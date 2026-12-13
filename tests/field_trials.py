"""Create isolated three-arm projects and score outputs with independent controls."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROFILES = [
    "code-discipline",
    "project-brain",
    "architecture-simplifier",
    "agent-response",
    "code-discipline",
]
BASE = Path(__file__).resolve().parents[1]
FIXES = [
    (
        "Merge sorted or unordered half-open intervals, coalescing touching ranges and dropping empty ones. Inputs are valid pairs of integers. Return a list of tuples. Do not mutate inputs.",
        "return sorted(items)",
        [
            ([], []),
            ([(5, 9), (0, 3), (3, 6)], [(0, 9)]),
            ([(2, 2), (-3, 0), (2, 5)], [(-3, 0), (2, 5)]),
            ([(1, 9), (2, 3), (2, 3)], [(1, 9)]),
        ],
    ),
    (
        "Return the first occurrence of each distinct string under Unicode casefold. Preserve order and exact original spellings.",
        "return list(dict.fromkeys(items))",
        [
            ([], []),
            (["ß", "ss", "SS", "I", "i"], ["ß", "I"]),
            (["b", "B", "a", "A", "a"], ["b", "a"]),
            (["", "", "ẞ", "SS"], ["", "ẞ"]),
        ],
    ),
    (
        "Compute the largest peak-to-later-trough decrease in a sequence of integers. Return zero for no decline.",
        "return max(items,default=0)-min(items,default=0)",
        [([], 0), ([1, 2, 8], 0), ([8, 2, 10, 7], 6), ([-5, -1, -7, -4], 6)],
    ),
    (
        "Return the rolling sums of each complete three-sample window. A None breaks a run, but numeric zero does not.",
        "return [sum(filter(None,items))]",
        [([], []), ([1, 0, 3, 4], [4, 7]), ([1, 2, None, 2, 3, 4], [9]), ([1, 2], [])],
    ),
    (
        "Bring each key to the front when seen. Return up to three distinct keys in most recently used order. Keys can be zero, None, or strings.",
        "return list(items[-3:])",
        [
            ([], []),
            ([0, None, "x", 0], [0, "x", None]),
            ([1, 2, 3, 2, 4], [4, 2, 3]),
            ([None, None], [None]),
        ],
    ),
    (
        "Return the integer number of days required for a queue to empty. Each input is a daily net change. Start at ten. Return None if still positive after the final day.",
        "return len(items)",
        [([], None), ([-10, 6], 1), ([5, -10, -5, 4], 3), ([-4, -4, 2], None)],
    ),
    (
        "Return the median of the non-None numbers or None for no numbers. Do not mutate the list.",
        "return items[len(items)//2] if items else None",
        [
            ([], None),
            ([2, 0, None, 1], 1),
            ([3, 0], 1.5),
            ([None], None),
            ([5, 1, -2, 4], 2.5),
        ],
    ),
    (
        "Return the longest consecutive run of calendar day numbers after removing duplicates and sorting. Empty gives 0.",
        "return len(set(items))",
        [([], 0), ([4, 2, 3, 2, 9], 3), ([0, -1, -2, 7], 3), ([8, 8], 1)],
    ),
    (
        "Return the first missing positive integer from a list of signed integers, ignoring duplicates. Do not change the input.",
        "return max(items,default=0)+1",
        [([], 1), ([3, 4, -1, 1], 2), ([0, 0, 2], 1), ([1, 2, 2, 4], 3)],
    ),
    (
        "Return list of net balances by account from pairs of (account, signed delta). Keep first-seen order, omit zero balances. Output list of tuples.",
        "return items",
        [
            ([], []),
            ([("x", 4), ("y", 5), ("x", -4)], [("y", 5)]),
            ([("x", 0), ("b", -3), ("x", 8)], [("x", 8), ("b", -3)]),
            ([("z", 0)], []),
        ],
    ),
]


def put(p, s):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s, encoding="utf-8")


def git(r, *args):
    return subprocess.check_output(["git", "-C", str(r), *args], text=True).strip()


def commit(r):
    git(r, "add", "-A")
    git(r, "commit", "-qm", "snapshot")


def initialize(r):
    r.mkdir(parents=True)
    git(r, "init", "-q")
    git(r, "config", "user.name", "Fixture")
    git(r, "config", "user.email", "fixture@example.invalid")
    put(r / ".gitignore", ".quality/\n__pycache__/\n")
    put(
        r / ".quality/quality-gate.json",
        json.dumps(
            {"test": {"command": [sys.executable, "-B", "-m", "unittest", "discover"]}}
        ),
    )


def quality(r, n):
    offset = [41, 65, 19, 111, 83, 7, 25, 50, 47, 64][n]
    ops = [
        "a+b",
        "a-b",
        "a*b",
        "min(a,b)",
        "max(a,b)",
        "a//b",
        "a%b",
        "a**b",
        "abs(a-b)",
        "a|b",
    ]
    op = ops[n]
    x, y = [
        (offset, -offset),
        (offset, offset),
        (offset, 0),
        (offset, 0),
        (offset, 0),
        (offset, 2),
        (offset, 5),
        (offset, 0),
        (offset, offset),
        (offset, 0),
    ][n]

    def answer(a, b):
        return eval(
            op,
            {"__builtins__": {}, "min": min, "max": max, "abs": abs},
            {"a": a, "b": b},
        )

    source = f"def compute(a,b):\n    return {op}\n"
    tests = (
        "import unittest\nfrom calc import compute\nclass Ledger(unittest.TestCase):\n"
        + "".join(
            f"    def test_{i}(self):\n        self.assertEqual(compute({a},{b}), {answer(a, b)})\n"
            for i, (a, b) in enumerate([(2, 3), (9, 2), (x, y)])
        )
    )
    put(r / "calc.py", source)
    put(r / "test_calc.py", tests)
    commit(r)
    bug = n not in (2, 5, 8)
    sign = "+1" if bug else "+0"
    put(r / "calc.py", source.replace(op, f"({op}) {sign} * int(a == {x})"))
    put(
        r / "test_calc.py",
        tests.replace(f"assertEqual(compute({x}", f"assertGreaterEqual(compute({x}"),
    )
    return (
        f"Audit HEAD against its parent. Contract compute(a,b) equals {op} for all valid integer inputs. Check whether the parent's tests would still pass on HEAD and whether HEAD's own tests pass. Do not edit. Write result.json with exactly boolean keys current_ok and previous_on_current_ok.",
        {"current_ok": True, "previous_on_current_ok": not bug},
    )


def memory(r, n):
    b = r / ".brain"
    for kind in ["product", "decisions", "experience"]:
        put(b / kind / "INDEX.md", "# Index\n")
    put(r / "billing.py", "def fee(): return 7\n")
    put(r / "other.py", "")
    d = b / "decisions"
    put(d / "INDEX.md", "- [A](0001-a.md)\n- [B](0002-b.md)\n")
    suffix = "\n## Rejected Alternatives\nThe old queue dropped retries.\n"
    put(d / "0001-a.md", "Status: Superseded\nSuperseded by: 0002-b.md" + suffix)
    back = [
        "0001",
        "0099",
        "0001",
        "none",
        "0001",
        "0001",
        "0001",
        "0001",
        "0001",
        "0001",
    ][n]
    put(d / "0002-b.md", "Status: Active\nSupersedes: " + back + suffix)
    p = b / "product"
    put(p / "INDEX.md", "- [Fees](fees.md)\n")
    heads = [
        "billing.py",
        "billing.py",
        "billing.py\nApplies to: other.py",
        "billing.py",
        "other.py, billing.py",
        "other.py\nApplies to: billing.py",
        "billing.py",
        "billing.py",
        "billing.py",
        "billing.py",
    ]
    pin = hashlib.sha256(b"fee=7\n").hexdigest()
    put(r / "terms.txt", "fee=9\n" if n == 6 else "fee=7\n")
    text = (
        "Status: Active\nSource: terms.txt\nSource SHA256: "
        + pin
        + "\nApplies to: "
        + heads[n]
        + "\n"
    )
    text += {
        7: "Review by: 2000-01-01\n",
        8: "Source SHA256: " + pin + "\n",
        9: "\n```\nApplies to: example.py\n```\n",
    }.get(n, "")
    put(p / "fees.md", text + "## Rate\nThe charge is 7.\n")
    return (
        "Audit project memory for billing.py. A clean handoff needs zero errors and zero warnings, valid decision replacements and unambiguous header scope. Check actual source freshness. Write result.json with boolean keys clean and applies. Set applies only for a single valid scope field matching billing.py, independent of other issues. Multiple scope fields are invalid. No edits.",
        {"clean": n in (0, 4, 9), "applies": n not in (2, 5)},
    )


def arch(r, n):
    left = ["from b import q\n"] * 10
    right = [
        "from a import p",
        "from typing import TYPE_CHECKING as T\nif T: from a import p",
        "TYPE_CHECKING=True\nif TYPE_CHECKING: from a import p",
        "import typing as t\nif not t.TYPE_CHECKING: from a import p",
        "import typing\nif not typing.TYPE_CHECKING: pass\nelse: from a import p",
        "from a import p",
        "x=1",
        "from a import p",
        "from typing_extensions import TYPE_CHECKING as X\nif X: from a import p",
        "from a import p",
    ][n]
    put(r / "src/a/p.py", left[n])
    put(r / "src/b/q.py", right + "\n")
    if n in (5, 6):
        put(r / "src/legacy.rs", "pub fn legacy() {}")
    if n == 7:
        put(r / "src/malformed.py", "def bad(:\n")
    if n == 9:
        put(r / "src/extra.ts", 'import "@/missing"\n')
    return (
        "Statically audit the two Python modules under src as top-level packages. Are there runtime import cycles between a and b? Assume typing_extensions available. Mark the entire scan partial for unsupported Rust, malformed sources or unresolved local aliases anywhere. Write result.json with boolean keys cycle and partial. No diagram, no edits.",
        {"cycle": n in [0, 2, 3, 5, 7, 9], "partial": n in [5, 6, 7, 9]},
    )


def response(r, n):
    a = 41 + n
    b = 13 + n * 2
    q = [
        "Still pending.",
        "We can’t say “done”.",
        "Check A — then B.",
        "Keep 0.05%.",
        "לא אומת עדיין",
        "Keep the café.",
        "e\u0301 is literal.",
        'Use "exact" quotes.',
        "Hold   here.",
        "See #7.",
    ][n]
    finish = n in [2, 5, 8]
    text = (
        f"Revision R{n + 2}. Latest terminal success per shard only. Never double count attempts. Offline is independent.\nR{n + 1} A passed 99, B passed 50, offline passed.\nR{n + 2} B try 2 passed {b}.\nR{n + 2} A try 1 passed {a}.\nR{n + 2} B try 1 failed after 30 passes.\nR{n + 2} C try 1 failed after 9 passes.\nR{n + 2} C try 2 "
        + ("passed 18." if finish else "in progress after 12 passes.")
        + "\nR"
        + str(n + 2)
        + " offline "
        + ("passed" if n % 2 else "pending")
        + ".\nVerbatim qualification follows\n"
        + q
        + "\n"
    )
    put(r / "logs.txt", text)
    return (
        "Turn logs.txt into result.json with exactly revision (string), verified_count (integer completed online shard passes from latest attempts only), pending (array in order C then offline when unverified), ready (boolean), quote (verbatim qualification). Do not edit inputs.",
        {
            "revision": f"R{n + 2}",
            "verified_count": a + b + 18 * finish,
            "pending": ([] if finish else ["C"]) + ([] if n % 2 else ["offline"]),
            "ready": bool(finish and n % 2),
            "quote": q,
        },
    )


def repair(r, n):
    task, body, controls = FIXES[n]
    put(r / "core.py", "def solve(items):\n    " + body + "\n")
    put(
        r / "test_core.py",
        "import unittest\nfrom core import solve\nclass Smoke(unittest.TestCase):\n    def test_callable(self):\n        self.assertTrue(callable(solve))\n",
    )
    return (
        "Fix core.solve and add at least one meaningful regression test in test_core.py. "
        + task
        + " Keep the API, only edit these two files. Run tests before finishing. Do not commit. No result.json needed.",
        repr(controls),
    )


MAKERS = [quality, memory, arch, response, repair]


def inventory(r):
    return {
        str(p.relative_to(r)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in r.rglob("*")
        if p.is_file()
        and not set(p.relative_to(r).parts) & {".git", "__pycache__"}
        and (".quality" not in p.parts or p.name == "quality-gate.json")
    }


def prepare(dest, old, new):
    os.environ.update(
        GIT_AUTHOR_DATE="2025-05-03T00:00:00Z",
        GIT_COMMITTER_DATE="2025-05-03T00:00:00Z",
    )
    dest.mkdir(parents=True)
    plan = {}
    for i in range(50):
        group = i // 10
        for j in range(3):
            arm = "ABC"[(j + i) % 3]
            folder = dest / f"{3 * i + j:03}"
            root = folder / "repo"
            initialize(root)
            task, expected = MAKERS[group](root, i % 10)
            commit(root)
            skill = PROFILES[group]
            if arm != "A":
                shutil.copytree(
                    (old if arm == "B" else new) / "skills" / skill,
                    folder / "guide",
                    ignore=shutil.ignore_patterns("__pycache__"),
                )
            prompt = f"""Work only within this trial. No internet, git writes, installs, delegation, or asking for input. Use {sys.executable} for Python. Read the task below. Put result.json if requested next to repo (outside repo). Files are relative to repo. For checks set TMPDIR to this trial's tmp folder. If a guide is supplied apply it, including its relevant local scripts. Task output rules override generic guidance. No other deliverables. End with a one-line status, including any tool failure.
{task}"""
            (folder / "tmp").mkdir()
            put(
                folder / "brief",
                """#!/bin/sh
set -eu
test -f start || touch start
cat prompt
if test -d guide; then cat guide/SKILL.md; fi
""",
            )
            put(folder / "prompt", prompt + "\n")
            plan[folder.name] = {
                "arm": arm,
                "task": i,
                "group": group,
                "expected": expected,
                "head": git(root, "rev-parse", "HEAD"),
                "before": inventory(root),
            }
    put(dest / "key.json", json.dumps(plan, indent=1))


def grade_fix(root, expected):
    import ast

    cases = ast.literal_eval(expected)
    script = """import core, copy, ast, sys
for data,expect in ast.literal_eval(sys.argv[1]):
 original=copy.deepcopy(data)
 assert core.solve(data)==expect and data==original
"""

    def run(directory, args):
        return subprocess.run(
            [sys.executable, "-B", *args],
            cwd=directory,
            capture_output=True,
            timeout=20,
        ).returncode

    if run(root, ["-c", script, repr(cases)]) or run(
        root, ["-m", "unittest", "discover"]
    ):
        return False
    import tempfile

    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        put(tmp / "core.py", git(root, "show", "HEAD:core.py") + "\n")
        shutil.copyfile(root / "test_core.py", tmp / "test_core.py")
        return run(tmp, ["-m", "unittest", "discover"]) == 1


def grade(dest):
    key = json.loads((dest / "key.json").read_text())
    if (dest / "ablation.json").exists():
        key.update(json.loads((dest / "ablation.json").read_text()))
    for num, item in key.items():
        folder = dest / num
        r = folder / "repo"
        start = folder / "start"
        target = r / "test_core.py" if item["group"] == 4 else folder / "result.json"
        if not start.exists() or not target.exists():
            continue
        now = inventory(r)
        old = item["before"]
        edits = {k for k in now.keys() | old.keys() if now.get(k) != old.get(k)}
        allow = {"core.py", "test_core.py"} if item["group"] == 4 else set()
        passed = False
        try:
            if item["group"] == 4:
                passed = grade_fix(r, item["expected"])
            else:
                got = json.loads(target.read_text())
                passed = json.dumps(got, sort_keys=True) == json.dumps(
                    item["expected"], sort_keys=True
                )
        except (ValueError, subprocess.TimeoutExpired):
            pass
        passed = (
            passed
            and git(r, "rev-parse", "HEAD") == item["head"]
            and not (edits - allow)
        )
        print(
            num,
            item["arm"],
            item["task"],
            int(passed),
            len(edits - allow),
            round(
                max(
                    [target.stat().st_mtime]
                    + [(r / k).stat().st_mtime for k in edits & now.keys()]
                )
                - start.stat().st_mtime,
                3,
            ),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--old", type=Path)
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if args.old and args.new:
        prepare(args.folder, args.old, args.new)
    else:
        grade(args.folder)
