"""The folder grouping: each connection kind, the limits, and the output."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "architecture-simplifier" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import arch_graph  # noqa: E402
import arch_groups  # noqa: E402
import arch_scan  # noqa: E402


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def plan(
    files: set[str],
    imports: dict[str, set[str]] | None = None,
    commits: list[set[str]] | None = None,
    limit: int = 10,
) -> arch_groups.FolderPlan:
    return arch_groups.plan_files("app", files, imports or {}, commits or [], limit)


def grouped(found: arch_groups.FolderPlan) -> list[tuple[str, ...]]:
    return [group.files for group in found.groups]


class ConnectionTests(unittest.TestCase):
    def test_files_that_import_each_other_form_a_group(self) -> None:
        found = plan({"cart.py", "price.py", "login.py"}, {"cart.py": {"price.py"}})
        self.assertEqual(grouped(found), [("cart.py", "price.py")])
        self.assertEqual(found.groups[0].links, {"imports": 1})
        self.assertEqual(found.loose, ("login.py",))

    def test_files_with_the_same_users_form_a_group(self) -> None:
        both = {"read.py", "write.py"}
        users = {"../a.py": both, "../b.py": both, "../c.py": {"login.py"}}
        found = plan(both | {"login.py"}, users)
        self.assertEqual(grouped(found), [("read.py", "write.py")])
        self.assertEqual(found.groups[0].links, {"same users": 1})

    def test_one_shared_user_is_not_enough(self) -> None:
        self.assertEqual(
            plan({"read.py", "write.py"}, {"../a.py": {"read.py", "write.py"}}).groups,
            (),
        )

    def test_files_that_change_together_form_a_group(self) -> None:
        together = [{"read.py", "write.py"}] * 3
        found = plan({"read.py", "write.py", "login.py"}, commits=together)
        self.assertEqual(found.groups[0].links, {"same commits": 1})
        self.assertEqual(plan({"read.py", "write.py"}, commits=together[:2]).groups, ())

    def test_sweeping_commits_do_not_count(self) -> None:
        sweep = {"read.py", "write.py"} | {f"../other{n}.py" for n in range(40)}
        self.assertEqual(plan({"read.py", "write.py"}, commits=[sweep] * 5).groups, ())

    def test_a_shared_name_prefix_links_files(self) -> None:
        files = {"user_card.ts", "user_card_menu.ts", "price.ts", "login.ts", "nav.ts"}
        found = plan(files)
        self.assertEqual(grouped(found), [("user_card.ts", "user_card_menu.ts")])
        self.assertEqual(found.groups[0].links, {"names": 1})

    def test_a_prefix_most_files_carry_says_nothing(self) -> None:
        self.assertEqual(plan({"arch_a.py", "arch_b.py", "arch_c.py"}).groups, ())

    def test_camel_case_names_split_into_words(self) -> None:
        self.assertEqual(
            arch_groups.name_words("UserCardMenu.tsx"), ["user", "card", "menu"]
        )


class PlanTests(unittest.TestCase):
    def test_no_group_passes_the_limit(self) -> None:
        files = {f"f{n}.py" for n in range(12)}
        chain = {f"f{n}.py": {f"f{n + 1}.py"} for n in range(11)}
        found = plan(files, chain, limit=4)
        self.assertTrue(found.groups)
        self.assertLessEqual(max(len(names) for names in grouped(found)), 4)

    def test_a_file_most_others_use_stays_shared(self) -> None:
        users = {f"f{n}.py" for n in range(8)}
        found = plan(users | {"types.py"}, {name: {"types.py"} for name in users})
        self.assertEqual(found.shared, ("types.py",))
        self.assertEqual(found.groups, ())

    def test_the_package_entry_file_never_moves(self) -> None:
        found = plan({"__init__.py", "cart.py"}, {"__init__.py": {"cart.py"}})
        self.assertEqual(found.groups, ())
        self.assertNotIn("__init__.py", found.loose + found.shared)
        self.assertEqual(found.count, 2)

    def test_the_result_does_not_depend_on_file_order(self) -> None:
        names = [f"f{n}.py" for n in range(9)]
        links = {f"f{n}.py": {f"f{(n + 3) % 9}.py"} for n in range(9)}
        forward = plan(set(names), links, limit=3)
        self.assertEqual(forward, plan(set(reversed(names)), links, limit=3))

    def test_a_label_names_the_shared_word_or_the_central_file(self) -> None:
        links = {"user_card.py": {"user_menu.py"}, "cart.py": {"price.py", "tax.py"}}
        files = {"user_card.py", "user_menu.py", "cart.py", "price.py", "tax.py"}
        found = plan(files, links)
        labels = [arch_groups.label(group, found.groups) for group in found.groups]
        self.assertEqual(labels, ["around cart.py", "user"])


class FolderTests(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()

    def run_cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = arch_groups.main(["--root", str(self.root), *args])
            except SystemExit as stop:
                code = int(stop.code or 0)
        return code, out.getvalue(), err.getvalue()

    def crowd(self) -> None:
        write(
            self.root,
            {f"app/tools/part{n}.py": f"import part{n ^ 1}\n" for n in range(12)},
        )
        write(self.root, {"app/main.py": "", "lib/other.py": ""})

    def test_bare_imports_between_scripts_count(self) -> None:
        self.crowd()
        code, out, _ = self.run_cli("--folder", "app/tools")
        self.assertEqual(code, 0)
        self.assertIn("app/tools/: 12 files (limit 10), 6 suggested groups", out)
        self.assertIn("part0.py part1.py", out)
        self.assertIn("ARCH_GROUPS=6", out)

    def test_without_a_folder_only_crowded_ones_are_listed(self) -> None:
        self.crowd()
        _, out, _ = self.run_cli()
        self.assertIn("app/tools/:", out)
        self.assertNotIn("lib/", out)
        self.assertIn("ARCH_GROUPS=0", self.run_cli("--limit", "12")[1])

    def test_json_holds_every_file_once(self) -> None:
        self.crowd()
        _, out, _ = self.run_cli("--folder", "app/tools", "--json")
        (found,) = json.loads(out)
        files = [name for group in found["groups"] for name in group["files"]]
        files += found["shared"] + found["loose"]
        self.assertEqual(len(files), 12)
        self.assertEqual(len(set(files)), 12)

    def test_wrong_input_is_an_error(self) -> None:
        self.crowd()
        for args in (("--folder", "missing"), ("--limit", "1"), ("--folder", "..")):
            with self.subTest(args=args):
                code, _, err = self.run_cli(*args)
                self.assertEqual(code, 2)
                self.assertIn("error:", err)

    def test_a_folder_outside_the_source_root_is_still_found(self) -> None:
        write(self.root, {"src/app.py": "", "tools/a.py": "import b\n"})
        write(self.root, {"tools/b.py": ""})
        _, out, _ = self.run_cli("--folder", "tools")
        self.assertIn("tools/: 2 files (limit 10), 1 suggested groups", out)

    def test_a_folder_without_source_says_so(self) -> None:
        self.crowd()
        write(self.root, {"docs/a.md": "# A\n"})
        _, out, _ = self.run_cli("--folder", "docs")
        self.assertIn("docs/: no Python, JavaScript, TypeScript or Go files", out)

    def test_commits_are_read_relative_to_the_scan(self) -> None:
        write(self.root, {"src/read.py": "", "src/write.py": "", "tool.py": ""})
        identity = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
        for command in (
            ["git", "init", "-q"],
            ["git", "add", "."],
            ["git", *identity, "commit", "-qm", "One", "--no-verify"],
        ):
            subprocess.run(command, cwd=self.root, check=True, capture_output=True)
        self.assertEqual(
            arch_groups.read_commits(self.root, "src", "."),
            [{"read.py", "write.py", "../tool.py"}],
        )

    def test_no_git_history_gives_no_commits(self) -> None:
        self.crowd()
        self.assertEqual(arch_groups.read_commits(self.root, ".", "app"), [])

    def test_the_audit_names_the_connected_files(self) -> None:
        self.crowd()
        scan = arch_scan.scan_repository(self.root)
        report = arch_graph.build_report_data(self.root, scan, use_git=False)
        issues = report["issues"]
        assert isinstance(issues, list)
        (crowded,) = [issue for issue in issues if issue["where"] == "app/tools/"]
        self.assertIn("Connected files: around part0.py (2)", crowded["suggestion"])
        self.assertIn("and 1 more.", crowded["suggestion"])


if __name__ == "__main__":
    unittest.main()
