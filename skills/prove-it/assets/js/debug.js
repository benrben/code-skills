// The debugger: record a test, then play it back like a debugger, forward and
// back, with the values at each step, the call stack, breakpoints and the checks.

import { el, icon, api, state, groups, statusIcon, short, human, toast, render, fileByPath, bareName } from "./core.js";
import { sameTest } from "./explain.js";
import { afterRun } from "./app.js";

const SPEEDS = [0.5, 1, 2, 4];
const BREAKS = "prove-it-breakpoints:" + state.feature;
const WATCHES = "prove-it-watches:" + state.feature;
state.breakpoints = new Set(JSON.parse(localStorage.getItem(BREAKS) || "[]"));
state.watches = JSON.parse(localStorage.getItem(WATCHES) || "[]");
state.speed = 1;
state.step = 0;

let timer = null;

export function steps() { return state.recording ? state.recording.steps : []; }
export function currentStep() { return steps()[state.step] || null; }

// ---- Breakpoints and watched names ----

export function hasBreakpoint(path, line) { return state.breakpoints.has(path + ":" + line); }

export function toggleBreakpoint(path, line) {
  const key = path + ":" + line;
  if (state.breakpoints.has(key)) state.breakpoints.delete(key); else state.breakpoints.add(key);
  localStorage.setItem(BREAKS, JSON.stringify([...state.breakpoints]));
  render();
}

function setWatches(names) {
  state.watches = names;
  localStorage.setItem(WATCHES, JSON.stringify(names));
  render();
}

// ---- Recording ----

function keepSummary(recording) {
  const { steps: all, ...rest } = recording;
  state.recordings = [{ ...rest, count: all.length }, ...state.recordings.filter((r) => r.name !== recording.name)];
}

// The first step worth seeing: the error or failed check of the focused test, else where it starts.
function firstStop(recording, focus) {
  const test = focus ? recording.tests.find((t) => t.id === focus || t.name === focus || sameTest(t.id, { id: focus, name: bareName(focus).split(".").pop() })) : null;
  const inTest = (index) => !test || (index >= test.start && index < (test.end ?? recording.steps.length));
  const error = recording.steps.findIndex((step, i) => step.event === "exception" && inTest(i));
  if (error >= 0) return error;
  const failed = recording.checks.find((check) => !check.ok && inTest(Math.max(0, check.step - 1)));
  if (failed) return Math.max(0, failed.step - 1);
  return test ? test.start : 0;
}

export async function record({ source = "tests", index, focus = "", inputs = undefined, label = "" }) {
  if (state.recordingBusy) return;
  stop();
  state.recordingBusy = label || "Recording";
  state.centerTab = "debug";
  render();
  try {
    const data = await api("/api/record", { source, index, focus, inputs });
    state.recording = data.recording;
    keepSummary(data.recording);
    if (source === "tests") await afterRun(data.run);
    if (data.recording.note) toast(data.recording.note, "error");
    goTo(firstStop(data.recording, focus));
  } catch (error) {
    toast(error.message, "error");
  }
  state.recordingBusy = null;
  render();
}

export async function openRecording(name) {
  stop();
  try {
    state.recording = await api("/api/recording?name=" + encodeURIComponent(name));
    goTo(firstStop(state.recording, state.recording.focus));
  } catch (error) {
    toast(error.message, "error");
  }
}

// ---- Moving through the steps ----

export function goTo(index) {
  const all = steps();
  if (!all.length) { render(); return; }
  state.step = Math.min(all.length - 1, Math.max(0, index));
  const step = all[state.step];
  if (fileByPath(step.path)) {
    state.currentFile = step.path;
    state.rightTab = "code";
    state.focus = { path: step.path, line: step.line, quiet: true };
  }
  render();
}

function failedAt() {
  return new Set((state.recording ? state.recording.checks : []).filter((check) => !check.ok).map((check) => check.step - 1));
}

// A step on a line, not a call ending there, is where a breakpoint stops.
function onLine(step) { return step.event === "line" || step.event === "call"; }

// Where playback stops: a breakpoint, an error or a failed check.
function stopsAt(step, index, failed) {
  return step.event === "exception" || failed.has(index) || (onLine(step) && hasBreakpoint(step.path, step.line));
}

function seek(from, direction, wanted) {
  const all = steps();
  for (let i = from + direction; i >= 0 && i < all.length; i += direction) if (wanted(all[i], i)) return i;
  return direction > 0 ? all.length - 1 : 0;
}

const MOVES = {
  start: () => 0,
  back: (i) => i - 1,
  into: (i) => i + 1,
  over: (i, all) => seek(i, 1, (step) => step.depth <= all[i].depth),
  backOver: (i, all) => seek(i, -1, (step) => step.depth <= all[i].depth),
  out: (i, all) => seek(i, 1, (step) => step.depth < all[i].depth),
  next: (i) => { const failed = failedAt(); return seek(i, 1, (step, j) => stopsAt(step, j, failed)); },
  previous: (i) => { const failed = failedAt(); return seek(i, -1, (step, j) => stopsAt(step, j, failed)); },
  end: (i, all) => all.length - 1,
};

export function move(name) {
  if (!steps().length) return;
  if (name !== "play") stop();
  goTo(MOVES[name](state.step, steps()));
}

function stop() {
  if (timer) clearTimeout(timer);
  timer = null;
  state.playing = false;
}

function tick() {
  const all = steps();
  const next = state.step + 1;
  if (next >= all.length) { stop(); render(); return; }
  goTo(next);
  if (stopsAt(all[next], next, failedAt())) { stop(); render(); return; }
  timer = setTimeout(tick, 650 / state.speed);
}

export function togglePlay() {
  if (state.playing) { stop(); render(); return; }
  if (state.step >= steps().length - 1) state.step = 0;
  state.playing = true;
  render();
  timer = setTimeout(tick, 200);
}

// ---- What a step shows ----

const EVENT_TEXT = {
  call: (step) => `enters ${step.fn}()`,
  return: (step) => `${step.fn}() returns ${step.value}`,
  exception: (step) => `raises ${step.value}`,
  unwind: (step) => `${step.fn}() stops: the error goes up to its caller`,
  line: (step) => `runs a line of ${step.fn}()`,
};

// The step before this one in the same call, to see which values changed.
function previousInFrame(index) {
  const all = steps();
  const step = all[index];
  for (let i = index - 1; i >= 0; i -= 1) {
    if (all[i].depth < step.depth) return null;
    if (all[i].depth === step.depth && all[i].fn === step.fn) return all[i];
  }
  return null;
}

// The calls under the current step, innermost first: the last step seen at each depth.
export function callStack(index = state.step) {
  const all = steps();
  const step = all[index];
  if (!step) return [];
  const frames = [{ step, index }];
  let depth = step.depth;
  for (let i = index - 1; i >= 0 && depth > 0; i -= 1) {
    if (all[i].depth === depth - 1) { frames.push({ step: all[i], index: i }); depth -= 1; }
  }
  return frames;
}

// A Python test is Class.method; a JavaScript test is its name, dots and all.
export function testOf(step) {
  if (!step || !step.t) return "";
  return human(/^\w+\.\w+$/.test(step.t) ? step.t.split(".")[1] : step.t);
}

// ---- The view ----

function recordMenu() {
  const items = groups().flatMap((group) => [
    el("button", { class: "menu-item", onclick: () => { state.recordMenu = false; record({ index: group.index, label: group.name }); } }, icon("bug", 13), el("span", { class: "grow", textContent: group.name }), el("span", { class: "muted small", textContent: "all cases" })),
    ...group.cases.map((item) => el("button", { class: "menu-item sub", onclick: () => { state.recordMenu = false; record({ index: group.index, focus: item.id, label: human(item.name) }); } }, statusIcon(item.outcome, 12), el("span", { class: "grow", textContent: human(item.name) }))),
  ]);
  return el("div", { class: "menu-holder" },
    el("button", { class: "button primary", disabled: Boolean(state.recordingBusy), onclick: () => { state.recordMenu = !state.recordMenu; render(); } }, icon("bug", 12), "Record a test", icon("chevronDown", 12)),
    state.recordMenu ? el("div", { class: "menu right" }, items) : null);
}

function recordingPicker() {
  if (state.recordings.length < 2) return null;
  return el("select", { class: "file-select", title: "Recordings", onchange: (event) => openRecording(event.target.value) },
    state.recordings.map((r) => el("option", { value: r.name, selected: state.recording && state.recording.name === r.name, textContent: (r.focus ? human(r.focus.split(".").pop()) : r.title) + " · " + r.at.slice(11, 16) })));
}

function recordBar() {
  const recording = state.recording;
  return el("div", { class: "debug-bar" },
    recording ? [statusIcon(recording.outcome, 13), el("strong", { textContent: recording.focus ? human(recording.focus.split(".").pop()) : recording.title }),
      el("span", { class: "muted small", textContent: `${recording.steps.length} steps · ${recording.at.replace("T", " ")}` + (recording.truncated ? " · cut short" : "") })] : el("strong", { textContent: "Debugger" }),
    recording && recording.code !== state.code ? el("span", { class: "stale-text small", title: "The code changed after this recording. Record it again.", textContent: "older code" }) : null,
    el("span", { class: "grow" }),
    state.recordingBusy ? el("span", { class: "muted small" }, el("span", { class: "spinner" }), ` Recording ${state.recordingBusy}… tests run slower while recorded`) : null,
    recordingPicker(),
    recordMenu());
}

function controlButton(name, iconName, title, disabled) {
  return el("button", { class: "icon-button control", title, disabled, onclick: () => move(name) }, icon(iconName, 15));
}

function controls() {
  const at = state.step;
  const last = steps().length - 1;
  return el("div", { class: "controls" },
    controlButton("start", "skipBack", "Back to the start (Home)", at === 0),
    controlButton("previous", "previousStop", "Back to the last stop (Shift+F5)", at === 0),
    controlButton("backOver", "stepBackOver", "Step back over a call", at === 0),
    controlButton("back", "stepBack", "Step back (←)", at === 0),
    el("button", { class: "button primary play", title: "Play (Space)", onclick: togglePlay }, icon(state.playing ? "pause" : "play", 13), state.playing ? "Pause" : "Play"),
    controlButton("into", "stepInto", "Step into (→ or F11)", at === last),
    controlButton("over", "stepOver", "Step over (F10)", at === last),
    controlButton("out", "stepOut", "Step out (Shift+F11)", at === last),
    controlButton("next", "nextStop", "Go to the next stop: a breakpoint, an error or a failed check (F5)", at === last),
    el("span", { class: "grow" }),
    el("span", { class: "segmented", title: "Playback speed" }, SPEEDS.map((speed) => el("button", { class: state.speed === speed ? "on" : "", onclick: () => { state.speed = speed; render(); } }, speed + "×"))));
}

function marker(kind, index, title, total) {
  return el("button", { class: "mark " + kind, title, style: `left:${(index / Math.max(1, total - 1)) * 100}%`, onclick: () => { stop(); goTo(index); } });
}

function timeline() {
  const all = steps();
  const recording = state.recording;
  const marks = [
    ...recording.tests.filter((test) => test.start < all.length && (test.end === undefined || test.end > test.start)).map((test) => marker("test" + (test.ok === false ? " bad" : ""), test.start, "Test starts: " + human(test.name), all.length)),
    ...recording.checks.filter((check) => !check.ok && check.step > 0).map((check) => marker("fail", check.step - 1, "Failed check: " + check.message, all.length)),
    ...all.map((step, i) => [step, i]).filter(([step]) => step.event === "exception").map(([step, i]) => marker("error", i, "Error: " + step.value, all.length)),
    ...all.map((step, i) => [step, i]).filter(([step]) => onLine(step) && hasBreakpoint(step.path, step.line)).map(([step, i]) => marker("break", i, "Breakpoint: " + step.path + ":" + step.line, all.length)),
  ];
  const range = el("input", { type: "range", min: 0, max: Math.max(0, all.length - 1), value: state.step, "aria-label": "Step", oninput: (event) => { stop(); goTo(Number(event.target.value)); } });
  return el("div", { class: "timeline" }, el("div", { class: "marks" }, marks), range);
}

function stepLine(step) {
  const test = testOf(step);
  return el("div", { class: "step-line " + step.event },
    el("span", { class: "step-count mono", textContent: `${state.step + 1} / ${steps().length}` }),
    el("button", { class: "link mono", textContent: `${step.path}:${step.line}`, onclick: () => goTo(state.step) }),
    el("span", { class: "step-text", textContent: EVENT_TEXT[step.event](step) }),
    el("span", { class: "grow" }),
    test ? el("span", { class: "muted small", textContent: test }) : null);
}

function valueRow(name, value, before, pinned) {
  const changed = before && name in before && before[name] !== value;
  const added = before && !(name in before);
  return el("div", { class: "var" + (changed ? " changed" : "") + (added ? " added" : "") },
    el("button", { class: "var-pin" + (pinned ? " on" : ""), title: pinned ? "Stop watching" : "Watch this value", onclick: () => setWatches(pinned ? state.watches.filter((w) => w !== name) : [...state.watches, name]) }, icon("eye", 11)),
    el("span", { class: "var-name mono", textContent: name }),
    el("span", { class: "var-value mono", title: changed ? "was " + before[name] : value, textContent: value }),
    changed ? el("span", { class: "var-was mono", textContent: "was " + short(before[name], 24) }) : null);
}

function variables(step) {
  const before = (previousInFrame(state.step) || {}).vars || null;
  const names = Object.keys(step.vars);
  const watched = state.watches.filter((name) => !names.includes(name));
  return el("div", { class: "pane" },
    el("div", { class: "pane-head" }, "Values", el("span", { class: "muted small", textContent: step.fn + "()" })),
    step.event === "return" ? el("div", { class: "var result" }, el("span", { class: "var-name mono", textContent: "↩ returns" }), el("span", { class: "var-value mono", textContent: step.value })) : null,
    step.event === "exception" ? el("div", { class: "var error" }, el("span", { class: "var-name mono", textContent: "✕ raises" }), el("span", { class: "var-value mono", textContent: step.value })) : null,
    names.length ? names.map((name) => valueRow(name, step.vars[name], before, state.watches.includes(name))) : el("p", { class: "muted small", textContent: "No values here yet." }),
    watched.map((name) => el("div", { class: "var faded" }, el("button", { class: "var-pin on", title: "Stop watching", onclick: () => setWatches(state.watches.filter((w) => w !== name)) }, icon("eye", 11)), el("span", { class: "var-name mono", textContent: name }), el("span", { class: "var-value muted", textContent: "not in this call" }))));
}

function stackPane() {
  return el("div", { class: "pane" },
    el("div", { class: "pane-head" }, "Call stack"),
    callStack().map(({ step, index }, i) => el("button", { class: "frame" + (i === 0 ? " on" : ""), onclick: () => { stop(); goTo(index); } },
      el("span", { class: "mono", textContent: step.fn + "()" }), el("span", { class: "muted small mono", textContent: step.path.split("/").pop() + ":" + step.line }))));
}

function checksPane(step) {
  const recording = state.recording;
  const mine = recording.checks.filter((check) => !step.t || check.t === step.t);
  return el("div", { class: "pane" },
    el("div", { class: "pane-head" }, "Checks", el("span", { class: "muted small", textContent: step.t ? testOf(step) : "" })),
    mine.length ? mine.map((check) => el("button", { class: "check-row" + (check.ok ? "" : " bad") + (check.step - 1 === state.step ? " on" : ""), title: check.message || "Passed", onclick: () => { stop(); goTo(Math.max(0, check.step - 1)); } },
      statusIcon(check.ok ? "passed" : "failed", 12), el("span", { class: "mono", textContent: `${check.method}(${check.values.join(", ")})` }), el("span", { class: "muted small mono", textContent: "line " + check.line }))) : el("p", { class: "muted small", textContent: "No checks recorded in this test." }),
    el("div", { class: "pane-head sub" }, "Tests in this recording"),
    recording.tests.map((test) => el("button", { class: "check-row" + (step.t === test.id ? " on" : ""), onclick: () => { stop(); goTo(test.start); } }, statusIcon(test.ok === false ? "failed" : test.ok ? "passed" : "idle", 12), el("span", { textContent: human(test.name) }))));
}

function emptyHelp() {
  return el("div", { class: "debug-empty" },
    el("p", {}, "Record a test to watch the changed code run, one line at a time: the values at each step, the calls, and every check the test makes."),
    el("p", { class: "muted small" }, "Then step forward and back, set breakpoints by clicking left of a line number, and watch the values you care about."),
    el("div", { class: "callout-actions" }, groups().map((group) => el("button", { class: "button", disabled: Boolean(state.recordingBusy), onclick: () => record({ index: group.index, label: group.name }) }, icon("bug", 12), "Record " + group.name))));
}

export function debugView() {
  const step = currentStep();
  return el("div", { class: "debug" },
    recordBar(),
    step ? [controls(), timeline(), stepLine(step), el("div", { class: "panes" }, variables(step), stackPane(), checksPane(step))]
      : state.recording ? el("p", { class: "empty", textContent: state.recording.note || "The recording has no steps in the changed files." }) : emptyHelp());
}

// ---- Keys, as in a code editor's debugger ----

const KEYS = { F10: "over", F11: "into", ArrowRight: "into", ArrowLeft: "back", F5: "next", Home: "start", End: "end" };
const SHIFT_KEYS = { F11: "out", F5: "previous" };

document.addEventListener("keydown", (event) => {
  if (state.centerTab !== "debug" || !steps().length || event.target.closest("input, textarea, select")) return;
  if (event.key === " ") { event.preventDefault(); togglePlay(); return; }
  const name = (event.shiftKey ? SHIFT_KEYS : KEYS)[event.key];
  if (!name) return;
  event.preventDefault();
  move(name);
});
