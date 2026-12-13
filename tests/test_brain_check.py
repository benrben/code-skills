from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "project-brain" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brain_check  # noqa: E402

ADR = (
    "# 0001. Use one queue\n\nStatus: Active\nDate: 2026-12-13\n\n"
    "## Context\n\nx\n\n## Decision\n\nx\n\n## Rejected Alternatives\n\n- y\n"
)
PRODUCT = "# Refunds\n\nStatus: Active\nSource: Ticket 43\n\n## Invariants\n\n### Refund window (30 days)\n"
EXPERIENCE = (
    "# CI clock\n\nStatus: Active\nApplies to: src/app.py\n\n"
    "**Trigger:** a date test fails in CI.\n\n"
    "**What Broke:** CI runs in UTC.\n\n**Rule:** pass a timezone.\n"
)


class BrainTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name).resolve()
        self.addCleanup(self._temporary.cleanup)

    def write(self, relative: str, text: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def doc(self, folder: str, name: str, text: str) -> None:
        self.write(f".brain/{folder}/{name}", text)
        index = self.root / ".brain" / folder / "INDEX.md"
        listed = index.read_text(encoding="utf-8") if index.exists() else ""
        index.write_text(f"{listed}- [{name}]({name}) — summary\n", encoding="utf-8")

    def healthy_brain(self) -> None:
        self.write("src/app.py", "x = 1\n")
        self.doc("decisions", "0001-queue.md", ADR)
        self.doc("product", "refunds.md", PRODUCT)
        self.doc("experience", "ci-clock.md", EXPERIENCE)

    def messages(self) -> list[tuple[str, str, bool]]:
        with mock.patch.object(brain_check.subprocess, "run", side_effect=OSError):
            findings = brain_check.check(self.root)
        return [(f.path, f.message, f.warning) for f in findings]


class BrainStructureTests(BrainTestCase):
    def test_a_healthy_brain_has_no_findings(self) -> None:
        self.healthy_brain()
        self.assertEqual(self.messages(), [])

    def test_no_brain_folder_checks_only_pointers(self) -> None:
        self.write("src/app.py", "x = 1\n")
        self.assertEqual(self.messages(), [])

    def test_a_missing_folder_and_a_missing_index_fail(self) -> None:
        self.healthy_brain()
        (self.root / ".brain" / "product" / "INDEX.md").unlink()
        for path in (self.root / ".brain" / "experience").iterdir():
            path.unlink()
        (self.root / ".brain" / "experience").rmdir()
        self.assertEqual(
            self.messages(),
            [
                (".brain/product/INDEX.md", "is missing", False),
                (".brain/experience", "folder is missing", False),
            ],
        )

    def test_the_index_and_the_folder_must_agree(self) -> None:
        self.healthy_brain()
        self.write(
            ".brain/product/glossary.md",
            "# Glossary\n\nStatus: Active\nSource: Owner\n",
        )
        index = self.root / ".brain" / "product" / "INDEX.md"
        index.write_text(
            index.read_text() + "- [Gone](gone.md) — x\n- [Web](https://x.io)\n"
        )
        self.assertEqual(
            self.messages(),
            [
                (".brain/product/glossary.md", "is not listed in INDEX.md", False),
                (
                    ".brain/product/INDEX.md",
                    "lists gone.md, which does not exist",
                    False,
                ),
                (
                    ".brain/product/INDEX.md",
                    "lists https://x.io, which does not exist",
                    False,
                ),
            ],
        )

    def test_every_file_needs_a_known_status(self) -> None:
        self.healthy_brain()
        self.doc("product", "plans.md", "# Plans\n")
        self.doc("product", "tiers.md", "# Tiers\n\nStatus: Draft\n")
        self.assertEqual(
            self.messages(),
            [
                (
                    ".brain/product/plans.md",
                    "has no Status line; use Active, Superseded, Deprecated",
                    False,
                ),
                (
                    ".brain/product/tiers.md",
                    "has status Draft; use Active, Superseded, Deprecated",
                    False,
                ),
            ],
        )

    def test_superseded_needs_a_link_to_an_existing_file(self) -> None:
        self.healthy_brain()
        self.write(".brain/decisions/0001-queue.md", ADR + "Supersedes: 0003\n")
        old = ADR.replace("Status: Active", "Status: Superseded")
        self.doc("decisions", "0002-old.md", old)
        self.doc(
            "decisions",
            "0003-older.md",
            old + "Superseded by: [0001](0001-queue.md)\n",
        )
        self.doc("decisions", "0004-oldest.md", old + "Superseded by: 0009-none.md\n")
        self.assertEqual(
            self.messages(),
            [
                (
                    ".brain/decisions/0002-old.md",
                    "is Superseded without a Superseded by: file",
                    False,
                ),
                (
                    ".brain/decisions/0004-oldest.md",
                    "is Superseded without a Superseded by: file",
                    False,
                ),
            ],
        )

    def test_an_adr_needs_rejected_alternatives(self) -> None:
        self.healthy_brain()
        self.doc("decisions", "0002-x.md", ADR.replace("## Rejected Alternatives", ""))
        self.assertEqual(
            self.messages(),
            [
                (
                    ".brain/decisions/0002-x.md",
                    "has no ## Rejected Alternatives section",
                    False,
                )
            ],
        )


class ExperienceTests(BrainTestCase):
    def test_an_entry_needs_the_three_labels_and_at_most_15_lines(self) -> None:
        self.healthy_brain()
        long_entry = EXPERIENCE.replace("**Rule:**", "Rule:") + "line\n" * 6
        self.doc("experience", "long.md", long_entry)
        found = self.messages()
        self.assertIn(
            (".brain/experience/long.md", "has no **Rule:** line", False), found
        )
        self.assertIn(
            (".brain/experience/long.md", "has 16 lines; the limit is 15", False), found
        )

    def test_stale_and_deprecated_entries_warn(self) -> None:
        self.healthy_brain()
        entry = EXPERIENCE.replace("Status: Active", "Status: Deprecated").replace(
            "src/app.py", "src/app.py, src/gone.py, src/**/*.py"
        )
        self.doc("experience", "old.md", entry)
        self.assertEqual(
            self.messages(),
            [
                (".brain/experience/old.md", "is Deprecated; delete it", True),
                (
                    ".brain/experience/old.md",
                    "applies to src/gone.py, which no longer exists",
                    True,
                ),
            ],
        )

    def test_too_many_entries_ask_for_consolidation(self) -> None:
        self.healthy_brain()
        for number in range(30):
            self.doc("experience", f"e{number}.md", EXPERIENCE)
        self.assertEqual(
            self.messages(),
            [
                (
                    ".brain/experience",
                    "has 31 entries; consolidate and prune to 30",
                    True,
                )
            ],
        )


class PointerTests(BrainTestCase):
    def test_pointers_must_reach_an_active_file_and_heading(self) -> None:
        self.healthy_brain()
        self.doc(
            "decisions",
            "0002-old.md",
            ADR.replace("Status: Active", "Status: Superseded")
            + "Superseded by: 0001-queue.md\n",
        )
        self.write(".brain/decisions/0001-queue.md", ADR + "Supersedes: 0002\n")
        lines = [
            "x = 1",
            "# @brain: decisions/0001-queue.md",
            "// @brain: product/refunds.md#refund-window-30-days.",
            "# @brain: decisions/0002-old.md",
            "# @brain: product/refunds.md#refund-window",
            "/* @brain: product/none.md */",
            "-- @brain: notes/x.md",
            "; @brain: decisions/../../src/app.py",
            "y = '# @brain: decisions/none.md'",
        ]
        self.write("src/app.py", "\n".join(lines) + "\n")
        self.assertEqual(
            self.messages(),
            [
                (
                    "src/app.py",
                    "@brain: decisions/0002-old.md is Superseded, not Active",
                    False,
                ),
                (
                    "src/app.py",
                    "@brain: product/refunds.md#refund-window "
                    "names no heading #refund-window",
                    False,
                ),
                ("src/app.py", "@brain: product/none.md does not exist", False),
                (
                    "src/app.py",
                    "@brain: notes/x.md is outside product/, decisions/, experience/",
                    False,
                ),
                (
                    "src/app.py",
                    "@brain: decisions/../../src/app.py does not exist",
                    False,
                ),
            ],
        )

    def test_a_pointer_to_a_file_without_status_names_the_gap(self) -> None:
        self.write(".brain/product/raw.md", "# Raw\n")
        self.assertEqual(
            brain_check.target_problem(self.root / ".brain", "product/raw.md"),
            "is missing a Status line, not Active",
        )

    def test_prose_brain_binary_and_vendored_files_are_not_scanned(self) -> None:
        self.healthy_brain()
        pointer = "# @brain: product/none.md\n"
        self.write("README.md", pointer)
        self.write(".brain/product/x.py", pointer)
        self.write("node_modules/pkg/index.js", pointer)
        (self.root / "image.bin").write_bytes(b"\0" + pointer.encode())
        self.assertEqual(self.messages(), [])

    def test_git_lists_files_when_it_can(self) -> None:
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write(".gitignore", "ignored.py\n")
        self.write("ignored.py", "# @brain: product/none.md\n")
        self.write("kept.py", "# @brain: product/none.md\n")
        self.assertEqual(
            brain_check.tracked_files(self.root), [".gitignore", "kept.py"]
        )

    def test_a_failed_git_call_falls_back_to_every_file(self) -> None:
        self.write("kept.py", "x = 1\n")
        error = subprocess.CalledProcessError(128, ["git"])
        with mock.patch.object(brain_check.subprocess, "run", side_effect=error):
            self.assertEqual(brain_check.tracked_files(self.root), ["kept.py"])


class AnchorTests(unittest.TestCase):
    def test_anchors_follow_github_rules(self) -> None:
        text = (
            "# Refunds\n## Refund window (30 days)\n## Notes\n## Notes ##\n"
            "```\n# Not a heading\n```\n"
        )
        self.assertEqual(
            brain_check.heading_anchors(text),
            {"refunds", "refund-window-30-days", "notes", "notes-1"},
        )


class MainTests(BrainTestCase):
    def run_main(self) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = brain_check.main(["--root", str(self.root)])
        return code, output.getvalue()

    def test_a_clean_brain_exits_0(self) -> None:
        self.healthy_brain()
        code, output = self.run_main()
        self.assertEqual((code, output), (0, "BRAIN_ITEMS=0\nBRAIN_WARNINGS=0\n"))

    def test_errors_exit_1_and_warnings_are_counted(self) -> None:
        self.healthy_brain()
        self.write("src/app.py", "x = 1\n# @brain: product/none.md\n")
        self.doc(
            "experience",
            "old.md",
            EXPERIENCE.replace("Status: Active", "Status: Deprecated"),
        )
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertEqual(
            output.splitlines(),
            [
                ".brain/experience/old.md:1: warning: is Deprecated; delete it",
                "src/app.py:2: error: @brain: product/none.md does not exist",
                "BRAIN_ITEMS=1",
                "BRAIN_WARNINGS=1",
            ],
        )


if __name__ == "__main__":
    unittest.main()
