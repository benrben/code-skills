"""Check delivery constraints, elapsed time and sealed evaluation inputs."""

import contextlib
import importlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "evals"),
    str(ROOT / "skills/project-brain/scripts"),
    str(ROOT / "skills/agent-response/scripts"),
]
trace = importlib.import_module("time_trace")
holdout = importlib.import_module("holdout")
delivery = importlib.import_module("json_contract")
del sys.path[:3]


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_json_keys_from_request(self):
        file = self.root / "result"
        for body, status in [
            ('{"x":1}', 0),
            ('{"x":0,"y":2}', 1),
            ('{"x":1,"x":2}', 1),
            ("[]", 1),
            ("{}", 1),
        ]:
            file.write_text(body)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(delivery.main([str(file), "--keys", "x"]), status)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(delivery.main([str(file), "--keys", "x", "x"]), 1)

    def test_utc_day_and_inclusive_window(self):
        data = self.run_trace(
            "Asia/Jerusalem",
            "2024-01-01T02:00:00+02:00",
            "2023-12-31T23:58:59Z",
            "2023-12-31T23:59:00Z",
            "2024-01-01T00:00:00Z",
            "2024-01-01T00:01:00Z",
            "2024-01-01T00:01:01Z",
        )
        self.assertEqual([r["delta_seconds"] for r in data], [-61, -60, 0, 60, 61])
        self.assertEqual([r["within"] for r in data], [False, True, True, True, False])
        self.assertEqual(data[1]["utc_day"], "2023-12-31")
        self.assertTrue(data[1]["local"].startswith("2024-01-01T01:59"))
        self.assertEqual(data[2]["utc_day"], "2024-01-01")

    def run_trace(self, zone, target, *times):
        import json

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(
                trace.main(
                    ["--zone", zone, "--target", target, "--window", "60", *times]
                ),
                0,
            )
        return json.loads(output.getvalue())

    def test_dst_leap_day_and_fraction(self):
        for earlier, later, delta in [
            ("2024-11-03T01:30:00-04:00", "2024-11-03T01:30:00-05:00", 3600),
            ("2024-03-10T01:59:59-05:00", "2024-03-10T03:00:00-04:00", 1),
            ("2024-02-29T23:59:00-05:00", "2024-03-01T00:00:00.001-05:00", 60.001),
        ]:
            row = self.run_trace("America/New_York", earlier, later)[0]
            self.assertEqual(row["delta_seconds"], delta)
            self.assertEqual(row["within"], delta <= 60)

    def test_daily_write_and_retry(self):
        target = "2024-03-01T00:00:00Z"
        events = ["2024-02-29T23:59:00Z", target, "2024-03-01T00:01:00Z"]
        for clock, failures, expected in [
            ("utc", [], ["saved", "saved", "skip"]),
            ("local", [], ["saved", "skip", "skip"]),
            ("utc", ["--failed-write", "2"], ["saved", "failed", "saved"]),
            ("local", ["--failed-write", "1"], ["failed", "saved", "skip"]),
            ("utc", ["--last-day", "2024-02-29"], ["skip", "saved", "skip"]),
        ]:
            rows = self.run_trace(
                "Asia/Jerusalem", target, "--daily-key", clock, *failures, *events
            )
            self.assertEqual([row["action"] for row in rows], expected)
            self.assertEqual(rows[-1]["saved_day"], "2024-03-01")
            if expected[1] == "failed":
                self.assertEqual(rows[1]["saved_day"], "2024-02-29")

    def test_invalid_state_options(self):
        instant = "2024-03-01T00:00:00Z"
        for flags in [
            ["--failed-write", "1"],
            ["--daily-key", "utc", "--failed-write", "0"],
            ["--daily-key", "utc", "--last-day", "2024-02-30"],
            ["--daily-key", "utc", "--last-day", "2024-03-01", "--failed-write", "1"],
        ]:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    trace.main(
                        [
                            "--zone",
                            "UTC",
                            "--window",
                            "1",
                            "--target",
                            instant,
                            *flags,
                            instant,
                        ]
                    ),
                    1,
                )

    def test_bad_time(self):
        good = "2024-03-01T00:00:00Z"
        for target, zone, window in [
            (good, "Bad/Zone", "1"),
            ("2024-01-01T01:01", "UTC", "1"),
            (good, "UTC", "-1"),
            ("2023-02-29T00:00:00Z", "UTC", "1"),
        ]:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    trace.main(
                        ["--zone", zone, "--target", target, "--window", window, good]
                    ),
                    1,
                )

    def test_sealed_comparison(self):
        roots = [self.root / name for name in ("cases", "baseline", "candidate")]
        for d in roots:
            d.mkdir()
            (d / "input").write_text(d.name)
        receipt = self.root / "receipt"

        def run(action, expected=1, items=roots, path=receipt):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    holdout.main([action, *map(str, items), str(path)]), expected
                )

        run("seal", 0)
        run("check", 0)
        run("seal")
        run("check", items=[roots[0], roots[2], roots[1]])
        run("check", items=[roots[0], roots[0], roots[1]])
        run("check", path=roots[0] / "record")
        (roots[0] / "rubric").write_text("extra")
        run("check")
        (roots[0] / "link").symlink_to(roots[1])
        run("check")
        (roots[0] / "link").unlink()
        (roots[2] / "input").write_text("baseline")
        run("check")
        (roots[2] / "input").unlink()
        run("check")
