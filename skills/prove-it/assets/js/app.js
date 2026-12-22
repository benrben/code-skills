// Loads the proof and wires the panels together. The main path: click a failure,
// and the diagram, the app, the code and the test all go to it at once.

import { $, api, state, render, failures, nodes, nodeById, nodeFailures, nodeOfFailure, changedPlace, scenarioFor, draftOf, toast } from "./core.js";
import { initLayout } from "./layout.js";
import { openGraph } from "./flow.js";
import { defaultTab } from "./center.js";
import "./code.js";
import "./checks.js";
import "./debug.js";

function noteFailingPaths() {
  state.failingPaths = new Set(failures().flatMap((failure) => failure.where.map(([path]) => path)));
}

async function loadFiles() {
  const { files, digest } = await api("/api/code");
  Object.assign(state, { files, code: digest });
  state.testFiles = (await api("/api/tests")).files;
  noteFailingPaths();
}

// The code can change while this page is in the background: look again on return.
async function refreshCode() {
  if (!state.spec) return;
  try {
    if ((await api("/api/code")).digest === state.code) return;
    await loadFiles();
    render();
  } catch (error) {
    toast(error.message, "error");
  }
}

// A test run from elsewhere, such as a recording: keep it and refresh the code.
export async function afterRun(run) {
  state.runs.push(run);
  await loadFiles();
}

export function openFile(path, line = null) {
  state.currentFile = path;
  state.rightTab = "code";
  if (line) state.focus = { path, line };
  render();
}

export function showCase(failure) {
  if (!failure) return;
  state.rightTab = "checks";
  state.groupOpen[failure.group] = true;
  state.caseOpen[failure.key] = true;
  state.highlightCase = failure.key;
  render();
}

export function selectNode(id) {
  if (state.selectedNode === id) { state.selectedNode = null; render(); return; }
  const node = nodeById(id);
  if (!node) return;
  state.selectedNode = id;
  const failing = nodeFailures(node);
  if (failing.length) { focusFailure(failing[0], { reproduce: true, files: node.files || [] }); return; }
  const changed = state.files.filter((file) => (node.files || []).includes(file.path));
  if (changed.length) { state.currentFile = changed[0].path; state.rightTab = "code"; }
  render();
}

// reproduce: true runs the linked scenario if there is one; "force" reruns the test otherwise.
// files: the part's own files, opened first when the failure names no line in them.
export async function focusFailure(failure, { reproduce = true, files = null } = {}) {
  if (!failure) return;
  const node = nodeOfFailure(failure);
  if (node) state.selectedNode = node.id;
  state.groupOpen[failure.group] = true;
  state.caseOpen[failure.key] = true;
  state.scenarioFailure = failure;
  showPlace(placeOf(failure, files), failure);
  render();
  if (!reproduce) return;
  const scenario = scenarioFor(failure);
  if (scenario) await runScenario(scenario, failure);
  else if (reproduce === "force") await runTest(failure.groupIndex);
}

// Where a failure points: [path, line], or [path, null] for a part's file with no named line.
function placeOf(failure, files) {
  if (!files) return changedPlace(failure.where);
  const own = state.files.find((file) => files.includes(file.path));
  const inOwn = changedPlace(failure.where.filter(([path]) => files.includes(path)));
  return inOwn || (own ? [own.path, null] : changedPlace(failure.where));
}

function showPlace(place, failure) {
  if (!place) {
    state.rightTab = "checks";
    state.highlightCase = failure.key;
    return;
  }
  state.currentFile = place[0];
  state.rightTab = "code";
  if (place[1] !== null) state.focus = { path: place[0], line: place[1] };
}

export function reproduceGroup(group) {
  const failure = failures().find((f) => f.group === group.name);
  if (failure) focusFailure(failure, { reproduce: "force" });
  else runTest(group.index);
}

function failureOf(scenario) {
  return failures().find((f) => {
    const linked = scenarioFor(f);
    return linked && linked.index === scenario.index && linked.source === scenario.source;
  }) || null;
}

// The center tab that shows a scenario's result, by "kind:mode" or by kind alone.
const RESULT_TAB = { open: "preview", "request:api": "requests", "request:full": "requests", "command:script": "run" };

// Saved calls and commands (script and api modes) run as themselves; spec scenarios go through /api/scenario.
async function fetchScenario(scenario, inputs) {
  if (scenario.source === "request") return { kind: "request", answer: await api("/api/call", scenario.request) };
  if (scenario.source === "command") return { kind: "command", run: await api("/api/command", { index: scenario.index }) };
  return api("/api/scenario", { index: scenario.index, inputs });
}

// inputs: the user's own values for the scenario's {name} places; its defaults when left out.
export async function runScenario(scenario, failure = null, inputs = undefined) {
  state.scenario = scenario.index;
  state.scenarioSource = scenario.source;
  state.scenarioFailure = failure || failureOf(scenario);
  state.scenarioResult = null;
  if (scenario.node) state.selectedNode = scenario.node;
  state.scenarioBusy = true;
  render();
  try {
    state.scenarioResult = await fetchScenario(scenario, inputs);
    if (state.scenarioResult.kind === "request") {
      state.requestDraft = draftOf(state.scenarioResult.request || scenario.request);
      state.response = state.scenarioResult.answer;
    }
    state.centerTab = RESULT_TAB[state.scenarioResult.kind + ":" + state.spec.mode] || RESULT_TAB[state.scenarioResult.kind] || state.centerTab;
  } catch (error) {
    toast(error.message, "error");
  }
  state.scenarioBusy = false;
  render();
}

export async function runTest(index) {
  if (state.running[index]) return null;
  state.running[index] = true;
  render();
  let run = null;
  try {
    run = await api("/api/run", { index });
    state.runs.push(run);
    await loadFiles();
  } catch (error) {
    toast(error.message, "error");
  }
  state.running[index] = false;
  render();
  return run;
}

export async function runAll() {
  for (let i = 0; i < state.spec.tests.length; i += 1) await runTest(i);
}

export async function saveComment(target, text) {
  if (!text.trim()) return false;
  try {
    state.review = await api("/api/comment", { target, text });
    state.composer = null;
    render();
    return true;
  } catch (error) {
    toast(error.message, "error");
    return false;
  }
}

export async function resolveComment(id, resolved) {
  try { state.review = await api("/api/resolve", { id, resolved }); render(); } catch (error) { toast(error.message, "error"); }
}

export async function setViewed(file, on) {
  try { state.review = await api("/api/viewed", { path: file.path, digest: on ? file.digest : "" }); render(); } catch (error) { toast(error.message, "error"); }
}

export async function decide(status, note) {
  try {
    state.verdict = await api("/api/verdict", { status, note });
    const item = state.proofs.find((p) => p.feature === state.spec.feature);
    if (item) item.verdict = status;
    toast(status === "approved" ? "Approved" : "Changes requested", status === "approved" ? "ok" : "error");
    render();
  } catch (error) {
    toast(error.message, "error");
  }
}

async function pollTrace() {
  try {
    const data = await api("/api/trace?since=" + state.traceNext);
    state.traceMissing = data.events.length || state.trace.length ? null : data.missing;
    const first = !state.tracePolled;
    state.tracePolled = true;
    state.traceNext = data.next;
    // Steps written before this page opened belong to older sessions: start clean.
    if (first) { state.traceSkipped = data.events.length; return; }
    if (data.events.length) {
      data.events.forEach((event) => {
        state.trace.push(event);
        if (event.node) { state.hits[event.node] = event.ok === false ? "bad" : "ok"; state.lastHit = event.node; }
      });
      render();
    }
  } catch (error) {
    state.traceMissing = error.message;
  } finally {
    setTimeout(pollTrace, 1500);
  }
}

function firstFile() {
  const failing = failures().map((f) => changedPlace(f.where)).find(Boolean);
  if (failing) return failing[0];
  const inDiagram = new Set(nodes().flatMap((n) => n.files || []));
  const file = state.files.find((f) => inDiagram.has(f.path)) || state.files[0];
  return file ? file.path : null;
}

async function load() {
  initLayout();
  $("expand-flow").addEventListener("click", openGraph);
  try {
    const data = await api("/api/overview");
    Object.assign(state, { spec: data.spec, proofs: data.proofs, runs: data.runs, shots: data.shots, verdict: data.verdict, review: data.review, git: data.git, recordings: data.recordings || [] });
    document.title = (data.spec.title || data.spec.feature) + " · Proof";
    await loadFiles();
    state.currentFile = firstFile();
    state.centerTab = defaultTab();
    if (["api", "full"].includes(data.spec.mode)) state.operations = (await api("/api/operations")).operations;
    render();
    window.addEventListener("focus", refreshCode);
    if (data.spec.trace) pollTrace();
  } catch (error) {
    $("center-body").replaceChildren(Object.assign(document.createElement("p"), { className: "empty error", textContent: error.message }));
  }
}

load();
