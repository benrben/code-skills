#!/usr/bin/env python3
"""Check the project brain in ``.brain/`` and every ``@brain:`` pointer.

Errors fail the check (exit 1). Warnings ask for consolidation and do not
fail. The last two lines are ``BRAIN_ITEMS=<errors>`` and
``BRAIN_WARNINGS=<warnings>``. The script needs only the standard library,
so a project can copy it into its own CI.
"""

from __future__ import annotations

import argparse
import hashlib
from fnmatch import fnmatchcase
import re
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

DESCRIPTION = "Check the project brain and every @brain: pointer."
BRAIN = ".brain"
FOLDERS = ("product", "decisions", "experience")
INDEX = "INDEX.md"
STATUSES = ("Active", "Superseded", "Deprecated")
ADR_SECTION = "## Rejected Alternatives"
EXPERIENCE_LABELS = ("**Trigger:**", "**What Broke:**", "**Rule:**")
EXPERIENCE_MAX_LINES = 15
CONSOLIDATE_AT = 30
PROSE_SUFFIXES = (".md", ".markdown", ".rst", ".txt")
SKIPPED_DIRECTORIES = {".git", BRAIN, "node_modules", ".venv", "__pycache__"}

POINTER = re.compile(r"^\s*(?:#|//|/\*|\*|--|;|%|<!--)\s*@brain:\s*(\S+)")
STATUS = re.compile(r"^Status:\s*(\S+)", re.MULTILINE)
SUPERSEDED_BY = re.compile(
    r"^Superseded by:[ \t]*(?:\[[^\]]*\]\()?([^)\s]+)", re.MULTILINE
)
SUPERSEDES = re.compile(r"^Supersedes:[ \t]*(.*)$", re.MULTILINE)
APPLIES_TO = re.compile(r"^Applies to:[ \t]*(.*)$", re.MULTILINE)
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
INDEX_LINK = re.compile(r"\]\(([^)#\s]+)")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    message: str
    warning: bool = False

    def __str__(self) -> str:
        kind = "warning" if self.warning else "error"
        return f"{self.path}:{self.line}: {kind}: {self.message}"


def visible_text(text: str) -> str:
    """Keep physical lines while hiding Markdown examples and comments."""
    lines = []
    fence = ""
    for line in text.splitlines():
        marker = FENCE.match(line)
        if marker:
            if not fence:
                fence = marker.group(1)
            elif marker.group(1).startswith(fence) and not marker.group(2).strip():
                fence = ""
        lines.append("" if marker or fence else line)
    return re.sub(
        r"<!--.*?-->",
        lambda m: "\n" * m.group().count("\n"),
        "\n".join(lines),
        flags=re.DOTALL,
    )


def metadata(text: str) -> str:
    """The document header ends at its first section heading."""
    return re.split(r"^#{2,6}[ \t]", visible_text(text), maxsplit=1, flags=re.M)[0]


def heading_anchors(text: str) -> set[str]:
    """The anchors GitHub gives the headings of a Markdown text."""
    anchors: set[str] = set()
    seen: dict[str, int] = {}
    for line in visible_text(text).splitlines():
        match = HEADING.match(line)
        if match is None:
            continue
        slug = re.sub(r"[^\w\- ]", "", match.group(1).lower()).replace(" ", "-")
        count = seen.get(slug, 0)
        candidate = slug
        while candidate in anchors:
            count += 1
            candidate = f"{slug}-{count}"
        seen[slug] = count
        anchors.add(candidate)
    return anchors


def status_of(text: str) -> str | None:
    statuses = STATUS.findall(visible_text(text))
    return statuses[0].rstrip(".") if len(statuses) == 1 else None


def is_inside(base: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    return True


def target_problem(brain: Path, target: str) -> str | None:
    """Why a pointer target is unusable, or None when it is an Active file."""
    relative, _, anchor = target.rstrip(".,;:)").partition("#")
    if relative.split("/", 1)[0] not in FOLDERS:
        return f"is outside {', '.join(f + '/' for f in FOLDERS)}"
    path = brain / relative
    if ".." in Path(relative).parts or not is_inside(brain, path) or not path.is_file():
        return "does not exist"
    text = path.read_text(encoding="utf-8", errors="replace")
    status = status_of(text)
    if status != "Active":
        return f"is {status or 'missing a Status line'}, not Active"
    if anchor and anchor not in heading_anchors(text):
        return f"names no heading #{anchor}"
    return None


def pointer_findings(brain: Path, relative: str, text: str) -> list[Finding]:
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        match = POINTER.match(line)
        if match is None:
            continue
        problem = target_problem(brain, match.group(1))
        if problem:
            message = f"@brain: {match.group(1)} {problem}"
            findings.append(Finding(relative, number, message))
    return findings


def tracked_files(root: Path) -> list[str]:
    """Files git tracks or would track; every file when git is unavailable."""
    command = ["git", "ls-files", "-co", "--exclude-standard", "-z"]
    try:
        listed = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            errors="surrogateescape",
            check=True,
        ).stdout.split("\0")
    except (OSError, subprocess.CalledProcessError):
        listed = [p.relative_to(root).as_posix() for p in root.rglob("*")]
    return sorted(
        name
        for name in listed
        if not SKIPPED_DIRECTORIES.intersection(name.split("/"))
        and not name.lower().endswith(PROSE_SUFFIXES)
        and (root / name).is_file()
    )


def code_text(path: Path) -> str | None:
    data = path.read_bytes()
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def all_pointer_findings(root: Path) -> list[Finding]:
    findings = []
    for relative in tracked_files(root):
        text = code_text(root / relative)
        if text is not None:
            findings.extend(pointer_findings(root / BRAIN, relative, text))
    return findings


def index_findings(folder: Path, label: str, docs: list[Path]) -> list[Finding]:
    index = folder / INDEX
    if not index.is_file():
        return [Finding(f"{label}/{INDEX}", 0, "is missing")]
    index_text = visible_text(index.read_text(encoding="utf-8"))
    links = set(INDEX_LINK.findall(index_text))
    findings = [
        Finding(f"{label}/{doc.name}", 1, f"is not listed in {INDEX}")
        for doc in docs
        if doc.name not in links
    ]
    findings.extend(
        Finding(f"{label}/{INDEX}", 1, f"lists {link}, which does not exist")
        for link in sorted(links)
        if not (folder / link).is_file()
    )
    return findings


def lifecycle_findings(path: Path, label: str, text: str) -> list[Finding]:
    status = status_of(text)
    if status not in STATUSES:
        found = f"has status {status}" if status else "has no Status line"
        return [Finding(label, 1, f"{found}; use {', '.join(STATUSES)}")]
    if status != "Superseded":
        return []
    return successor_findings(path, label, text)


def successor_path(folder: Path, targets: list[str]) -> Path | None:
    if not targets:
        return None
    target = (folder / targets[0]).resolve()
    if target.parent == folder and target.suffix == ".md" and target.is_file():
        return target
    return None


def successor_findings(path: Path, label: str, text: str) -> list[Finding]:
    folder = path.parent.resolve()
    seen = {path.resolve()}
    while True:
        targets = SUPERSEDED_BY.findall(visible_text(text))
        if len(targets) > 1:
            return [
                Finding(label, 1, "multiple Superseded by entries in replacement chain")
            ]
        target = successor_path(folder, targets)
        if target is None:
            break
        if target in seen:
            return [Finding(label, 1, f"has a supersession cycle at {target.name}")]
        seen.add(target)
        text = target.read_text(encoding="utf-8", errors="replace")
        status = status_of(text)
        if status == "Active":
            return []
        if status != "Superseded":
            return [Finding(label, 1, f"successor {target.name} is not Active")]
    return [Finding(label, 1, "is Superseded without a Superseded by: file")]


def decision_findings(text: str, label: str) -> list[Finding]:
    section = 0
    for number, line in enumerate(visible_text(text).splitlines(), 1):
        if line.strip() == ADR_SECTION:
            section = number
        elif section and re.match(r"^#{1,2}\s", line):
            break
        elif section and re.search(r"\w", line):
            return []
    if section:
        return [Finding(label, section, f"has an empty {ADR_SECTION} section")]
    return [Finding(label, 1, f"has no {ADR_SECTION} section")]


def source_findings(root: Path, text: str, label: str) -> list[Finding]:
    if status_of(text) != "Active":
        return []
    header = metadata(text)
    sources = re.findall(r"^Source:[ \t]*(.*)$", header, re.M)
    source = sources[0].strip() if len(sources) == 1 else ""
    if (
        not source
        or source.startswith("<")
        or source.lower() in {"tbd", "todo", "unknown", "none"}
    ):
        return [Finding(label, 1, "Active product requires one named Source")]
    pins = re.findall(r"^Source SHA256:[ \t]*(.*)$", header, re.M)
    if len(pins) > 1:
        return [
            Finding(
                label,
                1,
                "multiple Source SHA256 lines, provide a single verified digest",
            )
        ]
    if pins:
        return verify_source(root, source, pins[0].strip(), label)
    return []


def verify_source(root: Path, source: str, digest: str, label: str) -> list[Finding]:
    path = (root / source).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return [Finding(label, 1, "pinned source unavailable, verify the source", True)]
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        return [Finding(label, 1, "source changed, recheck affected rules", True)]
    return []


def relevant(root: Path, relative: str) -> list[str]:
    """Combine explicit pointers with active path rules without loading them into the prompt."""
    path = (root / relative).resolve()
    relative = path.relative_to(root.resolve()).as_posix()
    is_code = path.is_file() and not relative.lower().endswith(PROSE_SUFFIXES)
    code = code_text(path) if is_code else ""
    matches = {m[1] for line in (code or "").splitlines() if (m := POINTER.match(line))}
    brain = root / BRAIN
    for folder in FOLDERS:
        for doc in (brain / folder).glob("*.md"):
            if doc.name != INDEX and applies(doc, relative):
                matches.add(doc.relative_to(brain).as_posix())
    return sorted(matches)


def scope_patterns(text: str) -> list[str]:
    entries = APPLIES_TO.findall(metadata(text))
    if not entries:
        return []
    parts = [part.strip() for part in entries[0].split(",")]
    if len(entries) != 1 or not all(parts):
        raise ValueError("use one nonempty Applies to line with comma-separated paths")
    return parts


def applies(doc: Path, relative: str) -> bool:
    text = doc.read_text(encoding="utf-8")
    if status_of(text) != "Active":
        return False
    try:
        patterns = scope_patterns(text)
    except ValueError as exc:
        raise ValueError(f"{doc.name}: {exc}") from exc
    return any(
        fnmatchcase(relative, p + "*" if p.endswith("/") else p) for p in patterns if p
    )


def review_findings(text: str, label: str) -> list[Finding]:
    """A review date prompts a source check. It never invalidates a contract."""
    match = re.search(r"^Review by:[ \t]*(.*)$", visible_text(text), re.MULTILINE)
    if not match or status_of(text) != "Active":
        return []
    line = text.count("\n", 0, match.start()) + 1
    try:
        deadline = date.fromisoformat(match.group(1).strip())
    except ValueError:
        return [Finding(label, line, "use Review by: YYYY-MM-DD", True)]
    if deadline < date.today():
        return [Finding(label, line, f"review due {deadline}, verify the source", True)]
    return []


def experience_findings(root: Path, text: str, label: str) -> list[Finding]:
    lines = text.rstrip().splitlines()
    visible = visible_text(text).splitlines()
    findings = [
        Finding(label, 1, f"has no {name} line")
        for name in EXPERIENCE_LABELS
        if not any(
            line.startswith(name) and line[len(name) :].strip() for line in visible
        )
    ]
    if len(lines) > EXPERIENCE_MAX_LINES:
        message = f"has {len(lines)} lines; the limit is {EXPERIENCE_MAX_LINES}"
        findings.append(Finding(label, EXPERIENCE_MAX_LINES + 1, message))
    if status_of(text) == "Deprecated":
        findings.append(Finding(label, 1, "is Deprecated; delete it", True))
    findings.extend(stale_scope_findings(root, text, label))
    return findings


def stale_scope_findings(root: Path, text: str, label: str) -> list[Finding]:
    try:
        paths = scope_patterns(text)
    except ValueError as exc:
        return [Finding(label, 1, str(exc))]
    return [
        Finding(label, 1, f"applies to {p}, which no longer exists", True)
        for p in paths
        if p and "*" not in p and not (root / p).exists()
    ]


def document_findings(root: Path, folder: str, path: Path) -> list[Finding]:
    label = f"{BRAIN}/{folder}/{path.name}"
    text = path.read_text(encoding="utf-8", errors="replace")
    findings = lifecycle_findings(path, label, text)
    if folder != "experience":
        try:
            scope_patterns(text)
        except ValueError as exc:
            findings.append(Finding(label, 1, str(exc)))
    if folder == "product":
        findings.extend(review_findings(text, label))
        findings.extend(source_findings(root, text, label))
    if folder == "decisions":
        findings.extend(decision_findings(text, label))
    if folder == "experience":
        findings.extend(experience_findings(root, text, label))
    return findings


def decision_links(docs: list[Path]) -> list[Finding]:
    """Compare the complete forward and reverse ADR relations, including orphans."""
    records = {p.name: visible_text(p.read_text(encoding="utf-8")) for p in docs}
    by_id: dict[str, list[str]] = {}
    incoming: dict[str, set[str]] = {}
    findings: list[Finding] = []
    for name, text in records.items():
        by_id.setdefault(name.split("-")[0].split(".")[0], []).append(name)
        links = SUPERSEDED_BY.findall(text)
        if links and status_of(text) != "Superseded":
            findings.append(Finding(name, 1, "only Superseded decisions can point to successors"))
        for target in links:
            incoming.setdefault(target.removeprefix("./"), set()).add(name)
    for name, text in records.items():
        error = reverse_error(text, by_id, incoming.get(name, set()))
        if error:
            findings.append(Finding(f"{BRAIN}/decisions/{name}", 1, error))
    return findings


def reverse_error(text: str, by_id: dict[str, list[str]], expected: set[str]) -> str:
    values = SUPERSEDES.findall(text)
    actual: set[str] = set()
    if len(values) > 1:
        return "multiple Supersedes fields"
    if values and values[0].strip().lower() != "none":
        for code in values[0].split(","):
            matches = by_id.get(code.strip(), [])
            if len(matches) != 1 or matches[0] in actual:
                return f"missing, repeated or ambiguous Supersedes identifier {code}"
            actual.add(matches[0])
    if actual != expected:
        return f"Supersedes must match incoming Superseded by links from {sorted(expected)}"
    return ""


def folder_findings(root: Path, folder: str) -> list[Finding]:
    directory = root / BRAIN / folder
    label = f"{BRAIN}/{folder}"
    if not directory.is_dir():
        return [Finding(label, 0, "folder is missing")]
    docs = sorted(p for p in directory.glob("*.md") if p.name != INDEX)
    findings = index_findings(directory, label, docs)
    for doc in docs:
        findings.extend(document_findings(root, folder, doc))
    if folder == "decisions":
        findings.extend(decision_links(docs))
    if folder == "experience" and len(docs) > CONSOLIDATE_AT:
        message = f"has {len(docs)} entries; consolidate and prune to {CONSOLIDATE_AT}"
        findings.append(Finding(label, 0, message, True))
    return findings


def check(root: Path) -> list[Finding]:
    findings = []
    if (root / BRAIN).is_dir():
        for folder in FOLDERS:
            findings.extend(folder_findings(root, folder))
    return findings + all_pointer_findings(root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument(
        "--for-path",
        metavar="PATH",
        nargs="+",
        help="List the documents that cover these repository paths, then exit",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.for_path:
        try:
            matches = {m for path in args.for_path for m in relevant(root, path)}
        except ValueError as exc:
            parser.error(str(exc))
        for match in sorted(matches):
            print(match)
        return 0
    findings = check(root)
    for finding in findings:
        print(finding)
    errors = sum(not finding.warning for finding in findings)
    print(f"BRAIN_ITEMS={errors}")
    print(f"BRAIN_WARNINGS={len(findings) - errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
