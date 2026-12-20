// What each test checks and which changed lines the tests ran: read from the
// test files and from the recordings the debugger made.

import { state, fileByPath } from "./core.js";

// A recorded test id (Class.method in Python, the name in JavaScript) against a test case.
export function sameTest(id, item) {
  if (!id || !item) return false;
  return id === item.id || id === item.name || id.endsWith("." + item.name) || item.id.endsWith("." + id);
}

// The test as its file declares it: { about, checks: [{line, text}], path, line }.
export function factsFor(item) {
  for (const file of state.testFiles || []) {
    const found = file.tests.find((test) => test.id === item.id || (test.name === item.name && (!item.suite || !test.suite || test.suite === item.suite)));
    if (found) return { ...found, path: file.path };
  }
  return null;
}

// The newest recording that holds this test's checks.
function recordedChecks(item) {
  for (const recording of state.recordings) {
    const found = (recording.checks || []).filter((check) => sameTest(check.t, item));
    if (found.length) return { recording, checks: found };
  }
  return { recording: null, checks: [] };
}

// Each check of a test: the line from its file, with the values a recording saw.
export function caseChecks(item) {
  const facts = factsFor(item);
  const { recording, checks } = recordedChecks(item);
  const declared = facts ? facts.checks.map((check) => ({ ...check, path: facts.path })) : [];
  const seen = new Set();
  const rows = declared.map((check) => {
    const runs = checks.filter((c) => c.line === check.line && c.path === check.path);
    runs.forEach((c) => seen.add(c));
    return { ...check, runs };
  });
  checks.filter((c) => !seen.has(c)).forEach((c) => rows.push({ line: c.line, path: c.path, text: c.method + "(…)", runs: [c] }));
  return { facts, recording, rows };
}

// ---- Lines the recordings saw run ----

let cache = { key: null, all: null };

function merged() {
  const key = state.recordings.map((r) => r.name + r.at).join("|");
  if (cache.key === key) return cache.all;
  const all = {};
  state.recordings.forEach((recording) => Object.entries(recording.lines || {}).forEach(([test, paths]) => {
    all[test] = all[test] || {};
    Object.entries(paths).forEach(([path, lines]) => { all[test][path] = new Set([...(all[test][path] || []), ...lines]); });
  }));
  cache = { key, all };
  return all;
}

export function hasCoverage() { return state.recordings.length > 0; }

// The files the recordings followed: only for these can a line be "not run".
export function followed(path) { return state.recordings.some((recording) => (recording.files || []).includes(path)); }

// Lines that ran: in one test (by id), or anywhere when id is null.
export function linesRun(id = null) {
  const out = {};
  Object.entries(merged()).forEach(([test, paths]) => {
    if (id !== null && test !== id) return;
    Object.entries(paths).forEach(([path, lines]) => { out[path] = new Set([...(out[path] || []), ...lines]); });
  });
  return out;
}

export function recordedTestId(item) {
  return Object.keys(merged()).find((test) => sameTest(test, item)) || null;
}

// Lines that can run: not blank, not a comment, not a lone bracket or else, not a continuation.
const NOT_CODE = /^\s*($|#|\/\/|\/\*|\*|[)\]}]+[;,)]*\s*$|else\s*:?\s*\{?\s*$|try\s*:|finally\s*:|"""|''')/;
const CONTINUES = /[([{,\\+\-*/=&|]\s*$/;

export function canRun(rows, index) {
  if (NOT_CODE.test(rows[index][3])) return false;
  for (let i = index - 1; i >= 0; i -= 1) {
    if (rows[i][0] === "-" || !rows[i][3].trim()) continue;
    return !CONTINUES.test(rows[i][3]);
  }
  return true;
}

// Changed lines no recorded test ran, per file: [[path, line], ...].
export function missedLines(paths) {
  const ran = linesRun();
  const missed = [];
  paths.forEach((path) => {
    const file = fileByPath(path);
    if (!file || !followed(path)) return;
    file.rows.forEach((row, i) => {
      if (row[0] === "+" && canRun(file.rows, i) && !(ran[path] && ran[path].has(row[2]))) missed.push([path, row[2]]);
    });
  });
  return missed;
}

export function changedCount(paths) {
  return paths.reduce((sum, path) => {
    const file = fileByPath(path);
    return sum + (file ? file.rows.filter((row, i) => row[0] === "+" && canRun(file.rows, i)).length : 0);
  }, 0);
}

// One part of the diagram: its changed lines, those no test ran, and its tests.
export function partCoverage(node) {
  const paths = (node.files || []).filter((path) => fileByPath(path));
  return { paths, changed: changedCount(paths), missed: hasCoverage() ? missedLines(paths) : null };
}

// How many changed lines one test ran, per file.
export function caseLines(item) {
  const id = recordedTestId(item);
  if (!id) return null;
  const ran = linesRun(id);
  const changed = {};
  Object.entries(ran).forEach(([path, lines]) => {
    const file = fileByPath(path);
    if (!file) return;
    const count = file.rows.filter((row) => row[0] === "+" && lines.has(row[2])).length;
    if (count) changed[path] = count;
  });
  return { id, changed };
}

