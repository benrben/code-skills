#!/usr/bin/env python3
"""CLI entrypoint for architecture-simplifier analysis and HTML reporting."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from collections.abc import Sequence

from arch_graph import build_report_data
from arch_report import render_html_report
from arch_scan import scan_repository


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    root = pathlib.Path(args.root).resolve()
    scan = scan_repository(root, src_subdir=args.src)
    report = build_report_data(root, scan, use_git=not args.no_git)

    available = {item["id"] for item in report["cuts"]}
    for requested in args.check_cut:
        if report["status"] != "OK" or requested not in available:
            print("STALE_OR_INCOMPLETE: obtain a new review before acting.", file=sys.stderr)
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


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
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
    parser.add_argument("--check-cut", action="append", default=[],
                        help="Require this reviewed ID to survive a fresh complete scan. Repeat per ID.")
    return parser.parse_args(argv)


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
