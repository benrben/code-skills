"""Read test counts from the summaries of .NET test runs.

``dotnet test`` prints one of four summaries: a line per test project
(VSTest), a block per test project (VSTest with a verbose console logger),
one line for the whole command (the MSBuild terminal logger, .NET 9 and
later), or the block of Microsoft.Testing.Platform. Each run prints one kind,
so the counts of all kinds add up.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator

from gate_tests_parsers import TestExecution, measured_execution

_PROJECT_LINE = re.compile(
    r"Failed:\s*(?P<failed>\d+),\s*Passed:\s*(?P<passed>\d+),"
    r"\s*Skipped:\s*(?P<skipped>\d+),\s*Total:\s*(?P<total>\d+)"
)
_TERMINAL_LINE = re.compile(
    r"^Test summary: total: (?P<total>\d+), failed: (?P<failed>\d+),"
    r" succeeded: (?P<passed>\d+), skipped: (?P<skipped>\d+)\b",
    re.MULTILINE,
)
# Leaves out the outcomes that no test had.
_VERBOSE_BLOCK = re.compile(
    r"^Total tests: (?P<total>\d+)\n(?: +Passed: (?P<passed>\d+)\n)?"
    r"(?: +Failed: (?P<failed>\d+)\n)?(?: +Skipped: (?P<skipped>\d+)\n)?",
    re.MULTILINE,
)
_PLATFORM_BLOCK = re.compile(
    r"^(?P<kind>Test run|Retry) summary: .*\n(?:(?:  .*)?\n)*?"
    r"  total: (?P<total>\d+)(?: \(\+(?P<retried>\d+) retried\))?\n"
    r"  failed: (?P<failed>\d+)\n  succeeded: (?P<passed>\d+)\n"
    r"  skipped: (?P<skipped>\d+)\n(?:  flaky: (?P<flaky>\d+)\b)?",
    re.MULTILINE,
)
# The Retry extension runs the failed tests again after one of these lines.
_RUNS_AGAIN = re.compile(
    r"^Retry: attempt \d+/\d+ failed\b"
    r"|^Tests suite failed, .* attempt: (\d+)/(?!\1$)\d+$",
    re.MULTILINE,
)
_NO_MATCH = "No test matches the given testcase filter"
# NUnit leaves an inconclusive test out of every total but names it.
_NAMED_SKIP = re.compile(r"^  Skipped \S", re.MULTILINE)


def _counts(match: re.Match[str]) -> Counter[str]:
    """The named counts. The terminal logger puts an inconclusive test only in
    the total, so every test that neither passed nor failed is a skip."""
    counts = Counter(
        {
            name: int(amount or 0)
            for name, amount in match.groupdict().items()
            if name != "kind"
        }
    )
    counts["skipped"] = counts["total"] - counts["passed"] - counts["failed"]
    return counts


def _vstest_counts(text: str) -> Counter[str] | None:
    """Every project line and block, plus the terminal logger's line."""
    found = [
        _counts(match)
        for pattern in (_PROJECT_LINE, _TERMINAL_LINE, _VERBOSE_BLOCK)
        for match in pattern.finditer(text)
    ]
    if not found and _NO_MATCH not in text:
        return None
    counts = sum(found, Counter())
    unnamed = len(_NAMED_SKIP.findall(text)) - counts["skipped"]
    if unnamed > 0:
        counts.update(total=unnamed, skipped=unnamed)
    counts["deselected"] = int(_NO_MATCH in text)
    return counts


def _platform_runs(text: str) -> Iterator[Counter[str]]:
    """The counts of each Microsoft.Testing.Platform run. The attempts of a
    retried run are one run: the first says how many tests there are, the
    last which of them still fail. Only version 2 of the Retry extension ends
    with a ``Retry summary`` of its own."""
    blocks = list(_PLATFORM_BLOCK.finditer(text))
    ends = [block.start() for block in blocks[1:]] + [len(text)]
    first: Counter[str] | None = None
    for block, end in zip(blocks, ends):
        run = _counts(block)
        if first is not None and block["kind"] != "Retry":
            run = first + Counter(retried=first["failed"])
            run["failed"] = int(block["failed"])
        if _RUNS_AGAIN.search(text, block.end(), end):
            first = first or run
            continue
        first = None
        run["retried"] += run["flaky"]
        yield run


def parse_dotnet(text: str) -> TestExecution | None:
    """``dotnet test``, or a test project that runs itself."""
    found = [run for run in (_vstest_counts(text), *_platform_runs(text)) if run]
    if not found:
        return None
    counts = sum(found, Counter())
    return measured_execution(
        "dotnet",
        executed=counts["total"],
        failed=counts["failed"],
        skipped=counts["skipped"],
        retried=counts["retried"],
        deselected=counts["deselected"],
    )
