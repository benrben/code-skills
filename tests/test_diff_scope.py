from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "code-discipline" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import diff_scope  # noqa: E402


def git(root: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *arguments],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def make_repository(root: Path) -> None:
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    git(root, "config", "commit.gpgsign", "false")


class ParseUnifiedDiffTests(unittest.TestCase):
    def test_added_lines_use_new_file_numbers_and_removed_text_is_kept(self):
        diff = "\n".join(
            [
                "diff --git a/app.py b/app.py",
                "index 1..2 100644",
                "--- a/app.py",
                "+++ b/app.py",
                "@@ -2 +2,2 @@ def run():",
                "-    return old()",
                "+    value = new()",
                "+    return value",
                "@@ -9,0 +11 @@",
                "+extra = 1",
            ]
        )
        changes = dict(diff_scope.parse_unified_diff(diff))
        change = changes["app.py"]
        self.assertEqual(change.added, frozenset({2, 3, 11}))
        self.assertEqual(change.removed, ("    return old()",))
        self.assertFalse(change.is_new)
        self.assertIsNone(change.old_path)

    def test_removed_line_that_looks_like_a_header_stays_removed_text(self):
        diff = "\n".join(
            [
                "diff --git a/notes.md b/notes.md",
                "--- a/notes.md",
                "+++ b/notes.md",
                "@@ -1 +1 @@",
                "--- old heading",
                "+++ new heading",
            ]
        )
        change = dict(diff_scope.parse_unified_diff(diff))["notes.md"]
        self.assertEqual(change.removed, ("-- old heading",))
        self.assertEqual(change.added, frozenset({1}))

    def test_new_deleted_renamed_and_binary_files(self):
        diff = "\n".join(
            [
                "diff --git a/new.py b/new.py",
                "new file mode 100644",
                "--- /dev/null",
                "+++ b/new.py",
                "@@ -0,0 +1,2 @@",
                "+a = 1",
                "+b = 2",
                "diff --git a/gone.py b/gone.py",
                "deleted file mode 100644",
                "--- a/gone.py",
                "+++ /dev/null",
                "@@ -1 +0,0 @@",
                "-x = 1",
                "diff --git a/old.py b/moved.py",
                "similarity index 90%",
                "rename from old.py",
                "rename to moved.py",
                "--- a/old.py",
                "+++ b/moved.py",
                "@@ -1 +1 @@",
                "-x = 1",
                "+x = 2",
                "diff --git a/logo.png b/logo.png",
                "Binary files a/logo.png and b/logo.png differ",
            ]
        )
        changes = dict(diff_scope.parse_unified_diff(diff))
        self.assertTrue(changes["new.py"].is_new)
        self.assertTrue(changes["new.py"].all_lines)
        self.assertEqual(changes["moved.py"].old_path, "old.py")
        self.assertEqual(changes["moved.py"].added, frozenset({1}))
        self.assertTrue(changes["logo.png"].all_lines)
        self.assertTrue(diff_scope._deleted(changes["gone.py"]))


class ChangeSetTests(unittest.TestCase):
    def test_repository_scope_includes_every_line(self):
        changes = diff_scope.repository_changes()
        self.assertFalse(changes.incremental)
        self.assertTrue(changes.includes("any.py"))
        self.assertTrue(changes.is_added("any.py", 40))
        self.assertTrue(changes.touches("any.py", 1, 2))
        self.assertEqual(changes.added_lines("any.py", 3), frozenset({1, 2, 3}))
        self.assertIsNone(changes.base_text(Path("."), "any.py"))

    def test_incremental_scope_limits_lines_and_files(self):
        change = diff_scope.FileChange("a.py", frozenset({5, 6}), ("old",))
        changes = diff_scope.ChangeSet(
            diff_scope.LOCAL_CHANGES, "abc", {"a.py": change}
        )
        self.assertTrue(changes.incremental)
        self.assertEqual(changes.paths, ("a.py",))
        self.assertFalse(changes.includes("b.py"))
        self.assertTrue(changes.is_added("a.py", 5))
        self.assertFalse(changes.is_added("a.py", 4))
        self.assertFalse(changes.is_added("b.py", 5))
        self.assertTrue(changes.touches("a.py", 1, 5))
        self.assertFalse(changes.touches("a.py", 7, 9))
        self.assertFalse(changes.touches("b.py", 1, 9))
        self.assertEqual(changes.added_lines("a.py", 10), frozenset({5, 6}))
        self.assertEqual(changes.added_lines("b.py", 10), frozenset())
        self.assertEqual(list(changes.removed_text()), [("a.py", "old")])

    def test_whole_file_change_touches_every_line(self):
        change = diff_scope.FileChange("n.py", is_new=True, all_lines=True)
        changes = diff_scope.ChangeSet(diff_scope.COMMIT, None, {"n.py": change})
        self.assertTrue(changes.is_new_file("n.py"))
        self.assertTrue(changes.is_added("n.py", 99))
        self.assertTrue(changes.touches("n.py", 3, 4))
        self.assertEqual(changes.added_lines("n.py", 2), frozenset({1, 2}))


class GitChangeSetTests(unittest.TestCase):
    def test_local_changes_collect_lines_untracked_files_and_base_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_repository(root)
            (root / "app.py").write_text("a = 1\nb = 2\nc = 3\n")
            (root / "old.py").write_text("gone = True\n")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "base")
            (root / "app.py").write_text("a = 1\nb = 20\nc = 3\nd = 4\n")
            (root / "old.py").unlink()
            (root / "fresh.py").write_text("x = 1\ny = 2\n")

            changes = diff_scope.local_changes(root)

            self.assertEqual(changes.kind, diff_scope.LOCAL_CHANGES)
            self.assertIsNotNone(changes.base)
            self.assertEqual(changes.paths, ("app.py", "fresh.py"))
            self.assertEqual(changes.files["app.py"].added, frozenset({2, 4}))
            self.assertEqual(changes.files["app.py"].removed, ("b = 2",))
            self.assertTrue(changes.is_new_file("fresh.py"))
            self.assertEqual(changes.deleted, frozenset({"old.py"}))
            self.assertEqual(changes.base_text(root, "app.py"), "a = 1\nb = 2\nc = 3\n")
            self.assertIsNone(changes.base_text(root, "fresh.py"))

    def test_local_changes_without_any_commit_treat_files_as_new(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_repository(root)
            (root / "a.py").write_text("x = 1\n")
            git(root, "add", "a.py")
            (root / "b.py").write_text("y = 1\n")

            changes = diff_scope.local_changes(root)

            self.assertIsNone(changes.base)
            self.assertEqual(changes.paths, ("a.py", "b.py"))
            self.assertTrue(changes.is_new_file("a.py"))
            self.assertTrue(changes.is_added("b.py", 1))

    def test_commit_changes_compare_with_first_parent_and_root_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_repository(root)
            (root / "a.py").write_text("x = 1\n")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "first")
            first = diff_scope.commit_changes(root, "HEAD")
            self.assertIsNone(first.base)
            self.assertTrue(first.is_new_file("a.py"))

            (root / "a.py").write_text("x = 2\nz = 3\n")
            git(root, "commit", "-q", "-am", "second")
            second = diff_scope.commit_changes(root)
            self.assertEqual(second.kind, diff_scope.COMMIT)
            self.assertEqual(second.files["a.py"].added, frozenset({1, 2}))
            self.assertEqual(second.base_text(root, "a.py"), "x = 1\n")

    def test_unknown_commit_and_git_errors_raise_value_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_repository(root)
            with self.assertRaises(ValueError):
                diff_scope.commit_changes(root, "missing-ref")
            with self.assertRaises(ValueError):
                diff_scope._git(root, ["diff", "not-a-revision"])

    def test_git_show_returns_none_for_missing_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_repository(root)
            (root / "a.py").write_text("x = 1\n")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "first")
            self.assertIsNone(diff_scope.git_show(root, "HEAD", "missing.py"))
            self.assertEqual(diff_scope.git_show(root, "HEAD", "a.py"), "x = 1\n")


class GitSettingsTests(unittest.TestCase):
    """The user's git settings must not change which files a change touches."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        make_repository(self.root)
        (self.root / "b").mkdir()
        (self.root / "b" / "app.py").write_text("x = 1\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "base")

    def edited_paths(self, *setting: str) -> list[tuple[str, ...]]:
        git(self.root, "config", *setting)
        (self.root / "b" / "app.py").write_text("x = 1\ny = 2\n")
        local = diff_scope.local_changes(self.root)
        self.assertEqual(local.files[local.paths[0]].added, frozenset({2}))
        git(self.root, "commit", "-q", "-am", "edit")
        return [local.paths, diff_scope.commit_changes(self.root).paths]

    def test_mnemonic_prefixes_do_not_change_paths(self):
        paths = self.edited_paths("diff.mnemonicPrefix", "true")
        self.assertEqual(paths, [("b/app.py",)] * 2)

    def test_missing_prefixes_do_not_shorten_paths(self):
        paths = self.edited_paths("diff.noprefix", "true")
        self.assertEqual(paths, [("b/app.py",)] * 2)

    def test_text_conversion_does_not_change_line_numbers(self):
        attributes = self.root / ".git" / "info" / "attributes"
        attributes.parent.mkdir(exist_ok=True)
        attributes.write_text("*.py diff=numbered\n")
        paths = self.edited_paths("diff.numbered.textconv", "tail -n 1")
        self.assertEqual(paths, [("b/app.py",)] * 2)


class CheckoutShapeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "origin"
        self.root.mkdir()
        make_repository(self.root)
        (self.root / "a.py").write_text("x = 1\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "one")
        (self.root / "b.py").write_text("y = 1\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "two")

    def test_a_shallow_clone_does_not_make_every_file_new(self):
        clone = self.root.parent / "clone"
        source = self.root.resolve().as_uri()
        git(self.root, "clone", "-q", "--depth", "1", source, str(clone))
        with self.assertRaisesRegex(ValueError, "parent.*git fetch --deepen=1"):
            diff_scope.commit_changes(clone)
        git(clone, "fetch", "-q", "--deepen=1")
        self.assertEqual(diff_scope.commit_changes(clone).paths, ("b.py",))

    def test_a_lone_carriage_return_puts_the_whole_file_in_scope(self):
        (self.root / "a.py").write_bytes(b"x = 1\n# a\rb = 2\nz = 3\n")
        (self.root / "b.py").write_bytes(b"y = 1\r\nz = 2\r\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "three")
        with (self.root / "a.py").open("ab") as handle:
            handle.write(b"q = 4\n")
        with (self.root / "b.py").open("ab") as handle:
            handle.write(b"q = 4\r\n")
        changes = diff_scope.local_changes(self.root)
        # Python and most tools count five lines here, and git counts four.
        self.assertTrue(changes.is_added("a.py", 5))
        self.assertEqual(changes.files["b.py"].added, frozenset({3}))
        self.assertFalse(changes.files["b.py"].all_lines)
        git(self.root, "commit", "-q", "-am", "four")
        self.assertTrue(diff_scope.commit_changes(self.root).is_added("a.py", 5))


class PackageRootTests(unittest.TestCase):
    """``--root`` may name one package inside a larger repository."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.top = Path(directory.name)
        make_repository(self.top)
        self.package = self.top / "pkg"
        self.package.mkdir()
        for name in ("calc.py", "gone.py", "old.py", "new\nline.py"):
            (self.package / name).write_text(f"name = {name!r}\nb = 2\nc = 3\n")
        (self.top / "outside.py").write_text("o = 1\n")
        git(self.top, "add", ".")
        git(self.top, "commit", "-q", "-m", "base")
        with (self.package / "calc.py").open("a") as handle:
            handle.write("d = 4\n")
        (self.package / "gone.py").unlink()
        (self.package / "old.py").rename(self.package / "moved.py")
        (self.top / "outside.py").write_text("o = 2\n")

    def check(self, changes: diff_scope.ChangeSet) -> None:
        self.assertEqual(changes.paths, ("calc.py", "moved.py"))
        self.assertEqual(changes.files["calc.py"].added, frozenset({4}))
        self.assertEqual(changes.deleted, frozenset({"gone.py"}))
        self.assertEqual(changes.base_path("moved.py"), "old.py")
        self.assertEqual(
            changes.base_text(self.package, "calc.py"),
            "name = 'calc.py'\nb = 2\nc = 3\n",
        )
        self.assertIn("old.py", changes.base_text(self.package, "moved.py") or "")

    def test_local_changes_use_paths_from_the_package(self):
        git(self.top, "add", "-A")
        self.check(diff_scope.local_changes(self.package))

    def test_untracked_files_use_paths_from_the_package(self):
        (self.package / "fresh.py").write_text("f = 1\n")
        (self.top / "fresh_outside.py").write_text("f = 1\n")
        changes = diff_scope.local_changes(self.package)
        self.assertTrue(changes.is_new_file("fresh.py"))
        self.assertNotIn("fresh_outside.py", " ".join(changes.paths))

    def test_commit_changes_use_paths_from_the_package(self):
        git(self.top, "add", "-A")
        git(self.top, "commit", "-q", "-m", "edit")
        self.check(diff_scope.commit_changes(self.package))

    def test_move_into_the_package_is_a_new_file_there(self):
        git(self.top, "mv", "outside.py", "pkg/inside.py")
        changes = diff_scope.local_changes(self.package)
        self.assertTrue(changes.is_new_file("inside.py"))


if __name__ == "__main__":
    unittest.main()
