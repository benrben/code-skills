"""prove-it test helpers: a git project, a fake app and a running workspace."""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "prove-it" / "scripts"
sys.path.insert(0, str(SCRIPTS))
store = importlib.import_module("proof_store")
actions = importlib.import_module("proof_actions")
server = importlib.import_module("proof_server")
review = importlib.import_module("proof_review")
del sys.path[0]

PASS = [sys.executable, "-c", "print('all good')"]
OPENAPI = {
    "paths": {
        "/items": {
            "get": {"summary": "List items"},
            "parameters": [],
            "x-internal": {"summary": "not an operation"},
            "post": "not an object",
        }
    }
}


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class FakeApp(BaseHTTPRequestHandler):
    """The app under test: echoes calls, fails on /missing."""

    def log_message(self, format: str, *args: Any) -> None:
        return

    def reply(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/openapi.json":
            self.reply(200, OPENAPI)
        else:
            self.reply(404 if self.path == "/missing" else 200, {"path": self.path})

    def do_POST(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        self.reply(201, {"got": self.rfile.read(size).decode("utf-8")})


def start(handler: Any) -> tuple[ThreadingHTTPServer, str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


class Project(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        git(self.root, "init", "-q")
        write(self.root / "app.py", "def total():\n    return 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        write(self.root / "app.py", "def total():\n    return 2\n")
        self.app, self.base_url = start(FakeApp)
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)

    def spec(self, feature: str = "demo", **extra: Any) -> dict[str, Any]:
        data = {
            "mode": "full",
            "summary": "Shows the total",
            "after_url": "http://127.0.0.1:1/",
            "api_base": self.base_url,
            "tests": [{"name": "quick", "command": PASS}],
            **extra,
        }
        write(store.folder(self.root, feature) / "proof.json", json.dumps(data))
        return store.load(self.root, feature)


class Served(Project):
    def setUp(self) -> None:
        super().setUp()
        self.spec(requests=[{"method": "GET", "path": "/cart"}], trace="trace.jsonl")
        write(store.folder(self.root, "demo") / "shots" / "a.jpg", "jpg")
        self.space = server.Workspace(self.root, "demo", "HEAD")
        self.httpd, self.url = start(server.make_handler(self.space))
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def call(
        self,
        path: str,
        body: Optional[Any] = None,
        token: Optional[str] = "",
        host: str = "",
    ) -> tuple[int, Any]:
        headers = {"X-Proof-Token": self.space.token if token == "" else token or ""}
        if host:
            headers["Host"] = host
        data = (
            None
            if body is None
            else (body if isinstance(body, bytes) else json.dumps(body).encode())
        )
        request = urllib.request.Request(self.url + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                raw, status, kind = (
                    response.read(),
                    response.status,
                    response.headers["Content-Type"],
                )
        except urllib.error.HTTPError as error:
            raw, status, kind = error.read(), error.code, error.headers["Content-Type"]
        return status, json.loads(raw) if kind == "application/json" else raw
