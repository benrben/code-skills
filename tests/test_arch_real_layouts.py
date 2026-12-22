"""Scanner mistakes found by a review of real project layouts.

Most of them hid an import cycle behind a score of 100. Each fix has a
control: a healthy or ordinary project that must stay free of findings.
"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_architecture_simplifier import SCRIPTS, _write

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import arch_analyze  # noqa: E402
import arch_cuts  # noqa: E402
import arch_direct  # noqa: E402
import arch_graph  # noqa: E402
import arch_imports  # noqa: E402
import arch_layout  # noqa: E402
import arch_report  # noqa: E402
import arch_scan  # noqa: E402

GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
FLAGS = "def {}(\n    a: bool,\n    b: bool = False,\n):\n    return a\n"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *GIT_ID, *args], cwd=root, check=True, capture_output=True)


class ProjectCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def write(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            _write(self.root, name, text)

    def scan(self, src: str = "") -> arch_scan.ScanResult:
        return arch_scan.scan_repository(self.root, src)

    def imports(self, src: str = "") -> dict[str, tuple[str, ...]]:
        return {f.rel_path: f.imports for f in self.scan(src).files if f.imports}

    def report(self, src: str = "", use_git: bool = False) -> dict[str, object]:
        return arch_graph.build_report_data(self.root, self.scan(src), use_git=use_git)

    def titles(self, src: str = "", use_git: bool = False) -> list[str]:
        return [cut["title"] for cut in self.report(src, use_git)["cuts"]]

    def run_cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = arch_analyze.main(["--root", str(self.root), "--no-git", *args])
            except SystemExit as stop:
                code = int(str(stop.code))
        return code, out.getvalue(), err.getvalue()


class PythonLayoutTests(ProjectCase):
    """A cycle between ``orders`` and ``billing``, spelled for each layout."""

    def cycle(self, folder: str, prefix: str, marker: str = "") -> None:
        self.write(
            {
                f"{folder}/orders/s.py": f"from {prefix}billing.b import bill\nO = 1\n",
                f"{folder}/billing/b.py": f"from {prefix}orders.s import O\nbill = 1\n",
                f"{folder}/web/w.py": "W = 1\n",
                **({marker: ""} if marker else {}),
            }
        )

    def test_a_cycle_is_found_in_every_common_layout(self) -> None:
        layouts = {
            "package in src": ("src/pkg", "pkg.", "src/pkg/__init__.py"),
            "namespace package": ("src/acme/pkg", "acme.pkg.", ""),
            "names from the repository": ("src/pkg", "src.pkg.", ""),
        }
        for label, layout in layouts.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as folder:
                self.root = Path(folder).resolve()
                self.cycle(*layout)
                self.assertEqual(
                    self.titles(), ["Break import cycle: billing <-> orders"]
                )

    def test_a_cycle_inside_a_service_beside_a_frontend(self) -> None:
        self.cycle("backend/app", "app.", "backend/app/__init__.py")
        self.write({"backend/pyproject.toml": "", "frontend/main.ts": "export {}\n"})
        self.assertEqual(
            self.titles(),
            [
                "Circular imports in backend/app/billing/b.py, backend/app/orders/s.py",
            ],
        )

    def test_the_scan_scope_does_not_hide_a_cycle(self) -> None:
        self.cycle("src/pkg/core", "pkg.core.", "src/pkg/__init__.py")
        self.write({"src/pkg/core/__init__.py": "", "src/pkg/web/a.py": "A = 1\n"})
        self.assertEqual(
            self.titles("src/pkg/core"), ["Break import cycle: billing <-> orders"]
        )

    def test_a_package_that_shares_a_library_name_is_not_meant(self) -> None:
        self.write(
            {
                "src/pkg/__init__.py": "",
                "src/pkg/core/a.py": "import logging\nA = 1\nB = 2\nC = 3\n",
                "src/pkg/logging/__init__.py": "",
                "src/pkg/logging/setup.py": "from pkg.core.a import A\nX = 1\nY = 2\n",
            }
        )
        self.assertEqual(self.imports(), {"logging/setup.py": ("core",)})

    def test_a_script_reads_the_file_beside_it_before_the_library(self) -> None:
        self.write({"app/run.py": "import queue\n", "app/queue.py": "Q = 1\n"})
        files = {f.rel_path: f.file_imports for f in self.scan("app").files}
        self.assertEqual(files["run.py"], ("queue.py",))

    def test_an_import_of_the_package_itself_reaches_its_first_file(self) -> None:
        self.write(
            {
                "src/pkg/__init__.py": "from pkg.a.x import X\nV = 1\n",
                "src/pkg/a/x.py": "import pkg\nX = 1\n",
                "src/pkg/b/y.py": "Y = 1\n",
            }
        )
        self.assertEqual(self.titles(), ["Break import cycle: __init__.py <-> a"])

    def test_a_local_name_that_leads_nowhere_makes_the_scan_partial(self) -> None:
        self.write(
            {
                "src/pkg/__init__.py": "",
                "src/pkg/a/__init__.py": "",
                "src/pkg/a/x.py": "from .gone import Z\nimport pkg.a.lost\n",
                "src/pkg/b/y.py": "import requests\n",
            }
        )
        report = self.report()
        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(
            report["coverage"]["unresolved"],
            ["a/x.py -> .gone", "a/x.py -> pkg.a.lost"],
        )

    def test_optional_compiled_and_test_modules_are_not_missing(self) -> None:
        self.write(
            {
                "pkg/__init__.py": "",
                "pkg/a/__init__.py": "",
                "pkg/a/fast.pyx": "",
                "pkg/a/tests/__init__.py": "",
                "pkg/a/x.py": (
                    "from . import tests\nfrom .fast import f\n"
                    "try:\n    from .extra import e\nexcept ImportError:\n    e = None\n"
                ),
                "pkg/b/y.py": "Y = 1\n",
            }
        )
        self.assertEqual(self.report("pkg")["status"], "OK")

    def test_a_missing_module_inside_another_try_still_counts(self) -> None:
        self.write(
            {
                "a/x.py": "try:\n    from .gone import Z\nexcept (KeyError, OSError):\n    pass\n",
                "b/y.py": "",
            }
        )
        self.assertEqual(self.scan().unresolved, ("a/x.py -> .gone",))
        self.write({"a/x.py": "try:\n    from .gone import Z\nexcept:\n    pass\n"})
        self.assertEqual(self.scan().unresolved, ())

    def test_a_relative_import_above_the_repository_is_reported(self) -> None:
        self.write({"a/x.py": "from ....far import F\n", "b/y.py": ""})
        self.assertEqual(self.scan().unresolved, ("a/x.py -> ....far",))

    def test_byte_order_marks_and_declared_encodings_are_read(self) -> None:
        self.write({"b/y.py": "Y = 1\n"})
        (self.root / "a").mkdir()
        (self.root / "a/x.py").write_bytes(b"\xef\xbb\xbffrom b.y import Y\nZ = 1\n")
        (self.root / "a/z.py").write_bytes(b"# coding: latin-1\nname = '\xe9'\n")
        (self.root / "a/bad.py").write_bytes(b"# coding: no-such-codec\nN = 1\n")
        self.assertEqual(self.imports(), {"a/x.py": ("b",)})
        self.assertEqual(self.report()["coverage"]["parseErrors"], [])

    def test_a_very_long_sum_does_not_stop_the_audit(self) -> None:
        total = " + ".join(["part"] * 1500)
        self.write(
            {"a/x.py": f"from b.y import Y\nvalue = {total}\n", "b/y.py": "Y = 1\n"}
        )
        self.assertEqual(self.imports(), {"a/x.py": ("b",)})

    def test_the_projects_own_warnings_stay_off_the_screen(self) -> None:
        self.write({"a/x.py": "P = '\\_'\n", "b/y.py": "Y = 1\n"})
        run = subprocess.run(
            [sys.executable, str(SCRIPTS / "arch_analyze.py"), "--no-git"],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual((run.returncode, run.stderr), (0, ""))


class ScriptImportTests(ProjectCase):
    def edges(self, files: dict[str, str]) -> dict[str, tuple[str, ...]]:
        with tempfile.TemporaryDirectory() as folder:
            self.root = Path(folder).resolve()
            self.write(files)
            return self.imports("src")

    def test_each_way_to_write_an_import_is_an_edge(self) -> None:
        forms = (
            "import '../b/y'",
            "import y from'../b/y'",
            "import * as y from '../b/y.js'",
            "import {\n  y,\n  z,\n} from '../b/y'",
            "export * from '../b/y'",
            "export {\n  y\n} from '../b/y'",
            "const y = require('../b/y')",
            "const y = await import('../b/y')",
            "const text = \"Don't\"\nimport y from '../b/y' // it's here",
            "const quote = /[\"']/\nimport y from '../b/y'",
        )
        for form in forms:
            with self.subTest(form):
                files = {"src/a/x.ts": f"{form}\n", "src/b/y.ts": "export {}\n"}
                self.assertEqual(self.edges(files), {"a/x.ts": ("b",)})

    def test_text_that_only_looks_like_an_import_is_not_an_edge(self) -> None:
        forms = (
            "import type { Y } from '../b/y'",
            "import { type Y, type Z } from '../b/y'",
            "// import y from '../b/y'",
            "/* import '../b/y' */",
            "const s = 'import y from \"../b/y\"'",
            "export const root = join(here, '../b/y')",
            "const root = resolve(dirname(url(import.meta.url)), '../b/y')",
        )
        for form in forms:
            with self.subTest(form):
                files = {"src/a/x.ts": f"{form}\n", "src/b/y.ts": "export {}\n"}
                self.assertEqual(self.edges(files), {})

    def test_a_mixed_import_keeps_its_edge(self) -> None:
        for clause in ("{ type Y, z }", "type, { z }", "type"):
            with self.subTest(clause):
                files = {
                    "src/a/x.ts": f"import {clause} from '../b/y'\n",
                    "src/b/y.ts": "export {}\n",
                }
                self.assertEqual(self.edges(files), {"a/x.ts": ("b",)})

    def test_a_backtick_hides_text_but_not_the_code_after_it(self) -> None:
        after = "import y from '../b/y'\n"
        forms = {
            "const s = `an escaped \\` and import '../c/z'`\n" + after: ("b",),
            "const s = `${load(`import '../c/z'`)}`\n" + after: ("b",),
            after + "const open = <p>a ` that never closes</p>\n": ("b",),
        }
        for form, expected in forms.items():
            with self.subTest(form):
                files = {
                    "src/a/x.tsx": form,
                    "src/b/y.ts": "export {}\n",
                    "src/c/z.ts": "export {}\n",
                }
                self.assertEqual(self.edges(files), {"a/x.tsx": expected})

    def test_a_jsx_name_can_mean_a_tsx_file(self) -> None:
        files = {
            "src/a/x.ts": "import W from '../b/w.jsx'\n",
            "src/b/w.tsx": "export {}\n",
        }
        self.assertEqual(self.edges(files), {"a/x.ts": ("b",)})

    def test_style_sheets_and_pictures_do_not_make_a_scan_partial(self) -> None:
        self.write(
            {
                "src/ui/App.tsx": "import './App.css'\nimport logo from './logo.svg?url'\n",
                "src/ui/App.css": "",
                "src/ui/logo.svg": "",
                "src/api/a.ts": "import './gone.css'\nimport './Card.vue'\n",
                "src/api/Card.vue": "",
            }
        )
        self.assertEqual(
            self.scan().unresolved,
            ("api/a.ts -> ./gone.css", "api/a.ts -> ./Card.vue"),
        )

    def test_a_config_with_comments_and_a_base_folder_is_read(self) -> None:
        self.write(
            {
                "tsconfig.json": (
                    "{\n  // where names start\n"
                    '  "compilerOptions": {"baseUrl": "./src", /* aliases */\n'
                    '    "paths": {"@/*": ["./*"],},},\n}'
                ),
                "src/a/x.ts": "import { y } from 'b/y'\nimport react from 'react'\n",
                "src/b/y.ts": "import { x } from '@/a/x'\n",
            }
        )
        self.assertEqual(self.imports(), {"a/x.ts": ("b",), "b/y.ts": ("a",)})
        self.assertEqual(self.scan().unresolved, ())

    def test_plain_json_keeps_strings_that_look_like_comments(self) -> None:
        text = '{"url": "http://x/*y*/", "list": ["a,]", 1,], }'
        self.assertEqual(
            json.loads(arch_imports.plain_json(text)),
            {"url": "http://x/*y*/", "list": ["a,]", 1]},
        )

    def test_a_shared_top_level_script_is_not_the_entry_layer(self) -> None:
        self.write(
            {
                "src/main.ts": "import '../src/a/x'\nexport const m = 1\n",
                "src/lib.ts": "export const lib = 1\n",
                "src/a/x.ts": "import { lib } from '../lib'\nexport const x = 1\n",
            }
        )
        self.assertEqual(self.report()["metrics"]["cycles"]["now"], 0)
        self.assertEqual(self.imports()["a/x.ts"], ("lib.ts",))


class ScopeTests(ProjectCase):
    def test_a_go_module_file_above_the_scan_is_used(self) -> None:
        self.write(
            {
                "go.mod": "module example.com/app\n",
                "internal/api/a.go": (
                    'package api\nimport "example.com/app/internal/store"\nimport "log"\n'
                ),
                "internal/store/s.go": "package store\n",
                "internal/log/l.go": "package log\n",
            }
        )
        self.assertEqual(self.imports("internal"), {"api/a.go": ("store",)})

    def test_ignored_folders_and_environments_are_not_scanned(self) -> None:
        self.write(
            {
                ".gitignore": "generated/\nlocal.py\n",
                "app/x.py": "A = 1\n",
                "app/local.py": "B = 1\n",
                "api/y.py": "A = 1\n",
                "generated/g.py": "A = 1\n",
                "tools/odd/pyvenv.cfg": "",
                "tools/odd/lib/site.py": "A = 1\n",
            }
        )
        everything = {f.rel_path for f in self.scan().files}
        self.assertEqual(
            everything, {"app/x.py", "app/local.py", "api/y.py", "generated/g.py"}
        )
        _git(self.root, "init", "-q")
        self.assertEqual(
            {f.rel_path for f in self.scan().files}, {"app/x.py", "api/y.py"}
        )

    def test_a_scan_root_that_git_ignores_is_still_scanned(self) -> None:
        self.write(
            {".gitignore": "work/\n", "work/a/x.py": "A = 1\n", "work/b/y.py": ""}
        )
        _git(self.root, "init", "-q")
        self.assertEqual(len(self.scan("work").files), 2)

    def test_a_wrong_folder_is_a_usage_error(self) -> None:
        self.write({"src/a/x.py": "A = 1\n"})
        for args in (["--src", "missing"], ["--src", ".."], ["--root", "/no/such/dir"]):
            with self.subTest(args):
                code, _, err = self.run_cli(*args)
                self.assertEqual(code, 2)
                self.assertIn("is not a folder", err.splitlines()[-1])


class SmellTests(ProjectCase):
    def test_switches_count_however_the_parameters_are_laid_out(self) -> None:
        several = "".join(FLAGS.format(name) for name in ("one", "two", "three"))
        script = "export default async function (a = true, b: boolean) {}\n"
        self.write(
            {"src/a/x.py": several, "src/b/y.ts": script, "src/c/z.py": "Z = 1\n"}
        )
        names = {f.rel_path: f.flag_func_names for f in self.scan().files}
        self.assertEqual(names["a/x.py"], ("one", "two", "three"))
        self.assertEqual(names["b/y.ts"], ("fn",))

    def test_ordinary_functions_are_not_switch_problems(self) -> None:
        text = (
            "def keyword_pair(*, a: bool = False, b: bool = True): ...\n"
            "def single(a, b=True): ...\n"
            "def values(a=1, b=0, c='True'): ...\n"
        )
        self.write({"src/a/x.py": text, "src/b/y.py": ""})
        self.assertEqual([f.flag_funcs for f in self.scan().files], [0, 0])

    def test_a_forwarder_that_spans_lines_is_a_wrapper(self) -> None:
        names = "".join(f"    n{i},\n" for i in range(6))
        self.write(
            {
                "src/api/a.py": "from facade.f import n1\nA = 1\nB = 2\nC = 3\n",
                "src/facade/f.py": (
                    f"from impl.i import (\n{names})\n__all__ = [\n    'n1',\n]\n"
                ),
                "src/impl/i.py": "".join(f"n{i} = {i}\n" for i in range(6)),
            }
        )
        self.assertEqual(self.titles(), ["Remove pass-through wrapper: facade"])

    def test_entry_files_that_forward_are_no_wrappers(self) -> None:
        self.write(
            {
                "src/lib/index.ts": "export * from './core/a'\nexport { b } from './core/b'\n",
                "src/lib/core/a.ts": "export const a = 1\nexport const c = 2\n",
                "src/lib/core/b.ts": "export const b = 1\n",
                "src/lib/util/u.ts": "export const u = 1\n",
            }
        )
        self.assertEqual(self.titles(), [])

    def test_the_crowded_root_folder_points_at_a_node_on_the_map(self) -> None:
        self.write({f"m{i}.py": f"V = {i}\n" for i in range(12)})
        report = self.report()
        nodes = {node["id"] for node in report["graphs"]["current"]["nodes"]}
        self.assertEqual(report["cuts"][0]["nodes"], ["root"])
        self.assertIn("root", nodes)

    def test_a_long_cycle_names_a_few_files_and_the_first_imports(self) -> None:
        group = tuple(f"m/f{i}.py" for i in range(9))
        edges = list(zip(group, (*group[1:], group[0])))
        cut = arch_cuts.file_cycle_cut(1, group, "m", edges)
        self.assertTrue(cut["title"].endswith("m/f2.py and 6 more"))
        self.assertIn("Look at these imports first: m/f", cut["fence"])
        self.assertEqual(cut["files"], list(group))


class HistoryTests(ProjectCase):
    def commits(self, folder: Path, paths: tuple[str, ...], count: int) -> None:
        for number in range(count):
            for path in paths:
                _write(folder, path, f"V = {number}\n")
            _git(self.root, "add", "-A")
            _git(self.root, "commit", "-qm", "change")

    def test_files_outside_the_source_do_not_count_as_coupling(self) -> None:
        self.write({"src/main.py": "M = 1\n", "src/web/w.py": "W = 1\n"})
        _git(self.root, "init", "-q")
        self.commits(self.root, ("src/api/a.py", "src/README.md", "web/page.py"), 12)
        self.commits(self.root, ("notes.md", "src/web/w.py"), 24)
        self.assertEqual(self.report(use_git=True)["metrics"]["couplingPct"]["now"], 0)

    def test_history_is_read_for_a_project_inside_a_larger_repository(self) -> None:
        _git(self.root, "init", "-q")
        inner = self.root / "svc"
        self.commits(inner, ("src/àpi/a.py", "src/web/w.py"), 8)
        self.commits(inner, ("src/other/o.py",), 24)
        report = arch_graph.build_report_data(inner, arch_scan.scan_repository(inner))
        self.assertEqual(report["coverage"]["gitStatus"], "available")
        self.assertEqual(report["metrics"]["couplingPct"]["now"], 100)


class MapTests(ProjectCase):
    def test_a_project_with_its_own_core_keeps_both_on_the_sketch(self) -> None:
        self.write(
            {
                "src/api/a.py": "import svc.s\nfrom core.c import C\nA = 1\nB = 2\nD = 3\n",
                "src/svc/s.py": "from real.r import R\n",
                "src/real/r.py": "R = 1\n",
                "src/core/c.py": "from orders.o import O\nC = 1\nE = 2\n",
                "src/orders/o.py": "from core.c import C\nO = 1\nF = 2\n",
            }
        )
        sketch = self.report()["graphs"]["proposed"]
        ids = [node["id"] for node in sketch["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue({"core", "_core"} <= set(ids))
        edges = {(edge["from"], edge["to"]) for edge in sketch["edges"]}
        self.assertIn(("api", "real"), edges)
        self.assertFalse([pair for pair in edges if pair[0] == pair[1]])

    def test_wrappers_that_point_at_each_other_do_not_loop(self) -> None:
        edges = [("a", "w"), ("w", "v"), ("v", "w")]
        self.assertEqual(
            {src for src, _ in arch_layout._past_wrappers(edges, {"w", "v"})}, {"a"}
        )

    def test_a_folder_name_cannot_open_a_script_block(self) -> None:
        page = arch_report.render_html_report({"project": "<!--<script>"})
        self.assertNotIn("<!--<script>", page)
        self.assertIn("\\u003c!--\\u003cscript>", page)


class ReviewFlagTests(ProjectCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(
            {
                "src/a/x.py": "from b.y import Y\nX = 1\n",
                "src/b/y.py": "from a.x import X\nY = 1\n",
            }
        )
        self.cut = self.report()["cuts"][0]["id"]

    def test_verdicts_appear_on_the_card_and_keep_the_score(self) -> None:
        out = self.root / "out/report.json"
        before = self.report()["baseScore"]
        code, text, _ = self.run_cli(
            "--json",
            str(out),
            "--html",
            str(out.with_suffix(".html")),
            "--reject",
            f"{self.cut}=Kept on purpose = decision 4",
            "--note",
            f"{self.cut}=Checked both callers",
        )
        report = json.loads(out.read_text())
        self.assertEqual((code, report["baseScore"]), (0, before))
        self.assertIn("Rejected in review: 1", text)
        self.assertEqual(report["cuts"][0]["rejected"], "Kept on purpose = decision 4")
        self.assertEqual(report["cuts"][0]["note"], "Checked both callers")
        self.assertEqual(report["cuts"][0]["id"], self.cut)

    def test_a_verdict_needs_a_known_cut_and_a_text(self) -> None:
        for value, words in (("C-0=no", "is not a cut"), (self.cut, "write ID=text")):
            with self.subTest(value):
                code, _, err = self.run_cli("--reject", value)
                self.assertEqual(code, 2)
                self.assertIn(words, err)

    def test_a_cut_check_passes_only_while_the_code_is_the_same(self) -> None:
        self.assertEqual(self.run_cli("--check-cut", self.cut)[0], 0)
        self.write({"src/a/x.py": "X = 1\n"})
        code, _, err = self.run_cli("--check-cut", self.cut)
        self.assertEqual(code, 1)
        self.assertIn(f"STALE: {self.cut}", err)
        self.assertNotIn("INCOMPLETE", err)

    def test_a_cut_id_does_not_depend_on_where_the_checkout_lives(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.root = Path(folder).resolve()
            self.write(
                {
                    "src/a/x.py": "from b.y import Y\nX = 1\n",
                    "src/b/y.py": "from a.x import X\nY = 1\n",
                }
            )
            self.assertEqual(self.report()["cuts"][0]["id"], self.cut)

    def test_a_scan_with_gaps_names_them(self) -> None:
        self.write({f"src/c/bad{i}.py": "def (:\n" for i in range(4)})
        self.write({"src/c/z.py": "from .gone import G\n", "src/c/r.rs": ""})
        cut = self.report()["cuts"][0]["id"]
        code, _, err = self.run_cli("--check-cut", cut)
        self.assertEqual(code, 1)
        self.assertNotIn("STALE", err)
        self.assertIn("c/bad0.py (cannot be parsed)", err)
        self.assertIn("c/z.py -> .gone (not found)", err)
        self.assertIn("1 more in the --json report", err)

    def test_a_check_without_any_source_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.root = Path(folder)
            code, _, err = self.run_cli("--check-cut", self.cut)
        self.assertEqual(code, 1)
        self.assertIn("no usable source files", err)


class DirectGraphTests(ProjectCase):
    def direct(self) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = arch_direct.main(["--root", str(self.root), "--src", "."])
            except SystemExit as stop:
                code = int(str(stop.code))
        return code, out.getvalue(), err.getvalue()

    def test_installed_code_is_skipped_and_encodings_are_read(self) -> None:
        self.write({"a.py": "import b\n", "node_modules/x/bad.py": "print 1\n"})
        self.write({"env3/pyvenv.cfg": "", "env3/lib/bad.py": "print 1\n"})
        (self.root / "b.py").write_bytes(b"# coding: latin-1\nname = '\xe9'\n")
        code, out, _ = self.direct()
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["imports"], {"a.py": ["b.py"], "b.py": []})

    def test_a_problem_is_one_line_and_exit_2(self) -> None:
        self.write({"a.py": "def (:\n"})
        code, out, err = self.direct()
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.splitlines()[-1].endswith("Cannot parse a.py"))


if __name__ == "__main__":
    unittest.main()
