"""Run the same behavioral checks against a checkout of the four skills."""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

checkout = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and sys.argv[1:2] == ["--checkout"]:
    checkout = Path(sys.argv[2]).resolve()
    del sys.argv[1:3]

for folder in (checkout / "skills").glob("*/scripts"):
    sys.path.insert(0, str(folder))

arch_analyze = importlib.import_module("arch_analyze")
arch_graph = importlib.import_module("arch_graph")
arch_scan = importlib.import_module("arch_scan")
brain_check = importlib.import_module("brain_check")
diff_scope = importlib.import_module("diff_scope")
gate_comments = importlib.import_module("gate_comments")
source_files = importlib.import_module("source_files")
style_check = importlib.import_module("style_check")


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, capture_output=True, check=True)


class CodeDiscipline(Project):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.git("config", "user.name", "Tester")
        self.git("config", "user.email", "tester@example.org")
        self.git("config", "core.quotePath", "true")
        self.git("config", "commit.gpgsign", "false")
        self.name = "src/café.py"
        self.write(self.name, "x = 0\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")

    def test_every_checker_sees_a_tracked_unicode_path(self):
        self.write(self.name, "x = 0\n# @brain: product/missing.md\n")
        self.assertEqual(
            [item.path for item in brain_check.check(self.root)], [self.name]
        )
        self.git("add", ".")
        staged = diff_scope.local_changes(self.root)
        self.git("commit", "-qm", "new pointer")
        for scope in (staged, diff_scope.commit_changes(self.root)):
            self.assertTrue(scope.is_added(self.name, 2))
            files = source_files.discover_source_files(self.root, {}, scope)
            self.assertEqual(files, [self.root / self.name])
            gate = gate_comments.evaluate_comments(self.root, scope)
            self.assertEqual(gate.measurements["missing_pointers"], 1)

    def test_rename_and_delete_retain_original_names(self):
        new = "src/שלום.py"
        self.git("mv", self.name, new)
        scope = diff_scope.local_changes(self.root)
        self.assertEqual(scope.base_path(new), self.name)
        self.assertEqual(scope.base_text(self.root, new), "x = 0\n")
        self.git("rm", "-f", new)
        self.assertIn(self.name, diff_scope.local_changes(self.root).deleted)

    def test_untracked_names_are_already_literal(self):
        name = "src/東京.py"
        self.write(name, "x = 0\n")
        self.assertEqual(diff_scope.local_changes(self.root).paths, (name,))

    def test_checkout_must_match_requested_commit(self):
        self.write(self.name, "x = 4\n")
        self.git("commit", "-qam", "other revision")
        with self.assertRaisesRegex(ValueError, "HEAD"):
            diff_scope.commit_changes(self.root, "HEAD^")

    def test_uncommitted_changes_cannot_certify_head(self):
        self.write(self.name, "x = 4\n")
        with self.assertRaisesRegex(ValueError, "tracked"):
            diff_scope.commit_changes(self.root)
        self.assertTrue(diff_scope.local_changes(self.root).includes(self.name))

    def test_staged_changes_cannot_certify_head(self):
        self.write(self.name, "x = 4\n")
        self.git("add", ".")
        with self.assertRaisesRegex(ValueError, "tracked"):
            diff_scope.commit_changes(self.root)

    def test_untracked_source_changes_commit_evidence(self):
        self.write("new_test.py", "assert False\n")
        with self.assertRaisesRegex(ValueError, "untracked"):
            diff_scope.commit_changes(self.root)

    def test_annotated_tag_resolves_to_head(self):
        self.git("tag", "-a", "release", "-m", "First build")
        self.assertEqual(
            diff_scope.commit_changes(self.root, "release"),
            diff_scope.commit_changes(self.root),
        )

    def test_non_commit_reference_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "commit"):
            diff_scope.commit_changes(self.root, "HEAD^{tree}")

    def test_ignored_build_outputs_do_not_invalidate_commit(self):
        self.write(".gitignore", "out/\n")
        self.git("add", ".")
        self.git("commit", "-qm", "ignore generated outputs")
        self.write("out/generated.py", "generated = True\n")
        self.assertEqual(diff_scope.commit_changes(self.root).paths, (".gitignore",))


class Brain(Project):
    def test_empty_sections_are_errors(self):
        for body in ("", "  \n## Consequences\nOther prose", "<!-- todo -->", "- "):
            with self.subTest(body=body):
                doc = "## Rejected Alternatives\n" + body
                self.assertTrue(brain_check.decision_findings(doc, "one.md"))

    def test_only_real_alternatives_count(self):
        fenced = "```md\n## Rejected Alternatives\n- Example\n```"
        self.assertTrue(brain_check.decision_findings(fenced, "one.md"))
        real = "## Rejected Alternatives\n- Another option was slower."
        self.assertFalse(brain_check.decision_findings(real, "one.md"))

    def test_product_review_date_is_optional_and_actionable(self):
        for date, count in [("", 0), ("2000-01-01", 1), ("2099-01-01", 0), ("oops", 1)]:
            self.write(
                "one.md",
                "Status: Active\nSource: PO\n"
                + (f"Review by: {date}\n" if date else ""),
            )
            findings = brain_check.document_findings(
                self.root, "product", self.root / "one.md"
            )
            self.assertEqual(len(findings), count)
            self.assertTrue(all(item.warning for item in findings))

    def lifecycle(self, links):
        for name, value in links.items():
            text = (
                "Status: Superseded\nSuperseded by: " + value
                if value
                else "Status: Active"
            )
            self.write("decisions/" + name, text)
        path = self.root / "decisions" / "one.md"
        return brain_check.lifecycle_findings(path, path.name, path.read_text())

    def test_self_reference_is_rejected(self):
        self.assertTrue(self.lifecycle({"one.md": "one.md"}))

    def test_indirect_cycle_is_rejected(self):
        self.assertTrue(
            self.lifecycle(
                {"one.md": "two.md", "two.md": "three.md", "three.md": "one.md"}
            )
        )

    def test_chain_can_reach_an_active_successor(self):
        self.assertFalse(
            self.lifecycle(
                {"one.md": "[next](two.md)", "two.md": "three.md", "three.md": None}
            )
        )

    def test_successor_stays_in_its_own_collection(self):
        self.write("unrelated.md", "Status: Active")
        self.assertTrue(self.lifecycle({"one.md": "../unrelated.md"}))

    def test_status_inside_an_example_has_no_authority(self):
        text = "```md\nStatus: Active\n```\nStatus: Deprecated"
        self.assertEqual(brain_check.status_of(text), "Deprecated")

    def test_conflicting_statuses_have_no_authority(self):
        self.assertIsNone(brain_check.status_of("Status: Active\nStatus: Deprecated"))

    def test_missing_guardrail_text_is_an_error(self):
        text = "Status: Active\n**Trigger:** bug\n**What Broke:** test\n**Rule:**  \n"
        findings = brain_check.experience_findings(self.root, text, "lesson.md")
        self.assertEqual(len(findings), 1)
        self.assertIn("Rule", findings[0].message)


class Architecture(Project):
    def report(self):
        return arch_graph.build_report_data(
            self.root, arch_scan.scan_repository(self.root), use_git=False
        )

    def test_no_evidence_never_scores(self):
        for ext in ("rs", "java"):
            self.write("app." + ext, "sample")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = arch_analyze.main(
                [
                    "--root",
                    str(self.root),
                    "--json",
                    str(self.root / "data.json"),
                    "--html",
                    str(self.root / "view.html"),
                ]
            )
        data = json.loads((self.root / "data.json").read_text())
        self.assertEqual(code, 2)
        self.assertIsNone(data["baseScore"])
        self.assertIn("UNSUPPORTED", buf.getvalue())
        self.assertNotIn("100/100", buf.getvalue())
        self.assertIn("UNSUPPORTED", (self.root / "view.html").read_text())

    def test_empty_or_unparseable_tree_has_no_score(self):
        self.assertIsNone(self.report()["baseScore"])
        self.write("only.py", "def broken(")
        data = self.report()
        self.assertIsNone(data["baseScore"])
        self.assertEqual(data["coverage"]["parseErrors"], ["only.py"])

    def test_break_a_cycle_before_suggesting_wrapper_deletions(self):
        self.write("users/a.py", "import orders.b")
        self.write("orders/b.py", "import users.a")
        result = self.report()
        self.assertEqual(result["metrics"]["cycles"]["now"], 1)
        self.assertEqual(result["metrics"]["wrappers"]["now"], 0)
        self.assertEqual(
            {node["id"] for node in result["graphs"]["proposed"]["nodes"]},
            {"users", "orders", "core"},
        )

    def test_qualified_type_guard_and_relative_else(self):
        self.write(
            "a.py",
            "import typing\nif typing.TYPE_CHECKING:\n    import c\nelse:\n    from . import b",
        )
        self.write("b.py", "import a")
        self.write("c.py", "import a")
        result = self.report()
        self.assertIn("b.py", result["issues"][0]["where"])
        self.assertNotIn("c.py", result["issues"][0]["where"])

    def test_deep_graph_preserves_distinct_cycles(self):
        nodes = tuple(str(i) for i in range(2000))
        edges = [(str(i), str(i + 1)) for i in range(1999)]
        edges.extend([("1", "0"), ("1999", "1998"), ("6", "6")])
        self.assertEqual(
            arch_graph.find_cycles(nodes, edges), [("0", "1"), ("1998", "1999")]
        )

    def test_flat_cycle_has_evidence(self):
        self.write("a.py", "import b as other\n")
        self.write("b.py", "from a import thing\n")
        result = self.report()
        self.assertEqual(result["metrics"]["cycles"]["now"], 1)
        self.assertLess(result["baseScore"], 100)
        self.assertIn("a.py", result["cuts"][0]["title"])
        self.assertIn("b.py", result["issues"][0]["where"])

    def test_relative_imports_in_nested_package(self):
        self.write("src/api/a.py", "from . import b\n")
        self.write("src/api/b.py", "from .a import value\n")
        self.write("src/other/x.py", "pass\n")
        self.assertEqual(self.report()["metrics"]["cycles"]["now"], 1)

    def test_strings_and_type_only_imports_do_not_create_cycles(self):
        self.write("a.py", "import b\n")
        self.write("b.py", 's = """\nimport a\n"""\nif TYPE_CHECKING:\n    import a\n')
        self.assertEqual(self.report()["metrics"]["cycles"]["now"], 0)

    def test_mixed_sources_disclose_limits(self):
        self.write("a.py", "import b\n")
        self.write("b.py", "invalid (")
        self.write("app.rs", "fn main() {}")
        data = self.report()
        self.assertEqual(data["status"], "PARTIAL")
        self.assertIn("b.py", data["coverage"]["parseErrors"])
        self.assertEqual(data["coverage"]["unsupported"], {".rs": 1})

    def test_local_script_imports_resolve_without_type_or_comment_edges(self):
        self.write("app.ts", 'import { start } from "./lib";\n')
        self.write(
            "lib/index.ts", 'import type { App } from "../app";\n// import "../app";\n'
        )
        self.write("lib/other.ts", "const note = \"require(\\'../app\\')\";\n")
        self.assertEqual(self.report()["metrics"]["cycles"]["now"], 0)
        self.write("lib/index.ts", 'export { entry } from "../app.js";\n')
        self.assertEqual(self.report()["metrics"]["cycles"]["now"], 1)
        self.write("left.js", 'require("./right");\n')
        self.write("right.js", 'import "./left";\n')
        self.assertEqual(self.report()["metrics"]["cycles"]["now"], 2)


class Response(unittest.TestCase):
    def test_instruction_limit_and_explanation_are_distinct(self):
        for start, count, expected in [
            ("Run", 20, 0),
            ("Run", 21, 1),
            ("We", 21, 0),
            ("We", 26, 1),
        ]:
            text = start + " word" * (count - 1) + "."
            findings = style_check.check_text("-", text, {}).findings
            self.assertEqual(len(findings), expected)

    def test_quotations_keep_their_words_and_line_numbers(self):
        prose = 'It says “utilize\nthis.” Then "utilize".\nWe utilize it.'
        findings = style_check.check_text("-", prose, {"utilize": "use"}).findings
        self.assertEqual([item.line for item in findings], [3])

    def test_custom_instruction_limit_preserves_description_default(self):
        limits = style_check.Limits(instruction_words=2)
        result = style_check.check_text("-", "Please open it. It is ready.", {}, limits)
        self.assertEqual(len(result.findings), 1)
        self.assertIn("limit 2", result.findings[0].message)

    def flagged(self, text):
        report = style_check.check_text("note", text, {"utilize": "use"})
        return [item.line for item in report.findings]

    def test_block_quotes_are_verbatim(self):
        self.assertEqual(
            self.flagged("> Please utilize this.\n> utilize\n\nWe utilize it."), [4]
        )

    def test_contraction_in_quoted_text(self):
        self.assertEqual(
            self.flagged("She said ‘don’t utilize it.’ We utilize it."), [1]
        )

    def test_apostrophes_in_normal_prose(self):
        self.assertEqual(self.flagged("Don't utilize what isn't needed."), [1])

    def test_markdown_rule_does_not_hide_a_document(self):
        self.assertEqual(self.flagged("---\n\nPlease utilize this."), [3])

    def test_inline_code_with_backticks(self):
        self.assertEqual(
            self.flagged("Use ``a `utilize` token``.\nThen utilize it."), [2]
        )

    def test_command_after_a_quote_keeps_its_limit(self):
        self.assertEqual(self.flagged('He said "ok."\nRun' + " word" * 20 + "."), [2])

    def test_url_at_end_does_not_join_two_sentences(self):
        first = "We" + " word" * 15 + " https://example.org."
        self.assertEqual(self.flagged(first + " We" + " word" * 12 + "."), [])


if __name__ == "__main__":
    unittest.main()
