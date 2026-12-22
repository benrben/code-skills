"""Dependency graph analysis, Clean Architecture detectors, and scoring."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import re
import subprocess
from collections import defaultdict

from arch_cuts import build_all_cuts, file_cycle_cut, name_files, soften_cycle
from arch_groups import DEFAULT_LIMIT, MAX_COMMITS, plan_folder
from arch_issues import LATE_NOTE, AnalysisFindings, build_all_issues, cycle_advice
from arch_layout import (
    MAX_GRAPH_NODES,
    build_reuse_items,
    bulk,
    degrees,
    file_count,
    instability_map,
    layout_current,
    layout_proposed,
)
from arch_scan import GRAB_BAG_NAMES, ScanResult, find_layer_rules, top_folder

MIN_SHARED_COMMITS = 6
MIN_COUPLING_RATIO = 0.60
# A pair must change together this many times more often than chance predicts
# from how often each side changes: a module in nearly every commit pairs with
# everything by chance.
MIN_COUPLING_LIFT = 1.5
MAX_MODULES_PER_COMMIT = 8
# Fewer commits than this that touch the scanned source cannot show coupling.
MIN_HISTORY_COMMITS = 30
MIN_PAIN_CHURN = 8
WRAPPER_RATIO_THRESHOLD = 0.65
SDP_INSTABILITY_GAP = 0.30
PAIN_ZONE_DISTANCE = 0.75
NON_VOLATILE_NAMES = frozenset({"config", "types", "schemas", "constants", "errors"})
# A program's start and a package's public face forward on purpose.
ENTRY_MODULES = frozenset({"root", "__init__.py"})

__all__ = [
    "MAX_GRAPH_NODES",
    "GitCoupling",
    "build_report_data",
    "find_cycles",
    "find_git_coupling",
    "resolve_project_name",
]


@dataclasses.dataclass(frozen=True)
class GitCoupling:
    left: str
    right: str
    shared: int
    ratio: float


# @brain: experience/worktree-repository-name.md
def resolve_project_name(root: pathlib.Path) -> str:
    """Resolve the repository name cleanly even when running inside a git worktree."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(root),
            capture_output=True,
            text=True,
        )
    except OSError:
        return root.name
    if proc.returncode != 0:
        return root.name
    common = pathlib.Path(proc.stdout.strip())
    if not common.is_absolute():
        common = (root / common).resolve()
    return common.parent.name if common.name == ".git" else root.name


def _collect_findings(
    root: pathlib.Path,
    scan: ScanResult,
    use_git: bool,
    layer_rules: tuple[str, ...] = (),
) -> AnalysisFindings:
    weights = _edge_weights(scan)
    edges = sorted(weights)
    cycles = find_cycles(scan.modules, edges)
    load_cycles = find_cycles(scan.modules, _load_edges(scan))
    commits = _read_git_commits(root) if use_git else []
    owners = {item.rel_path: item.module for item in scan.files}
    mod_churn, git_raw = _analyze_git_history(
        commits, scan.source_root, set(scan.modules), owners
    )
    git_pairs = [
        (p.left, p.right, p.shared, int(round(p.ratio * 100))) for p in git_raw
    ]
    return AnalysisFindings(
        scan=scan,
        edges=edges,
        weights=weights,
        cycles=cycles,
        wrappers=_detect_wrappers(scan, edges) - set().union(*cycles),
        bags=_detect_grab_bags(scan, edges),
        god_mods=_detect_god_modules(scan),
        hubs=_detect_hub_modules(scan.modules, edges),
        sdp=_detect_sdp_violations(scan.modules, edges),
        pain=_detect_zone_of_pain(scan, edges, mod_churn if commits else None),
        git_pairs=git_pairs,
        history_size=len(commits),
        plans={
            smell.path: plan_folder(root, scan, smell.path, DEFAULT_LIMIT, use_git)
            for smell in scan.folder_smells
            if smell.kind == "crowded"
        },
        late_cycles=_late_groups(cycles, load_cycles),
        layer_rules=layer_rules,
        source_commits=_source_commit_count(commits, scan.source_root, owners),
    )


def _load_edges(scan: ScanResult) -> list[tuple[str, str]]:
    """Module edges that exist when the modules load, without imports inside functions."""
    return sorted(
        {
            (item.module, target)
            for item in scan.files
            for target in item.imports
            if target not in item.late_imports
        }
    )


def _late_groups(
    cycles: list[tuple[str, ...]], load_cycles: list[tuple[str, ...]]
) -> frozenset[tuple[str, ...]]:
    """A cycle with no load-time cycle inside it closes only when functions run."""
    loaded = {node for group in load_cycles for node in group}
    return frozenset(group for group in cycles if not loaded.intersection(group))


def _internal_cycles(
    scan: ScanResult,
) -> tuple[list[tuple[str, ...]], frozenset[tuple[str, ...]], list[tuple[str, str]]]:
    """Only follow edges inside a module, so folder cycles count once."""
    owners = {item.rel_path: item.module for item in scan.files}
    edges = [
        (item.rel_path, target, target in item.late_file_imports)
        for item in scan.files
        for target in item.file_imports
        if owners[target] == item.module
    ]
    pairs = [(src, dst) for src, dst, _ in edges]
    cycles = find_cycles(tuple(owners), pairs)
    loaded = find_cycles(
        tuple(owners), [(src, dst) for src, dst, late in edges if not late]
    )
    return cycles, _late_groups(cycles, loaded), pairs


def _coverage(scan: ScanResult) -> tuple[str, dict[str, object], str]:
    errors = [item.rel_path for item in scan.files if item.parse_error]
    scanned = len(scan.files) - len(errors)
    candidates = len(scan.files) + sum(scan.unsupported.values())
    status = "OK" if scanned == candidates and not scan.unresolved else "PARTIAL"
    if not scanned:
        status = "UNSUPPORTED"
    coverage = {
        "analyzed": scanned,
        "candidates": candidates,
        "parseErrors": errors,
        "unresolved": list(scan.unresolved),
        "resolvedScriptImports": scan.resolved,
        "unsupported": scan.unsupported,
    }
    scope = (
        f"{scan.source_root}/ · {status} · {scanned}/{candidates} source files analyzed"
    )
    if scan.unsupported:
        scope += " · skipped " + ", ".join(
            f"{n} {ext}" for ext, n in scan.unsupported.items()
        )
    if errors:
        scope += f" · {len(errors)} parse errors"
    if scan.unresolved:
        scope += f" · {len(scan.unresolved)} unresolved imports or config issues"
    return status, coverage, scope


def _recommendations(
    f: AnalysisFindings,
) -> tuple[list[dict[str, object]], list[dict[str, str]], list[str]]:
    scan = f.scan
    cuts = build_all_cuts(f)
    issues = build_all_issues(f)
    internal, late, inner = _internal_cycles(scan)
    owners = {item.rel_path: item.module for item in scan.files}
    for group in internal:
        is_late = group in late
        cut = file_cycle_cut(len(cuts) + 1, group, owners[group[0]], inner)
        cuts.append(soften_cycle(cut, len(group), is_late, f.layer_rules))
        advice = cycle_advice(is_late, f.layer_rules)
        issues.append(
            {
                "category": "Cycles",
                "severity": "medium" if is_late else "high",
                "principle": "ADP",
                "where": name_files(group),
                "metric": "Circular imports within a module"
                + (f" · {LATE_NOTE}" if is_late else ""),
                "suggestion": "Trace these imports and move the shared dependency out "
                f"of the cycle. {advice}".strip(),
            }
        )
    return cuts, issues, [owners[group[0]] for group in internal]


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _bind_cuts(
    root: pathlib.Path, f: AnalysisFindings, cuts: list[dict[str, object]]
) -> str:
    """Bind a recommendation to its scope, actual files, dependencies and content."""
    scan = f.scan
    config = root / "tsconfig.json"
    config_hash = (
        hashlib.sha256(config.read_bytes()).hexdigest() if config.is_file() else ""
    )
    sources = sorted(
        (item.rel_path, item.sha256, item.imports, item.file_imports)
        for item in scan.files
    )
    snapshot = _digest(
        [
            scan.source_root,
            sources,
            config_hash,
            scan.unsupported,
            scan.unresolved,
            f.git_pairs,
        ]
    )
    for cut in cuts:
        semantic = {k: v for k, v in cut.items() if k not in ("selected", "id")}
        cut["id"] = "C-" + _digest([snapshot, semantic])[:32]
    return snapshot


def _history_status(enabled: bool, count: int, source_commits: int) -> str:
    if not enabled:
        return "disabled"
    if not count:
        return "unavailable"
    return "available" if source_commits >= MIN_HISTORY_COMMITS else "too little"


def _history_coverage(
    coverage: dict[str, object], enabled: bool, f: AnalysisFindings
) -> None:
    coverage["gitCommits"] = f.history_size if enabled else None
    coverage["gitSourceCommits"] = f.source_commits if enabled else None
    coverage["gitStatus"] = _history_status(enabled, f.history_size, f.source_commits)


def _max_coupling(f: AnalysisFindings, status: object) -> int | None:
    """No pair above the threshold is a measured 0 only when the history was long enough."""
    if f.git_pairs:
        return max(pct for _, _, _, pct in f.git_pairs)
    return 0 if status == "available" else None


def build_report_data(
    root: pathlib.Path,
    scan: ScanResult,
    use_git: bool = True,
) -> dict[str, object]:
    """Compute metrics, architectural smells, cuts, and visual report JSON."""
    status, coverage, scope = _coverage(scan)
    layer_rules = find_layer_rules(root)
    coverage["layerRules"] = list(layer_rules)
    project = resolve_project_name(root) if use_git else root.name
    if status == "UNSUPPORTED":
        return {
            "status": status,
            "coverage": coverage,
            "scope": scope,
            "project": project,
            "baseScore": None,
            "cuts": [],
            "issues": [],
            "metrics": {},
            "graphs": {},
            "reuse": [],
        }
    f = _collect_findings(root, scan, use_git, layer_rules)
    cuts, issues, internal = _recommendations(f)
    snapshot = _bind_cuts(root, f, cuts)
    cycle_count = len(f.cycles) + len(internal)
    base_score = max(10, 100 - sum(int(str(c["scoreGain"])) for c in cuts))
    _history_coverage(coverage, use_git, f)
    max_coupling = _max_coupling(f, coverage["gitStatus"])

    cycle_nodes = {node for group in f.cycles for node in group}
    flagged = cycle_nodes | f.bags | f.god_mods | f.hubs | set(internal)
    git_edges = [(left, right, pct) for left, right, _, pct in f.git_pairs]
    current_graph = layout_current(
        scan, f.edges, cycle_nodes, f.wrappers, flagged, git_edges
    )
    proposed_graph = layout_proposed(scan, f.edges, cycle_nodes, f.wrappers, f.bags)

    return {
        "illustrative": False,
        "sourceSha256": snapshot,
        "project": project,
        "coverage": coverage,
        "status": status,
        "mode": "Codebase Audit",
        "scope": scope,
        "baseScore": base_score,
        "metrics": {
            "modules": {"now": len(scan.modules), "max": max(len(scan.modules), 1)},
            "cycles": {"now": cycle_count, "max": max(cycle_count, 3)},
            "wrappers": {"now": len(f.wrappers), "max": max(len(f.wrappers), 4)},
            "couplingPct": {"now": max_coupling, "max": 100},
        },
        "graphs": {"current": current_graph, "proposed": proposed_graph},
        "cuts": cuts,
        "issues": issues,
        "reuse": build_reuse_items(scan, f.bags, f.wrappers, f.cycles),
    }


def _edge_weights(scan: ScanResult) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for item in scan.files:
        for target in item.imports:
            counts[(item.module, target)] += 1
    return dict(counts)


def find_cycles(
    modules: tuple[str, ...], edges: list[tuple[str, str]]
) -> list[tuple[str, ...]]:
    """Kosaraju's two passes avoid a recursion limit on deep file graphs."""
    forward: dict[str, list[str]] = defaultdict(list)
    reverse: dict[str, list[str]] = defaultdict(list)
    for src, dst in edges:
        forward[src].append(dst)
        reverse[dst].append(src)

    seen: set[str] = set()
    order: list[str] = []
    for node in modules:
        if node not in seen:
            order.extend(_postorder(node, forward, seen))

    seen.clear()
    result: list[tuple[str, ...]] = []
    for node in reversed(order):
        if node not in seen:
            group = _postorder(node, reverse, seen)
            if len(group) > 1:
                result.append(tuple(sorted(group)))
    return sorted(result)


def _postorder(start: str, graph: dict[str, list[str]], seen: set[str]) -> list[str]:
    stack = [(start, False)]
    finished: list[str] = []
    while stack:
        node, leaving = stack.pop()
        if leaving:
            finished.append(node)
        elif node not in seen:
            seen.add(node)
            stack.append((node, True))
            stack.extend((child, False) for child in graph.get(node, ()))
    return finished


def _detect_wrappers(scan: ScanResult, edges: list[tuple[str, str]]) -> set[str]:
    _, out_counts = degrees(edges)
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for item in scan.files:
        totals[item.module][0] += item.code_lines
        totals[item.module][1] += item.forward_lines
    return {
        mod
        for mod, (code, fwd) in totals.items()
        if out_counts[mod] == 1
        and code > 0
        and (fwd / code) >= WRAPPER_RATIO_THRESHOLD
        and mod not in ENTRY_MODULES
    }


def _detect_god_modules(scan: ScanResult) -> set[str]:
    total = len(scan.files)
    if len(scan.modules) < 3 or total < 50:
        return set()
    return {mod for mod in scan.modules if bulk(scan, mod)}


def _detect_grab_bags(scan: ScanResult, edges: list[tuple[str, str]]) -> set[str]:
    """Flag grab-bag names only when size or scattered coupling shows junk-drawer behavior."""
    in_deg, out_deg = degrees(edges)
    bags: set[str] = set()
    for mod in scan.modules:
        if mod.lower() not in GRAB_BAG_NAMES:
            continue
        files = file_count(scan, mod)
        if files >= 8 or (files >= 5 and in_deg[mod] >= 3 and out_deg[mod] >= 1):
            bags.add(mod)
    return bags


def _detect_hub_modules(
    modules: tuple[str, ...], edges: list[tuple[str, str]]
) -> set[str]:
    """Flag central hubs with BOTH high fan-in and high fan-out (not entry layers)."""
    if len(modules) < 6:
        return set()
    in_deg, out_deg = degrees(edges)
    return {mod for mod in modules if in_deg[mod] >= 6 and out_deg[mod] >= 6}


def _detect_sdp_violations(
    modules: tuple[str, ...], edges: list[tuple[str, str]]
) -> list[tuple[str, str, float, float]]:
    _, _, inst = instability_map(modules, edges)
    return [
        (src, dst, inst[src], inst[dst])
        for src, dst in edges
        if inst[dst] - inst[src] >= SDP_INSTABILITY_GAP
    ]


def _pain_distance(
    mod: str,
    in_count: int,
    instability: float,
    counts: list[int],
    mod_churn: dict[str, int] | None,
) -> float | None:
    if in_count < 5 or mod.lower() in NON_VOLATILE_NAMES or instability > 0.25:
        return None
    total_cls, abs_cls = counts
    if mod_churn is not None and mod_churn.get(mod, 0) < MIN_PAIN_CHURN:
        return None
    if mod_churn is None and total_cls < 5:
        return None
    abstractness = abs_cls / total_cls if total_cls else 0.0
    distance = abs(abstractness + instability - 1.0)
    return distance if distance >= PAIN_ZONE_DISTANCE else None


def _detect_zone_of_pain(
    scan: ScanResult,
    edges: list[tuple[str, str]],
    mod_churn: dict[str, int] | None = None,
) -> list[tuple[str, float]]:
    """Flag stable concrete modules only when churn (or heavy concrete surface) causes real pain."""
    in_deg, _, inst = instability_map(scan.modules, edges)
    cls_counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for item in scan.files:
        cls_counts[item.module][0] += item.classes
        cls_counts[item.module][1] += item.abstracts

    pain: list[tuple[str, float]] = []
    for mod in scan.modules:
        dist = _pain_distance(mod, in_deg[mod], inst[mod], cls_counts[mod], mod_churn)
        if dist is not None:
            pain.append((mod, dist))
    return sorted(pain, key=lambda x: (-x[1], x[0]))


def find_git_coupling(
    root: pathlib.Path, source_root: str, modules: set[str]
) -> list[GitCoupling]:
    """Find module pairs that change together often in recent git history."""
    commits = _read_git_commits(root)
    _, pairs = _analyze_git_history(commits, source_root, modules)
    return pairs


def _analyze_git_history(
    commits: list[list[str]],
    source_root: str,
    modules: set[str],
    owners: dict[str, str] | None = None,
) -> tuple[dict[str, int], list[GitCoupling]]:
    if not commits:
        return {}, []
    prefix = _prefix(source_root)
    mod_hits, pair_hits, total = _count_commit_pairs(
        commits, prefix, modules, owners or {}
    )
    return mod_hits, _filter_couplings(mod_hits, pair_hits, total)


def _prefix(source_root: str) -> str:
    return "" if source_root == "." else source_root.rstrip("/") + "/"


def _source_commit_count(
    commits: list[list[str]], source_root: str, owners: dict[str, str]
) -> int:
    """Commits that touch at least one scanned module: the evidence coupling needs."""
    return _count_commit_pairs(
        commits, _prefix(source_root), set(owners.values()), owners
    )[2]


def _count_commit_pairs(
    commits: list[list[str]], prefix: str, modules: set[str], owners: dict[str, str]
) -> tuple[dict[str, int], dict[tuple[str, str], int], int]:
    """Per-module and per-pair commit counts, and the commits that touch any module."""
    mod_hits: dict[str, int] = defaultdict(int)
    pair_hits: dict[tuple[str, str], int] = defaultdict(int)
    total = 0
    for paths in commits:
        touched = sorted(_modules_in_commit(paths, prefix, modules, owners))
        total += bool(touched)
        for mod in touched:
            mod_hits[mod] += 1
        if len(touched) >= MAX_MODULES_PER_COMMIT:
            continue
        for i, left in enumerate(touched):
            for right in touched[i + 1 :]:
                pair_hits[(left, right)] += 1
    return mod_hits, pair_hits, total


def chance_lift(shared: int, left_hits: int, right_hits: int, total: int) -> float:
    """Shared commits over the number chance predicts: left_hits * right_hits / total."""
    expected = left_hits * right_hits / total if total else 0.0
    return shared / expected if expected else 0.0


def _filter_couplings(
    mod_hits: dict[str, int], pair_hits: dict[tuple[str, str], int], total: int
) -> list[GitCoupling]:
    """Three signals: enough shared commits, a high share, and more than chance."""
    pairs: list[GitCoupling] = []
    for (left, right), shared in sorted(pair_hits.items()):
        if shared < MIN_SHARED_COMMITS:
            continue
        denom = min(mod_hits[left], mod_hits[right])
        ratio = shared / denom if denom else 0.0
        lift = chance_lift(shared, mod_hits[left], mod_hits[right], total)
        if ratio >= MIN_COUPLING_RATIO and lift >= MIN_COUPLING_LIFT:
            pairs.append(GitCoupling(left, right, shared, ratio))
    return sorted(pairs, key=lambda p: (-p.ratio, p.left, p.right))


def _read_git_commits(root: pathlib.Path) -> list[list[str]]:
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotePath=false", "log", "-n", str(MAX_COMMITS)]
            + ["--name-only", "--relative", "--pretty=format:---"],
            cwd=str(root),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return []
    if proc.returncode != 0:
        return []
    commits = re.split(r"(?m)^---$", proc.stdout)
    paths = ([line.strip() for line in text.splitlines()] for text in commits)
    return [touched for lines in paths if (touched := [line for line in lines if line])]


def _modules_in_commit(
    paths: list[str],
    prefix: str,
    modules: set[str],
    owners: dict[str, str] | None = None,
) -> set[str]:
    found: set[str] = set()
    for path in paths:
        if not path.startswith(prefix):
            continue
        rel = path[len(prefix) :]
        part = (owners or {}).get(rel) or top_folder(rel)
        # A README beside the entry files is not code, so it is no sign of coupling.
        if part in modules and not (owners and part == "root" and rel not in owners):
            found.add(part)
    return found
