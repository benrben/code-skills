// The checks tab: tests as a checklist, failures first, passing groups folded.

import { $, el, fill, icon, state, groups, groupOutcome, plural, failures, totals, human, statusIcon, nodeById, caseMatches, onRender, render, openComments } from "./core.js";
import { runTest, runAll, focusFailure, reproduceGroup, openFile } from "./app.js";
import { composer } from "./code.js";
import { record } from "./debug.js";
import { factsFor, caseChecks, caseLines, partCoverage, hasCoverage } from "./explain.js";

const TEST_FILE = /(^|\/)(tests?|__tests__|spec)\/|(_test|\.test|\.spec)\.|(^|\/)test_/;

function caseLine(key, item, name, open, comments) {
  const ms = item.ms !== null && item.ms !== undefined ? item.ms + "ms" : "";
  const facts = factsFor(item);
  return el("button", { class: "case-line", onclick: () => { state.caseOpen[key] = !open; render(); } },
    statusIcon(item.outcome, 13),
    el("span", { class: "case-text" },
      el("span", { class: "case-name", title: item.id, textContent: name }),
      facts && facts.about ? el("span", { class: "case-about", textContent: facts.about }) : null),
    comments.length ? el("span", { class: "count-chip" }, icon("comment", 11), comments.length) : null,
    el("span", { class: "muted", textContent: ms }));
}

// One check of a test: its line, then what each recorded run of it compared.
function checkLine(check) {
  const run = check.runs[check.runs.length - 1];
  const status = run ? (run.ok ? "passed" : "failed") : "idle";
  return el("div", { class: "check-line " + status },
    statusIcon(status, 12),
    el("button", { class: "link mono", title: "Open " + check.path + " at line " + check.line, onclick: () => openFile(check.path, check.line) }, check.text),
    run ? el("span", { class: "check-values mono", textContent: run.ok ? "got " + run.values.join(", ") : run.message || run.values.join(" vs ") }) : null);
}

// Which changed lines a test ran, code files first, so "Show them" opens the code it is about.
function ranLines(lines) {
  const changed = Object.entries(lines.changed).sort(([a], [b]) => TEST_FILE.test(a) - TEST_FILE.test(b));
  if (!changed.length) return el("div", { class: "explain-lines" }, "Runs none of the changed lines");
  const parts = changed.map(([path, count], i) => [i ? ", " : "", `${count} changed ${count === 1 ? "line" : "lines"} in `, el("strong", { textContent: path.split("/").pop() })]);
  const show = () => { state.linesFor = lines.id; openFile(changed[0][0]); };
  return el("div", { class: "explain-lines" }, "Runs ", parts, el("button", { class: "link", onclick: show }, "Show them"));
}

function noChecksText(facts) {
  return facts ? "No assert lines found in this test." : "Its test file is not part of this change.";
}

// The recorders see the values of a check that is a call. A plain Python assert is none.
function debugHint(rows) {
  const calls = rows.some((row) => !/^assert(?![\w.(])/.test(row.text));
  return calls ? "Press Debug to see the values each check compared." : "A plain assert keeps no values. Press Debug to step through the test.";
}

// What one test checks and which changed lines it ran.
function caseExplain(item) {
  const { facts, recording, rows } = caseChecks(item);
  const lines = caseLines(item);
  return el("div", { class: "explain" },
    el("div", { class: "explain-head" }, "What it checks", facts ? el("span", { class: "muted small", textContent: facts.path + ":" + facts.line }) : null),
    rows.length ? rows.map(checkLine) : el("p", { class: "muted small", textContent: noChecksText(facts) }),
    !recording && rows.length ? el("p", { class: "muted small", textContent: debugHint(rows) }) : null,
    lines ? ranLines(lines) : null);
}

function commentNote(comment) {
  return el("div", { class: "comment" },
    el("div", { class: "comment-head" }, icon("comment", 12), el("strong", { textContent: "You" }), el("span", { class: "muted", textContent: comment.at.replace("T", " ") })),
    el("div", { class: "comment-text", textContent: comment.text }));
}

function caseDetail(group, item, key, comments) {
  const failure = failures().find((f) => f.key === key) || null;
  const target = "test:" + key;
  return el("div", { class: "case-detail" },
    item.message ? el("pre", { class: "callout-message", textContent: item.message }) : null,
    caseExplain(item),
    el("div", { class: "callout-actions" },
      failure ? el("button", { class: "button small", onclick: () => focusFailure(failure, { reproduce: true }) }, icon("play", 12), "Reproduce") : null,
      failure && failure.where.length ? el("button", { class: "button small", onclick: () => focusFailure(failure, { reproduce: false }) }, icon("code", 12), "Code") : null,
      el("button", { class: "button small", title: "Record this test and play it back step by step", disabled: Boolean(state.recordingBusy), onclick: () => record({ index: group.index, focus: item.id, label: human(item.name) }) }, icon("bug", 12), "Debug"),
      el("button", { class: "button small", onclick: () => runTest(group.index) }, icon("rerun", 12), "Rerun"),
      el("button", { class: "button small", onclick: () => { state.composer = target; render(); } }, icon("comment", 12), "Comment")),
    comments.map(commentNote),
    state.composer === target ? composer(target) : null);
}

function caseRow(group, item) {
  const key = group.name + "::" + item.id;
  const comments = openComments("test:" + key);
  const open = state.caseOpen[key] ?? item.outcome === "failed";
  const twin = group.cases.some((other) => other !== item && other.name === item.name);
  return el("div", { class: "case " + item.outcome + (state.highlightCase === key ? " flash" : ""), id: "case-" + CSS.escape(key) },
    caseLine(key, item, twin ? item.id : human(item.name), open, comments),
    open ? caseDetail(group, item, key, comments) : null);
}

function groupStatus(group) {
  return state.running[group.index] ? "running" : groupOutcome(group);
}

function groupLine(group, open, status) {
  const running = status === "running";
  return el("div", { class: "group-line" },
    el("button", { class: "group-toggle", onclick: () => { state.groupOpen[group.name] = !open; render(); } },
      icon(open ? "chevronDown" : "chevronRight", 13),
      running ? el("span", { class: "spinner" }) : statusIcon(status, 13),
      el("span", { class: "group-name", textContent: group.name }),
      el("span", { class: "muted", textContent: group.run ? `${group.passed + group.stale}/${group.total}` : "not run" })),
    group.old ? el("span", { class: "stale-text small", title: "The code changed after this run. Run it again.", textContent: "older code" }) : null,
    el("span", { class: "muted small", textContent: group.run ? group.run.seconds + "s" : "" }),
    el("button", { class: "icon-button", title: "Record every case and play them back", disabled: running || Boolean(state.recordingBusy), onclick: () => record({ index: group.index, label: group.name }) }, icon("bug", 13)),
    el("button", { class: "icon-button", title: group.run ? "Rerun" : "Run", disabled: running, onclick: () => runTest(group.index) }, icon(group.run ? "rerun" : "play", 13)));
}

// A test whose output names no cases shows its whole output, with its own buttons.
function wholeOutput(group, failed) {
  if (!group.run || group.cases.length) return null;
  const first = () => failures().find((x) => x.group === group.name);
  return [
    el("details", { open: failed }, el("summary", { textContent: "Output" }), el("pre", { class: "output", textContent: group.run.output })),
    failed ? el("div", { class: "callout-actions" },
      el("button", { class: "button small", onclick: () => reproduceGroup(group) }, icon("play", 12), "Reproduce"),
      el("button", { class: "button small", onclick: () => focusFailure(first(), { reproduce: false }) }, icon("code", 12), "Code")) : null,
  ];
}

function groupBody(group, filter, failed) {
  const shown = group.cases.filter((item) => !filter || filter.cases === null || filter.cases.some((c) => caseMatches(item, c)));
  const seenPassed = group.cases.filter((c) => ["passed", "stale"].includes(c.outcome)).length;
  const unseen = group.totals ? group.totals.passed - seenPassed : 0;
  return el("div", { class: "group-body" },
    group.run ? null : el("p", { class: "empty small", textContent: "Not run yet." }),
    shown.map((item) => caseRow(group, item)),
    unseen > 0 ? el("p", { class: "muted small more", textContent: `+ ${unseen} more passed. Run the tests in verbose mode to list each one.` }) : null,
    wholeOutput(group, failed));
}

function groupBlock(group, filter) {
  const failed = groupOutcome(group) === "failed";
  const open = state.groupOpen[group.name] ?? failed;
  const status = groupStatus(group);
  return el("div", { class: "group " + status },
    groupLine(group, open, status),
    open ? groupBody(group, filter, failed) : null);
}

function selectedPart() { return state.selectedNode ? nodeById(state.selectedNode) : null; }

function nodeFilter() {
  const node = state.selectedNode && nodeById(state.selectedNode);
  if (!node || !(node.tests || []).length) return null;
  const by = {};
  node.tests.forEach((entry) => {
    const [name, wanted] = entry.split("::");
    if (!wanted) by[name] = { cases: null };
    else if (!by[name] || by[name].cases) (by[name] = by[name] || { cases: [] }).cases.push(wanted);
  });
  return { node, by };
}

function missedLine([path, line], i) {
  const open = () => { state.linesFor = null; openFile(path, line); };
  return [i ? ", " : "", el("button", { class: "link mono", textContent: path.split("/").pop() + ":" + line, onclick: open })];
}

// Whether recorded tests ran a part's changed lines. No recording is not the same as a line not run.
function ranText({ missed, unknown }) {
  if (missed === null) return el("span", { class: "muted", textContent: "Record the tests to see which ones they run." });
  const lines = missed.length ? el("span", { class: "unrun-text" }, `${missed.length} not run by any recorded test: `, missed.slice(0, 8).map(missedLine), missed.length > 8 ? " …" : "") : null;
  if (unknown.length) return [lines, el("span", { class: "muted", textContent: ` No recording follows ${unknown.map((path) => path.split("/").pop()).join(", ")}.` })];
  return lines || el("span", { class: "pass-text", textContent: "Every one ran in a recorded test." });
}

// The selected part: what its tests check, and the changed lines no test ran.
function partBox(node) {
  const look = partCoverage(node);
  return el("div", { class: "part-box" },
    el("div", { class: "explain-head" }, "What checks ", el("strong", { textContent: node.label || node.id })),
    (node.tests || []).length ? null : el("p", { class: "warn small", textContent: "No test is linked to this part." }),
    look.changed ? el("p", { class: "small" }, plural(look.changed, "changed line") + ". ", ranText(look)) : null,
    !hasCoverage() ? el("button", { class: "button small", disabled: Boolean(state.recordingBusy), onclick: recordAll }, icon("bug", 12), "Record all tests") : null);
}

async function recordAll() {
  for (const group of groups()) await record({ index: group.index, label: group.name });
}

function history() {
  const open = state.historyOpen;
  return el("div", { class: "history" },
    el("button", { class: "group-toggle", onclick: () => { state.historyOpen = !open; render(); } }, icon(open ? "chevronDown" : "chevronRight", 13), el("span", { class: "group-name", textContent: "Run history" }), el("span", { class: "muted", textContent: String(state.runs.length) })),
    open ? el("div", { class: "group-body" }, state.runs.slice().reverse().slice(0, 40).map((run) => el("details", { class: "run" },
      el("summary", {}, statusIcon(run.outcome, 12), " ", run.test, el("span", { class: "muted", textContent: " · " + run.seconds + "s · " + run.at.replace("T", " ") })),
      el("pre", { class: "output", textContent: run.output })))) : null);
}

// The selected part: a chip that filters the checks, and what its tests cover.
function partSection(filter) {
  const node = filter ? filter.node : selectedPart();
  if (!node) return null;
  const chip = filter ? el("div", { class: "filter-chip" }, "Checks for ", el("strong", { textContent: node.label || node.id }), el("button", { class: "icon-button", title: "Show all checks", onclick: () => { state.selectedNode = null; render(); } }, icon("close", 12))) : null;
  return [chip, partBox(node)];
}

function scrollToCase() {
  if (!state.highlightCase) return;
  const node = document.getElementById("case-" + CSS.escape(state.highlightCase));
  if (node) node.scrollIntoView({ block: "center" });
  setTimeout(() => { state.highlightCase = null; }, 1600);
}

export function renderChecks() {
  const all = groups();
  const sum = totals();
  const done = sum.passed + sum.failed + sum.stale;
  const filter = nodeFilter();
  const anyRunning = Object.values(state.running).some(Boolean);
  const shown = all.filter((g) => !filter || filter.by[g.name])
    .sort((a, b) => (b.failed > 0) - (a.failed > 0) || (!a.run) - (!b.run));
  fill($("checks-body"),
    el("div", { class: "checks-head" },
      el("strong", { textContent: "CHECKS" }),
      el("span", { class: "muted", textContent: done ? `${sum.passed}/${done} passed` : "Not run yet" }),
      el("span", { class: "grow" }),
      el("button", { class: "button small primary", disabled: anyRunning, onclick: runAll }, anyRunning ? el("span", { class: "spinner light" }) : icon("play", 12), anyRunning ? "Running…" : "Run all")),
    partSection(filter),
    shown.map((group) => groupBlock(group, filter ? filter.by[group.name] : null)),
    el("hr"),
    history());
  scrollToCase();
}

onRender(renderChecks);
