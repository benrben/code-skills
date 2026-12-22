"""The developer's review of a proof: comments, viewed files and the decision.

Kept in .proof/<feature>/review.json and verdict.json, next to the proof.
A comment points at the whole change, a code line, a diagram box, a test,
a scenario or a screenshot.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import proof_store

Json = dict[str, Any]
TARGET = re.compile(r"^(change|line|node|test|scenario|shot)(:[^\n]{1,300})?$")
MAX_TEXT = 5000
DECISIONS = ("approved", "changes_requested")


def path(root: Path, feature: str) -> Path:
    return proof_store.folder(root, feature) / "review.json"


def load(root: Path, feature: str) -> Json:
    data = proof_store.read_json(path(root, feature), {})
    data = data if isinstance(data, dict) else {}
    return {"comments": data.get("comments", []), "viewed": data.get("viewed", {})}


def save(root: Path, feature: str, data: Json) -> None:
    text = json.dumps(data, indent=2) + "\n"
    path(root, feature).write_text(text, encoding="utf-8")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def add_comment(root: Path, feature: str, target: str, text: str) -> Json:
    if not TARGET.match(target):
        raise ValueError("a comment needs a target such as line:app.py:12")
    text = text.strip()
    if not text or len(text) > MAX_TEXT:
        raise ValueError(f"a comment needs 1 to {MAX_TEXT} characters")
    with proof_store.SAVING:
        data = load(root, feature)
        number = max((item.get("id", 0) for item in data["comments"]), default=0) + 1
        comment = {"id": number, "target": target, "text": text, "at": now()}
        data["comments"].append({**comment, "resolved": False})
        save(root, feature, data)
    return data


def resolve(root: Path, feature: str, number: int, resolved: bool) -> Json:
    with proof_store.SAVING:
        data = load(root, feature)
        found = [item for item in data["comments"] if item.get("id") == number]
        if not found:
            raise ValueError(f"no comment number {number}")
        found[0]["resolved"] = resolved
        save(root, feature, data)
    return data


def mark_viewed(root: Path, feature: str, name: str, digest: str) -> Json:
    """Mark a file viewed at this version of its change; an empty digest unmarks."""
    with proof_store.SAVING:
        data = load(root, feature)
        if digest:
            data["viewed"][name] = digest
        else:
            data["viewed"].pop(name, None)
        save(root, feature, data)
    return data


def decide(root: Path, feature: str, status: str, note: str) -> Json:
    if status not in DECISIONS:
        raise ValueError(f"the decision must be one of {', '.join(DECISIONS)}")
    verdict = {"status": status, "note": note.strip()[:MAX_TEXT], "at": now()}
    path = proof_store.folder(root, feature) / "verdict.json"
    path.write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
    return verdict
