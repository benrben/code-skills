"""Every skill folder is a well-formed package that works on its own.

These checks follow the skill-creator conventions: a short trigger
description, a SKILL.md under 500 lines, references that stay inside the
skill, a contents list in long references, and re-runnable eval cases in
evals/. An eval's ``setup`` commands run in an empty folder with ``$SKILL``
set to the skill folder's absolute path.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted(path for path in (ROOT / "skills").iterdir() if path.is_dir())

MAX_SKILL_LINES = 500
MAX_DESCRIPTION = 1024
LONG_REFERENCE = 300
LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
CODE_SPAN = re.compile(r"`[^`\n]*`")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.I)
FOUR_SKILL = re.compile(r"four[- ]skill", re.I)
HOME_PATH = re.compile(r"/Users/|/home/[a-z]")
EVAL_KEYS = {"id", "name", "prompt", "expected_output", "files", "expectations"}
SKIPPED_PARTS = {"__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}


def skill_files(skill: Path) -> list[Path]:
    return sorted(
        path
        for path in skill.rglob("*")
        if path.is_file()
        and not SKIPPED_PARTS.intersection(path.relative_to(skill).parts)
    )


def text_of(path: Path) -> str | None:
    data = path.read_bytes()
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def front_matter(skill: Path) -> list[str]:
    lines = (skill / "SKILL.md").read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    for end, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            return lines[1:end]
    return []


def field(lines: list[str], key: str) -> tuple[str, list[str]]:
    """The raw value of a top-level key and any lines that continue it."""
    for index, line in enumerate(lines):
        if line.startswith(f"{key}:"):
            rest = lines[index + 1 :]
            following = []
            for extra in rest:
                if extra and not extra[0].isspace():
                    break
                following.append(extra)
            return line[len(key) + 1 :].strip(), following
    return "", []


def unquoted(value: str) -> tuple[str, bool]:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1], True
    return value, False


def visible_lines(text: str) -> list[tuple[int, str]]:
    """Line numbers and text outside fenced code blocks, without code spans."""
    shown, fenced = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            shown.append((number, CODE_SPAN.sub("", line)))
    return shown


def markdown_files(skill: Path) -> list[Path]:
    return [skill / "SKILL.md", *sorted((skill / "references").rglob("*.md"))]


def anchor(heading: str) -> str:
    """The anchor GitHub gives a heading."""
    text = re.sub(r"[`*]|\[([^\]]*)\]\([^)]*\)", r"\1", heading.strip().lower())
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def contents_problems(text: str) -> list[str]:
    """What a long reference's ## Contents list gets wrong or leaves out."""
    lines = visible_lines(text)
    headings = [line[3:].strip() for _, line in lines if line.startswith("## ")]
    if "Contents" not in headings:
        return ["has no ## Contents list"]
    start = next(
        i
        for i, (_, line) in enumerate(lines)
        if line.startswith("## ") and line[3:].strip() == "Contents"
    )
    listed = []
    for _, line in lines[start + 1 :]:
        if line.startswith("#"):
            break
        listed += [
            target[1:] for target in LINK.findall(line) if target.startswith("#")
        ]
    # The list may also point at deeper headings, so any level is a target.
    anchors = {anchor(match[1]) for _, line in lines if (match := HEADING.match(line))}
    problems = [
        f"Contents links to #{name}, no such heading"
        for name in listed
        if name not in anchors
    ]
    problems += [
        f"Contents leaves out ## {heading}"
        for heading in headings
        if heading != "Contents" and anchor(heading) not in listed
    ]
    return problems


def link_problems(skill: Path, path: Path) -> list[str]:
    problems = []
    for number, line in visible_lines(path.read_text(encoding="utf-8")):
        for target in LINK.findall(line):
            if EXTERNAL.match(target) or target.startswith("#"):
                continue
            relative = target.partition("#")[0]
            resolved = (path.parent / relative).resolve()
            where = f"{path.relative_to(skill)}:{number} -> {target}"
            if skill.resolve() not in (resolved, *resolved.parents):
                problems.append(f"{where} leaves the skill folder")
            elif not resolved.exists():
                problems.append(f"{where} does not exist")
    return problems


def eval_problems(skill: Path, data: object) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("evals"), list):
        return ["evals.json must be an object with an evals list"]
    problems = []
    if data.get("skill_name") != skill.name:
        problems.append(f"skill_name is {data.get('skill_name')!r}, not {skill.name!r}")
    if not data["evals"]:
        problems.append("evals is empty")
    ids, names = [], []
    for case in data["evals"]:
        if not isinstance(case, dict):
            problems.append("an eval is not an object")
            continue
        label = case.get("name", case.get("id"))
        missing = EVAL_KEYS - set(case)
        if missing:
            problems.append(f"{label}: missing {sorted(missing)}")
        ids.append(case.get("id"))
        names.append(case.get("name"))
        if not isinstance(case.get("id"), int) or isinstance(case.get("id"), bool):
            problems.append(f"{label}: id must be an integer")
        for key in ("name", "prompt", "expected_output"):
            if not isinstance(case.get(key), str) or not case.get(key, "").strip():
                problems.append(f"{label}: {key} must be a non-empty string")
        for key in ("files", "expectations", "setup"):
            value = case.get(key, [])
            if not isinstance(value, list) or not all(
                isinstance(v, str) for v in value
            ):
                problems.append(f"{label}: {key} must be a list of strings")
        if not case.get("expectations"):
            problems.append(f"{label}: expectations is empty")
        for name in case.get("files", []):
            if not (skill / name).is_file():
                problems.append(f"{label}: file {name} does not exist")
    if len(set(map(str, ids))) != len(ids) or len(set(map(str, names))) != len(names):
        problems.append("ids and names must be unique")
    return problems


def trigger_problems(data: object) -> list[str]:
    if not isinstance(data, list) or not data:
        return ["trigger.json must be a non-empty list"]
    problems = [
        f"item {index} needs a query string and a should_trigger boolean"
        for index, item in enumerate(data)
        if not isinstance(item, dict)
        or set(item) != {"query", "should_trigger"}
        or not isinstance(item["query"], str)
        or not isinstance(item["should_trigger"], bool)
    ]
    if not problems and len({item["should_trigger"] for item in data}) != 2:
        problems.append("trigger.json needs queries that should and should not trigger")
    return problems


def run_setup(skill: Path, case: dict, folder: Path) -> str | None:
    """Run one eval's setup in an empty folder; None when it built the input."""
    env = {**os.environ, "SKILL": str(skill.resolve()), "GIT_CONFIG_NOSYSTEM": "1"}
    env.pop("GIT_DIR", None)
    for command in case.get("setup", []):
        done = subprocess.run(
            ["sh", "-ec", command],
            cwd=folder,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if done.returncode:
            return f"{command!r} failed: {done.stderr.strip()[-300:]}"
    if not any(folder.iterdir()):
        return "setup left the folder empty"
    repo = folder / "repo"
    if repo.is_dir():
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=repo,
            capture_output=True,
            text=True,
        ).stdout
        commits = subprocess.run(
            ["git", "rev-list", "--count", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if status or commits != "1":
            return f"repo/ should be one clean commit; commits {commits!r}, status {status!r}"
    return None


class SkillPackageTests(unittest.TestCase):
    def test_skills_are_found(self):
        self.assertTrue(SKILLS)

    def test_front_matter_name_matches_folder(self):
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                name, _ = field(front_matter(skill), "name")
                self.assertEqual(unquoted(name)[0], skill.name)

    def test_description_is_one_short_line_that_says_when_to_use(self):
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                raw, following = field(front_matter(skill), "description")
                value, quoted = unquoted(raw)
                self.assertFalse(following, "description must fit on one line")
                self.assertNotIn(raw, ("", "|", ">", "|-", ">-"))
                self.assertTrue(value.startswith("Use"), value[:60])
                self.assertLessEqual(len(value), MAX_DESCRIPTION)
                if not quoted:
                    self.assertNotIn(": ", value, "unquoted YAML value holds ': '")

    def test_skill_md_is_under_the_line_limit(self):
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                lines = (skill / "SKILL.md").read_text(encoding="utf-8").splitlines()
                self.assertLess(len(lines), MAX_SKILL_LINES)

    def test_markdown_links_stay_inside_the_skill_and_resolve(self):
        for skill in SKILLS:
            for path in markdown_files(skill):
                with self.subTest(file=str(path.relative_to(ROOT))):
                    self.assertEqual(link_problems(skill, path), [])

    def test_long_references_have_a_working_contents_list(self):
        for skill in SKILLS:
            for path in sorted((skill / "references").rglob("*.md")):
                text = path.read_text(encoding="utf-8")
                if len(text.splitlines()) <= LONG_REFERENCE:
                    continue
                with self.subTest(file=str(path.relative_to(ROOT))):
                    self.assertEqual(contents_problems(text), [])

    def test_openai_agent_file_has_a_policy_block(self):
        for skill in SKILLS:
            with self.subTest(skill=skill.name):
                text = (skill / "agents" / "openai.yaml").read_text(encoding="utf-8")
                self.assertRegex(text, r"(?m)^policy:\s*$")

    def test_script_commands_name_the_skill_directory(self):
        bare = re.compile(r"\bpython3?\s+(?:-\S+\s+)*(?:\./)?scripts/")
        for skill in SKILLS:
            for path in [skill / "SKILL.md", *(skill / "references").glob("*.md")]:
                with self.subTest(file=str(path.relative_to(ROOT))):
                    self.assertIsNone(bare.search(path.read_text(encoding="utf-8")))

    def test_no_text_assumes_a_joint_release_of_the_skills(self):
        for skill in SKILLS:
            for path in skill_files(skill):
                text = text_of(path)
                with self.subTest(file=str(path.relative_to(ROOT))):
                    self.assertIsNone(FOUR_SKILL.search(text or ""))

    def test_evals_follow_the_schema_without_local_paths(self):
        for skill in SKILLS:
            path = skill / "evals" / "evals.json"
            with self.subTest(skill=skill.name):
                self.assertTrue(path.is_file(), "evals/evals.json is missing")
                self.assertEqual(
                    eval_problems(skill, json.loads(path.read_text("utf-8"))), []
                )
            for evals_file in skill_files(skill / "evals") if path.is_file() else []:
                with self.subTest(file=str(evals_file.relative_to(ROOT))):
                    self.assertIsNone(HOME_PATH.search(text_of(evals_file) or ""))

    def test_trigger_queries_follow_the_schema(self):
        for skill in SKILLS:
            path = skill / "evals" / "trigger.json"
            if path.is_file():
                with self.subTest(skill=skill.name):
                    self.assertEqual(
                        trigger_problems(json.loads(path.read_text("utf-8"))), []
                    )

    def test_eval_setup_builds_the_input(self):
        for skill in SKILLS:
            path = skill / "evals" / "evals.json"
            if not path.is_file():
                continue
            for case in json.loads(path.read_text("utf-8")).get("evals", []):
                with self.subTest(skill=skill.name, case=case.get("name")):
                    with tempfile.TemporaryDirectory() as tmp:
                        self.assertIsNone(run_setup(skill, case, Path(tmp)))


if __name__ == "__main__":
    unittest.main()
