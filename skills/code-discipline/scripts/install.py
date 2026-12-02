#!/usr/bin/env python3
"""Install or update the self-contained code-discipline skill from GitHub."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

VERSION = "4.0.0"
GITHUB_REPOSITORY = "benrben/code-skills"
DEFAULT_REF = "refs/heads/main"
RAW_BASE = f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}"
API_BASE = f"https://api.github.com/repos/{GITHUB_REPOSITORY}"
INSTALLER_FILE = "scripts/install.py"
HANDOFF_ENV = "CODE_DISCIPLINE_INSTALLER_HANDOFF"
UPDATE_TARGET_ENV = "CODE_DISCIPLINE_UPDATE_TARGET"
REGISTRY_ENV = "CODE_DISCIPLINE_INSTALL_REGISTRY"
THRESHOLDS_SCHEMA = 3
# Every packaged file. A test compares this list with the skill directory.
SCRIPT_MODULES = """
diff_scope gate_comments gate_complexity gate_complexity_indent
gate_complexity_lizard
gate_complexity_python gate_coverage
gate_coverage_data gate_coverage_gcov gate_coverage_gcov_collect gate_coverage_paths
gate_coverage_programs gate_coverage_python gate_coverage_readers gate_coverage_recipes
gate_dead_code gate_dead_code_references gate_duplication gate_duplication_tokens
gate_file_size gate_project_checks gate_project_checks_inference
gate_project_checks_make gate_project_checks_safety gate_project_checks_shell
gate_secrets gate_shortcuts gate_shortcuts_handlers gate_shortcuts_markers
gate_shortcuts_text gate_tests gate_tests_command gate_tests_native gate_tests_parsers
gate_tests_parsers_other gate_types gate_vulnerabilities gate_vulnerabilities_manifests
install install_local portable_vulnerabilities project_setup quality_commands
quality_config quality_html quality_items quality_loop quality_model quality_report
quality_run quality_run_tests quality_self_update quality_tools quality_update
repo_quality_gate source_files
""".split()
SKILL_FILES = (
    "SKILL.md",
    "agents/openai.yaml",
    "quality-thresholds.json",
    "references/project-setup-chat.md",
    "references/quality-loop.md",
    "references/repository-setup.md",
    "scripts/quality",
    *(f"scripts/{module}.py" for module in SCRIPT_MODULES),
)
PYTHON_FILES = tuple(path for path in SKILL_FILES if path.endswith(".py"))
EXECUTABLE_FILES = (*PYTHON_FILES, "scripts/quality")


def validate_ref(reference: str) -> str:
    if (
        not reference
        or reference.startswith("/")
        or ".." in reference.split("/")
        or not re.fullmatch(r"[A-Za-z0-9._/-]+", reference)
    ):
        raise argparse.ArgumentTypeError(
            "ref may contain only letters, digits, '.', '_', '-', and '/'"
        )
    return reference


def raw_url(reference: str, relative_path: str) -> str:
    return (
        f"{RAW_BASE}/{quote(reference, safe='/')}/skills/code-discipline/"
        f"{quote(relative_path, safe='/')}"
    )


def curl_command(
    executable: str, url: str, maximum_bytes: int, headers: Mapping[str, str]
) -> list[str]:
    header_arguments = [
        argument
        for name, value in headers.items()
        for argument in ("--header", f"{name}: {value}")
    ]
    return [
        executable,
        "-fsSL",
        "--max-time",
        "30",
        "--max-filesize",
        str(maximum_bytes),
        *header_arguments,
        url,
    ]


def download_with_curl(
    url: str,
    maximum_bytes: int,
    python_error: Exception,
    headers: Mapping[str, str],
) -> bytes:
    curl = shutil.which("curl")
    if curl is None:
        raise RuntimeError(
            f"could not download {url}: {python_error}"
        ) from python_error
    try:
        completed = subprocess.run(
            curl_command(curl, url, maximum_bytes, headers),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=35,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as curl_error:
        raise RuntimeError(
            f"could not download {url} with Python HTTPS or curl: {curl_error}"
        ) from curl_error
    if completed.returncode != 0:
        details = completed.stderr.decode(errors="replace").strip()
        reason = details or f"curl exited {completed.returncode}"
        raise RuntimeError(
            f"could not download {url} with Python HTTPS or curl: {reason}"
        ) from python_error
    return bytes(completed.stdout)


def download_file(
    url: str,
    maximum_bytes: int = 2_000_000,
    headers: Mapping[str, str] | None = None,
) -> bytes:
    request_headers = {"User-Agent": f"code-discipline-installer/{VERSION}"}
    request_headers.update(headers or {})
    request = Request(url, headers=request_headers)
    try:
        with urlopen(request, timeout=30) as response:
            payload = bytes(response.read(maximum_bytes + 1))
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        payload = download_with_curl(url, maximum_bytes, error, request_headers)
    if len(payload) > maximum_bytes:
        raise RuntimeError(f"download exceeds {maximum_bytes} bytes: {url}")
    return payload


def resolve_reference(reference: str) -> str:
    url = f"{API_BASE}/commits/{quote(reference, safe='')}"
    try:
        commit = download_file(
            url, 100_000, {"Accept": "application/vnd.github.sha"}
        ).decode("ascii")
    except UnicodeDecodeError as error:
        raise RuntimeError(
            f"GitHub returned invalid ref metadata for {reference}"
        ) from error
    commit = commit.strip()
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError(f"GitHub did not resolve ref {reference} to a commit")
    return commit


def download_skill(commit: str) -> dict[str, bytes]:
    return {
        relative: download_file(raw_url(commit, relative)) for relative in SKILL_FILES
    }


def validate_skill_payloads(payloads: Mapping[str, bytes]) -> None:
    missing = sorted(set(SKILL_FILES) - set(payloads))
    unknown = sorted(set(payloads) - set(SKILL_FILES))
    details = []
    if missing:
        details.append(f"missing: {', '.join(missing)}")
    if unknown:
        details.append(f"unknown: {', '.join(unknown)}")
    if details:
        raise RuntimeError("invalid skill payload (" + "; ".join(details) + ")")


def write_staged_skill(directory: Path, payloads: Mapping[str, bytes]) -> None:
    validate_skill_payloads(payloads)
    for relative, payload in payloads.items():
        destination = directory / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        if relative in EXECUTABLE_FILES:
            destination.chmod(0o755)


def validate_skill_marker(directory: Path) -> None:
    skill_text = (directory / "SKILL.md").read_text(encoding="utf-8")
    if (
        not skill_text.startswith("---\n")
        or "\nname: code-discipline\n" not in skill_text
    ):
        raise RuntimeError("downloaded SKILL.md is not code-discipline")


def validate_staged_thresholds(directory: Path) -> None:
    thresholds = json.loads(
        (directory / "quality-thresholds.json").read_text(encoding="utf-8")
    )
    if (
        not isinstance(thresholds, dict)
        or thresholds.get("schema_version") != THRESHOLDS_SCHEMA
    ):
        raise RuntimeError("downloaded quality-thresholds.json is invalid")


def validate_staged_python(directory: Path) -> None:
    for relative in PYTHON_FILES:
        source = (directory / relative).read_text(encoding="utf-8")
        ast.parse(source, filename=relative)


def staged_versions(directory: Path) -> tuple[str, str]:
    versions = []
    for relative in (
        "scripts/repo_quality_gate.py",
        "scripts/quality_loop.py",
    ):
        completed = subprocess.run(
            [sys.executable, str(directory / relative), "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15,
            check=False,
        )
        if completed.returncode != 0:
            output = (completed.stdout + completed.stderr).strip()
            raise RuntimeError(f"downloaded {relative} failed validation: {output}")
        versions.append(completed.stdout.strip())
    return versions[0], versions[1]


def validate_staged_skill(directory: Path) -> tuple[str, str]:
    validate_skill_marker(directory)
    validate_staged_thresholds(directory)
    validate_staged_python(directory)
    return staged_versions(directory)


def path_exists(path: Path) -> bool:
    return os.path.lexists(path)


def managed_skill(path: Path) -> bool:
    try:
        text = (path.resolve() / "SKILL.md").read_text(encoding="utf-8")
    except OSError:
        return False
    return text.startswith("---\n") and "\nname: code-discipline\n" in text


def remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def validate_install_target(target: Path, update: bool) -> bool:
    exists = path_exists(target)
    if exists and not update:
        raise RuntimeError(f"skill already exists; use --update-current: {target}")
    if exists and not managed_skill(target):
        raise RuntimeError(f"refusing to replace an unmanaged path: {target}")
    return exists


def backup_existing_target(target: Path, backup: Path, target_exists: bool) -> bool:
    if target_exists:
        os.replace(target, backup)
    return target_exists


def restore_install_backup(target: Path, backup: Path, moved_existing: bool) -> None:
    if not moved_existing:
        return
    if path_exists(target):
        remove_path(target)
    os.replace(backup, target)


def install_skill(
    target: Path,
    payloads: Mapping[str, bytes],
    update: bool,
) -> tuple[str, str]:
    # Keep the lexical destination. Resolving an existing symlink here could
    # replace the shared source it points at instead of the requested install.
    target = target.absolute()
    target.parent.mkdir(parents=True, exist_ok=True)
    target_exists = validate_install_target(target, update)
    staging = Path(
        tempfile.mkdtemp(prefix=".code-discipline-install-", dir=target.parent)
    )
    backup = target.with_name(f".{target.name}.backup-{uuid.uuid4().hex}")
    moved_existing = False
    try:
        write_staged_skill(staging, payloads)
        versions = validate_staged_skill(staging)
        moved_existing = backup_existing_target(target, backup, target_exists)
        os.replace(staging, target)
    except Exception:
        restore_install_backup(target, backup, moved_existing)
        raise
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    if path_exists(backup):
        remove_path(backup)
    return versions


def claude_link_for(target: Path, scope_root: Path) -> Path:
    return scope_root / ".claude" / "skills" / "code-discipline"


def validate_claude_link(link: Path, target: Path) -> None:
    if not path_exists(link):
        return
    if link.is_symlink() and link.resolve() == target.resolve():
        return
    raise RuntimeError(f"refusing to replace existing Claude skill path: {link}")


def ensure_claude_link(link: Path, target: Path) -> None:
    if path_exists(link):
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    relative = os.path.relpath(target, link.parent)
    link.symlink_to(relative, target_is_directory=True)


def repo_target(root: Path) -> tuple[Path, Path]:
    resolved = root.resolve()
    return resolved / ".agents" / "skills" / "code-discipline", resolved


def global_target() -> tuple[Path, Path]:
    home = Path.home().resolve()
    return home / ".agents" / "skills" / "code-discipline", home


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument(
        "--repo", action="store_true", help="install in ROOT/.agents/skills"
    )
    destination.add_argument(
        "--global",
        dest="global_install",
        action="store_true",
        help="install in ~/.agents/skills",
    )
    destination.add_argument(
        "--update-current",
        action="store_true",
        help="update the skill containing this script",
    )
    destination.add_argument(
        "--update-all",
        action="store_true",
        help="update every install this installer has recorded on this computer",
    )
    parser.add_argument("--root", default=".", help="repository root for --repo")
    parser.add_argument(
        "--ref",
        default=DEFAULT_REF,
        type=validate_ref,
        help="Git tag, branch, or commit",
    )
    parser.add_argument("--version", action="version", version=VERSION)
    return parser.parse_args(argv)


def current_installer() -> Path:
    return Path(__file__).resolve()


def update_target() -> Path:
    handed_off = os.environ.get(UPDATE_TARGET_ENV)
    if handed_off:
        return Path(handed_off)
    return current_installer().parent.parent


def update_flag(args: argparse.Namespace) -> str | None:
    if args.update_all:
        return "--update-all"
    if args.update_current:
        return "--update-current"
    return None


def newer_installer(args: argparse.Namespace, commit: str) -> bytes | None:
    # An update fetches the target installer before the rest of the skill: a
    # stale installer knows a stale file list and validation rules, so it hands
    # off to the downloaded installer whenever the two differ.
    if update_flag(args) is None or os.environ.get(HANDOFF_ENV):
        return None
    installer = download_file(raw_url(commit, INSTALLER_FILE))
    return None if installer == current_installer().read_bytes() else installer


def run_downloaded_installer(
    installer: bytes, flag: str, target: Path, commit: str
) -> int:
    compile(installer, INSTALLER_FILE, "exec")
    with tempfile.TemporaryDirectory(prefix="code-discipline-installer-") as directory:
        script = Path(directory) / "install.py"
        script.write_bytes(installer)
        environment = {**os.environ, HANDOFF_ENV: "1", UPDATE_TARGET_ENV: str(target)}
        completed = subprocess.run(
            [sys.executable, str(script), flag, "--ref", commit],
            env=environment,
            check=False,
        )
    return completed.returncode


def registry_path() -> Path:
    configured = os.environ.get(REGISTRY_ENV)
    if configured:
        return Path(configured)
    return Path.home() / ".agents" / "code-discipline-installs.json"


def registered_installs() -> list[Path]:
    path = registry_path()
    if not path.is_file():
        return []
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"install registry is unreadable: {path} ({error})"
        ) from error
    return registry_entries(recorded, path)


def registry_entries(recorded: object, path: Path) -> list[Path]:
    if not isinstance(recorded, list) or not all(
        isinstance(entry, str) for entry in recorded
    ):
        raise RuntimeError(f"install registry must be a JSON list of paths: {path}")
    return [Path(entry) for entry in recorded]


def record_install(target: Path) -> None:
    entries = [str(entry) for entry in registered_installs()]
    if str(target) in entries:
        return
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([*entries, str(target)], indent=2) + "\n", encoding="utf-8"
    )


def sibling_claude_link(target: Path) -> Path | None:
    # Installs live at <scope>/.agents/skills/code-discipline; Claude Code reads
    # <scope>/.claude/skills/code-discipline, which links to the same files.
    if target.parent.name != "skills" or target.parent.parent.name != ".agents":
        return None
    return claude_link_for(target, target.parent.parent.parent)


def update_registered_installs(
    payloads: Mapping[str, bytes],
) -> list[tuple[Path, bool, Path | None, str, str]]:
    targets = registered_installs()
    if not targets:
        raise RuntimeError(
            f"no installs are registered in {registry_path()}; run "
            "--update-current once in each repository and for the global copy"
        )
    results = []
    for target in targets:
        if not managed_skill(target):
            print(f"skipped {target}: not a code-discipline install", file=sys.stderr)
            continue
        results.append(update_install(target, payloads))
    return results


def update_install(
    target: Path, payloads: Mapping[str, bytes]
) -> tuple[Path, bool, Path | None, str, str]:
    link = sibling_claude_link(target)
    if link:
        validate_claude_link(link, target)
    core_version, loop_version = install_skill(target, payloads, update=True)
    if link:
        ensure_claude_link(link, target)
    record_install(target)
    return target, True, link, core_version, loop_version


def install_destination(
    args: argparse.Namespace,
) -> tuple[Path, bool, Path | None]:
    if args.update_current:
        target = update_target()
        return target, True, sibling_claude_link(target)
    if args.repo:
        target, scope_root = repo_target(Path(args.root))
    else:
        target, scope_root = global_target()
    return target, False, claude_link_for(target, scope_root)


def install_from_args(
    args: argparse.Namespace, payloads: Mapping[str, bytes]
) -> tuple[Path, bool, Path | None, str, str]:
    target, update, link = install_destination(args)
    if link:
        validate_claude_link(link, target)
    core_version, loop_version = install_skill(target, payloads, update)
    if link:
        ensure_claude_link(link, target)
    record_install(target)
    return target, update, link, core_version, loop_version


def print_install_result(
    target: Path,
    update: bool,
    link: Path | None,
    core_version: str,
    loop_version: str,
) -> None:
    action = "Updated" if update else "Installed"
    print(f"{action} code-discipline at {target}")
    print(f"Quality engine {core_version}; quality loop {loop_version}")
    if link:
        print(f"Claude link: {link}")
    print(f"Next: read {target}/references/project-setup-chat.md; begin setup.")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        commit = resolve_reference(args.ref)
        installer = newer_installer(args, commit)
        if installer is not None:
            return run_downloaded_installer(
                installer, str(update_flag(args)), update_target(), commit
            )
        payloads = download_skill(commit)
        if args.update_all:
            results = update_registered_installs(payloads)
        else:
            results = [install_from_args(args, payloads)]
        finish_installations(results, commit)
    except (OSError, RuntimeError, ValueError, SyntaxError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


def finish_installations(
    results: Sequence[tuple[Path, bool, Path | None, str, str]], commit: str
) -> None:
    print(f"Source commit: {commit}", flush=True)
    for result in results:
        print_install_result(*result)
        if result[1]:
            completed = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(result[0] / "scripts/quality_update.py"),
                    "--skill",
                    str(result[0]),
                    "--ref",
                    commit,
                ],
                check=False,
            )
            if completed.returncode:
                raise RuntimeError(
                    f"Skill updated, but repository refresh failed at {result[0]}; rerun the update after resolving the error above"
                )


if __name__ == "__main__":
    raise SystemExit(main())
