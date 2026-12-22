// Records a Node.js test run line by line, for the proof workspace's debugger.
//
// The workspace adds --import=<this file> to NODE_OPTIONS when it records a
// test, so Node loads it before the test, in every Node process the test starts.
// It does nothing unless PROOF_RECORD names a folder.
//
// A helper thread connects to the main thread's inspector, stops on every line
// of the files PROOF_RECORD_FILES lists, saves the line, the function and the
// local values, and lets the code go on. The main thread notes each node:assert
// check with the values it compared. Both write JSON lines into PROOF_RECORD.

import fs from "node:fs";
import path from "node:path";
import { createRequire, syncBuiltinESMExports } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";
import { inspect } from "node:util";
import { isMainThread, Worker, workerData } from "node:worker_threads";

const STEP_LIMIT = Number(process.env.PROOF_RECORD_STEPS) || 4000;
const PAUSE_LIMIT = 50000;
const VALUES_PER_STEP = 15;
const SCRIPT = /\.[cm]?js$/;
// Test files: in a tests/ folder, or named *.test.js, *.spec.js, *_test.js or test_*.
const TEST_FILE = /(^|\/)(tests?|__tests__|spec)\/|(_test|\.test|\.spec)\.[cm]?js$|(^|\/)test_/;
const TEST_CALL = /\b(?:test|it)(?:\.only|\.skip|\.todo)?\s*\(\s*(['"`])((?:\\.|(?!\1).)*)\1/;
const ASSERTS = ["equal", "notEqual", "strictEqual", "notStrictEqual", "deepEqual", "notDeepEqual", "deepStrictEqual", "notDeepStrictEqual", "ok", "match", "doesNotMatch"];

const settings = {
  out: process.env.PROOF_RECORD || "",
  root: process.env.PROOF_RECORD_ROOT || process.cwd(),
  focus: process.env.PROOF_RECORD_FOCUS || "",
  files: JSON.parse(process.env.PROOF_RECORD_FILES || "[]").filter((name) => SCRIPT.test(name)),
};

function relative(file) { return path.relative(settings.root, file).split(path.sep).join("/"); }

// A test file of the project, not one of Node's own files such as node:internal/test_runner.
function inTests(file) {
  const name = relative(file);
  return path.isAbsolute(file) && !name.startsWith("..") && TEST_FILE.test(name);
}

function fileOf(url) {
  if (!url) return "";
  return url.startsWith("file:") ? fileURLToPath(url) : url;
}

const sources = new Map();
function sourceLines(file) {
  if (!sources.has(file)) {
    let lines = [];
    try { lines = fs.readFileSync(file, "utf8").split("\n"); } catch (error) { lines = []; /* the file went away: no test names */ }
    sources.set(file, lines);
  }
  return sources.get(file);
}

// The test a line belongs to: the nearest test("name") or it("name") at or above it.
function testAt(file, line) {
  const lines = sourceLines(file);
  for (let i = Math.min(line, lines.length) - 1; i >= 0; i -= 1) {
    const found = TEST_CALL.exec(lines[i]);
    if (found) return found[2];
  }
  return "";
}

function writer(name) {
  const fd = fs.openSync(path.join(settings.out, name), "a");
  return (item) => fs.writeSync(fd, JSON.stringify(item) + "\n");
}

// ---- The main thread: start the helper, wait for it, watch the checks ----

function stackPlaces() {
  const limit = Error.stackTraceLimit;
  Error.stackTraceLimit = 60;
  const stack = new Error().stack.split("\n").slice(1);
  Error.stackTraceLimit = limit;
  const self = fileURLToPath(import.meta.url);
  return stack.map((line) => /(?:\(|at )((?:file:\/\/)?\/[^():]+):(\d+):\d+\)?\s*$/.exec(line))
    .filter(Boolean)
    .map((found) => ({ file: fileOf(found[1]), line: Number(found[2]) }))
    .filter((place) => place.file !== self);
}

function currentTest(places) {
  const tests = places.filter((place) => inTests(place.file));
  const outer = tests[tests.length - 1];
  return outer ? testAt(outer.file, outer.line) : "";
}

function watchChecks(seq, write) {
  const require = createRequire(import.meta.url);
  const assert = require("node:assert");
  const note = (method, args, error) => {
    const places = stackPlaces();
    const caller = places[0] || { file: "", line: 0 };
    write({ k: "check", seq: Atomics.add(seq, 0, 1), t: currentTest(places), path: relative(caller.file), line: caller.line, method, values: args.slice(0, 2).map((value) => inspect(value, { depth: 2, breakLength: Infinity }).slice(0, 200)), ok: !error, message: error ? String(error.message).slice(0, 300) : "" });
  };
  [assert, assert.strict].forEach((target) => ASSERTS.forEach((method) => {
    const original = target[method];
    if (typeof original !== "function") return;
    target[method] = function (...args) {
      try {
        const result = original.apply(this, args);
        note(method, args, null);
        return result;
      } catch (error) {
        note(method, args, error);
        throw error;
      }
    };
  }));
  syncBuiltinESMExports();
}

async function startMain() {
  fs.mkdirSync(settings.out, { recursive: true });
  const write = writer(`node-${process.pid}-main.jsonl`);
  const seq = new Int32Array(new SharedArrayBuffer(4));
  write({ k: "start", started: Date.now() / 1000, argv: process.argv.slice(1, 8) });
  const helper = new Worker(fileURLToPath(import.meta.url), { workerData: { proofRecorder: true, seq }, execArgv: [] });
  await new Promise((resolve) => { helper.once("message", resolve); helper.once("error", resolve); helper.once("exit", resolve); });
  helper.unref();
  watchChecks(seq, write);
}

// ---- The helper thread: stop on each watched line, note it, go on ----

function shown(value) {
  if (!value) return "undefined";
  if (value.type === "string") return JSON.stringify(value.value).slice(0, 80);
  if (value.preview) return previewText(value.preview);
  if ("value" in value) return String(value.value);
  return value.description || value.type;
}

function previewText(preview) {
  const parts = (preview.properties || []).map((item) => {
    const value = item.valuePreview ? previewText(item.valuePreview) : item.type === "string" ? JSON.stringify(item.value) : item.value;
    return preview.subtype === "array" ? value : item.name + ": " + value;
  });
  const more = preview.overflow ? ", …" : "";
  const inner = parts.join(", ") + more;
  return (preview.subtype === "array" ? "[" + inner + "]" : (preview.description === "Object" ? "" : preview.description + " ") + "{" + inner + "}").slice(0, 120);
}

function skipValue(item) {
  if (!item.value || item.name === "this") return true;
  return item.value.type === "function" || item.name.startsWith("__");
}

async function scopeValues(post, frame) {
  const found = {};
  const scopes = frame.scopeChain.filter((scope) => scope.type === "local" || scope.type === "block" || scope.type === "closure");
  for (const scope of scopes) {
    const { result } = await post("Runtime.getProperties", { objectId: scope.object.objectId, ownProperties: true, generatePreview: true });
    result.filter((item) => !skipValue(item) && !(item.name in found)).forEach((item) => { found[item.name] = shown(item.value); });
    if (Object.keys(found).length >= VALUES_PER_STEP) break;
  }
  return Object.fromEntries(Object.entries(found).slice(0, VALUES_PER_STEP));
}

// The focus may be a test's name or a longer id that ends with it, such as suite.name.
function focused(test) {
  const focus = settings.focus;
  return !focus || test === focus || (Boolean(test) && focus.endsWith("." + test));
}

// Newer V8 leaves a frame's url empty: the script id says which file it is.
const scripts = new Map();

function pauseFacts(frames, watched) {
  const files = frames.map((frame) => fileOf(frame.url || scripts.get(frame.location.scriptId)));
  const mine = frames.filter((frame, i) => watched.has(files[i]));
  const tests = frames.map((frame, i) => ({ file: files[i], line: frame.location.lineNumber + 1 })).filter((place) => inTests(place.file));
  const outer = tests[tests.length - 1];
  return { top: frames[0], file: files[0], depth: Math.max(0, mine.length - 1), test: outer ? testAt(outer.file, outer.line) : "" };
}

function recorder(post, write) {
  const watched = new Set(settings.files);
  const covered = new Set();
  const counts = { steps: 0, pauses: 0 };
  return async (params) => {
    counts.pauses += 1;
    const facts = pauseFacts(params.callFrames, watched);
    if (!watched.has(facts.file)) return counts;
    const line = facts.top.location.lineNumber + 1;
    const key = facts.test + "\n" + facts.file + ":" + line;
    if (!covered.has(key)) { covered.add(key); write({ k: "cov", t: facts.test, path: relative(facts.file), line }); }
    if (counts.steps >= STEP_LIMIT || !focused(facts.test)) return counts;
    counts.steps += 1;
    const event = params.reason === "exception" ? "exception" : "line";
    const step = { k: "step", seq: Atomics.add(workerData.seq, 0, 1), t: facts.test, path: relative(facts.file), line, fn: facts.top.functionName || "(anonymous)", depth: facts.depth, event, vars: await scopeValues(post, facts.top) };
    if (event === "exception") step.value = shown(params.data);
    write(step);
    return counts;
  };
}

async function breakOnEveryLine(post, file) {
  const ids = [];
  // CommonJS code has its plain path. A module has a URL, where a space is %20.
  const url = "^(" + [file, pathToFileURL(file).href].map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")$";
  const lines = sourceLines(file);
  for (let line = 0; line < lines.length; line += 1) {
    if (!lines[line].trim() || /^\s*(\/\/|\/\*|\*)/.test(lines[line])) continue;
    try {
      ids.push((await post("Debugger.setBreakpointByUrl", { lineNumber: line, urlRegex: url })).breakpointId);
    } catch (error) {
      // V8 refuses a second breakpoint where one already stands: one is enough.
      ids.push(null);
    }
  }
  return ids.filter(Boolean);
}

async function startHelper() {
  const { Session } = await import("node:inspector");
  const { parentPort } = await import("node:worker_threads");
  // Messages to the inspector do not keep a thread alive; this timer does.
  setInterval(() => {}, 1 << 30);
  const session = new Session();
  session.connectToMainThread();
  const post = (method, params = {}) => new Promise((resolve, reject) => session.post(method, params, (error, result) => (error ? reject(error) : resolve(result))));
  const write = writer(`node-${process.pid}-steps.jsonl`);
  const onPause = recorder(post, write);
  const ids = [];
  session.on("Debugger.scriptParsed", ({ params }) => { scripts.set(params.scriptId, params.url); });
  session.on("Debugger.paused", async ({ params }) => {
    const counts = await onPause(params).catch((error) => { write({ k: "error", message: String(error && error.message) }); return { pauses: 0 }; });
    if (counts.pauses === PAUSE_LIMIT) { write({ k: "truncated" }); await Promise.all(ids.map((id) => post("Debugger.removeBreakpoint", { breakpointId: id }))); }
    await post("Debugger.resume");
  });
  await post("Debugger.enable");
  await post("Debugger.setPauseOnExceptions", { state: "all" });
  for (const file of settings.files) ids.push(...(await breakOnEveryLine(post, file)));
  parentPort.postMessage("ready");
}

if (settings.out && settings.files.length && isMainThread) await startMain();
else if (!isMainThread && workerData && workerData.proofRecorder) await startHelper();
