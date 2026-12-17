from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "code-discipline" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import diff_scope  # noqa: E402
import gate_folder_size  # noqa: E402
import quality_config  # noqa: E402
import source_files  # noqa: E402
from gate_types import GateOutcome  # noqa: E402

LIMIT = 3


class FolderSizeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *arguments: str) -> None:
        subprocess.run(
            ["git", "-C", str(self.root), *arguments], check=True, capture_output=True
        )

    def write(self, folder: str, *names: str) -> None:
        for name in names:
            path = self.root / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"NAME = {name!r}\n", encoding="utf-8")

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base", "--no-verify")

    def judge(
        self,
        changes: diff_scope.ChangeSet | None = None,
        source: dict[str, Any] | None = None,
        flat: tuple[str, ...] = (),
    ) -> GateOutcome:
        files = source_files.discover_source_files(self.root, source or {})
        scope = changes or diff_scope.local_changes(self.root)
        return gate_folder_size.evaluate_folder_size(
            self.root, files, scope, LIMIT, source or {}, flat
        )

    def whole(self, **options: Any) -> GateOutcome:
        return self.judge(diff_scope.repository_changes(), **options)


def found(outcome: GateOutcome) -> list[tuple[str, str]]:
    return [(item.path, item.value) for item in outcome.items]


class RepositoryScopeTests(FolderSizeTestCase):
    def test_every_folder_over_the_limit_fails_fullest_first(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "d.py")
        self.write("web", "a.ts", "b.ts", "c.ts", "d.ts", "e.ts")
        self.write("lib", "a.py", "b.py", "c.py")
        outcome = self.whole()
        self.assertEqual(outcome.status, "fail")
        self.assertEqual(found(outcome), [("web/", "5"), ("app/", "4")])
        self.assertEqual(outcome.summary, "Folders over 3 source files: 2 of 3.")
        self.assertEqual(outcome.details[0], "web/: source files 5 (limit 3)")

    def test_folders_at_the_limit_pass(self) -> None:
        self.write("app", "a.py", "b.py", "c.py")
        outcome = self.whole()
        self.assertEqual(outcome.status, "pass")
        self.assertEqual(outcome.summary, "Folders at or below 3 source files: 1 of 1.")
        self.assertEqual(
            outcome.measurements, {"max_files": LIMIT, "folders_checked": 1}
        )

    def test_files_in_sub_folders_count_for_their_own_folder(self) -> None:
        for folder in ("app", "app/cart", "app/users"):
            self.write(folder, "a.py", "b.py", "c.py")
        self.assertEqual(self.whole().status, "pass")

    def test_the_root_folder_is_named(self) -> None:
        self.write(".", "a.py", "b.py", "c.py", "d.py")
        self.assertEqual(found(self.whole()), [("./", "4")])

    def test_files_with_a_fixed_place_are_not_counted(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "__init__.py", "__main__.py")
        self.write("web", "a.ts", "b.ts", "c.ts", "index.ts", "vite.config.ts")
        self.write("web", "a.test.ts", "test_b.py", "notes.md", "style.css")
        self.write("app/migrations", *(f"000{n}_x.py" for n in range(9)))
        self.write("alembic/versions", *(f"{n}_x.py" for n in range(9)))
        self.assertEqual(self.whole().status, "pass")

    def test_project_settings_decide_what_is_counted(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "d.py")
        self.assertEqual(self.whole(flat=("app",)).status, "pass")
        self.assertEqual(self.whole(flat=("other",)).status, "fail")
        source = {"exclude": ["app/d.py"]}
        self.assertEqual(self.whole(source=source).status, "pass")


class ChangeScopeTests(FolderSizeTestCase):
    def test_a_new_file_that_crosses_the_limit_fails(self) -> None:
        self.write("app", "a.py", "b.py", "c.py")
        self.commit()
        self.write("app", "d.py")
        outcome = self.judge()
        self.assertEqual(found(outcome), [("app/", "4 (was 3)")])
        self.assertEqual(
            outcome.summary,
            "1 of 1 changed folder crossed or grew past 3 source files.",
        )

    def test_a_full_folder_fails_only_when_it_grows(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "d.py", "e.py")
        self.commit()
        (self.root / "app/a.py").write_text("NAME = 'edited'\n", encoding="utf-8")
        outcome = self.judge()
        self.assertEqual(outcome.status, "pass")
        self.assertEqual(
            outcome.details,
            [
                "app/ is over the limit (5 source files, limit 3) "
                "but the change did not add to it."
            ],
        )
        self.write("app", "f.py")
        self.assertEqual(found(self.judge()), [("app/", "6 (was 5)")])

    def test_replacing_a_file_does_not_grow_the_folder(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "d.py")
        self.commit()
        (self.root / "app/a.py").unlink()
        self.write("app", "other.py")
        self.assertEqual(self.judge().status, "pass")

    def test_folders_the_change_did_not_touch_stay_out(self) -> None:
        self.write("old", "a.py", "b.py", "c.py", "d.py")
        self.write("app", "a.py")
        self.commit()
        self.write("app", "b.py")
        outcome = self.judge()
        self.assertEqual((outcome.status, outcome.details), ("pass", []))
        self.assertEqual(outcome.measurements["folders_checked"], 1)

    def test_files_can_move_out_of_a_full_folder(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "d.py", "e.py", "f.py")
        self.commit()
        (self.root / "app/cart").mkdir()
        (self.root / "app/a.py").rename(self.root / "app/cart/a.py")
        for stage in (False, True):
            with self.subTest(staged=stage):
                if stage:
                    self.git("add", "-A")
                self.assertEqual(self.judge().status, "pass")

    def test_a_renamed_folder_is_judged_as_the_folder_it_was(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "d.py")
        self.commit()
        (self.root / "app").rename(self.root / "shop")
        for stage in (False, True):
            with self.subTest(staged=stage):
                if stage:
                    self.git("add", "-A")
                self.assertEqual(self.judge().status, "pass")
        self.write("shop", "e.py")
        self.assertEqual(found(self.judge()), [("shop/", "5 (was 4)")])

    def test_merging_two_folders_past_the_limit_fails(self) -> None:
        self.write("app", "a.py", "b.py")
        self.write("lib", "c.py", "d.py")
        self.commit()
        for name in ("c.py", "d.py"):
            (self.root / "lib" / name).rename(self.root / "app" / name)
        self.assertEqual(found(self.judge()), [("app/", "4 (was 2)")])

    def test_a_test_file_that_becomes_source_counts_as_added(self) -> None:
        self.write("app", "a.py", "b.py", "c.py", "test_d.py")
        self.commit()
        self.git("mv", "app/test_d.py", "app/d.py")
        self.assertEqual(found(self.judge()), [("app/", "4 (was 3)")])

    def test_commit_scope_and_unusual_names(self) -> None:
        self.write("café", "a.py", "b.py", "c.py")
        self.commit()
        self.write("café", "naïve.py")
        self.commit()
        outcome = self.judge(diff_scope.commit_changes(self.root))
        self.assertEqual(found(outcome), [("café/", "4 (was 3)")])


class SettingTests(unittest.TestCase):
    def test_flat_folders_come_from_the_project_file(self) -> None:
        self.assertEqual(quality_config.flat_folders({}), [])
        config = {"folder_size": {"flat": ["web/pages"]}}
        self.assertEqual(quality_config.flat_folders(config), ["web/pages"])

    def test_a_wrong_setting_is_refused(self) -> None:
        for section in ("app", {"flat": "app"}, {"flat": [1]}):
            with self.subTest(section=section):
                with self.assertRaisesRegex(ValueError, "folder_size.flat"):
                    quality_config.flat_folders({"folder_size": section})


if __name__ == "__main__":
    unittest.main()
