#!/usr/bin/env python3
"""CLI entrypoint for architecture-simplifier analysis and HTML reporting."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from collections.abc import Sequence

from arch_graph import build_report_data
from arch_report import add_verdicts, render_html_report
from arch_scan import scan_repository


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = pathlib.Path(args.root).resolve()
    try:
        scan = scan_repository(root, src_subdir=args.src)
        report = build_report_data(root, scan, use_git=not args.no_git)
        add_verdicts(report, "rejected", args.reject)
        add_verdicts(report, "note", args.note)
    except ValueError as error:
        parser.error(str(error))

    problems = _check_cuts(report, args.check_cut)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    if args.json:
        json_path = pathlib.Path(args.json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.html:
        html_path = pathlib.Path(args.html)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(render_html_report(report), encoding="utf-8")

    _print_summary(report, args.html)
    return 2 if report["status"] == "UNSUPPORTED" else 0


def _check_cuts(report: dict[str, object], requested: list[str]) -> list[str]:
    """Why a reviewed cut cannot go ahead: it is gone, or the scan has gaps."""
    cuts = report["cuts"]
    assert isinstance(cuts, list)
    available = {cut["id"] for cut in cuts}
    problems = [
        f"STALE: {item} is not in this scan. The code or the scan options changed "
        "since the review. Repeat the review's --src and --no-git options. If it is "
        "still missing, find the cut by its title in a new report and review it again."
        for item in requested
        if item not in available
    ]
    if requested and report["status"] != "OK":
        problems.append(
            f"INCOMPLETE: {report['scope']}. An ID cannot prove a cut while files or "
            "imports are missing. Check these by hand before you act: "
            + (_omissions(report) or "no usable source files")
        )
    return problems


def _omissions(report: dict[str, object], limit: int = 5) -> str:
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    gaps = [
        *(f"{path} (cannot be parsed)" for path in coverage["parseErrors"]),
        *(f"{item} (not found)" for item in coverage["unresolved"]),
        *(f"{n} {ext} files" for ext, n in coverage["unsupported"].items()),
    ]
    more = (
        f"; {len(gaps) - limit} more in the --json report" if len(gaps) > limit else ""
    )
    return "; ".join(gaps[:limit]) + more


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arch_analyze",
        description="Analyze module architecture and render the HTML report.",
    )
    flags = (
        ("--root", ".", "Repository root directory."),
        ("--src", "", "Optional source subdirectory."),
        ("--html", "", "Output path for the HTML report."),
        ("--json", "", "Output path for the JSON report."),
    )
    for flag, default, help_text in flags:
        parser.add_argument(flag, default=default, help=help_text)
    parser.add_argument(
        "--no-git", action="store_true", help="Skip git log change-coupling analysis."
    )
    repeated = (
        (
            "--check-cut",
            "ID",
            "Require this reviewed ID to survive a fresh complete scan.",
        ),
        ("--reject", "ID=REASON", "Show this cut as rejected, with the reason."),
        ("--note", "ID=TEXT", "Show a finding from your review on this cut."),
    )
    for flag, shape, help_text in repeated:
        parser.add_argument(
            flag,
            action="append",
            default=[],
            metavar=shape,
            help=f"{help_text} Repeat per ID.",
        )
    return parser


def _print_summary(report: dict[str, object], html_path: str) -> None:
    metrics = report["metrics"]
    assert isinstance(metrics, dict)
    cuts = report["cuts"]
    assert isinstance(cuts, list)
    print(f"Project: {report['project']} ({report['scope']})")
    if report["status"] == "UNSUPPORTED":
        print(
            "UNSUPPORTED: No usable source files. Check --src, file types and syntax."
        )
        print("ARCH_CUTS=0")
        return
    print(f"Architecture score: {report['baseScore']}/100")
    coverage = report["coverage"]
    assert isinstance(coverage, dict)
    print(
        f"Modules: {metrics['modules']['now']} | "
        f"Cycles: {metrics['cycles']['now']} | "
        f"Wrappers: {metrics['wrappers']['now']} | "
        f"Git coupling: {_coupling_label(metrics['couplingPct']['now'], coverage)}"
    )
    rules = coverage.get("layerRules") or []
    if rules:
        print(
            f"Layer rules: {', '.join(rules)} (the project's own layer checks: "
            "read them before you call a cycle a defect)"
        )
    rejected = sum("rejected" in cut for cut in cuts)
    if rejected:
        print(f"Rejected in review: {rejected}")
    print(f"ARCH_CUTS={len(cuts)}")
    if html_path:
        print(f"HTML report: {html_path}")


def _coupling_label(coupling: object, coverage: dict[str, object]) -> str:
    """Say why coupling is unknown, so missing evidence never reads as a finding."""
    status = coverage.get("gitStatus")
    commits = coverage.get("gitSourceCommits")
    if coupling == 0:
        return f"none above the threshold in {commits} commits"
    if coupling is not None:
        return f"{coupling}%"
    reasons = {
        "disabled": "git off",
        "unavailable": "no git history",
        "too little": f"only {commits} commits touch this source",
    }
    reason = reasons.get(str(status))
    return f"unknown ({reason})" if reason else "unknown"


if __name__ == "__main__":
    sys.exit(main())
