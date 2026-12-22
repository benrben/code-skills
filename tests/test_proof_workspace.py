"""prove-it: the proof records, the workspace actions and its local server."""

from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_fixtures import (
    OPENAPI,
    PASS,
    SCRIPTS,
    Project,
    Served,
    actions,
    git,
    review,
    server,
    store,
    write,
)


class SpecChecks(unittest.TestCase):
    def test_each_mistake_is_named(self) -> None:
        tests = [{"command": ["x"]}]
        cases = {
            "not an object": ([], "proof.json must hold a JSON object"),
            "mode": ({"mode": "tv"}, "mode must be one of ui, api, full"),
            "ui address": ({"mode": "ui", "tests": tests}, "after_url must be an http"),
            "before": (
                {
                    "mode": "ui",
                    "after_url": "http://a",
                    "before_url": "ftp://b",
                    "tests": tests,
                },
                "before_url must be an http",
            ),
            "no tests": ({"mode": "api", "api_base": "http://a"}, "tests must list"),
            "empty tests": (
                {"mode": "api", "api_base": "http://a", "tests": []},
                "tests must list",
            ),
            "no method": (
                {
                    "mode": "api",
                    "api_base": "http://a",
                    "tests": tests,
                    "requests": [{"path": "/x"}],
                },
                "requests[0] needs a method",
            ),
            "command": (
                {"mode": "api", "api_base": "http://a", "tests": [{"command": "x"}]},
                "tests[0].command must be a list",
            ),
            "words": (
                {"mode": "api", "api_base": "http://a", "tests": [{"command": [1]}]},
                "tests[0].command must hold only strings",
            ),
            "requests": (
                {"mode": "api", "api_base": "http://a", "tests": tests, "requests": {}},
                "requests must be a list",
            ),
            "path": (
                {
                    "mode": "api",
                    "api_base": "http://a",
                    "tests": tests,
                    "requests": [{"method": "GET", "path": "x"}],
                },
                "requests[0] needs a method",
            ),
        }
        cases["no commands"] = (
            {"mode": "script", "tests": tests},
            "commands must list",
        )
        cases["command words"] = (
            {"mode": "script", "tests": tests, "commands": [{"command": [2]}]},
            "commands[0].command must hold only strings",
        )
        for name, (spec, message) in cases.items():
            with self.subTest(name):
                self.assertTrue(
                    any(message in p for p in store.problems(spec)),
                    store.problems(spec),
                )
        good = {"mode": "api", "api_base": "http://a", "tests": tests}
        self.assertEqual(store.problems(good), [])
        script = {"mode": "script", "tests": tests, "commands": tests}
        self.assertEqual(store.problems(script), [])

    def test_a_spec_that_cannot_work_is_refused(self) -> None:
        tests = [{"name": "unit", "command": ["x"]}]
        base = {"mode": "script", "tests": tests, "commands": tests}
        call = {"method": "GET", "path": "/c"}
        many = {"command": ["x", "{qty}", "a{3}"], "inputs": {"code": "A"}}
        cases: list[tuple[dict[str, object], str]] = [
            ({"tests": tests * 2}, "tests must have different names: unit"),
            ({"tests": [{"command": ["x"], "timeout": "soon"}]}, "tests[0].timeout"),
            ({"tests": [{"command": ["x"], "timeout": 0}]}, "tests[0].timeout"),
            ({"tests": [{"command": ["x"], "timeout": True}]}, "tests[0].timeout"),
            ({"tests": [{"command": ["x"], "report": 3}]}, "tests[0].report must"),
            ({"trace": ["a"]}, "trace must be a path"),
            ({"headers": ["x"]}, "headers must map"),
            ({"headers": {"X-Key": None}}, "headers must map"),
            ({"requests": [{**call, "method": "BREW"}]}, "requests[0].method must"),
            ({"requests": [{**call, "path": "/x?u=http://a"}]}, "requests[0].path"),
            ({"scenarios": [{"name": "a"}]}, "scenarios[0] needs one of open"),
            ({"scenarios": [{"name": "a", "request": call}]}, "needs api_base"),
            ({"scenarios": [{"name": "a", **many}]}, "scenarios[0] uses {qty}"),
            (
                {"scenarios": [{"name": "a", "command": ["x"], "status": "1"}]},
                "scenarios[0].status must be a whole number",
            ),
            (
                {
                    "diagram": {
                        "nodes": [{"id": "a"}],
                        "edges": [{"from": ["a"], "to": "a"}],
                    }
                },
                "diagram.edges[0] needs",
            ),
        ]
        for extra, message in cases:
            with self.subTest(message=message):
                found = store.problems({**base, **extra})
                self.assertEqual(len(found), 1, found)
                self.assertIn(message, found[0])
        good = {
            **base,
            "api_base": "http://a",
            "tests": [{"command": ["x"], "timeout": 5, "report": "out/junit.xml"}],
            "headers": {"X-Key": "k", "X-Number": 5},
            "requests": [{"method": "patch", "path": "/x"}],
            "scenarios": [
                {"name": "a", "request": call, "status": 404},
                {"name": "b", "check": {"test": "x"}},
                {"name": "c", "command": ["{qty}", "{}"], "inputs": {"qty": 1}},
                {"name": "d", "command": ["awk", "{print}"]},
            ],
        }
        self.assertEqual(store.problems(good), [])

    def test_each_diagram_mistake_is_named(self) -> None:
        box = {"id": "a"}
        cases = {
            "not an object": ([], "diagram.nodes must list 1 to 40"),
            "no boxes": ({"nodes": []}, "diagram.nodes must list 1 to 40"),
            "too many": (
                {"nodes": [{"id": f"n{i}"} for i in range(41)]},
                "diagram.nodes must list 1 to 40",
            ),
            "box": ({"nodes": ["a"]}, "diagram.nodes[0] must be an object"),
            "id": ({"nodes": [{"id": "../x"}]}, "diagram.nodes[0].id must be"),
            "no id": ({"nodes": [{}]}, "diagram.nodes[0].id must be"),
            "label": ({"nodes": [{"id": "a", "label": 3}]}, "nodes[0].label must"),
            "layer": ({"nodes": [{"id": "a", "layer": []}]}, "nodes[0].layer must"),
            "files": ({"nodes": [{"id": "a", "files": "x"}]}, "nodes[0].files must"),
            "file words": (
                {"nodes": [{"id": "a", "files": [1]}]},
                "nodes[0].files must",
            ),
            "twice": ({"nodes": [box, box]}, "node ids must be unique: a"),
            "edges": ({"nodes": [box], "edges": {}}, "diagram.edges must be a list"),
            "edge": ({"nodes": [box], "edges": ["a"]}, "diagram.edges[0] needs"),
            "end": (
                {"nodes": [box], "edges": [{"from": "a", "to": "b"}]},
                "diagram.edges[0] needs from and to",
            ),
            "one end": ({"nodes": [box], "edges": [{"from": "a"}]}, "edges[0] needs"),
            "tests": (
                {"nodes": [{"id": "a", "tests": "unit"}]},
                "nodes[0].tests must list names from tests: unit, x y",
            ),
            "unknown test": (
                {"nodes": [{"id": "a", "tests": ["unit", "e2e"]}]},
                "nodes[0].tests must list names from tests: unit, x y",
            ),
        }
        tests = [
            {"name": "unit", "command": ["x"]},
            {"command": ["x", "y"]},
            {"command": "not words"},
            {"command": [1]},
            "not a test",
        ]
        spec = {"mode": "api", "api_base": "http://a", "tests": tests}
        for name, (diagram, message) in cases.items():
            with self.subTest(name):
                found = store.problems({**spec, "diagram": diagram})
                self.assertTrue(any(message in p for p in found), found)
        good = {
            "nodes": [
                {"id": "a", "label": "Form", "layer": "ui", "files": [], "tests": []},
                {"id": "c", "tests": ["unit", "x y"]},
                {"id": "b.2"},
            ],
            "edges": [{"from": "a", "to": "b.2", "label": "send"}],
        }
        names = store.test_names(tests)
        self.assertEqual(names, ["unit", "x y"])
        self.assertEqual(store.test_names("not a list"), [])
        forty = {"nodes": [{"id": f"n{i}"} for i in range(40)]}
        for diagram in (good, {"nodes": [box]}, forty, None):
            self.assertEqual(store.proof_diagram.problems(diagram, names), [])
        valid = {**spec, "tests": tests[:2], "diagram": good}
        self.assertEqual(store.problems(valid), [])

    def test_feature_names_cannot_leave_the_proof_folder(self) -> None:
        with self.assertRaisesRegex(ValueError, "feature names"):
            store.folder(Path("."), "../etc")


class Records(Project):
    def test_load_reports_a_missing_or_broken_spec(self) -> None:
        with self.assertRaisesRegex(FileNotFoundError, "no proof spec"):
            store.load(self.root, "none")
        write(store.folder(self.root, "bad") / "proof.json", '{"mode": "x"}')
        with self.assertRaisesRegex(ValueError, "mode must be"):
            store.load(self.root, "bad")

    def test_diagram_files_must_be_in_the_project(self) -> None:
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        outside = write(Path(other.name) / "outside.py", "x = 1\n")
        (self.root / "link.py").symlink_to(outside)
        nodes = [
            {"id": "app", "files": ["app.py"]},
            {"id": "typo", "files": ["ap.py", "link.py"]},
            {"id": "table", "layer": "db"},
        ]
        with self.assertRaises(ValueError) as caught:
            self.spec(diagram={"nodes": nodes})
        self.assertEqual(
            str(caught.exception),
            "diagram box typo names a missing file: ap.py; "
            "diagram box typo names a missing file: link.py",
        )
        spec = self.spec(diagram={"nodes": [nodes[0], nodes[2]]})
        self.assertEqual(spec["diagram"]["nodes"][0]["files"], ["app.py"])
        self.assertEqual(store.proof_diagram.missing_files(self.root, None), [])

    def test_runs_verdicts_and_the_list_of_proofs(self) -> None:
        self.spec("older")
        time.sleep(0.02)
        self.spec("newer")
        os.utime(store.folder(self.root, "newer") / "proof.json")
        self.assertEqual(store.runs(self.root, "newer"), [])
        store.record_run(self.root, "newer", {"outcome": "passed"})
        with self.assertRaisesRegex(ValueError, "decision must be"):
            review.decide(self.root, "newer", "maybe", "")
        review.decide(self.root, "newer", "approved", "  looks right ")
        write(self.root / ".proof" / "Bad Name" / "proof.json", "[]")
        listed = store.proofs(self.root)
        self.assertEqual([item["feature"] for item in listed], ["newer", "older"])
        self.assertEqual(listed[0]["verdict"], "approved")
        saved = store.read_json(store.folder(self.root, "newer") / "verdict.json", {})
        self.assertEqual(saved["note"], "looks right")
        self.assertEqual(listed[0]["last_run"], "passed")
        self.assertIsNone(listed[1]["last_run"])

    def test_a_summary_survives_a_spec_that_is_not_an_object(self) -> None:
        write(self.root / ".proof" / "odd" / "proof.json", "[]")
        self.assertEqual(store.summary(self.root, "odd")["mode"], "?")
        self.assertEqual(store.proofs(Path(self.root / "nowhere")), [])

    def test_only_image_screenshots_are_listed_and_served(self) -> None:
        self.assertEqual(store.shots(self.root, "demo"), [])
        shots = store.folder(self.root, "demo") / "shots"
        write(shots / "after-1.png", "png")
        write(shots / "notes.txt", "no")
        self.assertEqual(store.shots(self.root, "demo"), ["after-1.png"])
        self.assertIsNotNone(store.shot_path(self.root, "demo", "after-1.png"))
        self.assertIsNone(store.shot_path(self.root, "demo", "../proof.json"))

    def test_the_code_view_leaves_out_the_proof_records(self) -> None:
        self.spec()
        files = store.code_view(self.root, "HEAD")
        self.assertEqual([item["path"] for item in files], ["app.py"])
        self.assertIn(["+", 3, 2, "    return 2"], files[0]["rows"])

    def test_the_code_view_shows_whole_files_with_their_status(self) -> None:
        lines = [f"line{i}" for i in range(1, 11)]
        write(self.root / "long.py", "\n".join(lines) + "\n")
        write(self.root / "gone.py", "x = 1\ny = 2\n")
        git(self.root, "add", "long.py", "gone.py")
        git(self.root, "commit", "-qm", "long")
        lines[4] = "changed"
        write(self.root / "long.py", "\n".join(lines) + "\n")
        (self.root / "gone.py").unlink()
        write(self.root / "new.py", "a = 1\n")
        files = {item["path"]: item for item in store.code_view(self.root, "HEAD")}
        long = files["long.py"]
        kept = [row[3] for row in long["rows"] if row[0] == " "]
        self.assertEqual(kept, lines[:4] + lines[5:])
        self.assertEqual(
            (long["status"], long["added"], long["removed"]), ("modified", 1, 1)
        )
        self.assertEqual(
            (files["gone.py"]["status"], files["gone.py"]["removed"]), ("deleted", 2)
        )
        self.assertEqual(
            (files["new.py"]["status"], files["new.py"]["added"]), ("added", 1)
        )
        self.assertEqual(len(long["digest"]), 16)
        before = long["digest"]
        write(self.root / "long.py", "\n".join(lines) + "\nmore\n")
        again = {item["path"]: item for item in store.code_view(self.root, "HEAD")}
        self.assertNotEqual(again["long.py"]["digest"], before)
        self.assertEqual(store.file_view("logo.png", [])["status"], "modified")

    def test_failing_lines_come_from_tracebacks_and_path_line_marks(self) -> None:
        output = (
            f'File "{self.root / "app.py"}", line 2, in total\n'
            "app.py:1:5: error\n"
            'File "/elsewhere/app.py", line 9\n'
            "lib\\other.py:3\n"
        )
        found = store.failing_lines(output, self.root, ["app.py", "lib/other.py"])
        self.assertEqual(found, {"app.py": [1, 2], "lib/other.py": [3]})

    def test_trace_reads_new_events_and_refuses_files_outside_the_project(self) -> None:
        self.assertEqual(store.trace(self.root, {}, 0)["events"], [])
        outside = store.trace(self.root, {"trace": "../x.jsonl"}, 0)
        self.assertEqual(outside["missing"], "../x.jsonl")
        write(
            self.root / "trace.jsonl",
            '{"layer": "api", "name": "GET /"}\nnot json\n' + "x" * 300 + "\n",
        )
        data = store.trace(self.root, {"trace": "trace.jsonl"}, 0)
        self.assertEqual(data["next"], 3)
        self.assertEqual(data["events"][2]["name"], "x" * 200)
        self.assertEqual(data["events"][0]["layer"], "api")
        self.assertEqual(
            data["events"][1], {"layer": "?", "name": "not json", "ok": False}
        )
        self.assertEqual(
            store.trace(self.root, {"trace": "trace.jsonl"}, 3)["events"], []
        )


class Actions(Project):
    def test_a_passing_test_run_is_recorded(self) -> None:
        run = actions.run_test(self.root, self.spec(), 0, "HEAD")
        self.assertEqual(
            (run["test"], run["outcome"], run["failing"]), ("quick", "passed", {})
        )
        self.assertTrue(0 <= run["seconds"] < 60, run["seconds"])
        self.assertIn("all good", run["output"])
        self.assertEqual(store.runs(self.root, "demo")[0]["outcome"], "passed")

    def test_a_failing_run_marks_the_changed_lines_it_names(self) -> None:
        crash = [
            sys.executable,
            "-c",
            "import app; raise SystemExit('app.py:2: bad total')",
        ]
        spec = self.spec(tests=[{"command": crash}])
        run = actions.run_test(self.root, spec, 0, "HEAD")
        self.assertEqual((run["outcome"], run["failing"]), ("failed", {"app.py": [2]}))
        self.assertEqual(run["test"], " ".join(crash))

    def test_timeouts_missing_commands_and_bad_numbers(self) -> None:
        slow = [sys.executable, "-c", "import time; time.sleep(5)"]
        spec = self.spec(
            tests=[{"command": slow, "timeout": 1}, {"command": ["no-such-tool-x"]}]
        )
        self.assertEqual(
            actions.run_test(self.root, spec, 0, "HEAD")["outcome"], "timeout"
        )
        missing = actions.run_test(self.root, spec, 1, "HEAD")
        self.assertIn("could not start the command", missing["output"])
        with self.assertRaisesRegex(ValueError, "no test number 5"):
            actions.run_test(self.root, spec, 5, "HEAD")

    def test_calls_go_only_to_the_app_under_test(self) -> None:
        spec = self.spec()
        for path in ("items", "//evil.example/x", "/x?u=http://evil"):
            with self.subTest(path), self.assertRaisesRegex(ValueError, "single /"):
                actions.call_api(spec, {"path": path})
        with self.assertRaisesRegex(ValueError, "method must be"):
            actions.call_api(spec, {"method": "TRACE", "path": "/"})

    def test_call_results_for_success_errors_and_a_silent_app(self) -> None:
        spec = self.spec()
        sent = actions.call_api(
            spec, {"method": "post", "path": "/cart", "body": {"a": 1}}
        )
        self.assertEqual(
            (sent["status"], json.loads(sent["body"])), (201, {"got": '{"a": 1}'})
        )
        self.assertTrue(0 <= sent["ms"] < 60_000, sent["ms"])
        text = actions.call_api(
            spec, {"method": "POST", "path": "/cart", "body": "raw"}
        )
        self.assertEqual(json.loads(text["body"]), {"got": "raw"})
        self.assertIsNone(actions.request_body(""))
        self.assertIsNone(actions.request_body(None))
        self.assertEqual(actions.request_body([1]), b"[1]")
        self.assertEqual(actions.call_api(spec, {"path": "/missing"})["status"], 404)
        gone = dict(spec, api_base="http://127.0.0.1:9")
        self.assertEqual(actions.call_api(gone, {"path": "/"})["status"], 0)

    def test_operations_from_saved_calls_and_openapi(self) -> None:
        saved = [{"name": "Cart", "method": "GET", "path": "/cart"}]
        listed = actions.operations(
            self.root, self.spec(requests=saved, openapi="/openapi.json")
        )
        self.assertEqual(
            listed,
            [
                {"name": "Cart", "method": "GET", "path": "/cart", "saved": True},
                {"name": "List items", "method": "GET", "path": "/items"},
            ],
        )
        write(self.root / "api.json", json.dumps(OPENAPI))
        from_file = actions.operations(self.root, self.spec(openapi="api.json"))
        self.assertEqual(len(from_file), 1)
        outside = self.root.parent / f"{self.root.name}-outside.json"
        write(outside, json.dumps(OPENAPI))
        self.addCleanup(outside.unlink)
        for source in ("../api.json", f"../{outside.name}", "/missing", "", 5):
            with self.subTest(source):
                self.assertEqual(
                    actions.operations(self.root, self.spec(openapi=source)), []
                )
        write(self.root / "broken.json", "{")
        self.assertEqual(
            actions.operations(self.root, self.spec(openapi="broken.json")), []
        )


class Server(Served):
    def test_the_page_carries_the_key_for_its_own_actions(self) -> None:
        status, page = self.call("/")
        self.assertEqual(status, 200)
        self.assertIn(self.space.token.encode(), page)
        self.assertNotIn(b"__PROOF_TOKEN__", page)

    def test_reading_the_proof(self) -> None:
        status, overview = self.call("/api/overview")
        self.assertEqual(
            (status, overview["spec"]["feature"], overview["shots"]),
            (200, "demo", ["a.jpg"]),
        )
        self.assertEqual(self.call("/api/code")[1]["files"][0]["path"], "app.py")
        self.assertEqual(
            self.call("/api/operations?feature=demo")[1]["operations"][0]["path"],
            "/cart",
        )
        self.assertEqual(self.call("/api/trace?since=0")[1]["events"], [])
        self.assertEqual(
            self.call("/api/trace")[1],
            {"events": [], "next": 0, "missing": "trace.jsonl"},
        )
        self.assertEqual(self.call("/shot?name=a.jpg"), (200, b"jpg"))
        self.assertEqual(self.call("/shot?name=b.png")[0], 404)
        self.assertEqual(self.call("/nothing")[0], 404)
        self.assertEqual(self.call("/api/overview?feature=none")[0], 400)

    def test_actions_need_the_key_and_a_local_address(self) -> None:
        self.assertEqual(
            self.call("/api/verdict", {"status": "accepted"}, token=None)[0], 403
        )
        self.assertEqual(
            self.call("/api/verdict", {"status": "accepted"}, token="wrong")[0], 403
        )
        self.assertEqual(self.call("/api/overview", host="evil.example")[0], 403)
        self.assertEqual(
            self.call("/api/run", {"index": 0}, host="evil.example:80")[0], 403
        )

    def test_actions_run_tests_call_the_app_and_save_the_verdict(self) -> None:
        self.assertEqual(self.call("/api/run", {"index": 0})[1]["outcome"], "passed")
        self.assertEqual(self.call("/api/call", {"path": "/cart"})[1]["status"], 200)
        status, verdict = self.call(
            "/api/verdict", {"status": "changes_requested", "note": "total off"}
        )
        self.assertEqual((status, verdict["note"]), (200, "total off"))
        self.assertEqual(self.call("/api/verdict", {"status": "meh"})[0], 400)
        self.assertEqual(self.call("/api/verdict", b"{oops")[0], 400)
        self.assertEqual(self.call("/api/run", [1, 2])[0], 400)
        self.assertEqual(self.call("/api/delete", {})[0], 404)

    def test_the_script_view_runs_its_commands_without_recording_them(self) -> None:
        fails = [sys.executable, "-c", "import sys; print('app.py:2'); sys.exit(3)"]
        self.spec(
            "tool",
            mode="script",
            commands=[{"name": "try", "command": PASS}, {"command": fails}],
        )
        status, run = self.call("/api/command?feature=tool", {"index": 0})
        self.assertEqual((status, run["test"], run["outcome"]), (200, "try", "passed"))
        self.assertEqual(run["output"], "all good\n")
        run = self.call("/api/command?feature=tool", {"index": 1})[1]
        self.assertEqual((run["outcome"], run["failing"]), ("failed", {"app.py": [2]}))
        self.assertEqual(run["test"], " ".join(fails))
        self.assertEqual(store.runs(self.root, "tool"), [])
        status, error = self.call("/api/command?feature=tool", {"index": 2})
        self.assertEqual((status, error["error"]), (400, "no command number 2"))
        status, error = self.call("/api/command", {"index": 0})
        self.assertEqual((status, error["error"]), (400, "no command number 0"))


class CommandLine(Project):
    def cli(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = server.main(["--root", str(self.root), *args])
        return code, out.getvalue()

    def test_list_check_and_missing_feature(self) -> None:
        self.spec()
        self.assertEqual(
            self.cli("--list"),
            (0, "demo\tfull\ttests not run\twaiting for the user\nPROOFS=1\n"),
        )
        self.assertEqual(
            self.cli("--feature", "demo", "--check"), (0, "PROOF_SPEC=OK\n")
        )
        code, out = self.cli("--feature", "nope")
        self.assertEqual(code, 1)
        self.assertEqual(self.cli("--feature", "nope", "--check")[0], 1)
        self.assertIn("PROOF_SPEC=INVALID", out)
        self.assertEqual(self.cli()[0], 2)

    def test_the_workspace_starts_prints_its_address_and_stops_cleanly(self) -> None:
        self.spec()
        process = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPTS / "proof_server.py"),
                "--root",
                str(self.root),
                "--feature",
                "demo",
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(process.kill)
        watchdog = threading.Timer(20, process.kill)
        watchdog.start()
        self.addCleanup(watchdog.cancel)
        assert process.stdout is not None
        self.assertEqual(process.stdout.readline(), "PROOF_SPEC=OK\n")
        address = process.stdout.readline().strip().split("=", 1)[1]
        with urllib.request.urlopen(address, timeout=10) as response:
            self.assertIn(b"/assets/js/app.js", response.read())
        process.send_signal(signal.SIGINT)
        self.assertEqual(
            process.communicate(timeout=10)[0], "PROOF_WORKSPACE=STOPPED\n"
        )
        self.assertEqual(process.returncode, 0)


if __name__ == "__main__":
    unittest.main()
