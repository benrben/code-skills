"""Reproducible property sweeps for scope, decisions, claim types and cut bindings."""

import importlib
import itertools
import json
import sys
import tempfile
from pathlib import Path

checkout = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
for path in checkout.glob("skills/*/scripts"):
    sys.path.insert(0, str(path))
brain = importlib.import_module("brain_check")
graph = importlib.import_module("arch_graph")
scan = importlib.import_module("arch_scan")
handoff = importlib.import_module("verify_handoff")


def rejects(func, *args):
    try:
        func(*args)
    except ValueError:
        return True
    return False


def permutations():
    names = [f"part{x}.py" for x in range(6)]
    valid = blocked = 0
    for order in itertools.permutations(names):
        rows = "\n".join(f"Applies to: {p}" for p in order)
        blocked += rejects(brain.scope_patterns, rows)
        valid += set(brain.scope_patterns("Applies to: " + ", ".join(order))) == set(
            names
        )
    assert valid == blocked == 720
    return {"valid_scopes": valid, "duplicate_scopes_rejected": blocked}


def links():
    names = {f"{n:04d}": [f"{n:04d}-a.md"] for n in range(6)}
    subsets = [set(s) for i in range(7) for s in itertools.combinations(names, i)]
    matched = refused = 0
    for forward, back in itertools.product(subsets, repeat=2):
        ids = ", ".join(sorted(back)) or "none"
        linked = {names[f][0] for f in forward}
        err = brain.reverse_error("Supersedes: " + ids, names, linked)
        assert bool(err) == (forward != back)
        matched += not err
        refused += bool(err)
    return {"consistent_links": matched, "contradictions_rejected": refused}


def cuts(root):
    source = root / "cache"
    source.mkdir()
    (root / "store").mkdir()
    (root / "store/b.py").write_text("from cache import a\n")
    ids = set()

    def analyze():
        data = graph.build_report_data(root, scan.scan_repository(root), use_git=False)
        assert data["status"] == "OK" and data["metrics"]["cycles"]["now"] == 1
        return data["cuts"][0]["id"]

    for version in range(256):
        (source / "a.py").write_text(f"from store import b\nvalue = {version}\n")
        current = analyze()
        assert current == analyze() and current not in ids
        ids.add(current)
    return {"unique_and_repeatable_recommendations": len(ids)}


def claims():
    spec = {
        "goal": "Preserve zero",
        "revision": "x",
        "inputs_sha256": "y",
        "cases": ["zero"],
    }
    observed = {"verified_count": 1, "cycles": 0, "disabled": []}
    options = {
        "ready": [True, False, 1, None],
        "verified_count": [1, True, 1.0, "1"],
        "cycles": [0, False, 0.0, "0"],
        "cases": [{"zero": True}, {"zero": 1}, {}, {"zero": True, "other": True}],
        "disabled": [[], None, ["tests"]],
        "revision": ["x", "stale"],
    }
    valid = refused = 0
    for values in itertools.product(*options.values()):
        record = {**spec, **dict(zip(options, values))}
        invalid = rejects(handoff.check_claim, record, spec, observed)
        expected = all(
            value is choices[0] for value, choices in zip(values, options.values())
        )
        assert invalid != expected
        valid += not invalid
        refused += invalid
    return {"valid_claims": valid, "invalid_claims_rejected": refused}


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Enable assertions for the property checks")
    with tempfile.TemporaryDirectory() as directory:
        results = {**permutations(), **links(), **cuts(Path(directory)), **claims()}
    print(json.dumps(results, indent=2))
