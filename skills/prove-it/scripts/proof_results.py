"""Single test cases read from a test run, for the checklist in the workspace.

Reads Python unittest and pytest output, and a JUnit XML report, which most
other tools can write (Jest, Vitest, Playwright, Go, Maven). Each case has a
name, an outcome, a message when it failed and the places its failure names.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from collections import Counter
from pathlib import Path
from typing import Any, Optional

import proof_store

Json = dict[str, Any]
# Every case of a run under its full name, which keeps two files apart.
Cases = dict[str, Json]
COLOR = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
RULE = re.compile(r"^(=+|-+)$")
TRACEBACK = re.compile(r'File "([^"]+)", line (\d+)')
# Stack lines as JavaScript, Go and Java tools print them: path:line or path:line:col.
STACK = re.compile(r"([\w./@-]+\.\w+):(\d+)(?::\d+)?")


class Unittest:
    """Lines that python -m unittest prints."""

    NAME = re.compile(r"^(\w+) \(([\w.]+)\)")
    END = re.compile(
        r"(?:^| \.\.\. )(ok|FAIL|ERROR|skipped.*|expected failure|unexpected success)$"
    )
    BLOCK = re.compile(r"^(FAIL|ERROR): (\w+) \(([\w.]+)\)")
    RAN = re.compile(r"^Ran (\d+) tests? in")
    COUNTS = re.compile(r"(failures|errors|skipped)=(\d+)")


class Pytest:
    """Lines that pytest prints, also with pytest-xdist."""

    # path::test, where the [...] of a parametrized test may hold spaces.
    NODE = r"(\S[^:]*?)::([^\s\[]+(?:\[.*?\])?)"
    WORD = r"(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)"
    LINE = re.compile(rf"^{NODE} {WORD}(?=\s|$)")
    PARALLEL = re.compile(rf"^\[gw\d+\] \[\s*\d+%\] {WORD} {NODE}$")
    SUMMARY = re.compile(rf"^(FAILED|ERROR) {NODE}(?: - (.*))?$")
    SECTION = re.compile(r"^_+ (?:ERROR at \w+ of )?(.+?) _+$")
    TOTALS = re.compile(r"(\d+) (passed|failed|errors?|skipped)")
    TOTALS_LINE = re.compile(
        r"^=|^\d+ (?:passed|failed|errors?|skipped)\b.* in [\d.]+s"
    )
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


def keep(cases: Cases, full: str, item: Json) -> Json:
    """Add a case, or update it: a pass never replaces a failure."""
    found = cases.setdefault(full, item)
    if found["outcome"] != "failed":
        found["outcome"] = item["outcome"]
    return found


def unique(cases: Cases) -> list[Json]:
    """The cases with their short ids, and the full id where two are the same."""
    short = Counter(item["id"] for item in cases.values())
    for full, item in cases.items():
        if short[item["id"]] > 1:
            item["id"] = full
    return list(cases.values())


def suite_path(dotted: str, name: str) -> str:
    """unittest prints module.Class, or module.Class.test on Python 3.11+."""
    return dotted[: -len(name) - 1] if dotted.endswith("." + name) else dotted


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


def unittest_case(cases: Cases, name: str, dotted: str, outcome: str) -> Json:
    suite = suite_path(dotted, name)
    item = case(name, suite.split(".")[-1], outcome)
    return keep(cases, f"{suite}.{name}", item)


def unittest_cases(lines: list[str]) -> Cases:
    cases: Cases = {}
    named: Optional[re.Match[str]] = None
    for line in lines:
        named = Unittest.NAME.match(line) or named
        end = Unittest.END.search(line)
        if end and named:
            outcome = OUTCOMES.get(end.group(1), "skipped")
            unittest_case(cases, named.group(1), named.group(2), outcome)
            # The lines of its subtests come after a test, before its end.
            named = named if line.startswith(" ") else None
    return cases


def unittest_failures(lines: list[str], root: Path, cases: Cases) -> None:
    for index, line in enumerate(lines):
        start = Unittest.BLOCK.match(line)
        if not start or index == 0 or not lines[index - 1].startswith("==="):
            continue
        block = []
        for rest in lines[index:]:
            if rest.startswith("===") or Unittest.RAN.match(rest):
                break
            block.append(rest)
        found = unittest_case(cases, start.group(2), start.group(3), "failed")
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


def pytest_line(line: str) -> Optional[tuple[str, str, str, str]]:
    """The path, test, outcome and message of a line that names a test."""
    found = Pytest.LINE.match(line)
    if found:
        return found.group(1), found.group(2), found.group(3), ""
    found = Pytest.PARALLEL.match(line)
    if found:
        return found.group(2), found.group(3), found.group(1), ""
    found = Pytest.SUMMARY.match(line)
    if found:
        return found.group(2), found.group(3), found.group(1), found.group(4) or ""
    return None


def pytest_cases(lines: list[str]) -> Cases:
    cases: Cases = {}
    for line in lines:
        found = pytest_line(line)
        if not found:
            continue
        path, test, outcome, text = found
        suite, _, name = test.rpartition("::")
        module = path[: -len(".py")] if path.endswith(".py") else path
        full = ".".join([*module.split("/"), *test.split("::")])
        new = case(name, suite or Path(path).stem, OUTCOMES.get(outcome, "skipped"))
        item = keep(cases, full, new)
        item["message"] = text[:500] or item["message"]
        # What its section is called, and where; both go before the page sees it.
        item["title"], item["path"] = test.replace("::", "."), path
    return cases


def pytest_section(waiting: list[Json], title: str, where: list[list[Any]]) -> Json:
    """The failed case a section is about: by its title, then by a file it names."""
    same = [item for item in waiting if item["title"] == title]
    named = [item for item in same if item["path"] in [path for path, _ in where]]
    found = (named or same or [{}])[0]
    if found:
        waiting.remove(found)
    return found


def pytest_sections(lines: list[str], root: Path, cases: Cases) -> None:
    waiting = [item for item in cases.values() if item["outcome"] == "failed"]
    title, block = "", []
    for line in [*lines, "____ end ____"]:
        start = Pytest.SECTION.match(line)
        if not start:
            block.append(line)
            continue
        where = places(block, root, Pytest.WHERE)
        item = pytest_section(waiting, title, where)
        item["where"] = where
        item["message"] = item.get("message") or message(block)
        title, block = start.group(1), []
    for item in cases.values():
        del item["title"], item["path"]


def pytest_totals(lines: list[str]) -> Optional[Json]:
    for line in reversed(lines):
        if Pytest.TOTALS_LINE.match(line) and Pytest.TOTALS.search(line):
            counts = {k.rstrip("s"): int(v) for v, k in Pytest.TOTALS.findall(line)}
            failed = counts.get("failed", 0) + counts.get("error", 0)
            skipped = counts.get("skipped", 0)
            return {
                "passed": counts.get("passed", 0),
                "failed": failed,
                "skipped": skipped,
            }
    return None


def junit_suite(classname: str) -> str:
    """The class of a dotted name; a file name or a sentence stays whole."""
    whole = re.search(r"\s|\.(jsx?|tsx?|[cm]js|py|rb|go|php)$", classname)
    return classname if whole else classname.split(".")[-1]


def milliseconds(seconds: Optional[str]) -> Optional[int]:
    """The time a report gives. Some tools write thousands with a comma."""
    try:
        return round(float((seconds or "").replace(",", "")) * 1000)
    except (ValueError, OverflowError):
        return None  # The page leaves out a time it cannot read.


def junit_case(node: ElementTree.Element, root: Path) -> Json:
    problem = node.find("failure")
    problem = problem if problem is not None else node.find("error")
    outcome = "skipped" if node.find("skipped") is not None else "passed"
    item = case(node.get("name", ""), junit_suite(node.get("classname") or ""), outcome)
    item["ms"] = milliseconds(node.get("time"))
    if problem is not None:
        text = (problem.text or "").splitlines()
        item["outcome"] = "failed"
        item["message"] = (problem.get("message") or message(text))[:500]
        item["where"] = places(text, root, TRACEBACK) or places(text, root, STACK)
    return item


def junit_cases(report: Path, root: Path) -> Cases:
    """The cases of a report. One test may run in many suites, such as one
    suite for each browser, so the full name starts with the suite's."""
    cases: Cases = {}
    copies: Counter[str] = Counter()
    for suite in ElementTree.parse(report).getroot().iter():
        label = suite.get("hostname") or suite.get("name") or ""
        for node in suite.findall("testcase"):
            item = junit_case(node, root)
            full = f"{label}.{item['id']}"
            copies[full] += 1
            cases[f"{full} ({copies[full]})" if copies[full] > 1 else full] = item
    return cases


def totals_of(cases: list[Json]) -> Json:
    outcomes = [item["outcome"] for item in cases]
    return {key: outcomes.count(key) for key in ("passed", "failed", "skipped")}


def read(output: str, root: Path, report: Optional[Path] = None) -> Json:
    """The cases of one run, failures first, with totals for unseen passes."""
    lines = [line.rstrip() for line in COLOR.sub("", output).splitlines()]
    if report is not None and report.is_file():
        try:
            listed = unique(junit_cases(report, root))
        except ElementTree.ParseError:
            listed = []
        if listed:
            return {"cases": ordered(listed), "totals": totals_of(listed)}
    cases = unittest_cases(lines)
    unittest_failures(lines, root, cases)
    totals = unittest_totals(lines)
    if totals is None:
        cases = pytest_cases(lines)
        pytest_sections(lines, root, cases)
        totals = pytest_totals(lines)
    listed = unique(cases)
    named = totals_of(listed)
    if totals is not None:
        # A test with three failed subtests counts as three failures of one test.
        named = {**totals, "passed": max(totals["passed"], named["passed"])}
    return {"cases": ordered(listed), "totals": named}


def ordered(cases: list[Json]) -> list[Json]:
    rank = {"failed": 0, "skipped": 2}
    return sorted(cases, key=lambda item: rank.get(item["outcome"], 1))
