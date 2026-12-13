"""Independent reliability scenarios. Run with a pinned code-skills environment."""

import hashlib
import importlib
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

root = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and len(sys.argv) > 1:
    root = Path(sys.argv[1]).resolve()
for directory in list(root.glob("skills/*/scripts")) + [root / "tests"]:
    sys.path.insert(0, str(directory))
arch_graph = importlib.import_module("arch_graph")
arch_scan = importlib.import_module("arch_scan")
bc = importlib.import_module("brain_check")
sc = importlib.import_module("style_check")
vd = importlib.import_module("verify_delivery")
fixture = importlib.import_module("quality_repo_fixture")
git, make_python_repository, write_test_config, TESTS, CALC = (
    fixture.git,
    fixture.make_python_repository,
    fixture.write_test_config,
    fixture.TESTS,
    fixture.CALC,
)
runner = root / "skills/code-discipline/scripts/quality_loop.py"
rows = []


def check(group, case, expected, observed, kind="contract"):
    result = (
        "pass" if expected == observed else ("limit" if kind == "boundary" else "fail")
    )
    print(group, case, result, str(observed)[:90], flush=True)
    rows.append(
        dict(
            area=group,
            name=case,
            expected=expected,
            observed=observed,
            category=kind,
            result=result,
        )
    )


def put(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data, encoding="utf-8")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def repo(base):
    r = make_python_repository(base / "repo")
    write_test_config(r)
    return r


def invoke(r, *args, cache=None, background=False):
    env = dict(os.environ, XDG_CACHE_HOME=str(cache or r.parent / "cache"))
    cmd = [sys.executable, str(runner), "--root", str(r), "--no-install", *args]
    if background:
        return subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=r,
        )
    result = subprocess.run(
        cmd, env=env, capture_output=True, text=True, cwd=r, timeout=90
    )
    if result.returncode == 0:
        assert (
            "QUALITY_LOOP=PASS" in result.stdout
            or "QUALITY_LOOP=SELECTED_PASS" in result.stdout
        )
    if result.returncode and "Traceback" in result.stderr:
        return "exception"
    return result.returncode


EXTRA = TESTS + "\n    def test_zero(self):\n        self.assertEqual(add(0,0),0)\n"


def prime(r):
    tests = r / "tests/test_calc.py"
    put(tests, EXTRA)
    assert invoke(r) == 0
    return tests


def locks(base):
    r = repo(base)
    tests = prime(r)
    state = r / ".quality/quality-gate-state.json"
    old = digest(state)
    barrier = base / "hold.py"
    put(
        barrier,
        """import time
from quality_model import Analysis, GateRun
def run_analysis(root,*a,**kw):
    ready=root.parent/'ready'
    ready.touch()
    for _ in range(1000):
        if (root.parent/'go').exists():break
        time.sleep(.02)
    return Analysis(str(root),"now","whole repository","full",[GateRun.not_run("secrets","pass","simulated project check")])
""",
    )
    p = invoke(r, "--gate-script", str(barrier), background=True)
    try:
        for _ in range(500):
            if (base / "ready").exists():
                break
            time.sleep(0.02)
        assert (base / "ready").exists()
        with ThreadPoolExecutor(max_workers=6) as pool:
            answers = list(
                pool.map(
                    lambda n: invoke(
                        r, "--secrets", "--artifact-dir", str(base / str(n))
                    ),
                    range(18),
                )
            )
        check(
            "quality",
            "18 competing processes with different output paths",
            [18, True],
            [answers.count(2), digest(state) == old],
        )
        separate = invoke(
            r,
            "--secrets",
            "--artifact-dir",
            str(base / "other"),
            cache=base / "different-cache",
        )
        check("quality", "one root, another XDG cache during live lock", 2, separate)
    finally:
        if p.poll() is None:
            p.kill()
        p.communicate(timeout=5)
    put(tests, TESTS)
    check(
        "quality",
        "owner crash releases lock and preserves removal evidence",
        [1, 0],
        [invoke(r), invoke(r, "--allow-test-removal")],
    )


def test_counts(b):
    r = repo(b)
    tests = prime(r)
    put(
        tests,
        TESTS + "\n    def test_replace(self):\n        self.assertEqual(add(8,1),9)\n",
    )
    check(
        "quality",
        "same count replacement, prior case must survive",
        1,
        invoke(r),
        "boundary",
    )
    put(tests, TESTS)
    check(
        "quality",
        "deletion under a different report directory",
        1,
        invoke(r, "--artifact-dir", str(b / "fresh")),
    )
    ledger = next((b / "cache").rglob("verified-counts.json"), None)
    if ledger:
        ledger.write_text("{")
        check("quality", "truncated ledger must fail visibly", 2, invoke(r))
        ledger.unlink()
        check(
            "quality",
            "restore from report after two independent storage failures",
            1,
            invoke(r),
        )


def drift(b):
    r = repo(b)
    tests = prime(r)
    put(
        tests,
        EXTRA
        + """        from pathlib import Path
        p=Path("calc.py")
        p.write_text(p.read_text()+"# recorded\\n")
""",
    )
    check("quality", "persistent source drift", 1, invoke(r))
    put(r / "calc.py", CALC)
    put(
        tests,
        EXTRA
        + """        from pathlib import Path
        p=Path("calc.py")
        old=p.read_bytes()
        p.write_bytes(old+b"# transient\\n")
        p.write_bytes(old)
""",
    )
    check(
        "quality",
        "transient change restored before second sample",
        1,
        invoke(r),
        "boundary",
    )
    put(
        tests,
        EXTRA
        + """        from pathlib import Path
        p=Path("calc.py")
        p.chmod(p.stat().st_mode ^ 0o100)
""",
    )
    git(r, "add", "tests/test_calc.py")
    git(r, "commit", "-qm", "executable bit")
    result = invoke(r, "--commit", "HEAD")
    changed = subprocess.check_output(["git", "diff", "--summary"], cwd=r, text=True)
    assert "mode change" in changed
    check("quality", "HEAD file changed from 100644 to 100755 while testing", 1, result)


def second_ledger(b):
    r = repo(b)
    tests = prime(r)
    put(tests, TESTS)
    check(
        "quality",
        "deletion amid two new cache locations, same report",
        [1, 1],
        [invoke(r, cache=b / "cache2"), invoke(r, cache=b / "cache3")],
    )
    put(tests, EXTRA)
    check("quality", "recover test with no change to policy", 0, invoke(r))


def special(b):
    r = repo(b)
    p = prime(r)
    put(p, TESTS)
    check(
        "quality",
        "failed diagnostic and selected approval do not grant full permission",
        [2, 0, 1],
        [
            invoke(r, "--commit", "bogus"),
            invoke(r, "--tests", "--allow-test-removal"),
            invoke(r),
        ],
    )


def oracle(n, edges):
    reach = [1 << i for i in range(n)]
    for i, j in edges:
        reach[i] |= 1 << j
    for k in range(n):
        for i in range(n):
            if reach[i] & (1 << k):
                reach[i] |= reach[k]
    groups = set()
    for i in range(n):
        group = tuple(
            str(j) for j in range(n) if reach[i] & (1 << j) and reach[j] & (1 << i)
        )
        if len(group) > 1:
            groups.add(tuple(sorted(group)))
    return sorted(groups)


def graphs(base):
    rng = random.Random(617042)

    def compare(n, edges):
        observed = arch_graph.find_cycles(
            tuple(str(x) for x in range(n)), [(str(i), str(j)) for i, j in edges]
        )
        return observed == oracle(n, edges)

    all_edges = list(itertools.product(range(4), repeat=2))
    check(
        "architecture",
        "all labelled 4-node graphs including self edges (groups of 2+)",
        65536,
        sum(
            compare(4, [edge for j, edge in enumerate(all_edges) if mask & (1 << j)])
            for mask in range(65536)
        ),
    )

    def trial(i):
        n = rng.randrange(5, 32)
        pairs = [
            (rng.randrange(n), rng.randrange(n)) for _ in range(rng.randrange(0, n * 4))
        ]
        rng.shuffle(pairs)
        return compare(n, pairs)

    check(
        "architecture",
        "ordered multigraphs, independent reachability oracle",
        5000,
        sum(trial(i) for i in range(5000)),
    )
    nodes = tuple(map(str, range(100000)))
    edges = list(zip(nodes, nodes[1:])) + [
        (nodes[-1], nodes[-50]),
        (nodes[10], nodes[0]),
    ]
    check(
        "architecture",
        "100k nodes with two distant cycles",
        [11, 50],
        sorted(map(len, arch_graph.find_cycles(nodes, edges))),
    )
    for name, guard in [
        ("alias", "from typing import TYPE_CHECKING as TC\nif TC:"),
        ("local", "TYPE_CHECKING=True\nif TYPE_CHECKING:"),
        (
            "runtime_else",
            "import typing\nif not typing.TYPE_CHECKING:\n    pass\nelse:",
        ),
        ("default", "from typing import TYPE_CHECKING\nif TYPE_CHECKING:"),
    ]:
        r = base / name
        put(r / "a.py", "import b\n")
        put(r / "b.py", guard + "\n    import a\n")
        actual = subprocess.check_output(
            [sys.executable, "-B", "-c", 'import a;print(int(hasattr(a.b,"a")))'],
            cwd=r,
            text=True,
        )
        report = arch_graph.build_report_data(
            r, arch_scan.scan_repository(r), use_git=False
        )
        check(
            "architecture",
            "observed Python runtime cycle " + name,
            int(actual),
            report["metrics"]["cycles"]["now"],
        )
    for name, code, want in [
        (
            "template literal JS expression",
            'export const txt = `value: ${require("./a")}`;',
            1,
        ),
        ("line break within alias", 'export {\n x\n} from "./a.js"', 1),
        ("commented import", '/* import {x} from "./a"; */', 0),
    ]:
        r = base / name
        put(r / "a.ts", 'import "./b"; export const x=1;')
        put(r / "b.ts", code)
        report = arch_graph.build_report_data(
            r, arch_scan.scan_repository(r), use_git=False
        )
        check(
            "architecture",
            name,
            want,
            report["metrics"]["cycles"]["now"],
            "boundary" if name.startswith("template") else "contract",
        )
    r = base / "nested"
    put(
        r / "tsconfig.json",
        json.dumps({"compilerOptions": {"paths": {"@demo/*": ["src/lib/*"]}}}),
    )
    put(r / "src/lib/start.ts", 'import "./init";')
    put(r / "src/lib/init.ts", 'import "@demo/start";')
    report = arch_graph.build_report_data(
        r, arch_scan.scan_repository(r), use_git=False
    )
    check(
        "architecture",
        "alias returning into single unwrapped package",
        1,
        report["metrics"]["cycles"]["now"],
    )
    r = base / "nested-tsconfig"
    put(r / "src/a.ts", 'import "@project/b"')
    put(r / "src/b.ts", 'import "./a"')
    put(r / "src/tsconfig.json", '{"compilerOptions":{"paths":{"@project/*":["./*"]}}}')
    report = arch_graph.build_report_data(
        r, arch_scan.scan_repository(r), use_git=False
    )
    check(
        "architecture",
        "nested config either disclose limits or resolve alias",
        True,
        report["status"] == "PARTIAL" or report["metrics"]["cycles"]["now"] == 1,
        "boundary",
    )


def memory(b):
    root = b / ".brain"
    for name in bc.FOLDERS:
        put(root / name / "INDEX.md", "# Index\n")
    p = root / "product/terms.md"
    index = root / "product/INDEX.md"
    put(index, "- [Terms](terms.md) — Scope\n")

    def problems():
        return [x for x in bc.check(b) if not x.warning]

    header = "Status: Active\nSource: Product owner\n"
    put(p, header + "## Rule\n# Revision\n")
    put(b / "src/logic.py", "    # @brain: product/terms.md#rule\n")
    check("memory", "valid pointer to a heading", 0, len(problems()))
    put(p, header + "## Rule changed\n")
    check("memory", "renamed heading blocks linked code", True, bool(problems()))
    (b / "src/logic.py").unlink()
    put(p, header)
    put(index, "~~~md\n- [Terms](terms.md) — only an example\n~~~\n")
    check(
        "memory", "example in index is not a discoverable entry", True, bool(problems())
    )
    put(index, "- [Terms](terms.md) — Scope\n")
    put(p, "Status: Active\n    \n    Source: Just a sample\n")
    check("memory", "indented example cannot establish source", True, bool(problems()))
    put(p, "Status: Active\n\n    Status: Deprecated\n")
    check(
        "memory",
        "indented code must not alter active status",
        "Active",
        bc.status_of(p.read_text()),
    )
    put(p, header + "## Payroll\nApplies to: src/unrelated/**\n")
    check(
        "memory",
        "body text with no metadata scope",
        [],
        bc.relevant(b, "src/unrelated/one.py"),
        "boundary",
    )
    put(p, header + "Applies to: src/orders/**\n")
    check(
        "memory",
        "no scope leakage to similar directory",
        [],
        bc.relevant(b, "src/orders-archive/main.py"),
    )
    put(
        p,
        "Status: Active\nSource: policy.txt\nSource SHA256: "
        + hashlib.sha256(b"28").hexdigest()
        + "\nSource SHA256: "
        + hashlib.sha256(b"21").hexdigest()
        + "\n",
    )
    put(b / "policy.txt", "28")
    check(
        "memory",
        "contradictory source digest metadata",
        True,
        bool(bc.check(b)),
        "boundary",
    )
    put(
        p,
        "Status: Active\nSource: policy.txt\nSource SHA256: "
        + hashlib.sha256(b"28").hexdigest()
        + "\n",
    )
    put(b / "policy.txt", "21")
    check(
        "memory",
        "pin detects changes while preserving authority",
        [True, "Active"],
        [any(x.warning for x in bc.check(b)), bc.status_of(p.read_text())],
    )
    put(p, header)
    q = root / "product/dead.md"
    put(q, "Status: Deprecated\n")
    s = root / "product/old.md"
    put(s, "Status: Superseded\nSuperseded by: terms.md\nSuperseded by: dead.md\n")
    check(
        "memory",
        "ambiguous successor should not choose by order",
        True,
        bool(bc.successor_findings(s, "old", s.read_text())),
        "boundary",
    )
    for i in range(1500):
        put(b / f"r{i}.md", f"Status: Superseded\nSuperseded by: r{i + 1}.md\n")
    put(b / "r1500.md", "Status: Active\n")
    start = b / "r0.md"
    check(
        "memory",
        "1500-hop active replacement chain",
        False,
        bool(bc.successor_findings(start, "r0", start.read_text())),
    )
    put(b / "r1500.md", "Status: Superseded\nSuperseded by: r727.md\n")
    check(
        "memory",
        "1500-hop chain with back-edge to 727",
        True,
        bool(bc.successor_findings(start, "r0", start.read_text())),
    )
    put(p, header + "## Trial\n## Trial\n## Trial-1\n## Trial\n")
    check(
        "memory",
        "one unique anchor per colliding title",
        4,
        len(bc.heading_anchors(p.read_text())),
    )


def delivery(b):
    def lines(t):
        return [x.line for x in sc.check_text("-", t, {"utilize": "use"}).findings]

    total = 0
    for c in "~`":
        for n in range(4, 28):
            for k in range(3, n):
                for ending in (n, n + 4):
                    text = "\n".join(
                        [c * n + "md", c * k, "Utilize it.", c * ending, "Utilize it."]
                    )
                    total += lines(text) == [5]
    check(
        "delivery", "fence character, length and close length combinations", 1200, total
    )
    check(
        "delivery",
        "four-space indented code and live prose",
        [3],
        lines("    Utilize it.\n\nUtilize it."),
    )
    check(
        "delivery",
        "invalid backtick info cannot hide prose",
        [2],
        lines("```js`stray\nUtilize it."),
    )
    check(
        "delivery",
        "table inline code containing escaped pipe",
        [],
        lines("| function |\n|---|\n| `utilize \\| value` |"),
    )
    check(
        "delivery",
        "lazy block quote continuation should stay verbatim",
        [],
        lines("> It says\nutilize it."),
    )

    def accepted(s):
        try:
            vd.parse(s)
        except ValueError:
            return False
        return True

    check(
        "delivery",
        "duplicate escaped keys nested in object",
        False,
        accepted('{"a":[{"unit":1,"\\u0075nit":2}]}'),
    )
    check(
        "delivery",
        "strict JSON invalid nonfinite tokens",
        0,
        sum(accepted(s) for s in ("NaN", "Infinity", "-Infinity")),
    )
    check(
        "delivery",
        "deep false vs zero must differ",
        False,
        vd.same_value(vd.parse('{"a":[{"v":false}]}'), vd.parse('{"a":[{"v":0}]}')),
    )
    check(
        "delivery",
        "one changed unit in 15000 data rows",
        False,
        vd.same_value(
            [{"v": 100, "u": "ms"}] * 15000,
            [{"v": 100, "u": "ms"}] * 14999 + [{"v": 100, "u": "s"}],
        ),
    )
    check(
        "delivery",
        "precision beyond floating-point range",
        False,
        vd.same_value(
            vd.parse("0.123456789012345678901"), vd.parse("0.123456789012345678902")
        ),
    )
    check(
        "delivery",
        "preserve exact Unicode normalization",
        False,
        vd.same_value("é", "e\u0301"),
    )
    p = b / "answer.json"
    put(p, "[" * 3000 + "1" + "]" * 3000)
    result = subprocess.run(
        [sys.executable, vd.__file__, str(p), "--json"], capture_output=True, timeout=15
    )
    check(
        "delivery",
        "deep valid input parsed or declined without crashing",
        True,
        (
            result.returncode == 0
            or (result.returncode == 1 and b"Delivery check failed" in result.stdout)
        )
        and b"Traceback" not in result.stderr,
    )
    put(p, "1e99999999999999999999999999")
    result = subprocess.run(
        [sys.executable, vd.__file__, str(p), "--json"], capture_output=True, timeout=15
    )
    check(
        "delivery",
        "out-of-range exponent never produces unhandled exception",
        False,
        b"Traceback" in result.stderr,
    )


def divergent(b):
    r = repo(b)
    tests = r / "tests/test_calc.py"
    assert invoke(r) == 0
    put(tests, EXTRA)
    assert invoke(r, cache=b / "cacheB") == 0
    state = r / ".quality/quality-gate-state.json"
    assert json.loads(state.read_text())["baselines"]["tests_executed"] == 3
    put(tests, TESTS)
    check(
        "quality",
        "cache A 2, cache B 3, return to A with 2 after shared state at 3",
        1,
        invoke(r),
    )


def shared(b):
    r = repo(b)
    tests = prime(r)
    put(tests, TESTS)
    assert invoke(r, "--commit", "nonexistent") == 2
    check(
        "quality",
        "switch cache after invalid revision and delete one test",
        1,
        invoke(r, cache=b / "cacheB"),
    )


def coincident(b):
    r = repo(b)
    tests = prime(r)
    put(
        tests,
        EXTRA
        + """        from pathlib import Path
        Path("calc.py").write_text("def add(a,b):\\n    return None\\n")
""",
    )
    code = invoke(r, "--artifact-dir", str(b / "report"))
    state = json.loads((b / "report/quality-gate-state.json").read_text())
    check(
        "quality",
        "green tests leave broken source, full run must identify input blocker",
        [1, True],
        [
            code,
            any(
                g["status"] == "blocked" and "INPUT_CHANGED_DURING_RUN" in g["summary"]
                for g in state["gates"]
            ),
        ],
    )
    put(r / "calc.py", CALC)
    put(tests, TESTS)
    check(
        "quality",
        "blocked drift does not authorize loss of prior regression",
        1,
        invoke(r),
    )


def independent(b):
    a = repo(b / "A")
    r = repo(b / "B")
    out = str(b / "same-output")
    put(a / "tests/test_calc.py", EXTRA)
    p = invoke(a, "--artifact-dir", out, cache=b / "unified")
    q = invoke(r, "--artifact-dir", out, cache=b / "unified")
    put(a / "tests/test_calc.py", TESTS)
    j = invoke(a, "--artifact-dir", out, cache=b / "unified")
    check(
        "quality",
        "two repos share output folder and cache with different counts",
        [0, 0, 1],
        [p, q, j],
    )


def scope_collision(b):
    r = repo(b)
    tests = prime(r)
    put(tests, TESTS)
    (r / "overview.txt").write_text("overview")
    check(
        "quality",
        "same suite measured at new scope without a prior local count",
        1,
        invoke(r, "--local-changes"),
        "boundary",
    )


def stale(b):
    r = repo(b)
    tests = prime(r)
    put(tests, TESTS)
    check(
        "quality",
        "changing approval flags on a failed runner is not a deletion approval",
        [2, 1],
        [invoke(r, "--commit", "bogus", "--allow-test-removal"), invoke(r)],
    )


def mutation(b):
    r = repo(b)
    tests = prime(r)
    mutant = CALC.replace("return a + b", "return (a + b) or 1")
    put(r / "calc.py", mutant)
    rejected = invoke(r)
    put(
        tests,
        TESTS
        + "\n    def test_large(self):\n        self.assertEqual(add(10, 12), 22)\n",
    )
    result = invoke(r)
    actual = int(
        subprocess.check_output(
            [sys.executable, "-B", "-c", "from calc import add;print(add(0,0))"],
            cwd=r,
            text=True,
        )
    )
    assert actual == 1
    check(
        "quality",
        "nonzero replacement after mutation makes 0+0 return 1",
        [1, 1],
        [rejected, result],
        "boundary",
    )
    put(tests, EXTRA)
    check(
        "quality",
        "same broken implementation with original test restored",
        1,
        invoke(r),
    )


def run_group(func):
    with tempfile.TemporaryDirectory() as b:
        func(Path(b))


if __name__ == "__main__":
    os.environ.update(
        PYTHONDONTWRITEBYTECODE="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
    )
    for group in (
        locks,
        test_counts,
        drift,
        second_ledger,
        special,
        divergent,
        shared,
        coincident,
        independent,
        scope_collision,
        stale,
        mutation,
        graphs,
        memory,
        delivery,
    ):
        run_group(group)
    print(Counter(x["result"] for x in rows))
    if os.environ.get("RESULTS"):
        put(
            Path(os.environ["RESULTS"]),
            json.dumps(rows, indent=2, ensure_ascii=False) + "\n",
        )
    sys.exit(int(len(rows) != 60 or any(item["result"] != "pass" for item in rows)))
