"""Ablate one guidance block or substitute the shorter same-purpose entry point."""

import argparse
import importlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
trials = importlib.import_module("field_trials")
BLOCKS = [
    ("## Choose the workflow", "## The eleven gates"),
    ("## 6. Writing rules per folder", "## 7. Verification"),
    ("## Honest limits", None),
    ("## Keep the explanation accurate", "## Produce and verify the answer"),
]
SAMPLES = [0, 5, 13, 16, 22, 29, 36, 39]


def ablate(text, start, end):
    first = text.index(start)
    last = text.index(end, first) if end is not None else len(text)
    return text[:first] + text[last:]


def build(dest, full, short):
    original = json.loads((dest / "key.json").read_text())
    records = {}
    for idx, task in enumerate(SAMPLES):
        group = task // 10
        sample = next(
            k
            for k, row in original.items()
            if row["task"] == task and row["arm"] == "C"
        )
        for branch in range(3):
            arm = "FDS"[(branch + idx) % 3]
            number = str(150 + 3 * idx + branch)
            folder = dest / number
            root = folder / "repo"
            folder.mkdir()
            (folder / "tmp").mkdir()
            trials.initialize(root)
            _, expected = trials.MAKERS[group](root, task % 10)
            trials.commit(root)
            for file in ("brief", "prompt"):
                shutil.copyfile(dest / sample / file, folder / file)
            source = short if arm == "S" else full
            shutil.copytree(
                source / "skills" / trials.PROFILES[group],
                folder / "guide",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            guide = folder / "guide/SKILL.md"
            if arm == "D":
                trials.put(guide, ablate(guide.read_text(), *BLOCKS[group]))
            before = trials.inventory(root)
            assert before == original[sample]["before"]
            records[number] = {
                "arm": arm,
                "task": task,
                "group": group,
                "expected": expected,
                "head": trials.git(root, "rev-parse", "HEAD"),
                "before": before,
            }
    trials.put(dest / "ablation.json", json.dumps(records, indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dest", type=Path)
    parser.add_argument("--full", type=Path, required=True)
    parser.add_argument("--short", type=Path, required=True)
    args = parser.parse_args()
    build(args.dest, args.full, args.short)
