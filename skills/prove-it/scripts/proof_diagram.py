"""The feature diagram in proof.json: boxes for the parts, arrows between them.

The workspace draws it and marks each box from what it sees: changed files,
files a failing test names, the last run of the tests that cover the box, and
trace events that name the box.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

NODE_ID = re.compile(r"^[A-Za-z0-9][\w.-]{0,39}$")
MAX_NODES = 40
KINDS = (
    "screen",
    "api",
    "function",
    "database",
    "service",
    "queue",
    "file",
    "external",
)


def words(value: Any, allowed: Optional[list[str]] = None) -> bool:
    """A list of strings, each one of `allowed` when that is given."""
    listed = isinstance(value, list) and all(isinstance(v, str) for v in value)
    return listed and (allowed is None or all(item in allowed for item in value))


def test_groups(value: Any) -> Any:
    """A box may name a whole test, or one case in it as "test::case"."""
    if not isinstance(value, list):
        return value
    return [item.split("::")[0] if isinstance(item, str) else item for item in value]


def node_problems(index: int, node: Any, tests: list[str]) -> list[str]:
    where = f"diagram.nodes[{index}]"
    if not isinstance(node, dict):
        return [f"{where} must be an object"]
    checks = [
        (
            bool(NODE_ID.match(str(node.get("id", "")))),
            "id",
            "be a short name of letters, digits, . _ -",
        ),
        (isinstance(node.get("label", ""), str), "label", "be text"),
        (isinstance(node.get("layer", ""), str), "layer", "be text"),
        (node.get("kind", "screen") in KINDS, "kind", "be one of " + ", ".join(KINDS)),
        (words(node.get("files", [])), "files", "be a list of project paths"),
        (
            words(test_groups(node.get("tests", [])), tests),
            "tests",
            f"list names from tests: {', '.join(tests)}",
        ),
    ]
    return [f"{where}.{key} must {rule}" for ok, key, rule in checks if not ok]


def edge_problems(edges: Any, ids: set[str]) -> list[str]:
    if not isinstance(edges, list):
        return ["diagram.edges must be a list"]
    found = []
    for index, edge in enumerate(edges):
        ends = (edge.get("from"), edge.get("to")) if isinstance(edge, dict) else ()
        if len(ends) != 2 or not all(
            isinstance(end, str) and end in ids for end in ends
        ):
            found.append(f"diagram.edges[{index}] needs from and to that name nodes")
    return found


def id_problems(nodes: list[Any]) -> tuple[list[str], set[str]]:
    ids = [str(node.get("id")) for node in nodes if isinstance(node, dict)]
    repeated = sorted({name for name in ids if ids.count(name) > 1})
    found = (
        [f"diagram node ids must be unique: {', '.join(repeated)}"] if repeated else []
    )
    return found, set(ids)


def problems(diagram: Any, tests: list[str]) -> list[str]:
    """What is wrong with the diagram's shape. No diagram is fine."""
    if diagram is None:
        return []
    nodes = diagram.get("nodes") if isinstance(diagram, dict) else None
    if not isinstance(nodes, list) or not 0 < len(nodes) <= MAX_NODES:
        return [f"diagram.nodes must list 1 to {MAX_NODES} boxes"]
    found = [
        text for i, node in enumerate(nodes) for text in node_problems(i, node, tests)
    ]
    repeated, ids = id_problems(nodes)
    return found + repeated + edge_problems(diagram.get("edges", []), ids)


def missing_files(root: Path, diagram: Any) -> list[str]:
    """Files a box names that are not in the project, usually a typo."""
    if not isinstance(diagram, dict):
        return []
    base = root.resolve()
    found = []
    for node in diagram.get("nodes", []):
        for name in node.get("files", []):
            path = (base / name).resolve()
            if base not in path.parents or not path.is_file():
                found.append(f"diagram box {node['id']} names a missing file: {name}")
    return found
