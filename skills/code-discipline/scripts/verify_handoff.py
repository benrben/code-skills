"""Maintainers of code-skills: verify a release claim with fresh, revision-bound evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from quality_config import CONFIG_NAME, STATE_NAME, THRESHOLDS_NAME
from quality_evidence import fingerprint, revision

SKILLS = Path(__file__).resolve().parents[2]
Record = dict[str, Any]


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def snapshot(root: Path) -> dict[str, str]:
    head = revision(root)
    require(bool(head), "A Git revision is required")
    policy = [root / CONFIG_NAME, root / THRESHOLDS_NAME]
    return {"revision": head, "inputs_sha256": fingerprint(root, policy, set())}


def unique(pairs: list[tuple[str, Any]]) -> Record:
    result: Record = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate key {key}")
        result[key] = value
    return result


def read_object(path: Path) -> Record:
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def contract_for(path: Path, stamp: dict[str, str]) -> Record:
    data = read_object(path)
    allowed = {*stamp, "goal", "cases", "max_cycles"}
    if "review_author" in data:
        allowed.add("review_author")
        identity(data["review_author"])
    require(set(data) == allowed, "Invalid contract fields")
    for key, value in stamp.items():
        require(data[key] == value, f"Stale contract {key}")
    require(
        isinstance(data["goal"], str) and bool(data["goal"].strip()), "Missing goal"
    )
    cases = data["cases"]
    require(isinstance(cases, list) and bool(cases), "Missing acceptance cases")
    require(all(isinstance(x, str) and x.strip() for x in cases), "Invalid case")
    require(len(cases) == len(set(cases)), "Duplicate case")
    limit = data["max_cycles"]
    require(type(limit) is int and limit >= 0, "Invalid cycle limit")
    return data


def invoke(skills: Path, skill: str, script: str, *args: object) -> str:
    path = skills / skill / "scripts" / (script + ".py")
    command = [sys.executable, "-B", str(path), *map(str, args)]
    run = subprocess.run(command, capture_output=True, text=True, timeout=1800)
    if run.returncode:
        raise ValueError(
            f"{skill} failed ({run.returncode}): {(run.stdout or run.stderr)[:1200]}"
        )
    return run.stdout


def quality(skills: Path, root: Path, out: Path, digest: str) -> Record:
    log = invoke(
        skills,
        "code-discipline",
        "quality_loop",
        "--root",
        root,
        "--artifact-dir",
        out,
        "--no-install",
    )
    require("QUALITY_LOOP=PASS" in log.splitlines(), "No full certification")
    report = read_object(out / STATE_NAME)
    require(
        report["root"] == str(root) and report["inputs_sha256"] == digest,
        "Quality inputs differ",
    )
    require(
        report["mode"] == "full" and report["status"] == "pass",
        "Incomplete certification",
    )
    gates = {g["key"]: g for g in report["gates"]}
    require(gates["tests"]["status"] == "pass", "Tests must run")
    count = gates["tests"]["measurements"]["executed"]
    require(type(count) is int and count > 0, "Missing test count")
    return {
        "verified_count": count,
        "disabled": sorted(k for k, g in gates.items() if g["status"] == "off"),
    }


def architecture(skills: Path, root: Path, out: Path, limit: int) -> Record:
    report = out / "architecture.json"
    invoke(
        skills,
        "architecture-simplifier",
        "arch_analyze",
        "--root",
        root,
        "--src",
        ".",
        "--json",
        report,
    )
    graph = read_object(report)
    require(graph["status"] == "OK", "Architecture scan incomplete")
    cycles = graph["metrics"]["cycles"]["now"]
    require(type(cycles) is int and 0 <= cycles <= limit, "Cycle limit exceeded")
    return {"cycles": cycles, "architecture_sha256": graph["sourceSha256"]}


def check_claim(answer: Record, spec: Record, observed: Record) -> None:
    fields = {
        "goal",
        "revision",
        "inputs_sha256",
        "ready",
        "cases",
        "verified_count",
        "cycles",
        "disabled",
    }
    require(set(answer) == fields, "Unexpected or missing release fields")
    for key in ("goal", "revision", "inputs_sha256"):
        require(answer[key] == spec[key], f"Claim mismatch: {key}")
    require(answer["ready"] is True, "Release is not ready")
    results = answer["cases"]
    require(
        isinstance(results, dict) and set(results) == set(spec["cases"]),
        "Acceptance cases differ",
    )
    require(all(v is True for v in results.values()), "Acceptance incomplete")
    for key in ("cycles", "verified_count", "disabled"):
        require(
            type(answer[key]) is type(observed[key]) and answer[key] == observed[key],
            f"Claim mismatch: {key}",
        )


def evidence_hashes(files: list[Path]) -> list[str]:
    for index, path in enumerate(files):
        require(
            not any(path.samefile(other) for other in files[:index]),
            "Evidence files alias one another",
        )
    return [hashlib.sha256(path.read_bytes()).hexdigest() for path in files]


def identity(name: Any) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("A named review participant is required")
    return name.strip().casefold()


def review_packet(spec: Record) -> Record:
    """Expose the acceptance criteria without the author's rationale or verdict."""
    require("review_author" in spec, "Set review_author in the frozen contract")
    body = {key: value for key, value in spec.items() if key != "review_author"}
    encoded = json.dumps(spec, sort_keys=True, ensure_ascii=True).encode()
    return {**body, "contract_sha256": hashlib.sha256(encoded).hexdigest()}


def check_observation(entry: Record) -> None:
    require(
        set(entry) == {"state", "observation", "counterexample", "status"},
        "Incomplete review record",
    )
    require(entry["status"] == "pass", "Reviewer did not confirm this case")
    state = entry["state"]
    require(
        state in ("fact", "inference", "assumption", "unknown"),
        "Unknown evidence class",
    )
    require(state == "fact", f"Unresolved evidence: {state}")
    for key in ("observation", "counterexample"):
        require(
            isinstance(entry[key], str) and bool(entry[key].strip()), f"Missing {key}"
        )


def check_review(spec: Record, review: Record, evidence: Path) -> None:
    require(
        set(review)
        == {
            "status",
            "contract_sha256",
            "reviewer",
            "evidence_sha256",
            "open_findings",
            "cases",
        },
        "Unexpected or missing review fields",
    )
    require(review["status"] == "pass", "Review failed")
    packet = review_packet(spec)
    require(review["contract_sha256"] == packet["contract_sha256"], "Review is stale")
    require(
        identity(review["reviewer"]) != identity(spec["review_author"]), "Self-review"
    )
    require(review["open_findings"] == [], "Unresolved review findings")
    cases = review["cases"]
    require(
        isinstance(cases, dict) and set(cases) == set(spec["cases"]),
        "Review coverage differs",
    )
    for entry in cases.values():
        require(isinstance(entry, dict), "Invalid observation")
        check_observation(entry)
    content = evidence.read_bytes()
    require(
        bool(content.decode("utf-8", errors="replace").strip())
        and hashlib.sha256(content).hexdigest() == review["evidence_sha256"],
        "Missing or changed review evidence",
    )


def verify_review(spec: Record, review: Path | None, proof: Path | None) -> None:
    if review is None and proof is None and "review_author" not in spec:
        return
    if review is None or proof is None:
        raise ValueError("Independent review and proof are required")
    check_review(spec, read_object(review), proof)


def verify(
    root: Path,
    skills: Path,
    contract: Path,
    facts: Path,
    answer: Path,
    review: Path | None = None,
    proof: Path | None = None,
) -> Record:
    inputs = {"contract": contract, "facts": facts, "answer": answer}
    if review is not None:
        inputs["review"] = review
    if proof is not None:
        inputs["proof"] = proof
    files = list(inputs.values())
    signatures = evidence_hashes(files)
    stamp = snapshot(root)
    spec = contract_for(contract, stamp)
    verify_review(spec, review, proof)
    require((root / ".brain").is_dir(), "Missing project memory")
    memory = invoke(skills, "project-brain", "brain_check", "--root", root)
    require(
        "BRAIN_WARNINGS=0" in memory.splitlines(),
        "Review memory warnings before handoff",
    )
    invoke(
        skills, "agent-response", "verify_delivery", answer, "--facts", facts, "--exact"
    )
    with tempfile.TemporaryDirectory() as scratch:
        out = Path(scratch)
        measured = architecture(skills, root, out, spec["max_cycles"])
        measured.update(quality(skills, root, out, stamp["inputs_sha256"]))
    check_claim(read_object(answer), spec, measured)
    require(
        evidence_hashes(files) == signatures, "Evidence changed during verification"
    )
    require(snapshot(root) == stamp, "Source changed during verification")
    return {
        **stamp,
        **measured,
        "goal": spec["goal"],
        "cases": spec["cases"],
        "evidence_sha256": dict(zip(inputs, signatures)),
        "status": "pass",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--skills-dir", type=Path, default=SKILLS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--snapshot", action="store_true")
    mode.add_argument("--review-packet", action="store_true")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--proof", type=Path)
    for name in ("contract", "facts", "answer"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        if args.snapshot:
            result: Record = snapshot(root)
        elif args.review_packet:
            require(bool(args.contract), "Supply --contract")
            result = review_packet(contract_for(args.contract, snapshot(root)))
        else:
            require(
                all((args.contract, args.facts, args.answer)),
                "Supply --contract, --facts and --answer",
            )
            result = verify(
                root,
                args.skills_dir.resolve(),
                args.contract,
                args.facts,
                args.answer,
                args.review,
                args.proof,
            )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        subprocess.SubprocessError,
    ) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
