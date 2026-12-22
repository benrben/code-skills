"""Build ranked simplification cut cards from detected architectural smells."""

from __future__ import annotations

from collections import defaultdict

from arch_issues import LATE_NOTE, AnalysisFindings, cycle_advice
from arch_layout import bulk, degrees, file_count, rank_cycle_back_edges, shown
from arch_scan import FolderSmell, ScanResult

SHOWN_FILES = 3


def build_all_cuts(findings: AnalysisFindings) -> list[dict[str, object]]:
    """Build ordered simplification cuts with score gains and safety checks."""
    cuts: list[dict[str, object]] = []
    for group in findings.cycles:
        cut = _cycle_cut(len(cuts) + 1, group, findings.edges, findings.weights)
        late = group in findings.late_cycles
        cuts.append(soften_cycle(cut, len(group), late, findings.layer_rules))
    if findings.wrappers:
        cuts.append(_wrapper_cut(len(cuts) + 1, sorted(findings.wrappers)))
    for god in sorted(findings.god_mods):
        cuts.append(_god_cut(len(cuts) + 1, findings.scan, god))
    for bag in sorted(findings.bags):
        cuts.append(_bag_cut(len(cuts) + 1, findings.scan, bag))
    _append_coupling_cuts(
        cuts, findings.edges, findings.hubs, findings.sdp, findings.pain
    )
    git_top = findings.git_pairs[0] if findings.git_pairs else None
    _append_smell_cuts(cuts, findings.scan, git_top)
    return cuts


def _append_coupling_cuts(
    cuts: list[dict[str, object]],
    edges: list[tuple[str, str]],
    hubs: set[str],
    sdp: list[tuple[str, str, float, float]],
    pain: list[tuple[str, float]],
) -> None:
    if hubs:
        cuts.append(_hub_cut(len(cuts) + 1, sorted(hubs), edges))
    if sdp:
        cuts.append(_sdp_cut(len(cuts) + 1, sdp))
    if pain:
        cuts.append(_pain_cut(len(cuts) + 1, pain))


def _append_smell_cuts(
    cuts: list[dict[str, object]],
    scan: ScanResult,
    git_top: tuple[str, str, int, int] | None,
) -> None:
    crowded = [s for s in scan.folder_smells if s.kind == "crowded"]
    if crowded:
        cuts.append(_crowded_cut(len(cuts) + 1, crowded))
    deep_total = sum(f.deep_imports for f in scan.files)
    if deep_total >= 5:
        cuts.append(_metric_smell_cut(len(cuts) + 1, scan, "deep_imports", deep_total))
    flag_total = sum(f.flag_funcs for f in scan.files)
    if flag_total >= 3:
        cuts.append(_metric_smell_cut(len(cuts) + 1, scan, "flag_funcs", flag_total))
    if git_top is not None:
        cuts.append(_git_cut(len(cuts) + 1, git_top))


def _cycle_cut(
    idx: int,
    group: tuple[str, ...],
    edges: list[tuple[str, str]],
    weights: dict[tuple[str, str], int],
) -> dict[str, object]:
    ranked = rank_cycle_back_edges(group, edges, weights)[:3]
    gain = min(40, 12 + len(group) * 2)
    title = (
        f"Break import cycle: {' <-> '.join(group)}"
        if len(group) <= 3
        else f"Break {len(group)}-module cycle (cut back-edge {ranked[0][2]} -> {ranked[0][3]} first)"
    )
    weak_text = ", ".join(f"{s}->{d} ({w}f)" for _, w, s, d in ranked)
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "high",
        "action": "Break Cycle",
        "principle": "ADP · Acyclic",
        "scoreGain": gain,
        "delta": {"cycles": -1},
        "title": title,
        "stat": f"{len(group)} modules · back-edges: {weak_text}",
        "risk": "Low risk" if len(group) <= 3 else "Med risk",
        "nodes": [ranked[0][2], ranked[0][3]] if ranked else list(group[:2]),
        "diagram": "cycle",
        "fence": f"Cut upward back-edges first: {weak_text}.",
        "handoff": "Pin caller tests -> invert upward back-edge -> verify fewer SCCs -> rescan.",
    }


def _wrapper_cut(idx: int, names: list[str]) -> dict[str, object]:
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "medium",
        "action": "Delete Wrappers",
        "principle": "Deep Modules",
        "scoreGain": min(14, len(names) * 7),
        "delta": {"modules": -len(names), "wrappers": -len(names)},
        "title": f"Remove pass-through wrapper: {', '.join(names)}",
        "stat": f"{len(names)} wrapper module(s) >=65% forwarding",
        "risk": "Low risk",
        "nodes": names,
        "diagram": "wrapper",
        "fence": "Confirm no external package imports these wrapper modules.",
        "handoff": "Pin caller tests -> inline wrapper -> run code-discipline -> rescan.",
    }


def _god_cut(idx: int, scan: ScanResult, mod: str) -> dict[str, object]:
    path, count = bulk(scan, mod) or (mod, file_count(scan, mod))
    pct = int(round((count / max(len(scan.files), 1)) * 100))
    sub = f"{scan.source_root}/{path}" if scan.source_root != "." else path
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "high",
        "action": "Split Monolith",
        "principle": "SRP · Slices",
        "scoreGain": 12,
        "delta": {},
        "title": f"Audit & split dominant module {path}/",
        "stat": f"{count} files ({pct}% of codebase)",
        "risk": "Med risk",
        "nodes": [mod],
        "diagram": "bag",
        "fence": f"Run arch_analyze.py --src {sub} to inspect its internal slices first.",
        "handoff": "Split by feature boundary -> pin tests -> run code-discipline -> rescan.",
    }


def _bag_cut(idx: int, scan: ScanResult, bag: str) -> dict[str, object]:
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "medium",
        "action": "Split Grab-Bag",
        "principle": "Screaming Arch · CRP",
        "scoreGain": 8,
        "delta": {"modules": -1},
        "title": f"Dissolve grab-bag module {bag}/",
        "stat": f"{file_count(scan, bag)} files in {bag}/",
        "risk": "Low risk",
        "nodes": [bag],
        "diagram": "bag",
        "fence": "Verify external scripts do not import this grab-bag directly.",
        "handoff": "Move single-caller helpers to owners -> run code-discipline -> rescan.",
    }


def _hub_cut(
    idx: int, hubs: list[str], edges: list[tuple[str, str]]
) -> dict[str, object]:
    in_deg, out_deg = degrees(edges)
    top = max(hubs, key=lambda m: out_deg[m] + in_deg[m])
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "high",
        "action": "Decouple Hubs",
        "principle": "DIP · Low Coupling",
        "scoreGain": 10,
        "delta": {},
        "title": f"Reduce coupling in {len(hubs)} god-hub module(s) (top: {shown(top)})",
        "stat": f"{shown(top)} fan-in {in_deg[top]} · fan-out {out_deg[top]}",
        "risk": "Med risk",
        "nodes": hubs[:2],
        "diagram": "bag",
        "fence": "Keep a thin composition root; split orchestration logic by feature.",
        "handoff": "Invert dependencies with narrow ports -> test -> code-discipline -> rescan.",
    }


def _crowded_cut(idx: int, crowded: list[FolderSmell]) -> dict[str, object]:
    top_names = [s.path for s in crowded[:3]]
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "medium",
        "action": "Split Folders",
        "principle": "Screaming Arch · CCP",
        "scoreGain": 6,
        "delta": {},
        "title": f"Split {len(crowded)} crowded flat folder(s) (>10 files)",
        "stat": f"Top: {', '.join(top_names)}",
        "risk": "Low risk",
        "nodes": ["root" if top_names[0] == "." else top_names[0].split("/")[0]],
        "diagram": "bag",
        "fence": "Separate file moves from behavior changes.",
        "handoff": "Group by sub-feature -> update imports -> run code-discipline -> rescan.",
    }


def _sdp_cut(idx: int, sdp: list[tuple[str, str, float, float]]) -> dict[str, object]:
    src, dst, i_src, i_dst = sdp[0]
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "medium",
        "action": "Invert Dependency",
        "principle": "SDP · Stable Deps",
        "scoreGain": 8,
        "delta": {},
        "title": f"Fix unstable dependency: {shown(src)} -> {shown(dst)}",
        "stat": f"{len(sdp)} SDP edge(s) · I({src})={i_src:.2f} -> I({dst})={i_dst:.2f}",
        "risk": "Low risk",
        "nodes": [src, dst],
        "diagram": "boundary",
        "fence": "Define a small Protocol/interface in the stable caller (DIP).",
        "handoff": "Introduce port in stable module -> inject concrete impl -> rescan.",
    }


def _pain_cut(idx: int, pain: list[tuple[str, float]]) -> dict[str, object]:
    mod, dist = pain[0]
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "medium",
        "action": "Add Ports",
        "principle": "SAP · Zone of Pain",
        "scoreGain": 6,
        "delta": {},
        "title": f"Abstract rigid core {shown(mod)} (Zone of Pain, D={dist:.2f})",
        "stat": f"{len(pain)} rigid stable module(s) with A=0",
        "risk": "Med risk",
        "nodes": [mod],
        "diagram": "boundary",
        "fence": "Pure value types (e.g. money/config) can stay concrete; abstract I/O hubs.",
        "handoff": "Extract narrow Protocol -> migrate callers -> code-discipline -> rescan.",
    }


def _top_offender_module(scan: ScanResult, attr: str) -> tuple[str, int]:
    by_mod: dict[str, int] = defaultdict(int)
    for item in scan.files:
        by_mod[item.module] += int(getattr(item, attr))
    top_mod = max(by_mod, key=lambda m: by_mod[m])
    return top_mod, by_mod[top_mod]


_SMELL_SPECS: dict[str, tuple[str, str, str, str, str, str, str]] = {
    "deep_imports": (
        "Hide Internals",
        "Encapsulation · LoD",
        "Stop {n} deep cross-module import(s) reaching inner files",
        "Highest offender: {mod} ({c} deep imports)",
        "boundary",
        "Expose a clean public API in each module's entry file first.",
        "Re-export public symbols -> route callers via entry -> rescan.",
    ),
    "flag_funcs": (
        "Split Flag Args",
        "Clean Code · AHA",
        "Split {n} function(s) with 2+ boolean mode flags",
        "Most in {mod} ({c} functions)",
        "bag",
        "Check if callers pass fixed literals; replace flags with named functions.",
        "Pin unit tests -> split by behavior -> run code-discipline -> rescan.",
    ),
}


def _metric_smell_cut(
    idx: int, scan: ScanResult, attr: str, total: int
) -> dict[str, object]:
    top_mod, count = _top_offender_module(scan, attr)
    action, principle, title_tpl, stat_tpl, diagram, fence, handoff = _SMELL_SPECS[attr]
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "low",
        "action": action,
        "principle": principle,
        "scoreGain": 5,
        "delta": {},
        "title": title_tpl.format(n=total),
        "stat": stat_tpl.format(mod=shown(top_mod), c=count),
        "risk": "Low risk",
        "nodes": [top_mod],
        "diagram": diagram,
        "fence": fence,
        "handoff": handoff,
    }


def _git_cut(idx: int, top: tuple[str, str, int, int]) -> dict[str, object]:
    left, right, shared, pct = top
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "low",
        "action": "Isolate Boundary",
        "principle": "Git Coupling",
        "scoreGain": 6,
        "delta": {"couplingPct": -pct},
        "title": f"Decouple {shown(left)} and {shown(right)} boundary",
        "stat": f"{pct}% git co-change ({shared} commits)",
        "risk": "Med risk",
        "nodes": [left, right],
        "diagram": "boundary",
        "fence": "Check whether a shared data contract belongs in one owner.",
        "handoff": "Pin boundary tests -> introduce typed record -> ship report -> rescan.",
    }


def soften_cycle(
    cut: dict[str, object], size: int, late: bool, layer_rules: tuple[str, ...]
) -> dict[str, object]:
    """A cycle that cannot break loading weighs less; known layer rules are named."""
    advice = cycle_advice(late, layer_rules)
    if advice:
        cut["fence"] = f"{cut['fence']} {advice}"
    if late:
        cut.update(severity="medium", scoreGain=min(20, 6 + size), risk="Low risk")
        cut["stat"] = f"{cut['stat']} · {LATE_NOTE}"
    return cut


def name_files(group: tuple[str, ...]) -> str:
    """The first files of a cycle. The card's data keeps the whole list."""
    more = len(group) - SHOWN_FILES
    return ", ".join(group[:SHOWN_FILES]) + (f" and {more} more" if more > 0 else "")


def file_cycle_cut(
    idx: int, group: tuple[str, ...], owner: str, edges: list[tuple[str, str]]
) -> dict[str, object]:
    """Keep the map at module level and name the files on the card."""
    fence = "Verify the imports at runtime before moving code."
    if len(group) > SHOWN_FILES:
        ranked = rank_cycle_back_edges(group, edges, dict.fromkeys(edges, 1))
        first = ", ".join(f"{src} -> {dst}" for _, _, src, dst in ranked[:SHOWN_FILES])
        fence = f"Look at these imports first: {first}. {fence}"
    return {
        "id": f"C{idx}",
        "selected": False,
        "severity": "high",
        "action": "Break Cycle",
        "principle": "ADP · Acyclic",
        "scoreGain": min(40, 12 + len(group) * 2),
        "delta": {"cycles": -1},
        "title": "Circular imports in " + name_files(group),
        "stat": f"{len(group)} files in {owner}",
        "risk": "Med risk",
        "nodes": [owner],
        "diagram": "files",
        "files": list(group),
        "fence": fence,
        "handoff": "Pin behavior with tests, remove the circular dependency, then rescan.",
    }
