"""Single test cases read from a test run, for the checklist in the workspace.

Reads Python unittest and pytest output, and a JUnit XML report, which most
other tools can write (Jest, Vitest, Playwright, Go, Maven). Each case has a
name, an outcome, a message when it failed and the places its failure names.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any, Optional

import proof_store

Json = dict[str, Any]
RULE = re.compile(r"^(=+|-+)$")
TRACEBACK = re.compile(r'File "([^"]+)", line (\d+)')
# Stack lines as JavaScript, Go and Java tools print them: path:line or path:line:col.
STACK = re.compile(r"([\w./@-]+\.\w+):(\d+)(?::\d+)?")


class Unittest:
    """Lines that python -m unittest prints."""

    NAME = re.compile(r"^(\w+) \(([\w.]+)\)")
    END = re.compile(
        r" \.\.\. (ok|FAIL|ERROR|skipped.*|expected failure|unexpected success)$"
    )
    BLOCK = re.compile(r"^(FAIL|ERROR): (\w+) \(([\w.]+)\)")
    RAN = re.compile(r"^Ran (\d+) tests? in")
    COUNTS = re.compile(r"(failures|errors|skipped)=(\d+)")


class Pytest:
    """Lines that pytest prints."""

    LINE = re.compile(r"^(\S+?)::(\S+) (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)")
    SUMMARY = re.compile(r"^(FAILED|ERROR) (\S+?)::(\S+)(?: - (.*))?$")
    SECTION = re.compile(r"^_+ (?:ERROR at \w+ of )?(.+?) _+$")
    TOTALS = re.compile(r"(\d+) (passed|failed|errors?|skipped)")
    WHERE = re.compile(r"^([^\s:]+\.\w+):(\d+): ")


OUTCOMES = {
    "ok": "passed",
    "PASSED": "passed",
    "XPASS": "passed",
    "expected failure": "passed",
    "FAIL": "failed",
    "FAILED": "failed",
    "ERROR": "failed",
    "unexpected success": "failed",
}


def case(name: str, suite: str, outcome: str) -> Json:
    return {
        "id": f"{suite}.{name}" if suite else name,
        "name": name,
        "suite": suite,
        "outcome": outcome,
        "ms": None,
        "message": "",
        "where": [],
    }


def short_suite(dotted: str, name: str) -> str:
    """unittest prints module.Class, or module.Class.test on Python 3.11+."""
    parts = dotted.split(".")
    if parts[-1] == name:
        parts = parts[:-1]
    return parts[-1] if parts else ""


def places(lines: list[str], root: Path, pattern: re.Pattern[str]) -> list[list[Any]]:
    """Project files and lines a failure names, the deepest last."""
    found = []
    for line in lines:
        for name, number in pattern.findall(line):
            relative = proof_store.relative_name(name, root)
            if relative and not relative.startswith(".."):
                found.append([relative, int(number)])
    return found


def message(lines: list[str]) -> str:
    """The last line that says what went wrong, such as an AssertionError."""
    words = [line.strip() for line in lines if line.strip()]
    errors = [line for line in words if re.match(r"^[\w.]*(Error|Exception)\b", line)]
    chosen = errors[-1] if errors else (words[-1] if words else "")
    return chosen[:500]


def unittest_cases(lines: list[str]) -> dict[str, Json]:
    cases: dict[str, Json] = {}
    named: Optional[re.Match[str]] = None
    for line in lines:
        start = Unittest.NAME.match(line)
        named = start or named
        end = Unittest.END.search(line)
        if end and named:
            name, suite = named.group(1), short_suite(named.group(2), named.group(1))
            outcome = OUTCOMES.get(end.group(1), "skipped")
            found = case(name, suite, outcome)
            cases[found["id"]] = found
            named = None
    return cases


def unittest_failures(lines: list[str], root: Path, cases: dict[str, Json]) -> None:
    for index, line in enumerate(lines):
        start = Unittest.BLOCK.match(line)
        if not start or index == 0 or not lines[index - 1].startswith("==="):
            continue
        block = []
        for rest in lines[index:]:
            if rest.startswith("===") or Unittest.RAN.match(rest):
                break
            block.append(rest)
        name = start.group(2)
        suite = short_suite(start.group(3), name)
        found = cases.setdefault(f"{suite}.{name}", case(name, suite, "failed"))
        found["outcome"] = "failed"
        found["message"] = message([b for b in block if not RULE.match(b)])
        found["where"] = places(block, root, TRACEBACK)


def unittest_totals(lines: list[str]) -> Optional[Json]:
    ran = next((m for m in map(Unittest.RAN.match, lines) if m), None)
    if ran is None:
        return None
    counts = {"failures": 0, "errors": 0, "skipped": 0}
    for line in lines:
        if line.startswith(("FAILED (", "OK (")):
            counts.update({k: int(v) for k, v in Unittest.COUNTS.findall(line)})
    failed = counts["failures"] + counts["errors"]
    passed = int(ran.group(1)) - failed - counts["skipped"]
    return {"passed": passed, "failed": failed, "skipped": counts["skipped"]}


def pytest_cases(lines: list[str]) -> dict[str, Json]:
    cases: dict[str, Json] = {}
    for line in lines:
        found = Pytest.LINE.match(line) or Pytest.SUMMARY.match(line)
        if not found:
            continue
        if found.re is Pytest.SUMMARY:
            outcome, path, test = found.group(1), found.group(2), found.group(3)
        else:
            path, test, outcome = found.group(1), found.group(2), found.group(3)
        suite, _, name = test.rpartition("::")
        item = cases.setdefault(test, case(name, suite or Path(path).stem, ""))
        item["outcome"] = OUTCOMES.get(outcome, "skipped")
        if found.re is Pytest.SUMMARY and found.group(4):
            item["message"] = found.group(4)[:500]
    return {item["id"]: item for item in cases.values()}


def pytest_sections(lines: list[str], root: Path, cases: dict[str, Json]) -> None:
    title, block = "", []
    for line in [*lines, "____ end ____"]:
        start = Pytest.SECTION.match(line)
        if not start:
            block.append(line)
            continue
        name = title.split(".")[-1].split("[")[0]
        for item in cases.values():
            if item["name"].split("[")[0] == name:
                item["where"] = places(block, root, Pytest.WHERE)
                item["message"] = item["message"] or message(block)
        title, block = start.group(1), []


def pytest_totals(lines: list[str]) -> Optional[Json]:
    for line in reversed(lines):
        if line.startswith("=") and Pytest.TOTALS.search(line):
            counts = {k.rstrip("s"): int(v) for v, k in Pytest.TOTALS.findall(line)}
            failed = counts.get("failed", 0) + counts.get("error", 0)
            skipped = counts.get("skipped", 0)
            return {
                "passed": counts.get("passed", 0),
                "failed": failed,
                "skipped": skipped,
            }
    return None


def junit_cases(report: Path, root: Path) -> dict[str, Json]:
    cases: dict[str, Json] = {}
    for node in ElementTree.parse(report).getroot().iter("testcase"):
        name = node.get("name", "")
        suite = (node.get("classname") or "").split(".")[-1]
        problem = node.find("failure")
        problem = problem if problem is not None else node.find("error")
        skipped = node.find("skipped") is not None
        item = case(name, suite, "skipped" if skipped else "passed")
        seconds = node.get("time")
        if seconds:
            item["ms"] = round(float(seconds) * 1000)
        if problem is not None:
            text = (problem.text or "").splitlines()
            item["outcome"] = "failed"
            item["message"] = (problem.get("message") or message(text))[:500]
            item["where"] = places(text, root, TRACEBACK) or places(text, root, STACK)
        cases[item["id"]] = item
    return cases


def totals_of(cases: dict[str, Json]) -> Json:
    outcomes = [item["outcome"] for item in cases.values()]
    return {key: outcomes.count(key) for key in ("passed", "failed", "skipped")}


def read(output: str, root: Path, report: Optional[Path] = None) -> Json:
    """The cases of one run, failures first, with totals for unseen passes."""
    lines = output.splitlines()
    if report is not None and report.is_file():
        try:
            cases = junit_cases(report, root)
        except ElementTree.ParseError:
            cases = {}
        if cases:
            return {"cases": ordered(cases), "totals": totals_of(cases)}
    cases = unittest_cases(lines)
    unittest_failures(lines, root, cases)
    totals = unittest_totals(lines)
    if totals is None:
        cases = pytest_cases(lines)
        pytest_sections(lines, root, cases)
        totals = pytest_totals(lines)
    return {"cases": ordered(cases), "totals": totals or totals_of(cases)}


def ordered(cases: dict[str, Json]) -> list[Json]:
    rank = {"failed": 0, "skipped": 2}
    return sorted(cases.values(), key=lambda item: rank.get(item["outcome"], 1))
