"""Collect every concrete architectural issue with exact file, metric, and fix."""

from __future__ import annotations

import dataclasses

from arch_groups import FolderPlan, summary
from arch_layout import bulk, degrees, file_count, rank_cycle_back_edges, shown
from arch_scan import ScanResult, SourceFile

MAX_FILE_ISSUES = 30


@dataclasses.dataclass(frozen=True)
class AnalysisFindings:
    scan: ScanResult
    edges: list[tuple[str, str]]
    weights: dict[tuple[str, str], int]
    cycles: list[tuple[str, ...]]
    wrappers: set[str]
    bags: set[str]
    god_mods: set[str]
    hubs: set[str]
    sdp: list[tuple[str, str, float, float]]
    pain: list[tuple[str, float]]
    git_pairs: list[tuple[str, str, int, int]]
    history_size: int = 0
    plans: dict[str, FolderPlan] = dataclasses.field(default_factory=dict)
    # Cycles that close only through imports inside functions (none at load time).
    late_cycles: frozenset[tuple[str, ...]] = frozenset()
    layer_rules: tuple[str, ...] = ()
    source_commits: int = 0


LATE_NOTE = "closes only through imports inside functions"


def cycle_advice(late: bool, layer_rules: tuple[str, ...]) -> str:
    """What to check before cutting a cycle, from what the scan knows about it."""
    notes = []
    if late:
        notes.append(
            "These imports run when a function is called, not when the module loads, "
            "so the cycle cannot break loading. Check whether the code keeps them on purpose."
        )
    if layer_rules:
        notes.append(
            f"The project checks its own layers in {', '.join(layer_rules[:3])}. "
            "Read it first: it may allow this import, with a reason."
        )
    return " ".join(notes)


def build_all_issues(findings: AnalysisFindings) -> list[dict[str, str]]:
    """Return every concrete architectural issue with exact location and fix."""
    items: list[dict[str, str]] = []
    _add_cycle_issues(items, findings)
    _add_module_issues(items, findings)
    _add_dependency_issues(items, findings.sdp, findings.pain, findings.git_pairs)
    _add_folder_and_file_issues(items, findings.scan, findings.plans)
    return items


def _issue(
    category: str,
    severity: str,
    principle: str,
    where: str,
    metric: str,
    suggestion: str,
) -> dict[str, str]:
    return {
        "category": category,
        "severity": severity,
        "principle": principle,
        "where": where,
        "metric": metric,
        "suggestion": suggestion,
    }


def _add_cycle_issues(items: list[dict[str, str]], findings: AnalysisFindings) -> None:
    for group in findings.cycles:
        late = group in findings.late_cycles
        advice = cycle_advice(late, findings.layer_rules)
        ranked = rank_cycle_back_edges(group, findings.edges, findings.weights)
        for is_down, count, src, dst in ranked[:10]:
            direction = "upward back-edge" if is_down == 0 else "cycle edge"
            metric = f"{count} file(s) · {direction} ({len(group)}-mod cycle)"
            items.append(
                _issue(
                    "Cycles",
                    "medium" if late else "high",
                    "ADP",
                    f"{shown(src)} -> {shown(dst)}",
                    f"{metric} · {LATE_NOTE}" if late else metric,
                    f"Invert or extract the shared contract used by {shown(src)} from "
                    f"{shown(dst)} into a pure core. {advice}".strip(),
                )
            )


def _add_module_issues(items: list[dict[str, str]], findings: AnalysisFindings) -> None:
    scan = findings.scan
    in_deg, out_deg = degrees(findings.edges)
    for mod in sorted(findings.god_mods):
        path, count = bulk(scan, mod) or (mod, file_count(scan, mod))
        sub = f"{scan.source_root}/{path}" if scan.source_root != "." else path
        items.append(
            _issue(
                "Monolith",
                "high",
                "SRP",
                f"{path}/",
                f"{count} files ({round(count * 100 / max(len(scan.files), 1))}%)",
                f"Run arch_analyze.py --src {sub} and split by top-level feature domain.",
            )
        )
    for mod in sorted(findings.wrappers):
        items.append(
            _issue(
                "Wrappers",
                "medium",
                "Deep Modules",
                f"{shown(mod)}",
                f"{file_count(scan, mod)} files (>=65% forwarding)",
                f"Inline {shown(mod)} into callers and remove pass-through files.",
            )
        )
    for bag in sorted(findings.bags):
        items.append(
            _issue(
                "Grab-Bag",
                "medium",
                "CRP",
                f"{bag}/",
                f"{file_count(scan, bag)} files",
                f"Move each file in {bag}/ to its owning domain; extract only 3+-use helpers.",
            )
        )
    for hub in sorted(findings.hubs, key=lambda m: -(out_deg[m] + in_deg[m])):
        items.append(
            _issue(
                "God-Hubs",
                "high",
                "DIP",
                f"{shown(hub)}",
                f"fan-in {in_deg[hub]}, fan-out {out_deg[hub]}",
                f"Split {shown(hub)} by feature and inject dependencies through narrow Protocols.",
            )
        )


def _add_dependency_issues(
    items: list[dict[str, str]],
    sdp: list[tuple[str, str, float, float]],
    pain: list[tuple[str, float]],
    git_pairs: list[tuple[str, str, int, int]],
) -> None:
    for src, dst, i_src, i_dst in sdp:
        items.append(
            _issue(
                "Dependencies",
                "medium",
                "SDP",
                f"{shown(src)} -> {shown(dst)}",
                f"I: {i_src:.2f} -> {i_dst:.2f}",
                f"Define a Protocol in {shown(src)} and have {shown(dst)} implement it instead.",
            )
        )
    for mod, dist in pain:
        items.append(
            _issue(
                "Zone of Pain",
                "medium",
                "SAP",
                f"{shown(mod)}",
                f"D={dist:.2f}, A=0",
                f"Add narrow abstract interfaces in {shown(mod)} so callers decouple from concrete code.",
            )
        )
    for left, right, shared, pct in git_pairs:
        items.append(
            _issue(
                "Git Coupling",
                "low",
                "Temporal",
                f"{shown(left)} <-> {shown(right)}",
                f"{pct}% co-change ({shared} commits)",
                f"Isolate the shared data contract between {shown(left)} and {shown(right)} in one owner.",
            )
        )


def _split_advice(path: str, plan: FolderPlan | None) -> str:
    groups = summary(plan) if plan else ""
    advice = f"Group files in {path}/ into sub-folders of <=10 files by sub-feature."
    return f"{advice} Connected files: {groups}." if groups else advice


def _add_folder_and_file_issues(
    items: list[dict[str, str]], scan: ScanResult, plans: dict[str, FolderPlan]
) -> None:
    for smell in scan.folder_smells:
        if smell.kind == "crowded":
            items.append(
                _issue(
                    "Folders",
                    "medium",
                    "CCP",
                    f"{smell.path}/",
                    smell.detail,
                    _split_advice(smell.path, plans.get(smell.path)),
                )
            )
        elif smell.kind == "deep_tree":
            items.append(
                _issue(
                    "Folders",
                    "low",
                    "Shallow Tree",
                    f"{smell.path}/",
                    smell.detail,
                    f"Flatten {smell.path}/ to <=4 levels below source root.",
                )
            )
    _add_offending_files(items, scan)


def _top_offending_files(scan: ScanResult, attr: str) -> list[SourceFile]:
    ranked = sorted(
        (f for f in scan.files if int(getattr(f, attr)) > 0),
        key=lambda f: (-int(getattr(f, attr)), f.rel_path),
    )
    return list(ranked[:MAX_FILE_ISSUES])


def _add_offending_files(items: list[dict[str, str]], scan: ScanResult) -> None:
    for item in _top_offending_files(scan, "deep_imports"):
        targets = ", ".join(item.deep_import_targets[:2])
        items.append(
            _issue(
                "Deep Imports",
                "low",
                "Encapsulation",
                item.rel_path,
                f"{item.deep_imports} deep import(s)",
                f"Import from target module entry point instead of: {targets}.",
            )
        )
    for item in _top_offending_files(scan, "flag_funcs"):
        names = ", ".join(item.flag_func_names[:3])
        items.append(
            _issue(
                "Flag Args",
                "low",
                "Clean Code · AHA",
                item.rel_path,
                f"{item.flag_funcs} flag func(s): {names}",
                f"Split {names} into separate named functions without boolean mode flags.",
            )
        )
