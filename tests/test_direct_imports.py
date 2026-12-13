"""Tests for the direct dependency view and its reporting boundary."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from test_architecture_simplifier import SCRIPTS, _write

sys.path.insert(0, str(SCRIPTS))
import arch_direct  # noqa: E402
from arch_imports import PythonImports  # noqa: E402

sys.path.pop(0)


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import graph_contract

sys.path.pop(0)


class DirectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = "packages/code"
        self.src = self.root / self.source

    def test_member_precedence_mixed_imports_and_reporting_base(self):
        _write(self.src, "p/__init__.py", "from . import x")
        _write(self.src, "p/x.py", "from . import y, x\nimport p.y as z")
        _write(self.src, "p/y.py", "def load():\n from p import x, value")
        _write(self.src, "consumer.py", "import p\nimport elsewhere")
        report = arch_direct.measure(self.root, self.source)
        package, x, y, other = [
            self.source + "/" + s
            for s in ("p/__init__.py", "p/x.py", "p/y.py", "consumer.py")
        ]
        self.assertEqual(
            report["imports"], {package: [x], x: [y], y: [package, x], other: [package]}
        )
        self.assertEqual(report["components"], [(package, x, y)])
        self.assertEqual(report["incoming"], {package: 2, x: 2, y: 1, other: 0})
        self.assertEqual(report["edge_count"], 5)

    def test_distinct_report_is_opt_in(self):
        _write(self.src, "a.py", "import b")
        _write(self.src, "b.py", "import a")
        args = ["--root", str(self.root), "--src", self.source, "--relative-to", "src"]
        for flag in ([], ["--distinct-counts"]):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                graph_contract.main(args + flag)
            counts = json.loads(out.getvalue()).get("distinct_counts")
            self.assertEqual(counts, {"a.py": 1, "b.py": 1} if flag else None)

    def test_legacy_view_preserves_package_edges(self):
        visitor = PythonImports("other.py", "", {"p": "p/__init__.py", "p.x": "p/x.py"})
        visitor.read("from p import x")
        self.assertEqual(visitor.files, {"p/__init__.py", "p/x.py"})

    def test_typing_aliases_and_cli(self):
        _write(
            self.src,
            "a.py",
            "from typing import TYPE_CHECKING as TC\nif TC:\n import b\nelse:\n import c",
        )
        _write(self.src, "b.py", "")
        _write(self.src, "c.py", "")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            arch_direct.main(["--root", str(self.src), "--src", "."])
        report = json.loads(out.getvalue())
        self.assertEqual(report["imports"], {"a.py": ["c.py"], "b.py": [], "c.py": []})
        self.assertEqual(report["components"], [])

    def test_refuse_incomplete_graph(self):
        self.src.mkdir(parents=True)
        with self.assertRaises(ValueError):
            arch_direct.measure(self.root, self.source)
        _write(self.src, "a.py", "def (")
        with self.assertRaisesRegex(ValueError, "a.py"):
            arch_direct.measure(self.root, self.source)
        with self.assertRaises(ValueError):
            arch_direct.measure(self.src, "..")
        (self.src / "outside.py").symlink_to(self.root / "elsewhere")
        with self.assertRaisesRegex(ValueError, "link"):
            arch_direct.measure(self.root, self.source)

    def test_duplicate_module(self):
        _write(self.src, "pkg.py", "")
        _write(self.src, "pkg/__init__.py", "")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            arch_direct.measure(self.root, self.source)

    def test_compound_type_guards_keep_uncertain_runtime_paths(self):
        _write(
            self.src,
            "main.py",
            """import typing as t
if t.TYPE_CHECKING and available:
    import ghost
if available or not t.TYPE_CHECKING:
    import real
else:
    import ghost
if t.TYPE_CHECKING or available:
    import possible
else:
    import other
if not (not t.TYPE_CHECKING and True):
    import ghost
if t.TYPE_CHECKING or False:
    import ghost
""",
        )
        for name in ("real", "ghost", "possible", "other"):
            _write(self.src, name + ".py", "")
        graph = arch_direct.measure(self.src, ".")
        self.assertEqual(
            graph["imports"]["main.py"], ["other.py", "possible.py", "real.py"]
        )

    def test_contract_checks_requested_base_and_directed_pairs(self):
        _write(self.src, "a.py", "import b")
        _write(self.src, "b.py", "")
        args = ["--root", str(self.root), "--src", self.source, "--relative-to", "src"]
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            graph_contract.main(args)
        self.assertEqual(
            json.loads(stream.getvalue())["imports"], {"a.py": ["b.py"], "b.py": []}
        )
        path = self.root / "delivery.json"
        args += [
            "--check",
            str(path),
            "--keys",
            "layers",
            "links",
            "--files",
            "layers",
            "--edges",
            "links",
        ]
        path.write_text('{"layers":[["a.py"],["b.py"]],"links":["a.py>b.py"]}')
        with contextlib.redirect_stdout(io.StringIO()):
            graph_contract.main(args)
        for bad in [
            '{"layers":["packages/code/a.py"],"links":[]}',
            '{"layers":[],"links":["b.py>a.py"]}',
            '{"layers":[],"links":[],"extra":1}',
            '{"layers":[],"links":[],"links":[]}',
            '{"layers":[false],"links":[]}',
            '{"layers":"a.py","links":[]}',
            '{"layers":[],"links":[["a.py>b.py"]]}',
            '{"layers":[],"links":[NaN]}',
            '{"layers":[]}',
            "null",
        ]:
            path.write_text(bad)
            with (
                self.subTest(bad=bad),
                self.assertRaises(SystemExit),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                graph_contract.main(args)
        path.write_text('{"layers":[],"links":[]}')
        for flags in [
            args[:6] + ["--keys", "layers"],
            args + ["--files", "unknown"],
            args + ["--edges", "layers"],
        ]:
            with (
                self.assertRaises(SystemExit),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                graph_contract.main(flags)


class DistinctTests(unittest.TestCase):
    def test_distinct_after_cycle_and_diamond(self):
        graph = {"a": ["b", "c"], "b": ["a", "d"], "c": ["d"], "d": [], "x": []}
        self.assertEqual(
            graph_contract.distinct_counts(graph),
            {"a": 3, "b": 3, "c": 1, "d": 0, "x": 0},
        )
        graph["b"].remove("a")
        self.assertEqual(graph_contract.distinct_counts(graph)["b"], 1)
