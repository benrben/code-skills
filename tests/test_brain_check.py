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

    def test_an_index_may_use_dot_links(self) -> None:
        self.healthy_brain()
        self.write(".brain/product/INDEX.md", "- [Refunds](./refunds.md) — summary\n")
        self.assertEqual(self.messages(), [])

    def test_a_record_that_is_not_utf_8_does_not_stop_the_check(self) -> None:
        self.healthy_brain()
        for name in ("decisions/0001-queue.md", "product/INDEX.md"):
            path = self.root / ".brain" / name
            path.write_bytes(path.read_bytes() + b"caf\xe9\n")
        self.assertEqual(self.messages(), [])

    def test_a_link_on_an_active_decision_names_the_full_path(self) -> None:
        self.healthy_brain()
        self.doc("decisions", "0002-b.md", ADR.replace("0001", "0002"))
        text = ADR.replace("Date:", "Superseded by: 0002-b.md\nDate:")
        self.write(".brain/decisions/0001-queue.md", text)
        self.assertIn(
            (
                ".brain/decisions/0001-queue.md",
                "only Superseded decisions can point to successors",
                False,
            ),
            self.messages(),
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

    def test_a_jsx_comment_is_a_pointer_too(self) -> None:
        self.healthy_brain()
        self.write("src/Cart.tsx", "<div>\n  {/* @brain: product/none.md */}\n</div>\n")
        self.assertEqual(
            self.messages(),
            [("src/Cart.tsx", "@brain: product/none.md does not exist", False)],
        )

    def test_lines_are_counted_as_git_counts_them(self) -> None:
        self.write("src/app.py", "x = 1\n\f\ny = 2\n# @brain: product/none.md\n")
        with mock.patch.object(brain_check.subprocess, "run", side_effect=OSError):
            findings = brain_check.check(self.root)
        self.assertEqual([found.line for found in findings], [4])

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


class BlindSpotTests(BrainTestCase):
    """Faults the check once reported as a clean brain."""

    def setUp(self) -> None:
        super().setUp()
        self.healthy_brain()

    def test_a_product_rule_for_a_deleted_folder_warns(self) -> None:
        scoped = PRODUCT.replace(
            "Source:", "Applies to: src/, src/gone/, lib/*.py\nSource:"
        )
        self.doc("product", "tiers.md", scoped)
        message = "applies to src/gone/, which no longer exists"
        self.assertEqual(self.messages(), [(".brain/product/tiers.md", message, True)])

    def test_a_decision_for_a_missing_file_warns_only_while_active(self) -> None:
        scoped = ADR.replace("Date:", "Applies to: src/gone.py\nDate:")
        self.doc("decisions", "0002-new.md", scoped + "Supersedes: 0003\n")
        old = scoped.replace("Status: Active", "Status: Superseded")
        self.doc("decisions", "0003-old.md", old + "Superseded by: 0002-new.md\n")
        message = "applies to src/gone.py, which no longer exists"
        self.assertEqual(
            self.messages(), [(".brain/decisions/0002-new.md", message, True)]
        )

    def test_a_broken_link_between_records_fails(self) -> None:
        links = (
            "\nSee [queue](../decisions/0001-queue.md#context), [gone](<old.md>),\n"
            "[lost](../decisions/0009-lost.md#why), [code](../../src/none.py),\n"
            "[web](https://x.io/.brain/a.md), `[x](sample.md)` and [top](#rules).\n"
            "```\n[example](example.md)\n```\n[ref]: ../experience/none.md\n"
        )
        self.doc("product", "tiers.md", PRODUCT + links)
        label = ".brain/product/tiers.md"
        self.assertEqual(
            self.messages(),
            [
                (label, "links to old.md, which does not exist", False),
                (
                    label,
                    "links to ../decisions/0009-lost.md, which does not exist",
                    False,
                ),
                (label, "links to ../experience/none.md, which does not exist", False),
            ],
        )

    def test_a_broken_link_from_the_docs_into_the_brain_fails(self) -> None:
        self.write(
            "docs/guide.md",
            "[ok](../.brain/product/refunds.md)\n[home](/.brain/product/none.md)\n"
            "[gone](../.brain/product/no%20ne.md)\n[other](missing.md)\n",
        )
        self.write("node_modules/pkg/README.md", "[x](../../.brain/product/none.md)\n")
        with mock.patch.object(brain_check.subprocess, "run", side_effect=OSError):
            found = [str(finding) for finding in brain_check.check(self.root)]
        self.assertEqual(
            found,
            [
                "docs/guide.md:2: error: "
                "links to /.brain/product/none.md, which does not exist",
                "docs/guide.md:3: error: "
                "links to ../.brain/product/no%20ne.md, which does not exist",
            ],
        )

    def test_an_index_cannot_retire_an_active_record(self) -> None:
        index = self.root / ".brain" / "decisions" / "INDEX.md"
        for summary in (
            "Superseded by 0009",
            "deprecated",
            "**Superseded**",
            "Deprecated: old queue",
        ):
            with self.subTest(summary=summary):
                index.write_text(f"# Decisions\n\n- [Q](0001-queue.md) — {summary}\n")
                word = "Superseded" if "uperseded" in summary else "Deprecated"
                message = f"calls 0001-queue.md {word}, but its status is Active"
                self.assertEqual(
                    self.messages(), [(".brain/decisions/INDEX.md", message, False)]
                )

    def test_an_index_summary_may_mention_retired_things(self) -> None:
        index = self.root / ".brain" / "decisions" / "INDEX.md"
        for summary in (
            "why the superseded queue lost",
            "Superseded orders stay readable",
            "Deprecated endpoints answer 410",
        ):
            with self.subTest(summary=summary):
                index.write_text(f"- [Q](0001-queue.md) — {summary}\n")
                self.assertEqual(self.messages(), [])

    def test_a_retired_record_may_say_so_in_the_index(self) -> None:
        old = ADR.replace("Status: Active", "Status: Superseded")
        self.write(
            ".brain/decisions/0002-old.md", old + "Superseded by: 0001-queue.md\n"
        )
        self.write(".brain/decisions/0001-queue.md", ADR + "Supersedes: 0002\n")
        index = self.root / ".brain" / "decisions" / "INDEX.md"
        index.write_text(
            "- [Q](0001-queue.md) — one queue\n- [O](0002-old.md) — Superseded by 0001\n"
        )
        self.assertEqual(self.messages(), [])

    def test_a_record_outside_the_three_folders_fails(self) -> None:
        self.write(".brain/README.md", "# How this brain works\n")
        self.write(".brain/0003-loose.md", ADR)
        self.write(".brain/decisions/2026/0002-hidden.md", "no status\n")
        self.write(".brain/notes/rule.md", PRODUCT)
        message = (
            "is never read there; move it directly into "
            "product/, decisions/, experience/"
        )
        self.assertEqual(
            self.messages(),
            [
                (".brain/0003-loose.md", message, False),
                (".brain/decisions/2026/0002-hidden.md", message, False),
                (".brain/notes/rule.md", message, False),
            ],
        )


class LookupTests(BrainTestCase):
    def lookup(self, *paths: str) -> list[str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = brain_check.main(["--root", str(self.root), "--for-path", *paths])
        self.assertEqual(code, 0)
        return output.getvalue().splitlines()

    def test_each_record_shows_its_summary_and_why_it_matched(self) -> None:
        self.healthy_brain()
        self.write(
            "src/app.py", "x = 1\n# @brain: product/refunds.md#refund-window-30-days\n"
        )
        index = self.root / ".brain" / "experience" / "INDEX.md"
        index.write_text("- [CI clock](ci-clock.md) — when a date test fails in CI\n")
        self.assertEqual(
            self.lookup("src/app.py"),
            [
                "experience/ci-clock.md — when a date test fails in CI",
                "  Applies to: src/app.py",
                "product/refunds.md#refund-window-30-days — summary",
                "  @brain: src/app.py:2",
            ],
        )

    def test_a_record_for_many_files_names_the_first_three(self) -> None:
        self.healthy_brain()
        wide = EXPERIENCE.replace("src/app.py", "src/")
        self.write(".brain/experience/ci-clock.md", wide)
        names = [f"src/{letter}.py" for letter in "abcde"]
        for name in names:
            self.write(name, "x = 1\n")
        self.assertEqual(
            self.lookup(*names),
            [
                "experience/ci-clock.md — summary",
                "  Applies to: src/ (src/a.py, src/b.py, src/c.py and 2 more)",
            ],
        )

    def test_a_record_missing_from_its_index_shows_its_title(self) -> None:
        self.healthy_brain()
        (self.root / ".brain" / "experience" / "INDEX.md").unlink()
        self.assertEqual(
            self.lookup("src/app.py")[0], "experience/ci-clock.md — CI clock"
        )

    def test_a_pointer_to_an_unusable_record_says_so(self) -> None:
        self.healthy_brain()
        self.write("src/b.py", "# @brain: product/none.md\n")
        self.assertEqual(
            self.lookup("src/b.py"),
            ["product/none.md — does not exist", "  @brain: src/b.py:1"],
        )

    def test_the_three_silent_cases_are_told_apart(self) -> None:
        self.healthy_brain()
        self.write("src/b.py", "x = 1\n")
        self.assertEqual(self.lookup("src/b.py"), ["note: no record covers src/b.py"])
        missing = "note: src/ap.py does not exist; check the spelling unless it is new"
        self.assertEqual(
            self.lookup("src/ap.py"), [missing, "note: no record covers src/ap.py"]
        )
        self.assertEqual(
            self.lookup("src/app.py", "src/ap.py")[2:],
            [missing, "note: no record covers src/ap.py"],
        )
        (self.root / ".brain").rename(self.root / "elsewhere")
        self.assertEqual(
            self.lookup("src/b.py"),
            [f"note: {self.root} has no .brain/ folder; check --root"],
        )

    def test_a_new_file_gets_the_records_that_cover_its_folder(self) -> None:
        self.healthy_brain()
        wide = EXPERIENCE.replace("src/app.py", "src/")
        self.write(".brain/experience/ci-clock.md", wide)
        lines = self.lookup("src/new.py")
        self.assertEqual(lines[0], "experience/ci-clock.md — summary")
        self.assertIn("src/new.py does not exist", lines[-1])

    def test_a_folder_finds_the_records_that_cover_it(self) -> None:
        self.healthy_brain()
        wide = EXPERIENCE.replace("src/app.py", "src/")
        self.write(".brain/experience/ci-clock.md", wide)
        self.assertEqual(
            self.lookup("src"),
            [
                "experience/ci-clock.md — summary",
                "  Applies to: src/",
                "note: src/ is a folder; pass the files you will change",
            ],
        )

    def test_a_scope_covers_the_files_its_author_meant(self) -> None:
        cases = {
            "app/[id]/page.tsx": "app/[id]/page.tsx",
            "app/[id]/": "app/[id]/page.tsx",
            "./src/pay/refund.py": "src/pay/refund.py",
            "src/pay": "src/pay/refund.py",
            "./": "src/pay/refund.py",
            ".": "src/pay/refund.py",
        }
        for scope, path in cases.items():
            with self.subTest(scope=scope):
                self.healthy_brain()
                self.write(path, "x = 1\n")
                record = EXPERIENCE.replace("src/app.py", scope)
                self.write(".brain/experience/ci-clock.md", record)
                self.assertEqual(
                    self.lookup(path)[:2],
                    [
                        "experience/ci-clock.md — summary",
                        f"  Applies to: {scope}"
                        + ("" if scope == path else f" ({path})"),
                    ],
                )

    def test_a_scope_does_not_cover_a_neighbour(self) -> None:
        self.healthy_brain()
        self.write("src/payments.py", "x = 1\n")
        self.write("src/pay/refund.py", "x = 1\n")
        record = EXPERIENCE.replace("src/app.py", "src/pay")
        self.write(".brain/experience/ci-clock.md", record)
        self.assertEqual(
            self.lookup("src/payments.py"), ["note: no record covers src/payments.py"]
        )

    def test_a_record_that_is_not_utf_8_is_still_found(self) -> None:
        self.healthy_brain()
        record = self.root / ".brain" / "experience" / "ci-clock.md"
        record.write_bytes(record.read_bytes() + b"caf\xe9\n")
        self.assertEqual(
            self.lookup("src/app.py")[0], "experience/ci-clock.md — summary"
        )

    def test_a_path_outside_the_project_is_refused(self) -> None:
        self.healthy_brain()
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as stopped:
                brain_check.main(["--root", str(self.root), "--for-path", "../x.py"])
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("x.py", errors.getvalue())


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

    def test_a_project_without_a_brain_says_so(self) -> None:
        self.write("src/app.py", "x = 1\n")
        code, output = self.run_main()
        note = f"note: {self.root} has no .brain/ folder; check --root"
        self.assertEqual(code, 0)
        self.assertEqual(
            output.splitlines(), [note, "BRAIN_ITEMS=0", "BRAIN_WARNINGS=0"]
        )

    def test_a_root_that_does_not_exist_is_refused(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as stopped:
                brain_check.main(["--root", str(self.root / "gone")])
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("gone is not a folder", errors.getvalue())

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
