"""The proof workspace: a local page where the user reviews a finished feature.

Left: the parts of the feature and the changed files.
Center: the feature itself (the screen, an API panel, a full-stack trace, or
the commands of a script) and its scenarios.
Right: the changed code, each test case and the comments. The user approves
or requests changes there.
Debug: a test or command recorded line by line, played back with its values.

Usage:
  proof_server.py --root . --feature NAME            start the workspace
  proof_server.py --root . --feature NAME --check    check proof.json only
  proof_server.py --root . --list                    list proven features
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional, Sequence
from urllib.parse import parse_qs, urlparse

import changes
import proof_actions
import proof_review
import proof_store
import runner
from proof_debug import facts, recording

PAGE = Path(__file__).resolve().parents[1] / "assets" / "workspace.html"
ASSET = re.compile(r"^/assets/((?:js/)?[a-z-]+\.(js|css))$")
ASSET_TYPES = {"js": "text/javascript", "css": "text/css"}
LOCAL_HOSTS = ("127.0.0.1", "localhost")
MAX_BODY = 1_000_000
# Errors that say what is wrong with the request or the proof.
EXPECTED = (ValueError, TypeError, KeyError, FileNotFoundError, RuntimeError)
Json = dict[str, Any]


class Workspace:
    """What every request needs: the project, its default feature and a key."""

    def __init__(self, root: Path, feature: str, base: str) -> None:
        self.root, self.feature, self.base = root, feature, base
        self.token = secrets.token_urlsafe(24)

    def page(self) -> bytes:
        html = PAGE.read_text(encoding="utf-8")
        return html.replace("__PROOF_TOKEN__", self.token).encode("utf-8")

    def spec(self, query: Json) -> Json:
        return proof_store.load(self.root, query.get("feature") or self.feature)

    def overview(self, query: Json) -> Json:
        spec = self.spec(query)
        feature = spec["feature"]
        return {
            "spec": spec,
            "proofs": proof_store.proofs(self.root),
            "runs": proof_store.runs(self.root, feature),
            "shots": proof_store.shots(self.root, feature),
            "verdict": proof_store.read_json(
                proof_store.folder(self.root, feature) / "verdict.json", None
            ),
            "review": proof_review.load(self.root, feature),
            "git": proof_store.git_info(self.root, self.base),
            "recordings": recording.summaries(self.root, feature),
        }

    def code(self, query: Json) -> Json:
        return {
            "files": proof_store.code_view(self.root, self.base),
            "digest": proof_store.code_digest(self.root, self.spec(query)),
        }

    def operations(self, query: Json) -> Json:
        return {"operations": proof_actions.operations(self.root, self.spec(query))}

    def trace(self, query: Json) -> Json:
        return proof_store.trace(
            self.root, self.spec(query), int(query.get("since") or 0)
        )

    def tests(self, query: Json) -> Json:
        return {"files": facts.test_files(self.root, self.base)}

    def recording(self, query: Json) -> Json:
        feature = self.spec(query)["feature"]
        return recording.load(self.root, feature, str(query.get("name", "")))

    def record(self, query: Json, body: Json) -> Json:
        """Run a saved test or command with the recorders on."""
        return recording.record(
            self.root,
            self.spec(query),
            str(body.get("source", "tests")),
            int(body.get("index", -1)),
            self.base,
            str(body.get("focus") or ""),
            body.get("inputs"),
        )

    def scenario(self, query: Json, body: Json) -> Json:
        index = int(body.get("index", -1))
        return proof_actions.reproduce(
            self.root, self.spec(query), index, self.base, body.get("inputs")
        )

    def run_saved(self, action: Callable[..., Json], query: Json, body: Json) -> Json:
        index = int(body.get("index", -1))
        return action(self.root, self.spec(query), index, self.base)

    def call(self, query: Json, body: Json) -> Json:
        return proof_actions.call_api(self.spec(query), body)

    def reviewed(
        self,
        action: Callable[..., Json],
        read: Callable[[Json], tuple[Any, ...]],
        query: Json,
        body: Json,
    ) -> Json:
        """Save one review change: a comment, a resolve, a viewed file, a verdict."""
        return action(self.root, self.spec(query)["feature"], *read(body))


def comment_args(body: Json) -> tuple[str, str]:
    return str(body.get("target", "")), str(body.get("text", ""))


def resolve_args(body: Json) -> tuple[int, bool]:
    return int(body.get("id", 0)), bool(body.get("resolved", True))


def viewed_args(body: Json) -> tuple[str, str]:
    return str(body.get("path", "")), str(body.get("digest") or "")


def verdict_args(body: Json) -> tuple[str, str]:
    return str(body.get("status")), str(body.get("note", ""))


def result_of(action: Callable[[], Json]) -> tuple[int, Json]:
    """The status and data for one request. The page always gets an answer."""
    try:
        return 200, action()
    except (*EXPECTED, runner.Stopped) as error:
        return 400, {"error": str(error)}
    except Exception as error:
        reason = f"the workspace failed: {type(error).__name__}: {error}"
        return 500, {"error": reason}


def make_handler(space: Workspace) -> type[BaseHTTPRequestHandler]:
    reads: dict[str, Callable[[Json], Json]] = {
        "/api/overview": space.overview,
        "/api/code": space.code,
        "/api/operations": space.operations,
        "/api/trace": space.trace,
        "/api/tests": space.tests,
        "/api/recording": space.recording,
    }
    writes: dict[str, Callable[[Json, Json], Json]] = {
        "/api/run": partial(space.run_saved, proof_actions.run_test),
        "/api/call": space.call,
        "/api/command": partial(space.run_saved, proof_actions.run_command),
        "/api/scenario": space.scenario,
        "/api/record": space.record,
        "/api/verdict": partial(space.reviewed, proof_review.decide, verdict_args),
        "/api/comment": partial(space.reviewed, proof_review.add_comment, comment_args),
        "/api/resolve": partial(space.reviewed, proof_review.resolve, resolve_args),
        "/api/viewed": partial(space.reviewed, proof_review.mark_viewed, viewed_args),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def send(self, status: int, data: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def answer(self, status: int, data: Json) -> None:
            self.send(status, json.dumps(data).encode("utf-8"), "application/json")

        def local(self) -> bool:
            host = self.headers.get("Host", "").rsplit(":", 1)[0].strip("[]")
            return host in LOCAL_HOSTS

        def query(self) -> tuple[str, Json]:
            parsed = urlparse(self.path)
            values = {key: items[0] for key, items in parse_qs(parsed.query).items()}
            return parsed.path, values

        def serve(self, action: Callable[[], Json]) -> None:
            self.answer(*result_of(action))

        def do_GET(self) -> None:
            path, values = self.query()
            if not self.local():
                self.answer(403, {"error": "open the workspace on 127.0.0.1"})
            elif path == "/":
                self.send(200, space.page(), "text/html; charset=utf-8")
            elif path == "/shot":
                self.shot(values)
            elif ASSET.match(path):
                self.asset(ASSET.match(path))
            elif path in reads:
                self.serve(lambda: reads[path](values))
            else:
                self.answer(404, {"error": f"no page {path}"})

        def asset(self, found: Any) -> None:
            source = PAGE.parent / found.group(1)
            if not source.is_file():
                self.answer(404, {"error": f"no asset {found.group(1)}"})
                return
            kind = ASSET_TYPES[found.group(2)] + "; charset=utf-8"
            self.send(200, source.read_bytes(), kind)

        def shot(self, values: Json) -> None:
            feature = values.get("feature") or space.feature
            name = values.get("name", "")
            try:
                found = proof_store.shot_path(space.root, feature, name)
            except ValueError:
                found = None
            if found is None:
                self.answer(404, {"error": "no such screenshot"})
                return
            kind = "image/" + found.suffix.lower().lstrip(".").replace("jpg", "jpeg")
            self.send(200, found.read_bytes(), kind)

        def do_POST(self) -> None:
            path, values = self.query()
            if not self.local() or self.headers.get("X-Proof-Token") != space.token:
                self.answer(
                    403, {"error": "this request did not come from the workspace"}
                )
                return
            if path not in writes:
                self.answer(404, {"error": f"no action {path}"})
                return
            try:
                size = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
                body = json.loads(self.rfile.read(size) or b"{}")
            except ValueError:
                self.answer(400, {"error": "send a JSON body"})
                return
            self.serve(
                lambda: writes[path](values, body if isinstance(body, dict) else {})
            )

    return Handler


def parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = changes.parser(__doc__, "show code changed since this ref")
    parser.add_argument("--feature", help="the folder name under .proof/")
    parser.add_argument("--port", type=int, default=0, help="0 picks a free port")
    parser.add_argument(
        "--check", action="store_true", help="check proof.json and stop"
    )
    parser.add_argument("--list", action="store_true", help="list proven features")
    return parser.parse_args(argv)


def list_proofs(root: Path) -> int:
    found = proof_store.proofs(root)
    for item in found:
        verdict = item["verdict"] or "waiting for the user"
        print(
            f"{item['feature']}\t{item['mode']}\ttests {item['last_run'] or 'not run'}\t{verdict}"
        )
    print(f"PROOFS={len(found)}")
    return 0


def check(root: Path, feature: str) -> int:
    try:
        proof_store.load(root, feature)
    except (ValueError, FileNotFoundError) as error:
        print(f"PROOF_SPEC=INVALID\n{error}")
        return 1
    print("PROOF_SPEC=OK")
    return 0


def bind(root: Path, args: argparse.Namespace) -> ThreadingHTTPServer:
    """The server on its port, or a RuntimeError that says why it cannot start."""
    changes.check_base(root, args.base)
    space = Workspace(root, args.feature, args.base)
    try:
        return ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(space))
    except (OSError, OverflowError) as error:
        reason = getattr(error, "strerror", None) or error
        raise RuntimeError(f"port {args.port} cannot be used: {reason}") from error


def interrupt() -> None:
    raise KeyboardInterrupt


def serve(root: Path, args: argparse.Namespace) -> int:
    if check(root, args.feature):
        return 1
    try:
        server = bind(root, args)
    except RuntimeError as error:
        print(f"PROOF_WORKSPACE=BLOCKED\n{error}")
        return 2
    address = f"http://127.0.0.1:{server.server_address[1]}/?feature={args.feature}"
    with server, runner.stops_handled(interrupt):
        try:
            print(f"PROOF_WORKSPACE={address}", flush=True)
            server.serve_forever()
        except KeyboardInterrupt:
            runner.wait_until_gone()
            print("PROOF_WORKSPACE=STOPPED", flush=True)
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    root = Path(args.root).resolve()
    if args.list:
        return list_proofs(root)
    if not args.feature:
        print("give --feature NAME, or --list")
        return 2
    return check(root, args.feature) if args.check else serve(root, args)


if __name__ == "__main__":
    sys.exit(main())
