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
from typing import Mapping, Optional, Sequence, Tuple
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
# Target, whether it was an update, Claude link, engine version, loop version.
Installed = Tuple[Path, bool, Optional[Path], str, str]
# Every packaged file. A test compares this list with the skill directory.
SCRIPT_MODULES = """
diff_scope gate_comments gate_complexity gate_complexity_indent gate_complexity_lizard
gate_complexity_python gate_coverage gate_coverage_data gate_coverage_gcov
gate_coverage_gcov_collect gate_coverage_lines gate_coverage_paths gate_coverage_python
gate_coverage_programs gate_coverage_readers gate_coverage_recipes gate_dead_code
gate_dead_code_references gate_duplication gate_duplication_tokens gate_file_size
gate_folder_size gate_project_checks gate_project_checks_inference gate_secrets
gate_project_checks_make gate_project_checks_safety gate_project_checks_shell gate_tests
gate_shortcuts gate_shortcuts_handlers gate_shortcuts_markers gate_shortcuts_text
gate_tests_command gate_tests_native gate_tests_parsers gate_tests_parsers_dotnet
gate_tests_parsers_other gate_types gate_vulnerabilities gate_vulnerabilities_manifests
install install_local portable_vulnerabilities project_setup quality_commands
quality_config quality_evidence quality_html quality_items quality_loop quality_model
quality_replay quality_report quality_run quality_run_tests quality_self_update
quality_tools quality_update repo_quality_gate source_files verify_handoff
""".split()
SKILL_FILES = (
    "SKILL.md",
    "agents/openai.yaml",
    "quality-thresholds.json",
    "references/hard-cases.md",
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
    command = [executable, "-fsSL", "--max-time", "30"]
    command += ["--max-filesize", str(maximum_bytes)]
    for name, value in headers.items():
        command += ["--header", f"{name}: {value}"]
    return [*command, url]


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
    for relative in ("scripts/repo_quality_gate.py", "scripts/quality_loop.py"):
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
        raise RuntimeError(
            f"skill already exists: {target}; run its scripts/install.py "
            "--update-current, or quality --install --update for a local copy"
        )
    if exists and not managed_skill(target):
        raise RuntimeError(f"refusing to replace an unmanaged path: {target}")
    return exists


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
    try:
        write_staged_skill(staging, payloads)
        versions = validate_staged_skill(staging)
        staging.chmod(0o755)
        if target_exists:
            os.replace(target, backup)
        os.replace(staging, target)
    except BaseException:
        restore_install_backup(target, backup, path_exists(backup))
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
    # The link, or a folder above it, may lead to the installed files.
    if link.resolve() == target.resolve():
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
    # @brain: decisions/0006-installer-handoff.md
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


def try_record(target: Path) -> None:
    """The skill works without its registry entry, so a failure only warns."""
    try:
        record_install(target)
    except (OSError, RuntimeError) as error:
        text = f"installed, but --update-all will skip {target}: {error}"
        print(f"warning: {text}", file=sys.stderr)


def sibling_claude_link(target: Path) -> Path | None:
    # Installs live at <scope>/.agents/skills/code-discipline; Claude Code reads
    # <scope>/.claude/skills/code-discipline, which links to the same files.
    if target.parent.name != "skills" or target.parent.parent.name != ".agents":
        return None
    return claude_link_for(target, target.parent.parent.parent)


def update_registered_installs(
    payloads: Mapping[str, bytes], problems: list[str] | None = None
) -> list[Installed]:
    """Update every registered install; one that fails does not stop the rest."""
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
        try:
            results.append(update_install(target, payloads))
        except (OSError, RuntimeError, ValueError, SyntaxError) as error:
            print(f"not updated {target}: {error}", file=sys.stderr)
            if problems is not None:
                problems.append(str(target))
    return results


def update_install(target: Path, payloads: Mapping[str, bytes]) -> Installed:
    return install_with_link(target, True, sibling_claude_link(target), payloads)


def install_with_link(
    target: Path, update: bool, link: Path | None, payloads: Mapping[str, bytes]
) -> Installed:
    if link:
        validate_claude_link(link, target)
    core_version, loop_version = install_skill(target, payloads, update)
    if link:
        ensure_claude_link(link, target)
    try_record(target)
    return target, update, link, core_version, loop_version


def install_destination(
    args: argparse.Namespace,
) -> tuple[Path, bool, Path | None]:
    if args.update_current:
        target = update_target()
        return target, True, sibling_claude_link(target)
    if args.repo:
        if not Path(args.root).is_dir():
            raise RuntimeError(f"no such folder: {args.root}")
        target, scope_root = repo_target(Path(args.root))
    else:
        target, scope_root = global_target()
    return target, False, claude_link_for(target, scope_root)


def install_from_args(
    args: argparse.Namespace, payloads: Mapping[str, bytes]
) -> Installed:
    return install_with_link(*install_destination(args), payloads)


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
        problems: list[str] = []
        if args.update_all:
            results = update_registered_installs(payloads, problems)
        else:
            results = [install_from_args(args, payloads)]
        finish_installations(results, commit, problems)
    except (OSError, RuntimeError, ValueError, SyntaxError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


def refresh_repository(target: Path, commit: str) -> bool:
    script = str(target / "scripts/quality_update.py")
    command = [sys.executable, "-B", script, "--skill", str(target), "--ref", commit]
    return subprocess.run(command, check=False).returncode == 0


def finish_installations(
    results: Sequence[Installed], commit: str, problems: Sequence[str] = ()
) -> None:
    """Refresh each updated repository, then fail when anything went wrong."""
    print(f"Source commit: {commit}", flush=True)
    failures = []
    for result in results:
        print_install_result(*result)
        if result[1] and not refresh_repository(result[0], commit):
            failures.append(
                f"Skill updated, but repository refresh failed at {result[0]}; "
                "rerun the update after resolving the error above"
            )
    if problems:
        total = len(results) + len(problems)
        failures.append(f"{len(problems)} of {total} installs could not be updated")
    if failures:
        raise RuntimeError("; ".join(failures))


if __name__ == "__main__":
    raise SystemExit(main())
