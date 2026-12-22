// Shared state, small DOM helpers, icons and the review model every panel reads.

const params = new URLSearchParams(location.search);

export const state = {
  feature: params.get("feature") || "",
  token: document.querySelector('meta[name="proof-token"]').content,
  spec: null, proofs: [], runs: [], shots: [], verdict: null, git: {},
  review: { comments: [], viewed: {} },
  files: [], code: "",
  selectedNode: null,
  currentFile: null,
  focus: null,
  rightTab: "code",
  centerTab: null,
  scenario: null,
  scenarioResult: null,
  composer: null,
  running: {},
  groupOpen: {},
  caseOpen: {},
  trace: [], traceNext: 0, hits: {},
  recordings: [], recording: null, testFiles: [], inputValues: {}, linesFor: null, coverageHidden: false,
  diffMode: localStorage.getItem("prove-it-diff") || "inline",
};

const renderers = [];
export function onRender(fn) { renderers.push(fn); }
export function render() { renderers.forEach((fn) => fn()); }

export const $ = (id) => document.getElementById(id);

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.entries(props).forEach(([key, value]) => {
    if (value === undefined || value === null || value === false) return;
    if (key === "class") node.className = value;
    else if (key === "dataset") Object.assign(node.dataset, value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  });
  children.flat(Infinity).forEach((child) => {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  });
  return node;
}

// replaceChildren, but lists are flattened and empty parts left out.
export function fill(node, ...children) {
  node.replaceChildren(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
}

const SVG = "http://www.w3.org/2000/svg";
export function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG, tag);
  Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
  children.flat().forEach((child) => child && node.append(child));
  return node;
}

// Line icons in the Lucide style: 24-unit box, 2-unit round strokes.
const ICONS = {
  check: ["M20 6 9 17l-5-5"],
  x: ["M18 6 6 18", "M6 6l12 12"],
  dot: [{ circle: [12, 12, 8] }],
  chevronRight: ["m9 18 6-6-6-6"],
  chevronDown: ["m6 9 6 6 6-6"],
  chevronUp: ["m18 15-6-6-6 6"],
  screen: [{ rect: [2, 3, 20, 14, 2] }, "M8 21h8", "M12 17v4"],
  api: ["M8 3 4 7l4 4", "M4 7h16", "m16 21 4-4-4-4", "M20 17H4"],
  function: [{ rect: [3, 3, 18, 18, 2] }, "M14.5 7H13a2 2 0 0 0-2 2v8a2 2 0 0 1-2 2H8", "M8.5 12H14"],
  database: [{ ellipse: [12, 5, 9, 3] }, "M3 5v14a9 3 0 0 0 18 0V5", "M3 12a9 3 0 0 0 18 0"],
  service: [{ rect: [2, 2, 20, 8, 2] }, { rect: [2, 14, 20, 8, 2] }, "M6 6h.01", "M6 18h.01"],
  queue: ["m12 2 10 5-10 5L2 7z", "m2 17 10 5 10-5", "m2 12 10 5 10-5"],
  file: ["M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z", "M14 2v6h6"],
  external: [{ circle: [12, 12, 10] }, "M2 12h20", "M12 2a15 15 0 0 1 0 20 15 15 0 0 1 0-20"],
  play: ["m7 4 13 8-13 8z"],
  rerun: ["M21 12a9 9 0 1 1-2.6-6.4L21 8", "M21 3v5h-5"],
  open: ["M15 3h6v6", "M10 14 21 3", "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"],
  comment: ["M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"],
  pr: [{ circle: [18, 18, 3] }, { circle: [6, 6, 3] }, "M13 6h3a2 2 0 0 1 2 2v7", "M6 9v12"],
  branch: ["M6 3v12", { circle: [18, 6, 3] }, { circle: [6, 18, 3] }, "M18 9a9 9 0 0 1-9 9"],
  sun: [{ circle: [12, 12, 4] }, "M12 2v2", "M12 20v2", "m4.9 4.9 1.4 1.4", "m17.7 17.7 1.4 1.4", "M2 12h2", "M20 12h2", "m4.9 19.1 1.4-1.4", "m17.7 6.3 1.4-1.4"],
  moon: ["M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"],
  sidebar: [{ rect: [3, 3, 18, 18, 2] }, "M9 3v18"],
  expand: ["M15 3h6v6", "M9 21H3v-6", "m21 3-7 7", "m3 21 7-7"],
  eye: ["M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z", { circle: [12, 12, 3] }],
  folder: ["M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9L9.6 3.9A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z"],
  flask: ["M9 3h6", "M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3"],
  split: [{ rect: [3, 3, 18, 18, 2] }, "M12 3v18"],
  inline: [{ rect: [3, 3, 18, 18, 2] }, "M3 12h18"],
  terminal: ["m4 17 6-6-6-6", "M12 19h8"],
  trace: ["M22 12h-4l-3 9L9 3l-3 9H2"],
  image: [{ rect: [3, 3, 18, 18, 2] }, { circle: [9, 9, 2] }, "m21 15-5-5L5 21"],
  send: ["m22 2-7 20-4-9-9-4z", "M22 2 11 13"],
  code: ["m16 18 6-6-6-6", "m8 6-6 6 6 6"],
  close: ["M18 6 6 18", "M6 6l12 12"],
  bug: ["m8 2 1.88 1.88", "M14.12 3.88 16 2", "M9 7.13v-1a3 3 0 1 1 6 0v1", "M12 20c-3.3 0-6-2.7-6-6v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3c0 3.3-2.7 6-6 6", "M12 20v-9", "M6.53 9C4.6 8.8 3 7.1 3 5", "M6 13H2", "M3 21c0-2.1 1.7-3.9 3.8-4", "M20.97 5c0 2.1-1.6 3.8-3.5 4", "M22 13h-4", "M17.2 17c2.1.1 3.8 1.9 3.8 4"],
  pause: ["M6 4h4v16H6z", "M14 4h4v16h-4z"],
  skipBack: ["M19 20 9 12l10-8z", "M5 19V5"],
  previousStop: ["m11 17-5-5 5-5", "m18 17-5-5 5-5"],
  nextStop: ["m6 17 5-5-5-5", "m13 17 5-5-5-5"],
  stepBack: ["m15 18-6-6 6-6"],
  stepBackOver: ["M20 14a8 8 0 0 0-15-4", "M4 4v6h6", "M12 20h.01"],
  stepInto: ["M12 4v10", "m8 10 4 4 4-4", "M5 20h14"],
  stepOver: ["M4 14a8 8 0 0 1 15-4", "M20 4v6h-6", "M12 20h.01"],
  stepOut: ["M12 20V8", "m7 13 5-5 5 5", "M5 4h14"],
  dotOn: [{ circle: [12, 12, 5] }],
};

export function icon(name, size = 16, extra = "") {
  const parts = (ICONS[name] || ICONS.dot).map((part) => {
    if (typeof part === "string") return svg("path", { d: part });
    const [kind, values] = Object.entries(part)[0];
    const keys = { circle: ["cx", "cy", "r"], ellipse: ["cx", "cy", "rx", "ry"], rect: ["x", "y", "width", "height", "rx"] }[kind];
    return svg(kind, Object.fromEntries(keys.map((key, i) => [key, values[i]])));
  });
  return svg("svg", { class: "icon " + extra, width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, parts);
}

export async function api(path, body) {
  const url = path + (path.includes("?") ? "&" : "?") + "feature=" + encodeURIComponent(state.feature);
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Proof-Token": state.token },
    body: JSON.stringify(body),
  };
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

export function parsedJson(text) {
  try { return { ok: true, value: JSON.parse(text) }; } catch (error) { return { ok: false, error }; }
}

// The [values] of one case stay as they are: "[-1]" must not become "[ 1]".
export function human(name) {
  const [, first, values] = String(name).match(/^([^[]*)(.*)$/s);
  const words = first.replace(/^test_?/i, "").replace(/[_-]+/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").trim();
  return words ? words[0].toUpperCase() + words.slice(1) + values : String(name);
}

export function short(text, size) { return text.length > size ? text.slice(0, size - 1) + "…" : text; }

// ---- The review model: tests, cases, failures and the status of each box ----
// "stale" is a pass from before the last change of the code: it proves nothing now.

export function latestRun(name) {
  for (let i = state.runs.length - 1; i >= 0; i -= 1) if (state.runs[i].test === name) return state.runs[i];
  return null;
}

export function testName(test) { return test.name || test.command.join(" "); }

// Passed and failed counts for one run: from the cases it named, or 1 for the whole command.
function runCounts(run) {
  const ok = Boolean(run) && run.outcome === "passed";
  const totals = run && run.totals && (run.totals.passed + run.totals.failed) ? run.totals : null;
  if (totals) return { totals, passed: totals.passed, failed: Math.max(totals.failed, ok ? 0 : 1) };
  return { totals: null, passed: ok ? 1 : 0, failed: ok || !run ? 0 : 1 };
}

function aged(outcome, old) { return old && outcome === "passed" ? "stale" : outcome; }

export function groups() {
  return (state.spec ? state.spec.tests : []).map((test, index) => {
    const name = testName(test);
    const run = latestRun(name);
    const old = Boolean(run) && run.code !== state.code;
    const { totals, passed, failed } = runCounts(run);
    const cases = (run && run.cases ? run.cases : []).map((item) => ({ ...item, outcome: aged(item.outcome, old) }));
    return { index, name, run, old, cases, totals, outcome: run ? aged(run.outcome, old) : "idle", passed: old ? 0 : passed, stale: old ? passed : 0, failed, total: passed + failed };
  });
}

// The outcome of a whole test: a timeout is a failure too.
export function groupOutcome(group) {
  if (!group || !group.run) return "idle";
  return ["passed", "stale"].includes(group.outcome) ? group.outcome : "failed";
}

export function failures() {
  const found = [];
  groups().forEach((group) => {
    const failing = group.cases.filter((item) => item.outcome === "failed");
    failing.forEach((item) => found.push({ key: group.name + "::" + item.id, group: group.name, groupIndex: group.index, case: item, name: human(item.name), message: item.message, where: item.where || [] }));
    if (!failing.length && groupOutcome(group) === "failed") {
      const lines = (group.run.output || "").trim().split("\n");
      const where = Object.entries(group.run.failing || {}).flatMap(([path, nums]) => nums.map((n) => [path, n]));
      found.push({ key: group.name + "::*", group: group.name, groupIndex: group.index, case: null, name: group.name, message: group.outcome === "timeout" ? "No result before the time limit" : lines[lines.length - 1] || "Failed", where });
    }
  });
  return found;
}

export function totals() {
  const all = groups();
  const sum = (key) => all.reduce((total, group) => total + group[key], 0);
  return { passed: sum("passed"), stale: sum("stale"), failed: sum("failed"), notRun: all.filter((g) => !g.run).length };
}

export function plural(count, word) { return count + " " + word + (count === 1 ? "" : "s"); }

// Why passing checks are not enough yet: old results and tests that never ran.
export function gaps() {
  const { stale, notRun } = totals();
  return [
    stale ? plural(stale, "check") + (stale === 1 ? " is" : " are") + " older than the code" : "",
    notRun ? plural(notRun, "test") + " not run" : "",
  ].filter(Boolean);
}

export function nodes() { return state.spec && state.spec.diagram ? state.spec.diagram.nodes : []; }
export function nodeById(id) { return nodes().find((node) => node.id === id) || null; }

const KIND_BY_LAYER = { ui: "screen", screen: "screen", page: "screen", web: "screen", api: "api", route: "api", db: "database", database: "database", data: "database", storage: "database", queue: "queue", service: "service", external: "external" };
export function kindOf(node) { return node.kind || KIND_BY_LAYER[(node.layer || "").toLowerCase()] || "function"; }

// The name of a test without the [values] of one of its cases.
export function bareName(name) { return String(name).replace(/\[.*\]$/s, ""); }

export function caseMatches(item, wanted) {
  const names = [item.name, item.id, bareName(item.name), bareName(item.id)];
  return item.suite === wanted || names.includes(wanted) || names.some((name) => name.endsWith("." + wanted));
}

export function groupNamed(name) { return groups().find((g) => g.name === name) || null; }

function casesNamed(group, wanted) { return group.cases.filter((item) => caseMatches(item, wanted)); }

// One outcome for the cases a link names: a test class can name many.
function casesOutcome(cases) {
  const seen = cases.map((item) => item.outcome);
  return ["failed", "passed", "stale"].find((outcome) => seen.includes(outcome)) || seen[0] || "idle";
}

export function linkedOutcomes(node) {
  return (node.tests || []).map((entry) => {
    const [name, wanted] = entry.split("::");
    const group = groupNamed(name);
    if (!group || !group.run) return { entry, outcome: "idle", count: 0 };
    if (!wanted) return { entry, outcome: groupOutcome(group), count: group.total };
    const found = casesNamed(group, wanted);
    return { entry, outcome: casesOutcome(found), count: found.length };
  });
}

export function nodeFailures(node) {
  const files = new Set(node.files || []);
  const names = (node.tests || []).map((entry) => entry.split("::"));
  return failures().filter((failure) => names.some(([name, wanted]) => failure.group === name && (!wanted || (failure.case && caseMatches(failure.case, wanted))))
    || failure.where.some(([path]) => files.has(path)));
}

export function nodeStatus(node) {
  const linked = linkedOutcomes(node);
  const failing = nodeFailures(node);
  const hit = state.hits[node.id];
  const changed = state.files.filter((file) => (node.files || []).includes(file.path));
  const failed = failing.length || hit === "bad" || linked.some((item) => item.outcome === "failed");
  const tests = linked.reduce((sum, item) => sum + item.count, 0);
  return { status: failed ? "failed" : quietStatus(linked, hit), failing, changed, tests, hit };
}

// The status of a part with no failure. An old pass wins over a step in the trace.
function quietStatus(linked, hit) {
  const only = (...outcomes) => linked.length > 0 && linked.every((item) => outcomes.includes(item.outcome));
  if (only("passed")) return "passed";
  if (only("passed", "stale")) return "stale";
  return hit === "ok" ? "passed" : "idle";
}

export function fileByPath(path) { return state.files.find((file) => file.path === path) || null; }

// Test files: in a tests/ or spec/ folder, or named *_test.*, *.test.*, *.spec.* or test_*.
const TEST_PATH = new RegExp("(^|/)(tests?|__tests__|spec)/|(_test|\\.test|\\.spec)\\.|(^|/)test_");

export function changedPlace(where) {
  const places = (where || []).filter(([path]) => fileByPath(path));
  const notTests = places.filter(([path]) => !TEST_PATH.test(path));
  return (notTests.length ? notTests : places).slice(-1)[0] || null;
}

export function openComments(target) {
  return state.review.comments.filter((item) => !item.resolved && (target === undefined || item.target === target));
}

export function reviewedCount() {
  return state.files.filter((file) => state.review.viewed[file.path] === file.digest).length;
}

export function scenarios() {
  const spec = state.spec || {};
  if (spec.scenarios && spec.scenarios.length) return spec.scenarios.map((item, index) => ({ ...item, index, source: "scenario" }));
  if (spec.mode === "script") return (spec.commands || []).map((item, index) => ({ name: item.name || item.command.join(" "), command: item.command, index, source: "command" }));
  if (spec.mode === "api") return (spec.requests || []).map((item, index) => ({ name: item.name || item.method + " " + item.path, request: item, index, source: "request" }));
  return [];
}

export function scenarioOutcome(scenario) {
  const check = scenario.check || {};
  const group = groupNamed(check.test);
  const whole = groupOutcome(group);
  if (!check.case || whole === "idle") return whole;
  if (group.cases.length) return casesOutcome(casesNamed(group, check.case));
  return whole === "failed" ? "idle" : whole;
}

// How an answer or a finished command ended: its number, and "good", "refused" or "broken".
function ending(result) {
  if (result.kind === "command") {
    const { exit, outcome } = result.run;
    if (outcome === "passed") return { number: 0, end: "good" };
    return { number: exit, end: typeof exit === "number" ? "refused" : "broken" };
  }
  const status = result.answer.status;
  if (!status || status >= 500) return { number: status, end: "broken" };
  return { number: status, end: status < 400 ? "good" : "refused" };
}

// What trying a scenario showed. linked is the outcome of the test that checks it.
// Only the scenario's own status can turn a refusal into a pass.
export function resultOutcome(scenario, result, linked) {
  const { number, end } = ending(result);
  if (scenario.status !== undefined) return number === scenario.status && linked !== "failed" ? "passed" : "failed";
  if (end === "good") return result.kind === "command" ? "passed" : linked;
  return end === "refused" && scenario.expected && linked !== "failed" ? "idle" : "failed";
}

// A saved call or an OpenAPI operation, as the request editor holds it.
export function draftOf(request) {
  return { method: request.method, path: request.path, body: request.body === undefined ? "" : JSON.stringify(request.body, null, 2) };
}

export function nodeOfFailure(failure) {
  return nodes().find((n) => nodeFailures(n).some((f) => f.key === failure.key)) || null;
}

export function scenarioFor(failure) {
  const all = scenarios();
  const byCheck = all.find((s) => s.check && s.check.test === failure.group && (!s.check.case || (failure.case && caseMatches(failure.case, s.check.case))));
  if (byCheck) return byCheck;
  const node = nodeOfFailure(failure);
  return node ? all.find((s) => s.node === node.id) || null : null;
}

export function statusIcon(status, size = 14) {
  const name = { passed: "check", failed: "x", timeout: "x", stale: "rerun" }[status] || "dot";
  return el("span", { class: "status " + (status || "idle") }, icon(name, size));
}

export function toast(text, kind = "") {
  const node = el("div", { class: "toast " + kind, textContent: text });
  document.body.append(node);
  setTimeout(() => node.remove(), 3200);
}
