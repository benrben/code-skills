// The center: try the feature. Scenarios, the live app, before/after, the trace,
// and a console for APIs and scripts.

import { $, el, icon, api, state, scenarios, scenarioOutcome, resultOutcome, statusIcon, nodeById, parsedJson, short, kindOf, draftOf, groupNamed, onRender, render } from "./core.js";
import { runScenario, selectNode } from "./app.js";
import { debugView, record, openRecording } from "./debug.js";

const DEBUG = ["debug", "Debug", "bug"];
const TABS = {
  ui: [["preview", "Preview", "screen"], ["compare", "Compare", "split"], DEBUG, ["shots", "Screenshots", "image"]],
  api: [["requests", "Requests", "send"], ["trace", "Trace", "trace"], DEBUG, ["shots", "Screenshots", "image"]],
  full: [["preview", "Preview", "screen"], ["compare", "Compare", "split"], ["requests", "Requests", "send"], ["trace", "Trace", "trace"], DEBUG, ["shots", "Screenshots", "image"]],
  script: [["run", "Run", "terminal"], DEBUG, ["shots", "Screenshots", "image"]],
};

function tabs() {
  const spec = state.spec;
  return TABS[spec.mode].filter(([id]) => (id !== "compare" || spec.before_url) && (id !== "trace" || spec.trace) && (id !== "shots" || state.shots.length));
}

export function defaultTab() { return tabs()[0][0]; }

function menuItem(scenario, current, suggested) {
  const part = scenario.node ? (nodeById(scenario.node) || {}).label || scenario.node : "";
  return el("button", {
    class: "menu-item" + (current === scenario ? " on" : "") + (suggested === scenario ? " suggested" : ""),
    onclick: () => { state.scenarioMenu = false; runScenario(scenario); },
  }, statusIcon(scenarioOutcome(scenario), 13), el("span", { class: "grow", textContent: scenario.name }), part ? el("span", { class: "muted small", textContent: part }) : null);
}

function suggestion(node, scenario) {
  return el("button", { class: "button ghost suggestion", onclick: () => runScenario(scenario) }, "For ", el("strong", { textContent: node.label || node.id }), ": ", short(scenario.name, 34), icon("play", 12));
}

function dropdown(all, current, suggested) {
  const toggle = () => { state.scenarioMenu = !state.scenarioMenu; render(); };
  return el("div", { class: "menu-holder" },
    el("button", { class: "button", onclick: toggle }, icon("play", 12), current ? short(current.name, 40) : "Try a scenario", icon("chevronDown", 12)),
    state.scenarioMenu ? el("div", { class: "menu" }, all.map((s) => menuItem(s, current, suggested))) : null);
}

// What "Debug" records for a scenario: its own command, or the test that checks it.
function debugTarget(scenario) {
  if (!scenario) return null;
  if (scenario.source === "command") return { source: "commands", index: scenario.index, label: scenario.name };
  if (scenario.command) return { source: "scenarios", index: scenario.index, label: scenario.name, inputs: state.inputValues[scenario.index] };
  const group = scenario.check && groupNamed(scenario.check.test);
  return group ? { source: "tests", index: group.index, focus: scenario.check.case || "", label: scenario.check.case || group.name } : null;
}

function debugButton(scenario) {
  const target = debugTarget(scenario);
  if (!target) return null;
  const title = target.source === "tests" ? "Record the test that checks this scenario and play it back" : "Record this command and play it back";
  return el("button", { class: "button", title, disabled: Boolean(state.recordingBusy), onclick: () => record(target) }, icon("bug", 12), "Debug");
}

// One value's box: typing keeps the value, Enter runs the scenario.
function inputBox(values, name, run) {
  const box = el("input", { value: values[name], size: Math.max(4, Math.min(18, values[name].length + 2)), oninput: (event) => { values[name] = event.target.value; } });
  box.addEventListener("keydown", (event) => { if (event.key === "Enter") run(); });
  return box;
}

// The scenario's own values, to try it with other input.
function inputsRow(scenario) {
  const declared = scenario && scenario.inputs;
  if (!declared || !Object.keys(declared).length) return null;
  const values = state.inputValues[scenario.index] = state.inputValues[scenario.index] || Object.fromEntries(Object.entries(declared).map(([name, value]) => [name, String(value)]));
  const run = () => runScenario(scenario, null, { ...values });
  return el("div", { class: "inputs-row" },
    el("span", { class: "muted small", textContent: "Try your own values:" }),
    Object.keys(declared).map((name) => el("label", { class: "input-field" }, el("span", { textContent: name }), inputBox(values, name, run))),
    el("button", { class: "button small primary", disabled: state.scenarioBusy, onclick: run }, icon("play", 11), "Run"),
    el("button", { class: "link small", onclick: () => { delete state.inputValues[scenario.index]; render(); } }, "Reset"));
}

function scenarioMenu() {
  const all = scenarios();
  // Saved calls and commands already have their own list in the console.
  if (!(state.spec.scenarios || []).length) return null;
  const current = all.find((s) => s.index === state.scenario && s.source === state.scenarioSource) || null;
  const node = state.selectedNode && nodeById(state.selectedNode);
  const suggested = node ? all.find((s) => s.node === node.id) : null;
  return [el("div", { class: "scenario-bar" },
    dropdown(all, current, suggested),
    suggested && suggested !== current ? suggestion(node, suggested) : null,
    el("span", { class: "grow" }),
    state.scenarioBusy ? el("span", { class: "muted small" }, el("span", { class: "spinner" }), " Running…") : null,
    debugButton(current)),
  inputsRow(current)];
}

function browser(url, label) {
  const shown = url || "";
  const frame = el("iframe", { src: shown || "about:blank", title: label || "App preview" });
  return el("div", { class: "browser" },
    el("div", { class: "browser-bar" },
      el("span", { class: "dots" }, el("i"), el("i"), el("i")),
      label ? el("span", { class: "browser-label", textContent: label }) : null,
      el("span", { class: "address", textContent: shown.replace(/^https?:\/\//, "") || "no address in proof.json" }),
      el("button", { class: "icon-button", title: "Reload", onclick: () => { frame.src = shown; } }, icon("rerun", 13)),
      shown ? el("a", { class: "icon-button", href: shown, target: "_blank", rel: "noopener", title: "Open in a new tab" }, icon("open", 13)) : null),
    shown ? frame : el("div", { class: "empty" }, "Add after_url to proof.json to see the app here."));
}

function previewUrl() {
  const result = state.scenarioResult;
  return result && result.kind === "open" && result.url ? result.url : state.spec.after_url;
}

function samePath(base, url) {
  if (!base) return "";
  if (!url) return base;
  try { const u = new URL(url); return new URL(u.pathname + u.search + u.hash, base).href; } catch (error) { return base; }
}

function compare() {
  const after = previewUrl();
  return el("div", { class: "compare" }, browser(samePath(state.spec.before_url, after), "Before"), browser(after, "After"));
}

function shots() {
  return el("div", { class: "shots" }, state.shots.map((name) => {
    const src = "/shot?name=" + encodeURIComponent(name) + "&feature=" + encodeURIComponent(state.feature);
    return el("figure", {}, el("a", { href: src, target: "_blank" }, el("img", { src, alt: name })),
      el("figcaption", {}, el("span", { textContent: name }), el("button", { class: "icon-button", title: "Comment on this screenshot", onclick: () => { state.composer = "shot:" + name; state.rightTab = "comments"; render(); } }, icon("comment", 12))));
  }));
}

function traceView() {
  const events = state.trace;
  const selected = state.selectedNode;
  const shown = selected ? events.filter((e) => e.node === selected) : events;
  const longest = Math.max(1, ...events.map((e) => Number(e.ms) || 0));
  return el("div", { class: "trace" },
    el("div", { class: "trace-head" },
      el("strong", { textContent: "Trace" }),
      el("span", { class: "muted", textContent: events.length ? `${events.length} steps` + (selected ? ` · ${shown.length} in ${(nodeById(selected) || {}).label || selected}` : "") : "Use the app. Each step it records appears here." }),
      el("span", { class: "grow" }),
      events.length ? el("button", { class: "button small", onclick: () => { state.trace = []; state.hits = {}; render(); } }, "Clear") : null),
    state.traceMissing ? el("p", { class: "empty small", textContent: "No trace file yet at " + state.traceMissing + "." }) : null,
    el("div", { class: "trace-rows" }, shown.map((event, i) => {
      const node = event.node && nodeById(event.node);
      const ms = Number(event.ms) || 0;
      return el("button", { class: "trace-row" + (event.ok === false ? " bad" : ""), onclick: () => event.node && selectNode(event.node) },
        el("span", { class: "muted mono", textContent: String(i + 1).padStart(2, "0") }),
        node ? icon(kindOf(node), 13) : el("span", { class: "layer-chip", textContent: event.layer || "?" }),
        el("span", { class: "trace-name" }, el("span", { textContent: event.name || "" }), event.detail ? el("span", { class: "muted mono", textContent: " " + short(String(event.detail), 90) }) : null),
        el("span", { class: "bar" }, el("i", { style: `width:${Math.max(2, (ms / longest) * 100)}%` })),
        el("span", { class: "muted mono", textContent: ms ? ms + "ms" : "" }),
        statusIcon(event.ok === false ? "failed" : "passed", 12));
    })));
}

const LINKED_TEXT = { passed: "The linked test passed", failed: "The linked test failed", stale: "The linked test passed before the last change. Run it again." };

// What happened, for each kind of scenario result.
const ACTUAL = {
  request({ answer }) {
    return answer.error || `HTTP ${answer.status} · ${short((answer.body || "").replace(/\s+/g, " "), 120)}`;
  },
  command({ run }) {
    const lines = (run.output || "").trim().split("\n");
    const code = run.exit ? ` with exit code ${run.exit}` : "";
    return `${run.outcome}${code} · ${short(lines[lines.length - 1] || "", 120)}`;
  },
};

// Why the linked test says nothing about this scenario.
function unlinkedText(scenario) {
  const check = scenario.check;
  if (!check) return "Try it above; no test checks this yet";
  const group = groupNamed(check.test);
  return group && group.run ? `The last run of ${check.test} names no case ${check.case}` : "The linked test has not run yet";
}

// { actual: text, ok: status } for the strip under the view.
function verdictOf(scenario, result) {
  const linked = scenarioOutcome(scenario);
  if (result && ACTUAL[result.kind]) return { actual: ACTUAL[result.kind](result), ok: resultOutcome(scenario, result, linked) };
  if (state.scenarioFailure) return { actual: state.scenarioFailure.message || LINKED_TEXT.failed, ok: "failed" };
  return { actual: LINKED_TEXT[linked] || unlinkedText(scenario), ok: linked };
}

function verdictStrip(scenario) {
  const result = state.scenarioResult;
  if (!scenario || (!scenario.expected && !result)) return null;
  const { actual, ok } = verdictOf(scenario, result);
  return el("div", { class: "verdict-strip " + ok + (scenario.expected ? "" : " single") },
    scenario.expected ? el("div", {}, el("span", { class: "label", textContent: "Expected" }), el("span", { textContent: scenario.expected })) : null,
    el("div", {}, el("span", { class: "label", textContent: scenario.expected ? "Actual" : "Result" }), statusIcon(ok, 12), el("span", { class: "mono", textContent: actual, title: actual })));
}

function requests() {
  const all = state.operations || [];
  const draft = state.requestDraft || { method: "GET", path: "/", body: "" };
  const list = el("div", { class: "op-list" }, all.length ? all.map((op) => el("button", {
    class: "op" + (draft.path === op.path && draft.method === op.method ? " on" : ""),
    onclick: () => { state.requestDraft = draftOf(op); render(); },
  }, el("span", { class: "method " + op.method.toLowerCase(), textContent: op.method }), el("span", { class: "grow", textContent: op.path }), op.saved ? icon("check", 12) : null, op.name ? el("span", { class: "muted small", textContent: short(op.name, 22) }) : null)) : el("p", { class: "empty small", textContent: "No saved calls and no OpenAPI document." }));
  const method = el("select", { onchange: (e) => { draft.method = e.target.value; state.requestDraft = draft; } }, ["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => el("option", { value: m, selected: m === draft.method, textContent: m })));
  const path = el("input", { value: draft.path, oninput: (e) => { draft.path = e.target.value; state.requestDraft = draft; } });
  const body = el("textarea", { class: "mono", placeholder: "JSON body", value: draft.body, oninput: (e) => { draft.body = e.target.value; state.requestDraft = draft; } });
  const send = async () => {
    const raw = draft.body.trim();
    const parsed = parsedJson(raw);
    state.response = { pending: true };
    render();
    try { state.response = await api("/api/call", { method: draft.method, path: draft.path, body: raw === "" ? null : parsed.ok ? parsed.value : raw }); }
    catch (error) { state.response = { error: error.message }; }
    render();
  };
  return el("div", { class: "console" }, list, el("div", { class: "request" },
    el("div", { class: "request-line" }, method, path, el("button", { class: "button primary", onclick: send }, icon("send", 12), "Send")),
    body, response(state.response)));
}

function response(answer) {
  if (!answer) return el("p", { class: "empty small", textContent: "Pick a call or write one, then send it." });
  if (answer.pending) return el("p", { class: "muted" }, el("span", { class: "spinner" }), " Sending…");
  const ok = answer.status >= 200 && answer.status < 400;
  const parsed = parsedJson(answer.body || "");
  return el("div", { class: "response" },
    el("div", {}, el("span", { class: "pill " + (ok ? "passed" : "failed"), textContent: answer.status ? "HTTP " + answer.status : "No answer" }), answer.ms !== undefined ? el("span", { class: "muted", textContent: " " + answer.ms + " ms" }) : null),
    el("pre", { class: "output", textContent: answer.error || (parsed.ok ? JSON.stringify(parsed.value, null, 2) : answer.body) }));
}

function runConsole() {
  const result = state.scenarioResult && state.scenarioResult.kind === "command" ? state.scenarioResult.run : null;
  return el("div", { class: "run-console" },
    el("div", { class: "command-list" }, scenarios().filter((s) => s.command).map((s) => el("button", { class: "command" + (state.scenario === s.index && state.scenarioSource === s.source ? " on" : ""), onclick: () => runScenario(s) }, icon("play", 12), el("span", { textContent: s.name })))),
    el("div", { class: "terminal" }, result ? [el("div", { class: "terminal-head" }, statusIcon(result.outcome, 12), el("span", { textContent: result.test }), el("span", { class: "muted", textContent: result.seconds + "s" })), el("pre", { textContent: result.output })] : el("p", { class: "muted", textContent: state.scenarioBusy ? "Running…" : "Press a command to run it." })));
}

// The Debug tab opens on the newest recording, once.
function openLatestRecording() {
  if (state.centerTab !== "debug" || state.recording || !state.recordings.length || state.recordingOpening) return;
  state.recordingOpening = true;
  openRecording(state.recordings[0].name);
}

function tabButton([id, label, iconName]) {
  const count = id === "trace" && state.trace.length ? el("span", { class: "tab-count", textContent: String(state.trace.length) }) : null;
  return el("button", { class: "tab" + (state.centerTab === id ? " on" : ""), onclick: () => { state.centerTab = id; render(); } }, icon(iconName, 14), label, count);
}

export function renderCenter() {
  if (!state.spec) return;
  const all = tabs();
  if (!all.some(([id]) => id === state.centerTab)) state.centerTab = all[0][0];
  $("center-tabs").replaceChildren(...all.map(tabButton));
  const current = scenarios().find((s) => s.index === state.scenario && s.source === state.scenarioSource);
  const views = { preview: () => browser(previewUrl()), compare, shots, trace: traceView, requests, run: runConsole, debug: debugView };
  openLatestRecording();
  const body = $("center-body");
  if (!body.children.length) body.append(el("div", { id: "scenario-slot" }), el("div", { id: "view-slot" }), el("div", { id: "strip-slot" }));
  $("scenario-slot").replaceChildren(...[scenarioMenu()].flat().filter(Boolean));
  // Frames reload when moved, so the live app is rebuilt only when its address changes.
  const framed = state.centerTab === "preview" || state.centerTab === "compare" || state.centerTab === "shots";
  const key = state.centerTab + " " + previewUrl();
  if (!framed || $("view-slot").dataset.key !== key) {
    $("view-slot").replaceChildren(views[state.centerTab]());
    $("view-slot").dataset.key = framed ? key : "";
  }
  $("view-slot").className = "view-slot " + state.centerTab;
  $("strip-slot").replaceChildren(...[verdictStrip(current)].filter(Boolean));
}

onRender(renderCenter);
