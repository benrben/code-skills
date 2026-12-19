"""The five scanner mistakes found in a real audit, each pinned by a test.

1. A third-party import (``alembic.runtime``) was read as the local ``runtime/``.
2. A top-level file that packages import was grouped with the entry points.
3. Imports inside functions closed cycles that cannot break loading.
4. The project's own layer rules were never named.
5. Git coupling read too little history and said "unknown" without a reason.
   With more history, a module in nearly every commit paired with everything,
   so a pair must also change together more often than chance predicts.
"""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_architecture_simplifier import SCRIPTS, _write

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import arch_analyze  # noqa: E402
import arch_graph  # noqa: E402
import arch_groups  # noqa: E402
import arch_scan  # noqa: E402


def _report(root: Path, use_git: bool = False) -> dict[str, object]:
    return arch_graph.build_report_data(
        root, arch_scan.scan_repository(root), use_git=use_git
    )


def _imports(root: Path) -> dict[str, tuple[str, ...]]:
    return {f.rel_path: f.imports for f in arch_scan.scan_repository(root).files}


class ThirdPartyNameTests(unittest.TestCase):
    def test_a_library_path_holding_a_local_folder_name_is_not_local(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/app/runtime/run.py", "x = 1\n")
            _write(
                root,
                "src/app/db/migrate.py",
                "from alembic.runtime.migration import MigrationContext\n",
            )
            _write(root, "src/app/db/use.py", "from app.runtime import run\n")
            imports = _imports(root)
            self.assertEqual(imports["db/migrate.py"], ())
            self.assertEqual(imports["db/use.py"], ("runtime",))

    def test_an_unresolved_import_that_starts_with_a_module_still_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/app/runtime/run.py", "x = 1\n")
            _write(root, "src/app/db/use.py", "import runtime.missing.part\n")
            self.assertEqual(_imports(root)["db/use.py"], ("runtime",))

    def test_go_paths_under_a_go_mod_must_start_at_the_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "go.mod", "module example.com/app\n")
            _write(root, "http/server.go", "package http\n")
            _write(
                root,
                "api/a.go",
                'package api\nimport (\n  "net/http"\n  "example.com/app/http"\n)\n',
            )
            _write(root, "jobs/j.go", 'package jobs\nimport "net/http"\n')
            imports = _imports(root)
            self.assertEqual(imports["api/a.go"], ("http",))
            self.assertEqual(imports["jobs/j.go"], ())


def _entry_and_shared(root: Path) -> None:
    _write(root, "src/app/cli.py", "from app.studio import page\n")
    _write(root, "src/app/toolkit.py", "from app.common import text\n")
    _write(root, "src/app/glue.py", "from app import cli\n")
    _write(root, "src/app/studio/page.py", "from app.toolkit import x\n")
    _write(root, "src/app/common/text.py", "x = 1\n")


class SharedTopLevelFileTests(unittest.TestCase):
    def test_a_top_level_file_that_packages_import_is_its_own_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _entry_and_shared(root)
            scan = arch_scan.scan_repository(root)
            owners = {f.rel_path: f.module for f in scan.files}
            self.assertEqual(owners["toolkit.py"], "toolkit.py")
            self.assertEqual(owners["cli.py"], "root")
            self.assertEqual(owners["glue.py"], "root")
            self.assertEqual(scan.modules, ("common", "root", "studio", "toolkit.py"))
            by_file = {f.rel_path: f.imports for f in scan.files}
            self.assertEqual(by_file["studio/page.py"], ("toolkit.py",))

    def test_the_split_removes_the_false_cycle_and_reads_as_a_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _entry_and_shared(root)
            report = _report(root)
            self.assertEqual(report["metrics"]["cycles"]["now"], 0)
            names = {n["id"]: n["name"] for n in report["graphs"]["current"]["nodes"]}
            self.assertEqual(names["toolkit.py"], "toolkit.py")
            self.assertEqual(names["studio"], "studio/")

    def test_a_real_cycle_through_a_shared_file_is_still_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/app/toolkit.py", "from app.studio import page\n")
            _write(root, "src/app/studio/page.py", "from app.toolkit import x\n")
            _write(root, "src/app/common/text.py", "x = 1\n")
            self.assertEqual(_report(root)["metrics"]["cycles"]["now"], 1)

    def test_a_flat_project_keeps_one_root_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "pkg/a.py", "import b\n")
            _write(root, "pkg/b.py", "x = 1\n")
            self.assertEqual(arch_scan.scan_repository(root, "pkg").modules, ("root",))


def _two_way(root: Path, late: bool) -> None:
    _write(root, "src/app/api/routes.py", "from app.store import rows\n")
    back = (
        "def save():\n    from app.api import routes\n"
        if late
        else "from app.api import routes\n"
    )
    _write(root, "src/app/store/rows.py", back)
    _write(root, "src/app/core/x.py", "x = 1\n")


class FunctionLevelImportTests(unittest.TestCase):
    def test_imports_inside_functions_are_marked_late(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _two_way(root, late=True)
            _write(
                root, "src/app/core/y.py", "class C:\n    from app.api import routes\n"
            )
            files = {f.rel_path: f for f in arch_scan.scan_repository(root).files}
            self.assertEqual(files["store/rows.py"].imports, ("api",))
            self.assertEqual(files["store/rows.py"].late_imports, ("api",))
            self.assertEqual(
                files["store/rows.py"].late_file_imports, ("api/routes.py",)
            )
            self.assertEqual(files["api/routes.py"].late_imports, ())
            self.assertEqual(files["core/y.py"].late_imports, ())

    def test_a_cycle_that_closes_only_in_functions_is_medium_and_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _two_way(root, late=True)
            report = _report(root)
            cut = next(c for c in report["cuts"] if c["action"] == "Break Cycle")
            self.assertEqual(cut["severity"], "medium")
            self.assertIn("inside functions", str(cut["stat"]))
            self.assertIn("cannot break loading", str(cut["fence"]))
            issue = next(i for i in report["issues"] if i["category"] == "Cycles")
            self.assertEqual(issue["severity"], "medium")

    def test_a_load_time_cycle_stays_high_and_weighs_more(self) -> None:
        gains = {}
        for late in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _two_way(root, late=late)
                cut = next(
                    c for c in _report(root)["cuts"] if c["action"] == "Break Cycle"
                )
                gains[late] = int(str(cut["scoreGain"]))
                if not late:
                    self.assertEqual(cut["severity"], "high")
                    self.assertNotIn("inside functions", str(cut["stat"]))
        self.assertGreater(gains[False], gains[True])

    def test_a_file_cycle_inside_a_module_gets_the_same_treatment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "src/app/db/engine.py",
                "def ready():\n    from app.db import migrate\n",
            )
            _write(root, "src/app/db/migrate.py", "from app.db.engine import ready\n")
            _write(root, "src/app/api/a.py", "from app.db import engine\n")
            report = _report(root)
            cut = next(c for c in report["cuts"] if c.get("diagram") == "files")
            self.assertEqual(cut["severity"], "medium")
            self.assertIn("inside functions", str(cut["stat"]))


class LayerRuleTests(unittest.TestCase):
    def test_finds_layer_tests_and_import_linter_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "studio_tests/test_layers.py",
                "LAYERS = ['core', 'app']\nimport ast\n# a module may import only lower layers\n",
            )
            _write(root, ".importlinter", "[importlinter:contract:1]\ntype = layers\n")
            _write(root, "pyproject.toml", "[tool.ruff]\nline-length = 99\n")
            _write(root, "tests/test_layout.py", "def test_box():\n    assert True\n")
            _write(
                root, "tests/test_layers_empty.py", "def test_nothing():\n    pass\n"
            )
            _write(root, "node_modules/x/test_layers.py", "LAYERS = []\nimport ast\n")
            _write(
                root, ".claude/worktrees/w/test_layers.py", "LAYERS = []\nimport ast\n"
            )
            self.assertEqual(
                arch_scan.find_layer_rules(root),
                (".importlinter", "studio_tests/test_layers.py"),
            )

    def test_report_names_the_rules_in_coverage_cuts_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _two_way(root, late=False)
            _write(
                root,
                "tests/test_architecture.py",
                "LAYERS = ['store', 'api']\nimport ast\n",
            )
            report = _report(root)
            self.assertEqual(
                report["coverage"]["layerRules"], ["tests/test_architecture.py"]
            )
            cut = next(c for c in report["cuts"] if c["action"] == "Break Cycle")
            self.assertIn("tests/test_architecture.py", str(cut["fence"]))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                arch_analyze.main(["--root", str(root), "--no-git"])
            self.assertIn("Layer rules: tests/test_architecture.py", out.getvalue())

    def test_finds_other_rule_configs_and_stops_at_the_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root, ".dependency-cruiser.js", "module.exports = { forbidden: [] };\n"
            )
            _write(
                root,
                "pyproject.toml",
                "[tool.importlinter]\n[[tool.importlinter.contracts]]\ntype = 'layers'\n",
            )
            for idx in range(arch_scan.MAX_LAYER_RULES + 2):
                _write(root, f"t/test_layers_{idx:02}.py", "LAYERS = []\nimport ast\n")
            found = arch_scan.find_layer_rules(root)
            self.assertEqual(len(found), arch_scan.MAX_LAYER_RULES)
            self.assertEqual(found[:2], (".dependency-cruiser.js", "pyproject.toml"))

    def test_no_rules_adds_no_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _two_way(root, late=False)
            report = _report(root)
            self.assertEqual(report["coverage"]["layerRules"], [])
            cut = next(c for c in report["cuts"] if c["action"] == "Break Cycle")
            self.assertNotIn("layers in", str(cut["fence"]))


def _commits(count: int, path: str = "src/api/a.py") -> list[list[str]]:
    return [[path] for _ in range(count)]


class GitHistoryTests(unittest.TestCase):
    def _clean(self, root: Path) -> None:
        _write(root, "src/api/a.py", "import core\n")
        _write(root, "src/core/c.py", "x = 1\n")

    def test_reads_the_same_history_window_as_the_folder_groups(self) -> None:
        done = mock.Mock(returncode=0, stdout="")
        with mock.patch("arch_graph.subprocess.run", return_value=done) as run:
            arch_graph._read_git_commits(Path("."))
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("-n") + 1], str(arch_groups.MAX_COMMITS))
        self.assertGreaterEqual(arch_groups.MAX_COMMITS, 500)

    def test_enough_history_and_no_pair_is_a_measured_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clean(root)
            with mock.patch("arch_graph._read_git_commits", return_value=_commits(40)):
                report = _report(root, use_git=True)
            self.assertEqual(report["metrics"]["couplingPct"]["now"], 0)
            self.assertEqual(report["coverage"]["gitStatus"], "available")
            self.assertEqual(report["coverage"]["gitSourceCommits"], 40)
            label = arch_analyze._coupling_label(0, report["coverage"])
            self.assertEqual(label, "none above the threshold in 40 commits")

    def test_too_little_history_stays_unknown_and_says_why(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clean(root)
            commits = _commits(5) + _commits(50, "docs/readme.md")
            with mock.patch("arch_graph._read_git_commits", return_value=commits):
                report = _report(root, use_git=True)
            coverage = report["coverage"]
            self.assertIsNone(report["metrics"]["couplingPct"]["now"])
            self.assertEqual(coverage["gitStatus"], "too little")
            self.assertEqual(coverage["gitCommits"], 55)
            self.assertEqual(coverage["gitSourceCommits"], 5)
            self.assertEqual(
                arch_analyze._coupling_label(None, coverage),
                "unknown (only 5 commits touch this source)",
            )

    def test_git_that_returns_no_commits_is_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._clean(root)
            with mock.patch("arch_graph._read_git_commits", return_value=[]):
                report = _report(root, use_git=True)
            self.assertIsNone(report["metrics"]["couplingPct"]["now"])
            self.assertEqual(report["coverage"]["gitStatus"], "unavailable")

    def test_unknown_labels_name_their_cause(self) -> None:
        label = arch_analyze._coupling_label
        self.assertEqual(label(None, {"gitStatus": "disabled"}), "unknown (git off)")
        self.assertEqual(
            label(None, {"gitStatus": "unavailable"}), "unknown (no git history)"
        )
        self.assertEqual(label(42, {"gitStatus": "available"}), "42%")

    def test_commits_to_a_shared_top_level_file_count_for_its_module(self) -> None:
        owners = {"toolkit.py": "toolkit.py", "cli.py": "root"}
        found = arch_graph._modules_in_commit(
            ["src/app/toolkit.py", "src/app/cli.py", "src/app/studio/p.py"],
            "src/app/",
            {"toolkit.py", "root", "studio"},
            owners,
        )
        self.assertEqual(found, {"toolkit.py", "root", "studio"})


class ChanceCouplingTests(unittest.TestCase):
    """A module in nearly every commit pairs with everything by chance."""

    def test_a_module_in_every_commit_is_not_coupled_by_chance(self) -> None:
        # The audited repository: common/ changed 9 times, each time with studio/,
        # and studio/ changed in nearly every commit.
        commits = [["common/c.py", "studio/s.py"]] * 9 + [["studio/s.py"]] * 30
        _, pairs = arch_graph._analyze_git_history(commits, ".", {"common", "studio"})
        self.assertEqual(pairs, [])

    def test_a_pair_that_changes_together_more_than_chance_is_coupled(self) -> None:
        commits = [["api/a.py", "db/d.py"]] * 8 + [["web/w.py"]] * 20
        _, pairs = arch_graph._analyze_git_history(commits, ".", {"api", "db", "web"})
        self.assertEqual(
            [(p.left, p.right, p.shared) for p in pairs], [("api", "db", 8)]
        )

    def test_lift_compares_shared_commits_with_chance(self) -> None:
        self.assertLess(
            arch_graph.chance_lift(9, 9, 251, 267), arch_graph.MIN_COUPLING_LIFT
        )
        self.assertAlmostEqual(arch_graph.chance_lift(8, 8, 8, 28), 3.5)
        self.assertEqual(arch_graph.chance_lift(6, 6, 6, 0), 0.0)


if __name__ == "__main__":
    unittest.main()
