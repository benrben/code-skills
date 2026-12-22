"""prove-it: the workspace with bad input, bad files, redirects and stop signals."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_fixtures import (
    PASS,
    SCRIPTS,
    Project,
    Served,
    actions,
    git,
    review,
    server,
    start,
    store,
    write,
)

SECRET = {"Authorization": "Bearer test-key"}


class Elsewhere(BaseHTTPRequestHandler):
    """Another host that must never be called."""

    seen: list[str] = []

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        self.seen.append(self.path)
        self.send_response(200)
        self.end_headers()


class Redirects(Project):
    def setUp(self) -> None:
        super().setUp()
        Elsewhere.seen.clear()
        other, self.other_url = start(Elsewhere)
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)

    def answer(self, where: str) -> Any:
        """What the user sees when /go answers with a redirect to `where`."""

        class App(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                self.send_response(302 if self.path == "/go" else 200)
                self.send_header("Location", where)
                self.end_headers()
                self.wfile.write(b"" if self.path == "/go" else self.path.encode())

        app, url = start(App)
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        spec = self.spec(api_base=url, headers=SECRET)
        return actions.call_api(spec, {"path": "/go"})

    def test_a_redirect_to_another_host_is_shown_not_followed(self) -> None:
        found = self.answer(self.other_url + "/stolen")
        self.assertEqual(found["status"], 302)
        self.assertEqual(found["body"], f"redirects to {self.other_url}/stolen")
        self.assertEqual(Elsewhere.seen, [])

    def test_an_error_without_a_body_or_with_one_stays_as_it_is(self) -> None:
        spec = self.spec()
        found = actions.call_api(spec, {"path": "/missing"})
        self.assertEqual(
            (found["status"], found["body"]), (404, '{"path": "/missing"}')
        )
        found = actions.call_api(spec, {"path": "/missing", "method": "HEAD"})
        self.assertEqual((found["status"], found["body"]), (501, ""))

    def test_a_redirect_inside_the_app_is_followed(self) -> None:
        found = self.answer("/items/")
        self.assertEqual((found["status"], found["body"]), (200, "/items/"))


class Values(Project):
    def test_a_value_in_an_address_stays_one_value(self) -> None:
        request = {"method": "GET", "path": "/find?q={q}"}
        spec = self.spec(
            scenarios=[
                {"name": "call", "request": request, "inputs": {"q": "a"}},
                {"name": "page", "open": "/find?q={q}", "inputs": {"q": "a"}},
            ]
        )
        for value, sent in (
            ("SAVE 10", "SAVE%2010"),
            ("caf\u00e9", "caf%C3%A9"),
            ("a&b=1", "a%26b%3D1"),
            ("x#y", "x%23y"),
            ("http://x", "http%3A%2F%2Fx"),
        ):
            with self.subTest(value):
                given = {"q": value}
                called = actions.reproduce(self.root, spec, 0, "HEAD", given)
                path = json.loads(called["answer"]["body"])["path"]
                self.assertEqual(path, "/find?q=" + sent)
                self.assertEqual(called["request"]["path"], "/find?q=" + sent)
                page = actions.reproduce(self.root, spec, 1, "HEAD", given)
                self.assertTrue(page["url"].endswith("/find?q=" + sent), page)

    def test_a_value_cannot_turn_the_page_into_another_host(self) -> None:
        for page, value in (("/{p}", "/evil.example"), ("{p}", "evil.example")):
            with self.subTest(page):
                with self.assertRaisesRegex(ValueError, "must stay a path"):
                    actions.with_inputs(
                        {"open": page, "inputs": {"p": ""}}, {"p": value}
                    )

    def test_a_brace_that_is_not_an_input_stays(self) -> None:
        scenario = {"command": ["{q}", "a{3}"], "inputs": {"q": "x"}}
        filled = actions.with_inputs(scenario, {"q": "y"})
        self.assertEqual(filled["command"], ["y", "a{3}"])

    def test_a_saved_path_with_spaces_or_accents_can_be_sent(self) -> None:
        found = actions.call_api(self.spec(), {"path": "/caf\u00e9 a%20b?x=1&y=[2]"})
        self.assertEqual(
            json.loads(found["body"])["path"], "/caf%C3%A9%20a%20b?x=1&y=[2]"
        )

    def test_an_app_that_does_not_speak_http_is_reported(self) -> None:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()

            def nonsense() -> None:
                connection, _ = listener.accept()
                with connection:
                    connection.recv(4096)
                    connection.sendall(b"nonsense\r\n\r\n")

            threading.Thread(target=nonsense, daemon=True).start()
            port = listener.getsockname()[1]
            spec = self.spec(api_base=f"http://127.0.0.1:{port}")
            found = actions.call_api(spec, {"path": "/"})
        self.assertEqual(found["status"], 0)
        self.assertIn("the app did not answer", found["error"])


class Failures(Served):
    def test_every_bad_request_gets_an_answer(self) -> None:
        self.assertEqual(self.call("/api/run", b"\xff")[0], 400)
        self.assertEqual(self.call("/api/run", {"index": [1]})[0], 400)
        self.assertEqual(self.call("/shot?name=a.png&feature=../x")[0], 404)
        connection = http.client.HTTPConnection(self.url.split("//")[1], timeout=10)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/api/run?feature=demo")
        connection.putheader("X-Proof-Token", self.space.token)
        connection.putheader("Content-Length", "many")
        connection.endheaders()
        self.assertEqual(connection.getresponse().status, 400)

    def test_an_error_nobody_expected_is_named(self) -> None:
        with mock.patch.object(store, "runs", side_effect=MemoryError("full")):
            status, found = self.call("/api/overview")
        self.assertEqual(status, 500)
        self.assertEqual(found["error"], "the workspace failed: MemoryError: full")

    def test_a_broken_neighbor_does_not_hide_this_proof(self) -> None:
        write(self.root / ".proof" / "other" / "proof.json", "{")
        write(self.root / ".proof" / "third" / "proof.json", "{}")
        write(self.root / ".proof" / "third" / "verdict.json", "[]")
        runs = store.folder(self.root, "demo") / "runs.jsonl"
        write(runs, '{"outcome": "passed"}\n{"outcome": "pas\n7\n')
        write(store.folder(self.root, "demo") / "recordings" / "tests-0.json", "{")
        status, overview = self.call("/api/overview")
        self.assertEqual(status, 200)
        self.assertEqual(overview["runs"], [{"outcome": "passed"}])
        self.assertEqual(overview["recordings"], [])
        listed = {item["feature"]: item["mode"] for item in overview["proofs"]}
        self.assertEqual(listed, {"demo": "full", "other": "?", "third": "?"})
        status, found = self.call("/api/overview?feature=other")
        self.assertEqual(status, 400)
        self.assertIn("proof.json is not valid JSON", found["error"])

    def test_comments_sent_together_are_all_kept(self) -> None:
        def comment(number: int) -> None:
            review.add_comment(self.root, "demo", "change", f"note {number}")

        threads = [threading.Thread(target=comment, args=(n,)) for n in range(30)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        saved = review.load(self.root, "demo")["comments"]
        self.assertEqual([item["id"] for item in saved], list(range(1, 31)))

    def test_a_screenshot_name_may_hold_spaces(self) -> None:
        shots = store.folder(self.root, "demo") / "shots"
        names = ["Screenshot 2026-12-22 at 10.00\u202fPM.png", "caf\u00e9 (2).webp"]
        for name in [*names, ".hidden.png"]:
            write(shots / name, "png")
        self.assertEqual(store.shots(self.root, "demo"), sorted([*names, "a.jpg"]))
        self.assertEqual(self.call("/shot?name=caf%C3%A9%20(2).webp")[0], 200)
        for name in ("../shots/a.jpg", "x\\a.jpg", "a\0.jpg", ".hidden.png"):
            self.assertIsNone(store.shot_path(self.root, "demo", name))


class OldResults(Served):
    def digest(self) -> str:
        return str(self.call("/api/code")[1]["digest"])

    def test_a_run_says_which_code_it_tested(self) -> None:
        run = self.call("/api/run", {"index": 0})[1]
        self.assertEqual(run["code"], self.digest())
        self.assertEqual(store.runs(self.root, "demo")[0]["code"], run["code"])
        write(self.root / "app.py", "def total():\n    return 3\n")
        self.assertNotEqual(self.digest(), run["code"])

    def test_the_files_a_run_writes_do_not_make_it_old(self) -> None:
        writer = "import time; open('out.txt', 'w').write(str(time.time()))"
        tests = [{"command": [sys.executable, "-c", writer], "report": "./out.txt"}]
        self.spec(tests=tests, trace="trace.txt")
        run = self.call("/api/run", {"index": 0})[1]
        write(self.root / "trace.txt", "{}")
        self.assertEqual(self.digest(), run["code"])

    def test_a_recorded_run_and_a_scenario_say_more_about_their_run(self) -> None:
        done = self.call("/api/record", {"index": 0})[1]
        self.assertEqual(done["run"]["code"], self.digest())
        exits = [sys.executable, "-c", "raise SystemExit(3)"]
        scenarios = [
            {"name": "refuses", "command": exits, "status": 3},
            {"name": "typo", "command": ["no-such-tool-x"]},
        ]
        self.spec(scenarios=scenarios)
        found = [self.call("/api/scenario", {"index": n})[1]["run"] for n in (0, 1)]
        self.assertEqual([run["exit"] for run in found], [3, None])


class Start(Project):
    def blocked(self, root: Path, *args: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = server.main(["--root", str(root), "--feature", "demo", *args])
        self.assertEqual(code, 2)
        self.assertIn("PROOF_WORKSPACE=BLOCKED\n", out.getvalue())
        return out.getvalue().split("BLOCKED\n")[1].strip()

    def test_what_stops_the_workspace_is_said_in_one_line(self) -> None:
        self.spec()
        self.assertIn("nope", self.blocked(self.root, "--base", "nope"))
        port = str(self.app.server_address[1])
        self.assertIn(f"port {port}", self.blocked(self.root, "--port", port))
        reason = self.blocked(self.root, "--port", "99999")
        self.assertIn("port 99999 cannot be used: ", reason)
        self.assertIn("0-65535", reason)
        with tempfile.TemporaryDirectory() as plain:
            spec = (store.folder(self.root, "demo") / "proof.json").read_text()
            write(Path(plain) / ".proof" / "demo" / "proof.json", spec)
            reason = self.blocked(Path(plain))
        self.assertIn("not a git repository", reason)
        self.assertEqual(len(reason.splitlines()), 1)

    def test_a_project_without_a_commit_can_be_shown(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fresh = Path(temp).resolve()
            git(fresh, "init", "-q")
            write(fresh / "tool.py", "print('hi')\n")
            spec = {"mode": "script", "tests": [{"command": PASS}]}
            spec["commands"] = spec["tests"]
            write(fresh / ".proof" / "demo" / "proof.json", json.dumps(spec))
            run = actions.run_test(fresh, store.load(fresh, "demo"), 0, "HEAD")
            self.assertEqual(run["outcome"], "passed")
            files = store.code_view(fresh, "HEAD")
        self.assertEqual([item["path"] for item in files], ["tool.py"])

    def workspace(self, ignore_interrupts: bool) -> subprocess.Popen[str]:
        """A running workspace, started as a shell starts it with & at the end."""
        before = signal.getsignal(signal.SIGINT)
        if ignore_interrupts:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            process = subprocess.Popen(
                [sys.executable, str(SCRIPTS / "proof_server.py")]
                + ["--root", str(self.root), "--feature", "demo"],
                stdout=subprocess.PIPE,
                text=True,
            )
        finally:
            signal.signal(signal.SIGINT, before)
        self.addCleanup(process.kill)
        return process

    def stop_during_a_test(self, number: int, ignore_interrupts: bool) -> None:
        note = self.root / "pid.log"
        slow = (
            "import os, time; "
            f"open({str(note)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
        )
        self.spec(tests=[{"name": "slow", "command": [sys.executable, "-c", slow]}])
        process = self.workspace(ignore_interrupts)
        assert process.stdout is not None
        process.stdout.readline()
        host = process.stdout.readline().split("//")[1].split("/")[0]
        page = http.client.HTTPConnection(host, timeout=30)
        self.addCleanup(page.close)
        page.request("GET", "/")
        text = page.getresponse().read().decode()
        token = text.split('proof-token" content="')[1].split('"')[0]
        page.request("POST", "/api/run", '{"index": 0}', {"X-Proof-Token": token})
        deadline = time.monotonic() + 20
        while not (note.exists() and note.read_text()):
            self.assertLess(time.monotonic(), deadline, "the test did not start")
            time.sleep(0.02)
        process.send_signal(number)
        self.assertEqual(
            process.communicate(timeout=20)[0], "PROOF_WORKSPACE=STOPPED\n"
        )
        self.assertEqual(process.returncode, 0)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(note.read_text()), 0)
        self.assertEqual(store.runs(self.root, "demo"), [])
        note.unlink()

    def test_both_stop_signals_end_the_workspace_and_its_test(self) -> None:
        for number in (signal.SIGINT, signal.SIGTERM):
            for ignored in (False, True):
                with self.subTest(number=number, ignored=ignored):
                    self.stop_during_a_test(number, ignored)


if __name__ == "__main__":
    unittest.main()
