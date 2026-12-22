#!/usr/bin/env python3
"""Check the project brain in ``.brain/`` and every pointer and link to it.

Errors fail the check (exit 1). Warnings ask for consolidation and do not
fail. The last two lines are ``BRAIN_ITEMS=<errors>`` and
``BRAIN_WARNINGS=<warnings>``. The script needs only the standard library,
so a project can copy it into its own CI.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import unquote

DESCRIPTION = "Check the project brain and every pointer and link to it."
BRAIN = ".brain"
FOLDERS = ("product", "decisions", "experience")
INDEX = "INDEX.md"
NO_BRAIN = f"note: {{}} has no {BRAIN}/ folder; check --root"
STATUSES = ("Active", "Superseded", "Deprecated")
ADR_SECTION = "## Rejected Alternatives"
EXPERIENCE_LABELS = ("**Trigger:**", "**What Broke:**", "**Rule:**")
EXPERIENCE_MAX_LINES = 15
CONSOLIDATE_AT = 30
SHOWN_PLACES = 3
NO_SOURCE = {"", "tbd", "todo", "unknown", "none"}
PROSE_SUFFIXES = (".md", ".markdown", ".rst", ".txt")
SKIPPED_DIRECTORIES = {".git", BRAIN, "node_modules", ".venv", "__pycache__"}

POINTER = re.compile(r"^\s*(?:#|//|\{?/\*|\*|--|;|%|<!--)\s*@brain:\s*(\S+)")
STATUS = re.compile(r"^Status:\s*(\S+)", re.MULTILINE)
SUPERSEDED_BY = re.compile(
    r"^Superseded by:[ \t]*(?:\[[^\]]*\]\()?([^)\s]+)", re.MULTILINE
)
SUPERSEDES = re.compile(r"^Supersedes:[ \t]*(.*)$", re.MULTILINE)
APPLIES_TO = re.compile(r"^Applies to:[ \t]*(.*)$", re.MULTILINE)
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$", re.MULTILINE)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
INDEX_LINK = re.compile(r"\]\((?:\./)?([^)#\s]+)")
INDEX_ENTRY = re.compile(r"\]\((?:\./)?([^)#\s]+)[^)]*\)\s*(?:[—–:-]+\s*)?(.*)")
RETIRED = re.compile(
    r"(?i)\W*(Superseded|Deprecated)\b(?=\W*$|\W*by\b|\s*[.:;,(—–]|\s+-)"
)
CODE_SPAN = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
LINK = re.compile(  # An inline or reference link to a path, not to a URL or an anchor.
    r"(?i)(?:\]\(|^ {0,3}\[(?!\^)[^\]]+\]:)\s*"
    r"(?!<?(?:#|//|[a-z][a-z0-9+.-]*:))(?:<([^>]+)>|([^)\s]+))"
)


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
    for line in text.split("\n"):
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
    for line in visible_text(text).split("\n"):
        if not (match := HEADING.match(line)):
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
        return path.resolve().is_relative_to(base.resolve())
    except ValueError:
        return False


def target_problem(brain: Path, target: str) -> str | None:
    """Why a pointer target is unusable, or None when it is an Active file."""
    relative, _, anchor = target.rstrip(".,;:)").partition("#")
    if relative.split("/", 1)[0] not in FOLDERS:
        return f"is outside {', '.join(f + '/' for f in FOLDERS)}"
    path = brain / relative
    if ".." in Path(relative).parts or not is_inside(brain, path) or not path.is_file():
        return "does not exist"
    text = path.read_text(encoding="utf-8", errors="replace")
    if (status := status_of(text)) != "Active":
        return f"is {status or 'missing a Status line'}, not Active"
    if anchor and anchor not in heading_anchors(text):
        return f"names no heading #{anchor}"
    return None


def pointer_findings(brain: Path, relative: str, text: str) -> list[Finding]:
    findings = []
    for number, line in enumerate(text.split("\n"), 1):
        match = POINTER.match(line)
        if match and (problem := target_problem(brain, match[1])):
            findings.append(Finding(relative, number, f"@brain: {match[1]} {problem}"))
    return findings


def link_findings(root: Path, label: str, text: str) -> list[Finding]:
    """Relative Markdown links that lead into the brain and reach nothing."""
    findings = []
    for number, line in enumerate(visible_text(text).split("\n"), 1):
        for match in LINK.finditer(CODE_SPAN.sub("", line)):
            target = (match[1] or match[2]).partition("#")[0]
            base = root if target.startswith("/") else (root / label).parent
            linked = base / unquote(target).lstrip("/")
            if is_inside(root / BRAIN, linked) and not linked.exists():
                message = f"links to {target}, which does not exist"
                findings.append(Finding(label, number, message))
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
        and (root / name).is_file()
    )


def code_text(path: Path) -> str | None:
    data = path.read_bytes()
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n")


def project_findings(root: Path) -> list[Finding]:
    """Code reaches the brain through pointers, and Markdown through links."""
    findings = []
    for relative in tracked_files(root):
        text = code_text(root / relative) or ""
        if relative.lower().endswith((".md", ".markdown")):
            findings.extend(link_findings(root, relative, text))
        elif not relative.lower().endswith(PROSE_SUFFIXES):
            findings.extend(pointer_findings(root / BRAIN, relative, text))
    return findings


def index_entries(folder: Path) -> dict[str, tuple[int, str]]:
    """The line number and the summary that INDEX.md gives each record."""
    text = code_text(folder / INDEX) if (folder / INDEX).is_file() else ""
    return {
        match[1]: (number, match[2].strip())
        for number, line in enumerate(visible_text(text or "").split("\n"), 1)
        if (match := INDEX_ENTRY.search(line))
    }


def index_status_findings(folder: Path, label: str) -> list[Finding]:
    """An agent skips a record its index calls retired, so the two must agree."""
    findings = []
    for name, (number, summary) in index_entries(folder).items():
        if (retired := RETIRED.match(summary)) and (folder / name).is_file():
            word = retired[1].capitalize()
            status = status_of(code_text(folder / name) or "")
            if status in STATUSES and status != word:
                message = f"calls {name} {word}, but its status is {status}"
                findings.append(Finding(f"{label}/{INDEX}", number, message))
    return findings


def misplaced_findings(brain: Path) -> list[Finding]:
    """Records no lookup or check would read. A plain note at the top is fine."""
    message = f"is never read there; move it directly into {'/, '.join(FOLDERS)}/"
    findings = []
    for path in sorted(brain.rglob("*.md")):
        name = path.relative_to(brain).as_posix()
        folder = name.rpartition("/")[0]
        if folder not in FOLDERS and (folder or status_of(code_text(path) or "")):
            findings.append(Finding(f"{BRAIN}/{name}", 1, message))
    return findings


def index_findings(folder: Path, label: str, docs: list[Path]) -> list[Finding]:
    index = folder / INDEX
    if not index.is_file():
        return [Finding(f"{label}/{INDEX}", 0, "is missing")]
    index_text = visible_text(index.read_text(encoding="utf-8", errors="replace"))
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
    target = (folder / targets[0]).resolve() if targets else folder
    usable = target.parent == folder and target.suffix == ".md" and target.is_file()
    return target if usable else None


def successor_findings(path: Path, label: str, text: str) -> list[Finding]:
    folder = path.parent.resolve()
    seen = {path.resolve()}
    while True:
        targets = SUPERSEDED_BY.findall(visible_text(text))
        if len(targets) > 1:
            message = "multiple Superseded by entries in replacement chain"
            return [Finding(label, 1, message)]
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
    for number, line in enumerate(visible_text(text).split("\n"), 1):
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
    if source.startswith("<") or source.lower() in NO_SOURCE:
        return [Finding(label, 1, "Active product requires one named Source")]
    pins = re.findall(r"^Source SHA256:[ \t]*(.*)$", header, re.M)
    if len(pins) > 1:
        message = "multiple Source SHA256 lines, provide a single verified digest"
        return [Finding(label, 1, message)]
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


def relevant(root: Path, relative: str) -> list[tuple[str, str, str]]:
    """Each record for a path, the scope that covers it or "", and the place."""
    path = root / relative
    is_code = path.is_file() and not relative.lower().endswith(PROSE_SUFFIXES)
    code = (code_text(path) if is_code else "") or ""
    matches = [
        (match[1].rstrip(".,;:)"), "", f"{relative}:{number}")
        for number, line in enumerate(code.split("\n"), 1)
        if (match := POINTER.match(line))
    ]
    for folder in FOLDERS:
        for doc in (root / BRAIN / folder).glob("*.md"):
            if doc.name != INDEX and (scope := covering_scope(root, doc, relative)):
                matches.append((f"{folder}/{doc.name}", scope, relative))
    return matches


def summary_of(brain: Path, target: str) -> str:
    """Why a record is unusable, or its index summary, or its title."""
    if problem := target_problem(brain, target):
        return problem
    path = brain / target.partition("#")[0]
    title = HEADING.search(visible_text(code_text(path) or ""))
    summary = index_entries(path.parent).get(path.name, (0, ""))[1]
    return summary or (title[1] if title else f"no summary in {INDEX}")


def reason_line(scope: str, places: list[str]) -> str:
    more = len(places) - SHOWN_PLACES
    shown = ", ".join(places[:SHOWN_PLACES]) + (f" and {more} more" if more > 0 else "")
    if not scope:
        return f"  @brain: {shown}"
    return f"  Applies to: {scope}" + ("" if places == [scope] else f" ({shown})")


def path_note(root: Path, path: str) -> tuple[str, str]:
    """The path relative to the root, and what may make its lookup misleading."""
    full = (root / path).resolve()
    name = full.relative_to(root).as_posix()
    if full.is_dir():
        return f"{name}/", f"note: {name}/ is a folder; pass the files you will change"
    note = f"note: {name} does not exist; check the spelling unless it is new"
    return name, "" if full.exists() else note


def lookup(root: Path, paths: list[str]) -> list[str]:
    """Each record to read with its reasons, then notes on paths that need care."""
    if not (root / BRAIN).is_dir():
        return [NO_BRAIN.format(root)]
    found: dict[str, dict[str, list[str]]] = {}
    uncovered = []
    notes = dict(path_note(root, path) for path in paths)
    for relative in notes:
        matches = relevant(root, relative)
        if not matches:
            uncovered.append(relative)
        for target, scope, place in matches:
            found.setdefault(target, {}).setdefault(scope, []).append(place)
    lines = []
    for target, reasons in sorted(found.items()):
        lines.append(f"{target} — {summary_of(root / BRAIN, target)}")
        lines.extend(reason_line(*reason) for reason in reasons.items())
    lines.extend(filter(None, notes.values()))
    if uncovered:
        lines.append(f"note: no record covers {', '.join(uncovered)}")
    return lines


def scope_patterns(text: str) -> list[str]:
    entries = APPLIES_TO.findall(metadata(text))
    if not entries:
        return []
    parts = [part.strip() for part in entries[0].split(",")]
    if len(entries) != 1 or not all(parts):
        raise ValueError("use one nonempty Applies to line with comma-separated paths")
    return parts


def scope_covers(root: Path, scope: str, relative: str) -> bool:
    """Whether a scope covers a path. Only ``*`` is a wildcard, so a bracket in
    a route such as ``app/[id]/`` is itself, and a folder covers its files."""
    pattern = "" if scope == "." else scope.removeprefix("./")
    if not pattern or pattern.endswith("/"):
        pattern += "*"
    elif (root / pattern).is_dir():
        pattern += "/*"
    return fnmatchcase(relative, pattern.replace("[", "[[]"))


def covering_scope(root: Path, doc: Path, relative: str) -> str:
    """The first Applies to pattern of an Active record that covers the path."""
    text = code_text(doc) or ""
    if status_of(text) != "Active":
        return ""
    try:
        patterns = scope_patterns(text)
    except ValueError as exc:
        raise ValueError(f"{doc.name}: {exc}") from exc
    return next((p for p in patterns if scope_covers(root, p, relative)), "")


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
    visible = visible_text(text).split("\n")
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
    return findings + stale_scope_findings(root, text, label)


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
    findings.extend(link_findings(root, label, text))
    if folder != "experience":
        scopes = stale_scope_findings(root, text, label)
        active = status_of(text) == "Active"
        findings.extend(found for found in scopes if active or not found.warning)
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
    records = {p.name: visible_text(code_text(p) or "") for p in docs}
    by_id: dict[str, list[str]] = {}
    incoming: dict[str, set[str]] = {}
    findings: list[Finding] = []
    for name, text in records.items():
        by_id.setdefault(name.split("-")[0].split(".")[0], []).append(name)
        links = SUPERSEDED_BY.findall(text)
        if links and status_of(text) != "Superseded":
            message = "only Superseded decisions can point to successors"
            findings.append(Finding(f"{BRAIN}/decisions/{name}", 1, message))
        for target in links:
            incoming.setdefault(target.removeprefix("./"), set()).add(name)
    for name, text in records.items():
        if error := reverse_error(text, by_id, incoming.get(name, set())):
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
    findings.extend(index_status_findings(directory, label))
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
        findings.extend(misplaced_findings(root / BRAIN))
    return findings + project_findings(root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument(
        "--for-path",
        metavar="PATH",
        nargs="+",
        help="List the records that cover these repository paths and why, then exit",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if not root.is_dir():
        parser.error(f"--root {root} is not a folder")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    if args.for_path:
        try:
            print("\n".join(lookup(root, args.for_path)))
        except ValueError as exc:
            parser.error(str(exc))
        return 0
    if not (root / BRAIN).is_dir():
        print(NO_BRAIN.format(root))
    findings = check(root)
    for finding in findings:
        print(finding)
    errors = sum(not finding.warning for finding in findings)
    print(f"BRAIN_ITEMS={errors}")
    print(f"BRAIN_WARNINGS={len(findings) - errors}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
