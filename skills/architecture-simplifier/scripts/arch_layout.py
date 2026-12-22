"""SVG graph summarization, lane layout, and reuse quadrant builder."""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath

from arch_scan import GRAB_BAG_NAMES, SOURCE_EXTS, ScanResult, SourceFile

MAX_GRAPH_NODES = 9
# Nodes of the map that are no module of the project.
INVENTED = {"_other": "other/", "_core": "new core/"}


def shown(module: str) -> str:
    """A folder module reads ``name/``; a top-level file that is its own module reads as the file."""
    return (
        module if PurePosixPath(module).suffix.lower() in SOURCE_EXTS else f"{module}/"
    )


def degrees(edges: list[tuple[str, str]]) -> tuple[dict[str, int], dict[str, int]]:
    """Compute incoming and outgoing dependency degree per module."""
    in_deg: dict[str, int] = defaultdict(int)
    out_deg: dict[str, int] = defaultdict(int)
    for src, dst in edges:
        out_deg[src] += 1
        in_deg[dst] += 1
    return in_deg, out_deg


def instability_map(
    modules: tuple[str, ...] | set[str], edges: list[tuple[str, str]]
) -> tuple[dict[str, int], dict[str, int], dict[str, float]]:
    """Compute fan-in, fan-out, and Robert C. Martin Instability per module."""
    in_deg, out_deg = degrees(edges)
    inst = {
        m: out_deg[m] / (in_deg[m] + out_deg[m]) if (in_deg[m] + out_deg[m]) else 0.0
        for m in modules
    }
    return in_deg, out_deg, inst


def rank_cycle_back_edges(
    group: tuple[str, ...],
    edges: list[tuple[str, str]],
    weights: dict[tuple[str, str], int],
) -> list[tuple[int, int, str, str]]:
    """Rank cycle edges with upward back-edges (stable -> unstable) first."""
    members = set(group)
    _, _, inst = instability_map(members, edges)
    return sorted(
        (0 if inst[src] < inst[dst] else 1, count, src, dst)
        for (src, dst), count in weights.items()
        if src in members and dst in members
    )


def file_count(scan: ScanResult, module: str) -> int:
    return sum(1 for item in scan.files if item.module == module)


BULK_FILES = 50
BULK_SHARE = 0.5


def _parts(members: list[SourceFile], depth: int) -> dict[str, list[SourceFile]]:
    """Group files by the folder at this depth; files that sit above it share the empty key."""
    parts: dict[str, list[SourceFile]] = defaultdict(list)
    for item in members:
        names = item.rel_path.split("/")
        parts[names[depth] if len(names) > depth + 1 else ""].append(item)
    return parts


def _linked(parts: dict[str, list[SourceFile]]) -> bool:
    owner = {item.rel_path: name for name, items in parts.items() for item in items}
    return any(
        owner.get(target, name) != name
        for name, items in parts.items()
        for item in items
        for target in item.file_imports
    )


def bulk(scan: ScanResult, module: str) -> tuple[str, int] | None:
    """Find the folder that holds a dominant module's bulk; independent small parts give None."""
    total = len(scan.files)
    members = [item for item in scan.files if item.module == module]
    path = module
    while len(members) >= BULK_FILES and len(members) / total > BULK_SHARE:
        parts = _parts(members, path.count("/") + 1)
        if "" in parts or _linked(parts):
            return path, len(members)
        name, members = max(parts.items(), key=lambda part: len(part[1]))
        path = f"{path}/{name}"
    return None


def layout_current(
    scan: ScanResult,
    edges: list[tuple[str, str]],
    cycle_nodes: set[str],
    wrappers: set[str],
    flagged: set[str],
    git_edges: list[tuple[str, str, int]],
) -> dict[str, object]:
    priority = (
        flagged
        | wrappers
        | {s for s, _, _ in git_edges[:2]}
        | {d for _, d, _ in git_edges[:2]}
    )
    shown, shown_edges, hidden_n, hidden_f = _summarize_modules(
        scan, scan.modules, edges, priority
    )
    columns = _current_columns(shown, shown_edges, wrappers, flagged)
    nodes = _place_current_nodes(scan, columns, cycle_nodes, wrappers, flagged)
    if hidden_n:
        _append_grouped_node(
            columns, 3, 494, 46, nodes, f"+{hidden_n} modules", hidden_f
        )
    edge_dicts = _current_edges(shown_edges, cycle_nodes, git_edges, set(shown))
    lanes = [
        {"label": "Entry", "x": 10, "w": 135},
        {"label": "Wrappers", "x": 158, "w": 148},
        {"label": "Domains", "x": 319, "w": 150},
        {"label": "Shared / IO", "x": 482, "w": 148},
    ]
    return {
        "height": _graph_height(columns),
        "lanes": lanes,
        "nodes": nodes,
        "edges": edge_dicts,
    }


def layout_proposed(
    scan: ScanResult,
    edges: list[tuple[str, str]],
    cycle_nodes: set[str],
    wrappers: set[str],
    bags: set[str],
) -> dict[str, object]:
    kept_all = tuple(m for m in scan.modules if m not in wrappers and m not in bags)
    shown, base_edges, hidden_n, hidden_f = _summarize_modules(
        scan, kept_all, _past_wrappers(edges, wrappers), cycle_nodes
    )
    core = "_core" if "core" in scan.modules else "core"
    clean_edges = _clean_proposed_edges(list(shown), base_edges, cycle_nodes, core)
    cols = _proposed_columns(list(shown), clean_edges, core if cycle_nodes else "")
    nodes = _place_proposed_nodes(scan, cols, core)
    if hidden_n:
        _append_grouped_node(cols, 1, 248, 48, nodes, f"+{hidden_n} slices", hidden_f)
    lanes = [
        {"label": "Shell", "x": 16, "w": 175},
        {"label": "Feature Slices", "x": 212, "w": 200},
        {"label": "Pure Core & Storage", "x": 434, "w": 190},
    ]
    edge_dicts = [{"from": s, "to": d, "kind": "import"} for s, d in clean_edges]
    return {
        "height": _graph_height(cols),
        "lanes": lanes,
        "nodes": nodes,
        "edges": edge_dicts,
    }


def _past_wrappers(
    edges: list[tuple[str, str]], wrappers: set[str]
) -> list[tuple[str, str]]:
    """Callers of a removed wrapper import its target instead."""
    target = {src: dst for src, dst in edges if src in wrappers}
    result = set()
    for src, dst in edges:
        seen = {src}
        while dst in target and dst not in seen:
            seen.add(dst)
            dst = target[dst]
        if src not in wrappers and src != dst:
            result.add((src, dst))
    return sorted(result)


def build_reuse_items(
    scan: ScanResult,
    bags: set[str],
    wrappers: set[str],
    cycles: list[tuple[str, ...]],
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    if cycles:
        items.append(
            {"name": f"{cycles[0][0]} core", "x": 0.78, "y": 0.76, "quad": "dry"}
        )
    for bag in sorted(bags)[:1]:
        items.append({"name": f"{bag}/ helpers", "x": 0.25, "y": 0.74, "quad": "aha"})
    for wrap in sorted(wrappers)[:1]:
        items.append(
            {"name": f"{shown(wrap)} layer", "x": 0.26, "y": 0.28, "quad": "crp"}
        )
    if not items and scan.modules:
        items.append({"name": scan.modules[0], "x": 0.74, "y": 0.26, "quad": "rule3"})
    return items


def _summarize_modules(
    scan: ScanResult,
    modules: tuple[str, ...],
    edges: list[tuple[str, str]],
    priority: set[str],
) -> tuple[tuple[str, ...], list[tuple[str, str]], int, int]:
    if len(modules) <= MAX_GRAPH_NODES:
        return modules, edges, 0, 0
    in_deg, out_deg = degrees(edges)
    ranked = sorted(
        modules,
        key=lambda m: (
            0 if m in priority else 1,
            -(file_count(scan, m) + (in_deg[m] + out_deg[m]) * 5),
            m,
        ),
    )
    kept = tuple(sorted(ranked[: MAX_GRAPH_NODES - 1]))
    kept_set = set(kept)
    hidden = [m for m in modules if m not in kept_set]
    hidden_files = sum(file_count(scan, m) for m in hidden)
    remapped: set[tuple[str, str]] = set()
    for src, dst in edges:
        new_src = src if src in kept_set else "_other"
        new_dst = dst if dst in kept_set else "_other"
        if new_src != new_dst:
            remapped.add((new_src, new_dst))
    return kept, sorted(remapped), len(hidden), hidden_files


def _current_columns(
    modules: tuple[str, ...],
    edges: list[tuple[str, str]],
    wrappers: set[str],
    flagged: set[str],
) -> list[list[str]]:
    in_deg, out_deg = degrees(edges)
    columns: list[list[str]] = [[], [], [], []]
    for mod in modules:
        if mod in wrappers:
            columns[1].append(mod)
        elif mod in flagged or out_deg[mod] == 0:
            columns[3].append(mod)
        elif in_deg[mod] == 0:
            columns[0].append(mod)
        else:
            columns[2].append(mod)
    return columns


def _current_edges(
    edges: list[tuple[str, str]],
    cycle_nodes: set[str],
    git_edges: list[tuple[str, str, int]],
    shown_mods: set[str],
) -> list[dict[str, object]]:
    edge_set = set(edges)
    result: list[dict[str, object]] = []
    for src, dst in edges:
        is_cycle = (dst, src) in edge_set or (src in cycle_nodes and dst in cycle_nodes)
        result.append(
            {"from": src, "to": dst, "kind": "cycle" if is_cycle else "import"}
        )
    for left, right, pct in git_edges[:2]:
        if left in shown_mods and right in shown_mods:
            result.append(
                {"from": left, "to": right, "kind": "git", "label": f"{pct}% co-change"}
            )
    return result


def _append_grouped_node(
    columns: list[list[str]],
    col_idx: int,
    x: int,
    y0: int,
    nodes: list[dict[str, object]],
    role: str,
    hidden_files: int,
) -> None:
    row = len(columns[col_idx])
    columns[col_idx].append("_other")
    nodes.append(_make_node("_other", role, hidden_files, "clean", x, y0 + row * 68))


def _make_node(
    mod: str, role: str, files: int, status: str, x: int, y: int
) -> dict[str, object]:
    return {
        "id": mod,
        "name": INVENTED.get(mod) or shown(mod),
        "role": role,
        "files": files,
        "status": status,
        "x": x,
        "y": y,
    }


def _graph_height(columns: list[list[str]]) -> int:
    tallest = max((len(col) for col in columns), default=1)
    return max(310, 48 + tallest * 68 + 34)


def _place_current_nodes(
    scan: ScanResult,
    columns: list[list[str]],
    cycle_nodes: set[str],
    wrappers: set[str],
    flagged: set[str],
) -> list[dict[str, object]]:
    x_positions = [20, 170, 332, 494]
    nodes: list[dict[str, object]] = []
    for col_idx, mods in enumerate(columns):
        for row_idx, mod in enumerate(mods):
            status = _node_status(mod, cycle_nodes, wrappers, flagged)
            role = _node_role(mod, status, col_idx)
            nodes.append(
                _make_node(
                    mod,
                    role,
                    file_count(scan, mod),
                    status,
                    x_positions[col_idx],
                    46 + row_idx * 68,
                )
            )
    return nodes


def _node_status(
    mod: str, cycle_nodes: set[str], wrappers: set[str], flagged: set[str]
) -> str:
    if mod in cycle_nodes or mod in flagged:
        return "issue"
    if mod in wrappers:
        return "wrapper"
    return "clean"


def _node_role(mod: str, status: str, col_idx: int) -> str:
    if status == "wrapper":
        return "Wrapper"
    if mod.lower() in GRAB_BAG_NAMES:
        return "Grab-bag"
    return ("Entry", "Layer", "Domain", "Core / IO")[col_idx]


def _clean_proposed_edges(
    kept: list[str], edges: list[tuple[str, str]], cycle_nodes: set[str], core: str
) -> list[tuple[str, str]]:
    kept_set = set(kept)
    clean = [
        (s, d)
        for s, d in edges
        if s in kept_set
        and d in kept_set
        and not (s in cycle_nodes and d in cycle_nodes)
    ]
    for mod in sorted(cycle_nodes):
        if mod in kept_set:
            clean.append((mod, core))
    return sorted(set(clean))


def _proposed_columns(
    kept: list[str], clean_edges: list[tuple[str, str]], core: str
) -> list[list[str]]:
    in_deg, out_deg = degrees(clean_edges)
    cols: list[list[str]] = [[], [], []]
    for mod in kept:
        if in_deg[mod] == 0 and out_deg[mod] > 0:
            cols[0].append(mod)
        elif out_deg[mod] == 0:
            cols[2].append(mod)
        else:
            cols[1].append(mod)
    if core:
        cols[2].append(core)
    return cols


def _place_proposed_nodes(
    scan: ScanResult, cols: list[list[str]], core: str
) -> list[dict[str, object]]:
    x_positions = [40, 248, 465]
    roles = ("Shell", "Feature Slice", "Pure Core / IO")
    nodes: list[dict[str, object]] = []
    for col_idx, mods in enumerate(cols):
        for row_idx, mod in enumerate(mods):
            files = 2 if mod == core else file_count(scan, mod)
            nodes.append(
                _make_node(
                    mod,
                    roles[col_idx],
                    files,
                    "clean",
                    x_positions[col_idx],
                    48 + row_idx * 68,
                )
            )
    return nodes
