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

import quality_replay  # noqa: E402


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            *args,
        ],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


class CopyCurrentTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.root = base / "project"
        self.dest = base / "copy"
        self.root.mkdir()
        self.dest.mkdir()

    def write(self, relative: str, text: str = "x\n") -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit_project(self) -> None:
        self.write("src/app.py", "VALUE = 1\n")
        self.write("vendor/fixtures/data.json", "{}\n")
        self.write("build/templates/page.html", "<p></p>\n")
        self.write(".gitignore", "*.log\n")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")

    def test_tracked_folders_the_gates_skip_are_still_copied(self) -> None:
        # Tests may read tracked fixtures under vendor/ or build/.
        self.commit_project()
        self.write("ignored.log")
        quality_replay.copy_current(self.root, self.dest)
        self.assertTrue((self.dest / "vendor/fixtures/data.json").is_file())
        self.assertTrue((self.dest / "build/templates/page.html").is_file())
        self.assertTrue((self.dest / "src/app.py").is_file())
        self.assertFalse((self.dest / "ignored.log").exists())

    def test_the_copy_has_the_project_history(self) -> None:
        self.commit_project()
        self.write("src/app.py", "VALUE = 2\n")
        self.write("src/new.py")
        (self.root / "build/templates/page.html").unlink()
        quality_replay.copy_current(self.root, self.dest)
        self.assertEqual(
            git(self.dest, "rev-parse", "HEAD"), git(self.root, "rev-parse", "HEAD")
        )
        self.assertEqual(
            sorted(git(self.dest, "status", "--porcelain").splitlines()),
            [" D build/templates/page.html", " M src/app.py", "?? src/new.py"],
        )
        self.assertEqual(
            (self.dest / "src/app.py").read_text(encoding="utf-8"), "VALUE = 2\n"
        )

    def test_a_copy_outside_git_still_holds_the_files(self) -> None:
        self.write("src/app.py")
        quality_replay.copy_current(self.root, self.dest)
        self.assertTrue((self.dest / "src/app.py").is_file())
        self.assertFalse((self.dest / ".git").exists())


if __name__ == "__main__":
    unittest.main()
