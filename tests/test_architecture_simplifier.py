from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "architecture-simplifier" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import arch_analyze  # noqa: E402
import arch_graph  # noqa: E402
import arch_report  # noqa: E402
import arch_scan  # noqa: E402


def _write(base: Path, rel: str, content: str) -> None:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class ScanTests(unittest.TestCase):
    def test_scans_python_js_go_and_skips_tests_and_hidden_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root, "src/api/routes.py", "import orders\nfrom billing import pay\n"
            )
            _write(root, "src/orders/core.ts", "import { x } from '../billing/calc';\n")
            _write(
                root,
                "src/billing/calc.go",
                'package billing\nimport (\n  "app/orders"\n)\n',
            )
            _write(root, "src/api/test_routes.py", "import orders\n")
            _write(root, "src/.hidden/secret.py", "import api\n")
            _write(root, "src/orders/notes.md", "not code\n")

            scan = arch_scan.scan_repository(root)
            self.assertEqual(scan.source_root, "src")
            self.assertEqual(scan.modules, ("api", "billing", "orders"))
            by_mod = {f.module: f.imports for f in scan.files}
            self.assertEqual(by_mod["api"], ("billing", "orders"))
            self.assertEqual(by_mod["orders"], ("billing",))
            self.assertEqual(by_mod["billing"], ("orders",))

    def test_detects_folder_smells_grab_bag_deep_and_crowded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "utils/a.py", "x = 1\n")
            _write(root, "a/b/c/d/e/deep.py", "x = 1\n")
            for idx in range(11):
                _write(root, f"big/f{idx}.py", f"v = {idx}\n")

            scan = arch_scan.scan_repository(root)
            kinds = {s.kind for s in scan.folder_smells}
            self.assertEqual(kinds, {"grab_bag", "deep_tree", "crowded"})
            report = arch_graph.build_report_data(root, scan, use_git=False)
            issues = report["issues"]
            assert isinstance(issues, list)
            self.assertTrue(any(i["principle"] == "Shallow Tree" for i in issues))

    def test_explicit_src_subdir_and_root_level_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "pkg/app.py", "import os\n# comment\n\nreturn helper(1)\n")
            scan = arch_scan.scan_repository(root, src_subdir="pkg")
            self.assertEqual(scan.source_root, "pkg")
            self.assertEqual(scan.modules, ("root",))
            self.assertEqual(scan.files[0].code_lines, 2)
            self.assertEqual(scan.files[0].forward_lines, 2)

    def test_unwraps_single_package_src_layout_and_flags_god_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/my_pkg/api/a.py", "import studio\nx = 1\ny = 2\n")
            _write(root, "src/my_pkg/db/d.py", "x = 1\n")
            for idx in range(52):
                _write(root, f"src/my_pkg/studio/f{idx}.py", f"v = {idx}\n")

            scan = arch_scan.scan_repository(root)
            self.assertEqual(scan.source_root, "src/my_pkg")
            self.assertEqual(scan.modules, ("api", "db", "studio"))
            report = arch_graph.build_report_data(root, scan, use_git=False)
            cuts = report["cuts"]
            assert isinstance(cuts, list)
            self.assertEqual(
                [c["action"] for c in cuts], ["Split Monolith", "Split Folders"]
            )


class DominantFolderTests(unittest.TestCase):
    def _cuts(self, files: dict[str, str]) -> list[dict[str, object]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in files.items():
                _write(root, name, text)
            _write(root, "tools/t.py", "x = 1\n")
            _write(root, "docs/d.py", "x = 1\n")
            scan = arch_scan.scan_repository(root)
            report = arch_graph.build_report_data(root, scan, use_git=False)
            cuts = report["cuts"]
            assert isinstance(cuts, list)
            return [c for c in cuts if c["action"] == "Split Monolith"]

    def test_independent_small_parts_are_not_a_monolith(self) -> None:
        files = {
            f"kits/{part}/f{idx}.py": "x = 1\n"
            for part in ("a", "b", "c")
            for idx in range(20)
        }
        self.assertEqual(self._cuts(files), [])

    def test_names_the_part_that_holds_the_bulk(self) -> None:
        files = {f"kits/big/scripts/f{idx}.py": "x = 1\n" for idx in range(55)}
        files.update({f"kits/small/f{idx}.py": "x = 1\n" for idx in range(5)})
        (cut,) = self._cuts(files)
        self.assertEqual(
            cut["title"], "Audit & split dominant module kits/big/scripts/"
        )
        self.assertEqual(cut["stat"], "55 files (89% of codebase)")
        self.assertEqual(cut["nodes"], ["kits"])
        self.assertIn("--src kits/big/scripts ", str(cut["fence"]))

    def test_linked_parts_stay_one_monolith(self) -> None:
        files = {
            f"kits/{part}/f{idx}.py": "x = 1\n"
            for part in ("a", "b", "c")
            for idx in range(20)
        }
        files["kits/a/f0.py"] = "import kits.b.f1\n"
        (cut,) = self._cuts(files)
        self.assertEqual(cut["title"], "Audit & split dominant module kits/")
        self.assertEqual(cut["stat"], "60 files (97% of codebase)")


class GraphAndCouplingTests(unittest.TestCase):
    def test_tarjan_cycles_wrappers_bags_and_score(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/api/app.py", "import svc\nx = 1\ny = 2\n")
            _write(
                root,
                "src/svc/wrap.py",
                "from orders import run\ndef go():\n    return run()\n",
            )
            _write(
                root, "src/orders/a.py", "import billing\nimport utils\nx = 1\ny = 2\n"
            )
            _write(
                root, "src/billing/b.py", "import orders\nimport utils\nx = 1\ny = 2\n"
            )
            for idx in range(8):
                _write(root, f"src/utils/u{idx}.py", f"x = {idx}\ny = 2\n")
            _write(root, "src/db/store.py", "x = 1\ny = 2\n")

            scan = arch_scan.scan_repository(root)
            report = arch_graph.build_report_data(root, scan, use_git=False)
            metrics = report["metrics"]
            assert isinstance(metrics, dict)
            self.assertEqual(metrics["cycles"]["now"], 1)
            self.assertEqual(metrics["wrappers"]["now"], 1)
            self.assertLess(int(str(report["baseScore"])), 100)
            cuts = report["cuts"]
            assert isinstance(cuts, list)
            actions = {c["action"] for c in cuts}
            self.assertEqual(
                actions, {"Delete Wrappers", "Break Cycle", "Split Grab-Bag"}
            )

    def test_clean_repo_scores_100_and_has_default_reuse_item(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/api/app.py", "import core\nx = 1\ny = 2\nz = 3\n")
            _write(
                root,
                "src/core/calc.py",
                "def add(a, b):\n    x = a + b\n    return x\n",
            )
            scan = arch_scan.scan_repository(root)
            report = arch_graph.build_report_data(root, scan, use_git=False)
            self.assertEqual(report["baseScore"], 100)
            self.assertEqual(report["cuts"], [])
            reuse = report["reuse"]
            assert isinstance(reuse, list)
            self.assertEqual(len(reuse), 1)

    def test_git_change_coupling_detects_co_changed_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "test@example.com"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            # api and db change together; web changes alone, so the pair is more than chance.
            for idx in range(12):
                if idx < 6:
                    _write(root, "src/api/a.py", f"v = {idx}\n")
                    _write(root, "src/db/d.py", f"v = {idx}\n")
                else:
                    _write(root, "src/web/w.py", f"v = {idx}\n")
                subprocess.run(
                    ["git", "add", "."], cwd=root, check=True, capture_output=True
                )
                subprocess.run(
                    ["git", "commit", "-m", f"c{idx}"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                )

            pairs = arch_graph.find_git_coupling(root, "src", {"api", "db", "web"})
            self.assertEqual(len(pairs), 1)
            self.assertEqual((pairs[0].left, pairs[0].right), ("api", "db"))
            self.assertEqual(pairs[0].ratio, 1.0)

            scan = arch_scan.scan_repository(root)
            report = arch_graph.build_report_data(root, scan, use_git=True)
            cuts = report["cuts"]
            assert isinstance(cuts, list)
            self.assertTrue(any(c["action"] == "Isolate Boundary" for c in cuts))

    def test_git_coupling_handles_oserror_and_non_git_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(arch_graph.find_git_coupling(root, ".", {"a"}), [])
            with mock.patch("arch_graph.subprocess.run", side_effect=OSError("no git")):
                self.assertEqual(arch_graph.find_git_coupling(root, ".", {"a"}), [])

    def test_large_repo_summarizes_graph_and_scales_cycle_score(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [f"m{i:02d}" for i in range(12)]
            for i, name in enumerate(names):
                nxt = names[(i + 1) % 6] if i < 6 else "m11"
                body = f"import {nxt}\nx = 1\ny = 2\n" if i < 11 else "x = 1\ny = 2\n"
                _write(root, f"src/{name}/a.py", body)

            scan = arch_scan.scan_repository(root)
            report = arch_graph.build_report_data(root, scan, use_git=False)
            cuts = report["cuts"]
            assert isinstance(cuts, list)
            cycle_cut = next(c for c in cuts if c["action"] == "Break Cycle")
            self.assertEqual(cycle_cut["scoreGain"], 24)
            self.assertIn("back-edges:", str(cycle_cut["stat"]))
            graphs = report["graphs"]
            assert isinstance(graphs, dict)
            curr_nodes = graphs["current"]["nodes"]
            self.assertEqual(len(curr_nodes), arch_graph.MAX_GRAPH_NODES)
            self.assertTrue(any(n["id"] == "_other" for n in curr_nodes))

    def test_detects_hubs_sdp_zone_of_pain_deep_imports_and_flag_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pain_cls = "\n".join(f"class Rigid{i}:\n    pass" for i in range(5))
            _write(root, "src/pain/rigid.py", pain_cls + "\n")
            imports_for_hub = "\n".join(
                f"from m{i}.inner.deep import f{i}" for i in range(6)
            )
            flags_code = (
                "def single_ok(tasks: bool = True):\n    return tasks\n"
                "def kw_only_ok(x, *, a: bool = False, b: bool = True):\n    return x\n"
                "def f1(a: bool = False, b: bool = True):\n    return a\n"
                "def f2(a: bool = False, b: bool = True):\n    return a\n"
                "def f3(a: bool = False, b: bool = True):\n    return a\n"
            )
            _write(root, "src/hub/all.py", f"{imports_for_hub}\n{flags_code}")
            entry_imps = "\n".join(f"import m{i}" for i in range(6))
            _write(root, "src/entry/e.py", f"{entry_imps}\nx = 1\ny = 2\n")
            for idx in range(6):
                _write(root, f"src/m{idx}/a.py", "import pain\nx = 1\ny = 2\n")
                _write(
                    root,
                    f"src/c{idx}/c.py",
                    "import hub\nimport stable\nx = 1\ny = 2\n",
                )
            _write(root, "src/stable/s.py", "import entry\nx = 1\ny = 2\n")
            for idx in range(11):
                _write(root, f"src/crowded/f{idx}.py", f"x = {idx}\ny = 2\n")

            scan = arch_scan.scan_repository(root)
            report = arch_graph.build_report_data(root, scan, use_git=False)
            cuts = report["cuts"]
            assert isinstance(cuts, list)
            actions = {c["action"] for c in cuts}
            self.assertTrue(
                {
                    "Decouple Hubs",
                    "Split Folders",
                    "Invert Dependency",
                    "Add Ports",
                    "Hide Internals",
                    "Split Flag Args",
                }.issubset(actions),
                f"Missing actions in {actions}",
            )
            issues = report["issues"]
            assert isinstance(issues, list)
            hub_wheres = [i["where"] for i in issues if i["category"] == "God-Hubs"]
            self.assertEqual(hub_wheres, ["hub/"])
            flag_issue = next(i for i in issues if i["category"] == "Flag Args")
            self.assertIn("f1", flag_issue["metric"])
            self.assertNotIn("single_ok", flag_issue["metric"])
            self.assertNotIn("kw_only_ok", flag_issue["metric"])
            deep_issue = next(i for i in issues if i["category"] == "Deep Imports")
            self.assertIn("inner.deep", deep_issue["suggestion"])

    def test_issues_4_to_11_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "src/a/mod.py",
                "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import b\nx = 1\n",
            )
            _write(root, "src/b/mod.py", "import a\nx = 1\n")
            _write(root, "src/helpers/h1.py", "x = 1\n")
            _write(root, "src/helpers/h2.py", "x = 2\n")
            scan = arch_scan.scan_repository(root)
            report = arch_graph.build_report_data(root, scan, use_git=False)
            self.assertEqual(report["cuts"], [])

        import arch_layout

        edges = [("top", "core"), ("core", "top"), ("extra", "core")]
        weights = {("top", "core"): 1, ("core", "top"): 2, ("extra", "core"): 1}
        ordered = arch_layout.rank_cycle_back_edges(("core", "top"), edges, weights)
        self.assertEqual((ordered[0][2], ordered[0][3]), ("core", "top"))

        fake_proc = mock.Mock(returncode=0, stdout="/tmp/real-repo/.git\n")
        with mock.patch("arch_graph.subprocess.run", return_value=fake_proc):
            self.assertEqual(
                arch_graph.resolve_project_name(Path("/tmp/real-repo-wt")), "real-repo"
            )
        rel_proc = mock.Mock(returncode=0, stdout=".git\n")
        with mock.patch("arch_graph.subprocess.run", return_value=rel_proc):
            self.assertEqual(
                arch_graph.resolve_project_name(Path("/tmp/local-repo")), "local-repo"
            )
        with mock.patch("arch_graph.subprocess.run", side_effect=OSError("no git")):
            self.assertEqual(
                arch_graph.resolve_project_name(Path("/tmp/fallback-name")),
                "fallback-name",
            )
        # #7: bulk sweep commits (>=8 modules) are ignored by git change coupling
        sweep = [[f"m{i}/a.py" for i in range(9)] for _ in range(7)]
        _, pairs = arch_graph._analyze_git_history(
            sweep, ".", {f"m{i}" for i in range(9)}
        )
        self.assertEqual(pairs, [])
        # #9: low-churn stable concrete module is not flagged as Zone of Pain
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root,
                "src/base/b.py",
                "class A(ABC):\n    pass\nclass B:\n    pass\n",
            )
            for idx in range(6):
                _write(root, f"src/u{idx}/x.py", "import base\nx = 1\n")
            scan = arch_scan.scan_repository(root)
            self.assertEqual(
                arch_graph._detect_zone_of_pain(
                    scan, [(f"u{i}", "base") for i in range(6)], {"base": 2}
                ),
                [],
            )


class ReportAndCliTests(unittest.TestCase):
    def test_render_html_escapes_script_close_and_rejects_bad_template(self) -> None:
        html_out = arch_report.render_html_report({"project": "</script><b>x</b>"})
        self.assertIn("<\\/script>", html_out)
        self.assertNotIn('"</script>', html_out)

        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.html"
            bad.write_text("<html></html>", encoding="utf-8")
            with self.assertRaises(ValueError):
                arch_report.render_html_report({}, template_path=bad)

    def test_cli_writes_html_and_json_and_prints_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/api/a.py", "import core\nx = 1\ny = 2\n")
            _write(root, "src/core/b.py", "x = 1\ny = 2\n")
            html_out = root / "out" / "report.html"
            json_out = root / "out" / "report.json"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = arch_analyze.main(
                    [
                        "--root",
                        str(root),
                        "--html",
                        str(html_out),
                        "--json",
                        str(json_out),
                        "--no-git",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertTrue(html_out.is_file())
            self.assertTrue(json_out.is_file())
            data = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(data["baseScore"], 100)
            self.assertIn("ARCH_CUTS=0", buf.getvalue())
            self.assertIn("HTML report:", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
