"""What the proof workspace does for the user: run a saved test, reproduce a
scenario with the user's own values, send an API call to the app, and list
the API's operations.

It runs only the commands in proof.json and calls only its api_base, so a
page in the browser can never choose a command or a host.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping, Optional
from urllib.parse import quote, urljoin, urlparse

import changes
import proof_results
import proof_store
import runner

METHODS = proof_store.METHODS
PLACEHOLDER = proof_store.PLACEHOLDER
OUTPUT_LIMIT = 200_000
CALL_TIMEOUT = 30
INPUT_LIMIT = 2000
# What may stay as it is in the path of a saved call, "%" included.
PATH_MARKS = "%/:?#[]@!$&'()*+,;=~"
Json = dict[str, Any]


def execute(
    root: Path, item: Json, base: str, env: Optional[Mapping[str, str]] = None
) -> Json:
    """Run one saved command and point at changed lines its output names."""
    timeout = int(item.get("timeout", 600))
    started, started_at = time.monotonic(), time.time()
    try:
        code, output = runner.run(item["command"], root, timeout, env)
    except OSError as error:
        code, outcome = None, "failed"
        output = f"could not start the command: {error}"
    else:
        outcome = "passed" if code == 0 else "failed"
        if code is None:
            outcome = "timeout"
            output = f"no result after {timeout} seconds\n{output}"
    paths = list(changes.changed_lines(root, base))
    found = proof_results.read(output, root, fresh_report(root, item, started_at))
    return {
        "test": item.get("name", " ".join(item["command"])),
        "outcome": outcome,
        "exit": code,
        "seconds": round(time.monotonic() - started, 2),
        "output": output[-OUTPUT_LIMIT:],
        "failing": proof_store.failing_lines(output, root, paths)
        if outcome != "passed"
        else {},
        **found,
    }


def fresh_report(root: Path, item: Json, since: float) -> Optional[Path]:
    """The JUnit report the run wrote, if the test names one inside the project."""
    name = item.get("report")
    path = (root / name).resolve() if isinstance(name, str) else None
    if path is None or root.resolve() not in path.parents or not path.is_file():
        return None
    return path if path.stat().st_mtime >= since - 1 else None


def saved(spec: Json, key: str, index: int) -> Json:
    items = spec.get(key) or []
    if not 0 <= index < len(items):
        raise ValueError(f"no {key[:-1]} number {index}")
    return dict(items[index])


def run_test(root: Path, spec: Json, index: int, base: str) -> Json:
    """Run one saved test and record it with the proof."""
    code = proof_store.code_digest(root, spec)
    run = execute(root, saved(spec, "tests", index), base)
    return proof_store.record_run(root, spec["feature"], {**run, "code": code})


def run_command(root: Path, spec: Json, index: int, base: str) -> Json:
    """Run one of the script view's commands. It is not a test, so not recorded."""
    return execute(root, saved(spec, "commands", index), base)


def typed(name: str, value: Any, default: Any) -> Any:
    """The user's value, a number when the scenario's default is one."""
    text = str(value)[:INPUT_LIMIT]
    if isinstance(default, bool) or not isinstance(default, (int, float)):
        return text
    try:
        return int(text) if isinstance(default, int) else float(text)
    except ValueError:
        raise ValueError(f"{name} must be a number") from None


def fill_text(text: str, values: Json, write: Callable[[Any], str] = str) -> str:
    def value(match: Any) -> str:
        name = match.group(1)
        return write(values[name]) if name in values else match.group(0)

    return PLACEHOLDER.sub(value, text)


def in_address(value: Any) -> str:
    """A value as one part of an address, so "a&b" does not become two values."""
    return quote(str(value), safe="")


def fill_body(value: Any, values: Json) -> Any:
    """A request body with each {name} filled; a lone "{name}" keeps its type."""
    if isinstance(value, str):
        whole = PLACEHOLDER.fullmatch(value)
        return (
            values[whole.group(1)]
            if whole and whole.group(1) in values
            else fill_text(value, values)
        )
    if isinstance(value, list):
        return [fill_body(item, values) for item in value]
    if isinstance(value, dict):
        return {key: fill_body(item, values) for key, item in value.items()}
    return value


def input_values(scenario: Json, given: Any) -> Json:
    declared = scenario.get("inputs") or {}
    values = dict(declared)
    for name, value in (given if isinstance(given, dict) else {}).items():
        if name not in declared:
            raise ValueError(f"this scenario has no input called {name!r}")
        values[name] = typed(name, value, declared[name])
    return values


def with_inputs(scenario: Json, given: Any = None) -> Json:
    """The scenario with the user's values, or its defaults, in each {name}."""
    values = input_values(scenario, given)
    if not values:
        return scenario
    filled = dict(scenario)
    if "command" in scenario:
        filled["command"] = [fill_text(word, values) for word in scenario["command"]]
    if "open" in scenario:
        page = fill_text(str(scenario["open"]), values)
        if not page.startswith("/") or page.startswith("//"):
            raise ValueError("the page to open must stay a path that starts with /")
        filled["open"] = fill_text(str(scenario["open"]), values, in_address)
    if "request" in scenario:
        request = dict(scenario["request"])
        path = str(request.get("path", ""))
        request["path"] = fill_text(path, values, in_address)
        if "body" in request:
            request["body"] = fill_body(request["body"], values)
        filled["request"] = request
    return filled


def reproduce(
    root: Path, spec: Json, index: int, base: str, inputs: Any = None
) -> Json:
    """Do what a scenario names: open a page, send a call or run a command."""
    scenario = with_inputs(saved(spec, "scenarios", index), inputs)
    if "request" in scenario:
        sent = scenario["request"]
        return {"kind": "request", "request": sent, "answer": call_api(spec, sent)}
    if "command" in scenario:
        return {"kind": "command", "run": execute(root, scenario, base)}
    page = spec.get("after_url", "")
    return {
        "kind": "open",
        "url": urljoin(page, scenario.get("open", "")) if page else "",
    }


def target(spec: Json, path: str) -> str:
    if not path.startswith("/") or "://" in path or path.startswith("//"):
        raise ValueError("an API path must start with a single /")
    return str(spec["api_base"]).rstrip("/") + quote(path, safe=PATH_MARKS)


def origin(url: str) -> tuple[str, str]:
    parsed = urlparse(url)
    return parsed.scheme, parsed.netloc


class SameHost(urllib.request.HTTPRedirectHandler):
    """Follows a redirect inside the app only. Another host must not be called,
    and must not receive the headers in proof.json."""

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Optional[urllib.request.Request]:
        if origin(newurl) != origin(req.full_url):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request_body(body: Any) -> bytes | None:
    if body is None or body == "":
        return None
    return (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")


def call_api(spec: Json, call: Json) -> Json:
    """Send one call to the app under test and return what came back."""
    method = str(call.get("method", "GET")).upper()
    if method not in METHODS:
        raise ValueError(f"method must be one of {', '.join(METHODS)}")
    request = urllib.request.Request(
        target(spec, str(call.get("path", ""))),
        data=request_body(call.get("body")),
        method=method,
        headers={"Content-Type": "application/json", **spec.get("headers", {})},
    )
    opener = urllib.request.build_opener(SameHost)
    started = time.monotonic()
    try:
        with opener.open(request, timeout=CALL_TIMEOUT) as response:
            status, text = response.status, response.read(OUTPUT_LIMIT)
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read(OUTPUT_LIMIT)
        if not text and error.headers.get("Location"):
            text = f"redirects to {error.headers['Location']}".encode()
    except (OSError, http.client.HTTPException) as error:
        return {"status": 0, "error": f"the app did not answer: {error}"}
    return {
        "status": status,
        "ms": round((time.monotonic() - started) * 1000),
        "body": text.decode("utf-8", errors="replace"),
    }


def openapi_document(root: Path, spec: Json) -> Any:
    source = spec.get("openapi")
    if not isinstance(source, str) or not source:
        return None
    if source.startswith("/"):
        answer = call_api(spec, {"method": "GET", "path": source})
        return json.loads(answer["body"]) if answer.get("status") == 200 else None
    path = (root / source).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def operations(root: Path, spec: Json) -> list[Json]:
    """The saved calls, then every operation the OpenAPI document lists."""
    found = [dict(item, saved=True) for item in spec.get("requests", [])]
    try:
        document = openapi_document(root, spec)
    except (ValueError, OSError):
        document = None
    paths = document.get("paths", {}) if isinstance(document, dict) else {}
    for path, entries in sorted(paths.items()):
        for method, entry in sorted(entries.items()):
            if method.upper() in METHODS and isinstance(entry, dict):
                name = entry.get("summary") or entry.get("operationId") or ""
                found.append({"name": name, "method": method.upper(), "path": path})
    return found
