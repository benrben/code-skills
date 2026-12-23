"""Which reported line answers for a changed line, checked against real reports.

Each sample is a small program and the report that its coverage tool wrote.
The columns left of the source tell what a change to that line alone counts
as: ``C8`` is covered and ``U8`` uncovered by the hits of line 8, ``.`` is a
line that needs no test."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "code-discipline" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import diff_scope  # noqa: E402
import gate_coverage  # noqa: E402
import gate_coverage_data  # noqa: E402
import gate_coverage_readers as readers  # noqa: E402

# Jest 30.5.2 (coverage-final.json), Vitest 4 (lcov), Jest with V8 (lcov).
JS = """\
C1  C1  C1 | const table = {
C1  .   C2 |   a: 1,
C1  .   C3 |   b: 2,
.   .   .  | };
.   .   .  |
.   .   C6 | function pick(flag, a, b) {
C7  C7  C7 |   if (flag) {
C8  C8  C8 |     return Math.max(
C8  C8  C9 |       a,
C8  C8  C10|       b,
.   .   .  |     );
.   .   .  |   }
.   .   .  |   // a comment
U14 U14 U14|   const list = [
U14 U14 U15|     a,
.   .   .  |
U14 U14 U17|     b,
.   .   .  |     // inner comment
U14 U14 U19|     table.a,
.   .   .  |   ];
U21 U21 U21|   const text = `one
U21 .   U22| two ${a}
U21 .   U23| three`;
U24 U24 U24|   const f = (x) => {
U25 U25 U25|     const y = x + 1;
.   .   .  |
U27 U27 U27|     return y;
.   .   .  |   };
U29 U29 U29|   return list.map(
U30 U30 U30|     (v) => v * 2,
U29 U29 U31|   ).reduce((p, q) => {
U32 U32 U32|     return p + q;
U29 .   U33|   }, 0) + text.length + f(
U29 .   U34|     1,
.   .   .  |   );
.   .   .  | }
.   .   .  |
C38 C38 C38| const never = (
C38 C38 U39|   a,
C38 C38 U40|   b,
U41 U41 U41| ) => a
U41 .   C42|   + b;
.   .   .  |
.   .   C44| class K {
C45 C45 C45|   static z = [
C45 C45 C46|     1,
C45 C45 C47|     2,
.   .   .  |   ];
.   .   .  |
.   .   C50|   method(
.   .   U51|     a,
.   .   U52|     b,
.   .   .  |   ) {
U54 U54 U54|     return {
U54 .   U55|       a,
U54 .   U56|       b,
.   .   .  |     };
.   .   .  |   }
.   .   .  | }
.   .   .  |
C61 .   C61| module.exports = { pick, never, K };
"""
JS_STATEMENTS = (
    "1-4 1; 7-12 1; 8-11 1; 14-20 0; 21-23 0; 24-28 0; 25-25 0; 27-27 0; 29-35 0; "
    "30-30 0; 32-32 0; 38-42 1; 41-42 0; 45-48 1; 54-57 0; 61-61 1"
)
JS_VITEST = "1,1 7,1 8,1 14,0 21,0 24,0 25,0 27,0 29,0 30,0 32,0 38,1 41,0 45,1 54,0"
JS_V8 = (
    "1,1 2,1 3,1 4,1 5,1 6,1 7,1 8,1 9,1 10,1 11,1 12,1 13,0 14,0 15,0 16,0 17,0 18,0 "
    "19,0 20,0 21,0 22,0 23,0 24,0 25,0 26,0 27,0 28,0 29,0 30,0 31,0 32,0 33,0 34,0 "
    "35,0 36,0 37,1 38,1 39,0 40,0 41,0 42,1 43,1 44,1 45,1 46,1 47,1 48,1 49,1 50,1 "
    "51,0 52,0 53,0 54,0 55,0 56,0 57,0 58,0 59,1 60,1 61,1"
)

# The same three tools.
TS = """\
.   .   .  | import type { X } from './x';
.   .   .  |
.   .   .  | export interface Shape {
.   .   .  |   a: number;
.   .   .  |   b: string;
.   .   .  | }
.   .   .  |
.   .   .  | type Alias = {
.   .   .  |   c: number;
.   .   .  | };
.   .   .  |
.   .   C12| export function pick(
.   .   .  |   flag: boolean,
.   .   .  |   a: number,
.   .   .  |   b: number,
.   .   C16| ): number {
C17 C17 C17|   if (flag) {
C18 C18 C18|     return a;
.   .   .  |   }
.   .   U20|   const shape: {
.   .   .  |     c: number;
.   .   .  |     d: string;
U23 U23 U23|   } = {
U23 .   U24|     c: a,
U23 .   U25|     d: 'x',
.   .   .  |   };
.   .   .  |   interface Inner {
.   .   .  |     q: number;
.   .   .  |   }
U30 U30 U30|   const other = shape as unknown as {
.   .   .  |     c: number;
.   .   .  |   };
U33 U33 U33|   return (
U33 U33 U34|     other.c +
U33 U33 U35|     b
.   .   .  |   );
.   .   .  | }
.   .   .  |
C39 C39 C39| export const x: X | Alias | undefined = undefined;
"""
TS_STATEMENTS = "17-19 1; 18-18 1; 23-26 0; 30-32 0; 33-36 0; 39-39 1"
TS_VITEST = "17,1 18,1 23,0 30,0 33,0 39,1"
TS_V8 = (
    "1,1 2,1 3,1 4,1 5,1 6,1 7,1 8,1 9,1 10,1 11,1 12,1 13,1 14,1 15,1 16,1 17,1 18,1 "
    "19,1 20,0 21,0 22,0 23,0 24,0 25,0 26,0 27,0 28,0 29,0 30,0 31,0 32,0 33,0 34,0 "
    "35,0 36,0 37,0 38,1 39,1"
)

# Go 1.25. A block covers its blank lines and comments.
GO = """\
.  | package m
.  |
.  | type Pair struct {
.  | \tA int
.  | \tB int
.  | }
.  |
.  | var table = map[string]int{
.  | \t"a": 1,
.  | \t"b": 2,
.  | }
.  |
C13| func max(a, b int) int { return a + b }
.  |
.  | func Pick(
.  | \tflag bool,
.  | \ta int,
.  | \tb int,
C19| ) int {
C20| \tif flag {
C21| \t\treturn max(
C22| \t\t\ta,
C23| \t\t\tb,
.  | \t\t)
.  | \t}
.  | \t// a comment
U27| \tlist := []int{
U28| \t\ta,
.  |
U30| \t\tb,
.  | \t\t// inner
.  | \t}
.  |
U34| \treturn max(
U35| \t\tlist[0],
U36| \t\tlist[1],
.  | \t)
.  | }
"""
GO_REPORT = """\
mode: atomic
m.go:13.24,13.40 1 1
m.go:19.7,20.10 1 1
m.go:20.10,25.3 1 1
m.go:27.2,37.3 2 0
"""

# JaCoCo 0.8.12 leaves out arguments that are plain variables.
JAVA = """\
.  | package p;
.  |
.  | import java.util.List;
.  |
U5 | public class M {
.  |     static int max(int a, int b) {
C7 |         return Math.max(a, b);
.  |     }
.  |
.  |     public static int pick(
.  |         boolean flag,
.  |         int a,
.  |         int b
.  |     ) {
C15|         if (flag) {
C16|             return max(
C16|                 a,
C16|                 b
.  |             );
.  |         }
.  |         // a comment
U22|         List<Integer> list = List.of(
U23|             a,
.  |
U25|             b,
.  |             // inner
U27|             3,
U28|             max(a, b),
U29|             "x".length()
.  |         );
U31|         String text = "a"
.  |             + a
.  |             + "b";
U34|         return max(
U35|             list.get(0),
U36|             text.length()
.  |         );
.  |     }
.  |
.  |     void nothing() {
U41|     }
.  |
.  |     public static void main(String[] x) {
C44|         pick(true, 1, 2);
C45|     }
.  | }
"""
JAVA_LINES = (
    "5,0 7,4 15,2 16,4 22,0 23,0 25,0 27,0 28,0 29,0 31,0 34,0 35,0 36,0 41,0 44,5 45,1"
)

# gcov leaves out inner lines without a call.
C = """\
C1 | int max2(int a, int b) { return a > b ? a : b; }
.  |
C3 | int pick(
.  |     int flag,
.  |     int a,
.  |     int b)
.  | {
C8 |     if (flag) {
C9 |         return max2(
C9 |             a,
C9 |             b);
.  |     }
.  |     /* a comment */
U14|     int list[] = {
.  |         a,
.  |
.  |         b,
.  |         3,
.  |     };
U20|     return max2(
U20|         list[0],
U22|         max2(a, b)
U20|             + 4);
.  | }
C25| int main(void) { return pick(1, 0, 0); }
"""
C_REPORT = """\
        -:    0:Source:m.c
        1:    1:
        1:    3:
        1:    8:
        1:    9:
    #####:   14:
    #####:   20:
    #####:   22:
        1:   25:
"""

# Ruby 2.6.10 reports the first element, not the line with the bracket.
RUBY = """\
C1 | def pick(flag, a, b)
C2 |   if flag
.  |     return [
C4 |       a,
C4 |       b,
C4 |     ].max
.  |   end
.  |   # a comment
.  |   list = [
U10|     a,
.  |
U10|     b,
U10|     [a, b].max,
.  |   ]
U15|   list.map do |v|
U16|     v + 1
.  |   end
U18|   foo(
U18|     a: a,
U18|     b: b,
.  |   )
.  | end
"""
RUBY_LINES = [
    1,
    1,
    None,
    1,
    None,
    None,
    None,
    None,
    None,
    0,
    None,
    None,
    None,
    None,
    0,
    0,
    None,
    0,
    None,
    None,
    None,
    None,
]

# coverlet 6, where a lone brace is real evidence.
CSHARP = """\
.  | namespace P;
.  | public class M {
C3 |     static int Max(int a, int b) => a + b;
.  |     public static int Pick(
.  |         bool flag,
.  |         int a,
.  |         int b)
C8 |     {
C9 |         if (flag)
C10|         {
C11|             return Max(
C12|                 a,
C13|                 b);
.  |         }
.  |         // a comment
U16|         var list = new[] {
U17|             a,
.  |
U19|             b,
.  |             // inner
U21|             3,
U22|         };
U23|         return Max(
U24|             list[0],
U25|             list[1]
U26|                 + 4);
C27|     }
.  | }
"""
CSHARP_LINES = (
    "3,1 8,1 9,1 10,1 11,1 12,1 13,1 16,0 17,0 18,0 19,0 20,0 21,0 22,0 23,0 24,0 "
    "25,0 26,0 27,1"
)


def split_columns(annotated):
    """(expected value per line of each column, source lines)."""
    rows = [line.partition("|") for line in annotated.splitlines()]
    values = [row[0].replace(".", " . ").split() for row in rows]
    source = [row[2][1:] for row in rows]
    return list(zip(*values)), source


def scope_of(path, source, coverage, *added):
    change = diff_scope.FileChange(path, frozenset(added))
    changes = diff_scope.ChangeSet("local", files={path: change})
    return gate_coverage.file_scope(path, source, changes, coverage)


def answers(path, source, coverage):
    """What a change to each line alone counts as."""
    found = []
    for number in range(1, len(source) + 1):
        scope = scope_of(path, source, coverage, number)
        covered = [f"C{line}" for line in scope.covered]
        found.append(" ".join(covered + [f"U{n}" for n in scope.uncovered]) or ".")
    return tuple(found)


def lcov(path, lines):
    records = "\n".join(f"DA:{line}" for line in lines.split())
    return readers.parse_lcov(f"SF:{path}\n{records}\nend_of_record\n")[path]


def istanbul(path, statements, branches=None):
    """``first-last hits`` of each statement, as in coverage-final.json."""
    spans = {}
    hits = {}
    for index, statement in enumerate(statements.split("; ")):
        lines, count = statement.split()
        start, end = map(int, lines.split("-"))
        spans[str(index)] = {
            "start": {"line": start, "column": 0},
            "end": {"line": end, "column": None},
        }
        hits[str(index)] = int(count)
    places = {
        str(index): {"loc": {"start": {"line": line}}, "locations": []}
        for index, line in enumerate(branches or {})
    }
    taken = {str(i): counts for i, counts in enumerate((branches or {}).values())}
    entry = {
        "path": path,
        "statementMap": spans,
        "s": hits,
        "branchMap": places,
        "b": taken,
    }
    return readers.parse_istanbul_json(json.dumps({path: entry}))[path]


def coverage_of(lines):
    pairs = (pair.split(",") for pair in lines.split())
    return gate_coverage_data.FileCoverage(
        {int(line): int(hits) for line, hits in pairs}
    )


class RealReportTests(unittest.TestCase):
    maxDiff = None

    def assert_answers(self, path, annotated, *reports):
        expected, source = split_columns(annotated)
        self.assertEqual(len(expected), len(reports))
        for column, coverage in zip(expected, reports):
            self.assertEqual(answers(path, source, coverage), column)

    def test_javascript(self):
        self.assert_answers(
            "m.js",
            JS,
            istanbul("m.js", JS_STATEMENTS),
            lcov("m.js", JS_VITEST),
            lcov("m.js", JS_V8),
        )

    def test_typescript(self):
        self.assert_answers(
            "t.ts",
            TS,
            istanbul("t.ts", TS_STATEMENTS),
            lcov("t.ts", TS_VITEST),
            lcov("t.ts", TS_V8),
        )

    def test_go(self):
        self.assert_answers("m.go", GO, readers.parse_go_cover(GO_REPORT)["m.go"])

    def test_java(self):
        rows = (pair.split(",") for pair in JAVA_LINES.split())
        lines = "".join(
            f'<line nr="{line}" mi="{int(hits == "0")}" ci="{hits}" mb="0" cb="0"/>'
            for line, hits in rows
        )
        report = (
            '<report name="r"><package name="p"><sourcefile name="M.java">'
            f"{lines}</sourcefile></package></report>"
        )
        self.assert_answers("p/M.java", JAVA, readers.parse_jacoco(report)["p/M.java"])

    def test_c(self):
        coverage = readers.PARSERS["gcov"](C_REPORT)["m.c"]
        self.assert_answers("m.c", C, coverage)

    def test_ruby(self):
        report = json.dumps({"files": {"m.rb": {"lines": RUBY_LINES}}})
        coverage = readers.parse_ruby_coverage(report)["m.rb"]
        self.assert_answers("m.rb", RUBY, coverage)

    def test_csharp(self):
        self.assert_answers("M.cs", CSHARP, coverage_of(CSHARP_LINES))


class StatementTests(unittest.TestCase):
    def answer(self, path, text, coverage, line):
        scope = scope_of(path, text.splitlines(), coverage, line)
        return sorted(scope.covered), sorted(scope.uncovered)

    def test_a_changed_condition_asks_for_both_branches(self):
        text = "if (\n  a &&\n  b\n) {\n  run();\n}\n"
        coverage = istanbul("m.js", "1-6 1; 5-5 1", {1: [1, 0]})
        scope = scope_of("m.js", text.splitlines(), coverage, 3)
        self.assertEqual((scope.covered, scope.branches), ({1}, {1: (1, 2)}))

    def test_words_that_only_open_a_block_have_no_value(self):
        text = "\n".join(
            (
                "outer(() => {",
                "  try {",
                "    run();",
                "  } catch (error) {",
                "    stop();",
                "  } finally {",
                "    switch (a) {",
                "      case 1:",
                "        go();",
                "      default:",
                "    }",
                "  }",
                "  if (a) {",
                "    go();",
                "  } else {",
                "    go();",
                "  }",
                "});",
            )
        )
        coverage = istanbul("m.js", "1-18 0")
        for line in (2, 4, 6, 8, 10, 11, 15, 17, 18):
            with self.subTest(line=line):
                self.assertEqual(self.answer("m.js", text, coverage, line), ([], []))
        self.assertEqual(self.answer("m.js", text, coverage, 3), ([], [1]))

    def test_types_inside_a_statement_have_no_value(self):
        text = "\n".join(
            (
                "make<{",
                "  readonly a: Set<string>;",
                "  b?: Other;",
                "  [key: string]: number;",
                "  'c-d': string,",
                "}>({",
                "  a: value,",
                "} as unknown as Shape);",
            )
        )
        coverage = istanbul("m.ts", "1-8 0")
        for line in (2, 3, 4, 5, 8):
            with self.subTest(line=line):
                self.assertEqual(self.answer("m.ts", text, coverage, line), ([], []))
        self.assertEqual(self.answer("m.ts", text, coverage, 7), ([], [1]))

    def test_block_comments_never_count(self):
        text = "call(\n  /* one\n     two */\n  a, /* tail */\n  /* lead */ b\n);\n"
        dense = lcov("m.js", "1,0 2,0 3,0 4,0 5,0 6,0")
        sparse = lcov("m.js", "1,0")
        for line, dense_answer, sparse_answer in (
            (2, [], []),
            (3, [], []),
            (4, [4], [1]),
            (5, [5], [1]),
        ):
            with self.subTest(line=line):
                self.assertEqual(
                    self.answer("m.js", text, dense, line), ([], dense_answer)
                )
                self.assertEqual(
                    self.answer("m.js", text, sparse, line), ([], sparse_answer)
                )

    def test_a_comment_that_never_ends_is_text(self):
        text = "const glob = `\n/* every file`;\nrun();\n"
        coverage = lcov("m.js", "1,0 2,0 3,0")
        self.assertEqual(self.answer("m.js", text, coverage, 2), ([], [2]))
        self.assertEqual(self.answer("m.js", text, coverage, 3), ([], [3]))

    def test_brackets_that_do_not_match_tell_nothing(self):
        text = "call(\n  a,\n  {\n  )\n  b,\n"
        coverage = lcov("m.js", "1,0")
        for line in (2, 5):
            self.assertEqual(self.answer("m.js", text, coverage, line), ([], []))
        crossed = "call([\n  a,\n);\nrun(b);\n"
        self.assertEqual(self.answer("m.js", crossed, coverage, 2), ([], [1]))
        self.assertEqual(self.answer("m.js", "a)\nb\n", coverage, 2), ([], []))

    def test_a_language_without_brackets_to_follow_is_left_alone(self):
        coverage = coverage_of("1,0")
        self.assertEqual(self.answer("m.ex", "call(\n  a\n)\n", coverage, 2), ([], []))

    def test_a_c_condition_runs_but_parameters_do_not(self):
        text = "int f(\n    int a)\n{\n    if (\n        a)\n    {\n    }\n}\n"
        coverage = coverage_of("1,1 4,0")
        self.assertEqual(self.answer("m.c", text, coverage, 2), ([], []))
        self.assertEqual(self.answer("m.c", text, coverage, 5), ([], [4]))

    def test_ruby_structure_and_comments_have_no_value(self):
        text = "call(\n  # why\n  run do\n    a\n  end,\n  b\n)\n"
        coverage = coverage_of("1,0 4,1")
        for line, expected in ((2, []), (5, []), (6, [1])):
            with self.subTest(line=line):
                self.assertEqual(
                    self.answer("m.rb", text, coverage, line), ([], expected)
                )

    def test_merged_reports_keep_their_statements(self):
        merged = istanbul("m.js", "1-3 0")
        merged.merge(istanbul("m.js", "5-7 1"))
        text = "a(\n  b,\n);\n\nc(\n  d,\n);\n"
        self.assertEqual(self.answer("m.js", text, merged, 2), ([], [1]))
        self.assertEqual(self.answer("m.js", text, merged, 6), ([5], []))

    def test_the_whole_repository_counts_reported_lines_only(self):
        changes = diff_scope.ChangeSet(diff_scope.REPOSITORY)
        coverage = istanbul("m.js", "1-3 1; 5-5 0")
        source = "a(\n  b,\n);\n\nc();\n".splitlines()
        scope = gate_coverage.file_scope("m.js", source, changes, coverage)
        self.assertEqual((scope.covered, scope.uncovered), ({1}, {5}))


if __name__ == "__main__":
    unittest.main()
