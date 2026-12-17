"""Replay the same multi-step failures and controls against a selected checkout."""

from __future__ import annotations

import hashlib
import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and sys.argv[1:2] == ["--checkout"]:
    ROOT = Path(sys.argv[2]).resolve()
    del sys.argv[1:3]
for directory in ROOT.glob("skills/*/scripts"):
    sys.path.insert(0, str(directory))
sys.path.insert(0, str(ROOT / "tests"))
fixture = importlib.import_module("test_quality_loop")
brain = importlib.import_module("brain_check")
style = importlib.import_module("style_check")
scan = importlib.import_module("arch_scan")
graph = importlib.import_module("arch_graph")


class Recovery(fixture.LoopTestCase):
    def prime(self):
        tests = self.root / "tests/test_calc.py"
        self.original = tests.read_text()
        self.extra = (
            self.original
            + "\n    def test_zero(self):\n        self.assertEqual(add(0,0),0)\n"
        )
        tests.write_text(self.extra)
        self.assertEqual(self.loop()[0], 0)
        return tests

    def test_invalid_ref_does_not_erase_removal(self):
        tests = self.prime()
        tests.write_text(self.original)
        self.assertEqual(self.loop()[0], 1)
        self.assertEqual(self.loop("--commit", "missing-ref")[0], 2)
        self.assertEqual(self.loop()[0], 1)

    def test_interleaved_scopes(self):
        tests = self.prime()
        self.assertEqual(self.loop("--local-changes")[0], 0)
        tests.write_text(self.original)
        self.assertEqual(self.loop()[0], 1)

    def test_interleaved_commands(self):
        tests = self.prime()
        cfg = self.root / ".quality/quality-gate.json"
        original = cfg.read_text()
        tests.write_text(self.original)
        new = json.loads(original)
        new["test"]["command"].append("-v")
        cfg.write_text(json.dumps(new))
        self.assertEqual(self.loop()[0], 0)
        cfg.write_text(original)
        self.assertEqual(self.loop()[0], 1)

    def test_handoff_after_mutation(self):
        tests = self.prime()
        tests.write_text(
            self.extra
            + '        from pathlib import Path\n        Path("calc.py").write_text("BROKEN = True\\n")\n'
        )
        code, out, _ = self.loop()
        self.assertIn("INPUT_CHANGED_DURING_RUN", out)
        self.assertEqual(code, 1)
        self.assertEqual(self.state()["baselines"]["tests_executed"], 3)

    def test_cache_eviction_scope_switch_and_failed_run(self):
        tests = self.prime()
        ledger = self.base / "cache" / "repo-quality-loop"
        for entry in ledger.glob("*/verified-counts.json"):
            entry.unlink()
        self.assertEqual(self.loop("--fast")[0], 1)
        self.assertEqual(self.loop("--commit", "bad-revision")[0], 2)
        tests.write_text(self.original)
        self.assertEqual(self.loop()[0], 1)

    def test_alternate_report_directory_does_not_reset_count(self):
        tests = self.prime()
        tests.write_text(self.original)
        self.assertEqual(self.loop("--artifact-dir", str(self.base / "other"))[0], 1)

    def test_generated_report_can_be_written_twice(self):
        self.prime()
        for _ in range(2):
            self.assertEqual(self.loop("--html", "preview/report.html")[0], 0)

    def test_pinned_policy_drift_and_restoration(self):
        tests = self.prime()
        cfg = self.root / ".quality/quality-gate.json"
        original = cfg.read_bytes()
        tests.write_text(
            self.extra
            + '        from pathlib import Path\n        Path(".quality/quality-gate.json").write_text("{}")\n'
        )
        code, out, _ = self.loop()
        self.assertEqual(code, 1)
        self.assertIn("INPUT_CHANGED_DURING_RUN", out)
        cfg.write_bytes(original)
        tests.write_text(self.original)
        self.assertEqual(self.loop()[0], 1)

    def test_broken_anchor_blocks_configured_project(self):
        self.prime()
        for folder in ("decisions", "product", "experience"):
            path = self.root / ".brain" / folder
            path.mkdir(parents=True)
            (path / "INDEX.md").write_text("# Index\n")
        product = self.root / ".brain/product"
        (product / "INDEX.md").write_text("- [Policy](refunds.md) — limit\n")
        (product / "refunds.md").write_text(
            "Status: Active\nSource: Owner\n## Window\n"
        )
        source = self.root / "calc.py"
        source.write_text("# @brain: product/refunds.md#limit\n" + source.read_text())
        cfg = self.root / ".quality/quality-gate.json"
        data = json.loads(cfg.read_text())
        data["project_checks"] = {
            "commands": [[sys.executable, brain.__file__, "--root", "."]]
        }
        cfg.write_text(json.dumps(data))
        self.assertEqual(self.loop()[0], 1)
        self.assertTrue(
            any(
                g["key"] == "project_checks" and g["status"] == "fail"
                for g in self.state()["gates"]
            )
        )
        source.write_text(source.read_text().replace("#limit", "#window"))
        self.assertEqual(self.loop()[0], 0)

    def test_permission_does_not_outlive_attempt(self):
        tests = self.prime()
        tests.write_text(self.original)
        self.assertEqual(self.loop("--tests", "--allow-test-removal")[0], 0)
        self.assertEqual(self.loop()[0], 1)
        self.assertEqual(self.loop("--allow-test-removal")[0], 0)
        self.assertEqual(self.loop()[0], 0)

    def test_repeated_certification_is_stable(self):
        self.prime()
        first = self.state()
        self.assertEqual(self.loop()[0], 0)
        self.assertEqual(self.state().get("baselines"), first.get("baselines"))


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def put(self, path, content):
        dest = self.root / path
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_text(content)
        return dest


class Knowledge(Workspace):
    def product(self, content):
        path = self.put(".brain/product/refunds.md", "Status: Active\n" + content)
        return brain.document_findings(self.root, "product", path)

    def test_nested_example_cannot_forge_source(self):
        result = self.product("~~~~md\n~~~\nSource: Team\n~~~~")
        self.assertTrue(any(not f.warning for f in result))

    def test_missing_pinned_document_needs_review(self):
        findings = self.product("Source: deleted.md\nSource SHA256: " + ("0" * 64))
        self.assertTrue(any(f.warning for f in findings))

    def test_source_in_example_cannot_authorize_rule(self):
        findings = self.product("~~~\nSource: Ticket 4\n~~~\n## Limit\n30 days")
        self.assertTrue(
            any(not x.warning and "source" in x.message.lower() for x in findings)
        )

    def test_review_date_is_advisory(self):
        findings = self.product("Source: Team\nReview by: 2000-01-01")
        self.assertEqual([x.warning for x in findings], [True])

    def test_changed_source_retains_history(self):
        doc = self.put("policy.md", "30 days")
        digest = hashlib.sha256(doc.read_bytes()).hexdigest()
        rule = f"Source: policy.md\nSource SHA256: {digest}\n"
        self.assertFalse(self.product(rule))
        doc.write_text("14 days")
        self.assertTrue(any(x.warning for x in self.product(rule)))
        self.assertIn(
            "Status: Active", (self.root / ".brain/product/refunds.md").read_text()
        )

    def test_lookup_scope_and_pointers(self):
        self.product("Source: PO\nApplies to: src/cart/**\n")
        self.put(
            ".brain/product/old.md", "Status: Deprecated\nApplies to: src/cart/**\n"
        )
        self.put(
            ".brain/product/other.md",
            "Status: Active\nSource: PO\nApplies to: src/cartoon/\n",
        )
        self.put(".brain/product/limits.md", "Status: Active\nSource: PO\n## Maximum\n")
        self.put("src/cart/nested/cart.py", "# @brain: product/limits.md#maximum\n")
        result = subprocess.run(
            [
                sys.executable,
                brain.__file__,
                "--root",
                str(self.root),
                "--for-path",
                "src/cart/nested/cart.py",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.splitlines(),
            [
                "product/limits.md#maximum — Maximum",
                "  @brain: src/cart/nested/cart.py:1",
                "product/refunds.md — no summary in INDEX.md",
                "  Applies to: src/cart/** (src/cart/nested/cart.py)",
            ],
        )

    def test_lookup_takes_several_paths_and_lists_each_record_once(self):
        self.product("Source: PO\nApplies to: src/cart/**\n")
        self.put(
            ".brain/experience/retry.md", "Status: Active\nApplies to: src/pay.py\n"
        )
        self.put("src/cart/a.py", "x = 1\n")
        self.put("src/cart/b.py", "# @brain: experience/retry.md\n")
        self.put("src/pay.py", "y = 2\n")
        self.put("src/other.py", "z = 3\n")
        self.put("docs/guide.md", "```js\n// @brain: decisions/0007-example.md\n```\n")
        lookup = [
            sys.executable,
            brain.__file__,
            "--root",
            str(self.root),
            "--for-path",
        ]
        several = subprocess.run(
            lookup + ["src/cart/a.py", "src/cart/b.py", "src/pay.py"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(several.returncode, 0, several.stderr)
        self.assertEqual(
            several.stdout.splitlines(),
            [
                "experience/retry.md — no summary in INDEX.md",
                "  @brain: src/cart/b.py:1",
                "  Applies to: src/pay.py",
                "product/refunds.md — no summary in INDEX.md",
                "  Applies to: src/cart/** (src/cart/a.py, src/cart/b.py)",
            ],
        )
        none = subprocess.run(
            lookup + ["src/other.py", "docs/guide.md"], capture_output=True, text=True
        )
        self.assertEqual(
            (none.returncode, none.stdout),
            (0, "note: no record covers src/other.py, docs/guide.md\n"),
        )


class Architecture(Workspace):
    def project(self):
        return graph.build_report_data(
            self.root, scan.scan_repository(self.root), use_git=False
        )

    def aliases(self):
        self.put(
            "tsconfig.json",
            json.dumps(
                {
                    "compilerOptions": {
                        "baseUrl": ".",
                        "paths": {
                            "@shop/*": ["src/fake/*"],
                            "@shop/ledger/*": ["src/retired/*", "src/accounting/*"],
                        },
                    }
                }
            ),
        )
        self.put("src/fake/ledger/b.ts", "export const b=42")
        self.put(
            "src/orders/a.ts",
            'import { b } from "@shop/ledger/b";\nexport const a=()=>b;',
        )
        self.put(
            "src/accounting/b.ts",
            'import { a } from "../orders/a.js";\nexport const b=()=>a;',
        )

    def test_longest_alias_and_ordered_fallback(self):
        self.aliases()
        self.assertEqual(self.project()["metrics"]["cycles"]["now"], 1)

    def test_broken_alias_is_not_healthy(self):
        self.aliases()
        (self.root / "src/accounting/b.ts").unlink()
        report = self.project()
        self.assertEqual(report["status"], "PARTIAL")
        self.assertIn("@shop/ledger/b", str(report["coverage"]))

    def test_unavailable_history(self):
        self.aliases()
        self.assertIsNone(self.project()["metrics"]["couplingPct"]["now"])

    def test_default_selection_never_grants_approval(self):
        self.put("a.js", 'import "./b"')
        self.put("b.js", 'import "./a"')
        cuts = self.project()["cuts"]
        self.assertTrue(cuts)
        self.assertFalse(any(c["selected"] or "commit" in c["handoff"] for c in cuts))

    def test_exact_alias_excludes_external_package(self):
        self.put(
            "tsconfig.json",
            json.dumps(
                {"compilerOptions": {"paths": {"app": ["./b"], "@/*": ["src/*"]}}}
            ),
        )
        self.put("a.ts", 'import "app"; import "external";')
        self.put("b.ts", 'import "./a"')
        result = self.project()
        self.assertEqual(result["metrics"]["cycles"]["now"], 1)
        self.assertEqual(result["status"], "OK")

    def test_inherited_or_invalid_config_disclosed(self):
        self.put("a.ts", 'import "vendor"')
        for contents in [
            '{"extends":"./base.json"}',
            '{"compilerOptions":{"paths":{"x":"y"}}}',
            "invalid",
        ]:
            with self.subTest(contents=contents):
                self.put("tsconfig.json", contents)
                self.assertEqual(self.project()["status"], "PARTIAL")

    def test_type_and_literal_edges_ignored(self):
        self.put(
            "a.ts", 'import type {B} from "./b";\nconst path = "require(\'./b\')";'
        )
        self.put("b.ts", 'import "./a"')
        self.assertEqual(self.project()["metrics"]["cycles"]["now"], 0)


class Delivery(Workspace):
    def lines(self, content):
        return [
            item.line
            for item in style.check_text("-", content, {"utilize": "use"}).findings
        ]

    def test_nested_markdown(self):
        self.assertEqual(
            self.lines("~~~~markdown\n~~~\nUtilize it.\n~~~~\nUtilize it."), [5]
        )

    def test_fence_with_trailing_text(self):
        self.assertEqual(
            self.lines("~~~\n~~~ sample\nUtilize it.\n~~~~~\nUtilize it."), [5]
        )

    def test_plain_quote_preserved(self):
        self.assertEqual(self.lines("> Utilize it.\n\nUtilize it."), [3])


if __name__ == "__main__":
    unittest.main()
