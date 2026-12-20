// The code panel: an editor-like view of the change, with failures and comments
// under the lines they belong to.

import { $, el, icon, state, fileByPath, failures, nodes, nodeFailures, short, onRender, render } from "./core.js";
import { highlight, language } from "./highlight.js";
import { openFile, focusFailure, saveComment, resolveComment, setViewed, showCase } from "./app.js";
import { currentStep, hasBreakpoint, toggleBreakpoint, record } from "./debug.js";
import { hasCoverage, followed, linesRun, canRun } from "./explain.js";

const CONTEXT = 3;
const openGaps = {};
const openImports = {};
const folds = {};
const cursor = {};
const IMPORT = /^\s*(import\s|from\s+\S+\s+import\s|const\s+\w+\s*=\s*require\(|#include\s|using\s|package\s|@import\s)/;

function indent(text) { return text.match(/^\s*/)[0].replace(/\t/g, "    ").length; }
function lineKey(path, row) { return row[0] === "-" ? `line:${path}:-${row[1]}` : `line:${path}:${row[2]}`; }

function changeStarts(rows) {
  return rows.map((row, i) => (row[0] !== " " && (i === 0 || rows[i - 1][0] === " ") ? i : -1)).filter((i) => i >= 0);
}

function foldable(rows, i) {
  const text = rows[i][3];
  if (!text.trim() || rows[i][0] === "-") return false;
  for (let j = i + 1; j < rows.length; j += 1) {
    if (rows[j][0] === "-" || !rows[j][3].trim()) continue;
    return indent(rows[j][3]) > indent(text);
  }
  return false;
}

function foldEnd(rows, i) {
  const base = indent(rows[i][3]);
  let end = i;
  for (let j = i + 1; j < rows.length; j += 1) {
    if (rows[j][3].trim() && rows[j][0] !== "-" && indent(rows[j][3]) <= base) break;
    end = j;
  }
  return end;
}

const COMMENT = /^\s*(#|\/\/|"""|'''|\*|\/\*)/;

// The first run of imports, if it starts near the top: [first row, last row].
function importBlock(rows) {
  const start = rows.findIndex((row) => IMPORT.test(row[3]));
  if (start < 0 || start > 12) return null;
  let end = start;
  for (let i = start + 1; i < rows.length; i += 1) {
    const text = rows[i][3];
    if (IMPORT.test(text)) end = i;
    else if (text.trim() && !COMMENT.test(text)) break;
  }
  return end - start >= 2 ? [start, end] : null;
}

function runEnd(rows, start) {
  let end = start;
  while (end + 1 < rows.length && rows[end + 1][0] === " ") end += 1;
  return end;
}

// Long unchanged stretches fold to a "Show N unchanged lines" row, keeping CONTEXT lines around changes.
function hideGaps(rows, hidden, opened) {
  let start = 0;
  while (start < rows.length) {
    if (rows[start][0] !== " ") { start += 1; continue; }
    const end = runEnd(rows, start);
    const keepBefore = start === 0 ? 0 : CONTEXT;
    const keepAfter = end === rows.length - 1 ? 0 : CONTEXT;
    if (end - start + 1 > keepBefore + keepAfter + 2 && !opened.has(start)) hideRange(hidden, start + keepBefore, end - keepAfter, { gap: start });
    start = end + 1;
  }
}

function hideRange(hidden, from, to, mark) {
  for (let i = from; i <= to; i += 1) hidden[i] = hidden[i] || mark;
}

// Which rows show, and where gaps and folded imports go.
function layout(file) {
  const rows = file.rows;
  const path = file.path;
  const hidden = new Array(rows.length).fill(null);
  if (file.status === "modified") hideGaps(rows, hidden, openGaps[path] || new Set());
  const block = importBlock(rows);
  if (block && !openImports[path]) hideRange(hidden, block[0], block[1], { imports: block });
  (folds[path] || new Set()).forEach((i) => hideRange(hidden, i + 1, foldEnd(rows, i), { fold: i }));
  return hidden;
}

function reveal(file, index) {
  const hidden = layout(file)[index];
  if (!hidden) return;
  if (hidden.gap !== undefined) (openGaps[file.path] = openGaps[file.path] || new Set()).add(hidden.gap);
  if (hidden.imports) openImports[file.path] = true;
  if (hidden.fold !== undefined) folds[file.path].delete(hidden.fold);
  reveal(file, index);
}

// The dot left of a line number: a breakpoint where playback stops.
function breakpoint(file, row) {
  if (row[0] === "-" || !/\.(py|[cm]?js)$/.test(file.path)) return el("span", { class: "bp-space" });
  const on = hasBreakpoint(file.path, row[2]);
  return el("button", { class: "bp" + (on ? " on" : ""), title: on ? "Remove the breakpoint" : "Add a breakpoint: playback stops here", onclick: () => toggleBreakpoint(file.path, row[2]) });
}

function gutter(file, row, index) {
  const key = lineKey(file.path, row);
  const canFold = foldable(file.rows, index);
  const folded = (folds[file.path] || new Set()).has(index);
  return el("td", { class: "gutter" },
    breakpoint(file, row),
    canFold ? el("button", { class: "fold" + (folded ? " folded" : ""), title: folded ? "Unfold" : "Fold", onclick: () => toggleFold(file.path, index) }, icon(folded ? "chevronRight" : "chevronDown", 12)) : el("span", { class: "fold-space" }),
    el("button", { class: "line-no", title: "Comment on this line", onclick: () => { state.composer = key; render(); } }, row[0] === "-" ? String(row[1]) : String(row[2])));
}

function toggleFold(path, index) {
  folds[path] = folds[path] || new Set();
  if (folds[path].has(index)) folds[path].delete(index); else folds[path].add(index);
  render();
}

// Values beside the line playback is on: those the line names, and what a call returns.
function inlineValues(row, step) {
  const words = new Set(row[3].match(/[A-Za-z_$][\w$]*/g) || []);
  const shown = Object.entries(step.vars).filter(([name]) => words.has(name)).map(([name, value]) => name + " = " + value);
  if (step.event === "return") shown.push("returns " + step.value);
  if (step.event === "exception") shown.push("raises " + step.value);
  return shown.length ? el("span", { class: "inline-values mono", title: shown.join("\n"), textContent: shown.join("  ·  ") }) : null;
}

function isCurrent(file, row, step) {
  return Boolean(step) && step.path === file.path && row[0] !== "-" && row[2] === step.line;
}

function codeCell(file, row, lang, index) {
  const folded = (folds[file.path] || new Set()).has(index);
  const count = folded ? foldEnd(file.rows, index) - index : 0;
  const step = currentStep();
  return el("td", { class: "code" }, el("span", { class: "marker", textContent: row[0] === " " ? "" : row[0] }), highlight(row[3], lang),
    folded ? el("button", { class: "fold-chip", onclick: () => toggleFold(file.path, index) }, "⋯ " + count + " lines") : null,
    isCurrent(file, row, step) ? inlineValues(row, step) : null);
}

// "ran": a recorded test ran the line; "unrun": a changed line no recorded test ran.
function coverageClass(file, row, index, ran) {
  if (!ran || row[0] === "-") return "";
  if (ran[file.path] && ran[file.path].has(row[2])) return "ran";
  return state.linesFor === null && row[0] === "+" && canRun(file.rows, index) ? "unrun" : "";
}

function coverageSets(file) {
  if (!hasCoverage() || state.coverageHidden || !followed(file.path)) return null;
  return linesRun(state.linesFor ?? null);
}

function failureCallout(failure, file) {
  return el("div", { class: "callout failure" },
    el("div", { class: "callout-title" }, el("span", { class: "status failed" }, icon("x", 14)), el("strong", { textContent: failure.name }), el("span", { class: "muted", textContent: failure.group })),
    failure.message ? el("pre", { class: "callout-message", textContent: failure.message }) : null,
    el("div", { class: "callout-actions" },
      el("button", { class: "button small", onclick: () => focusFailure(failure, { reproduce: true }) }, icon("play", 12), "Reproduce"),
      el("button", { class: "button small", onclick: () => showCase(failure) }, icon("flask", 12), "View test"),
      el("button", { class: "button small", title: "Record this test and play it back step by step", disabled: Boolean(state.recordingBusy), onclick: () => record({ index: failure.groupIndex, focus: failure.case ? failure.case.id : "", label: failure.name }) }, icon("bug", 12), "Debug"),
      el("button", { class: "button small", onclick: () => { state.composer = "test:" + failure.key; state.composerLine = file.path; render(); } }, icon("comment", 12), "Comment")));
}

function thread(comments) {
  return el("div", { class: "callout thread" }, comments.map((item) => el("div", { class: "comment" },
    el("div", { class: "comment-head" }, icon("comment", 12), el("strong", { textContent: "You" }), el("span", { class: "muted", textContent: item.at.replace("T", " ") }), el("button", { class: "link", textContent: "Resolve", onclick: () => resolveComment(item.id, true) })),
    el("div", { class: "comment-text", textContent: item.text }))));
}

const drafts = {};

export function composer(target, placeholder = "Leave a comment", focus = true) {
  const box = el("textarea", { placeholder, rows: 3, value: drafts[target] || "", oninput: (event) => { drafts[target] = event.target.value; } });
  const send = () => saveComment(target, box.value).then((ok) => { if (ok) delete drafts[target]; });
  box.addEventListener("keydown", (event) => { if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) send(); if (event.key === "Escape") { state.composer = null; render(); } });
  if (focus) setTimeout(() => { if (!document.activeElement || document.activeElement === document.body) box.focus(); }, 0);
  return el("div", { class: "callout composer" }, box, el("div", { class: "callout-actions" },
    el("span", { class: "muted", textContent: "⌘↵ to send" }),
    el("button", { class: "button small", onclick: () => { state.composer = null; render(); } }, "Cancel"),
    el("button", { class: "button small primary", onclick: send }, "Comment")));
}

function extras(file, row, all) {
  const key = lineKey(file.path, row);
  const out = [];
  if (row[0] !== "-") all.filter((f) => f.where.some(([p, n]) => p === file.path && n === row[2])).forEach((f) => {
    out.push(failureCallout(f, file));
    if (state.composer === "test:" + f.key && state.composerLine === file.path) out.push(composer("test:" + f.key));
  });
  const comments = state.review.comments.filter((c) => !c.resolved && c.target === key);
  if (comments.length) out.push(thread(comments));
  if (state.composer === key) out.push(composer(key));
  return out;
}

function hotLines(file, all) {
  return new Set(all.flatMap((f) => f.where.filter(([p]) => p === file.path).map(([, n]) => n)));
}

function openGap(path, gap) {
  (openGaps[path] = openGaps[path] || new Set()).add(gap);
  render();
}

function gapRow(mark, text, onclick, wide = false) {
  const button = el("button", { class: "gap", onclick }, mark, text);
  return el("tr", { class: "gap-row" }, wide ? el("td", { colspan: 4 }, button) : [el("td", { colspan: 2 }), el("td", {}, button)]);
}

// The row that stands for hidden lines: only on the first line of a gap or of the imports.
function markerRow(file, hidden, i) {
  const skip = hidden[i];
  if (skip.gap !== undefined && (i === 0 || !hidden[i - 1] || hidden[i - 1].gap !== skip.gap)) {
    let count = 0;
    while (hidden[i + count] && hidden[i + count].gap === skip.gap) count += 1;
    return gapRow(icon("chevronDown", 12), " Show " + count + " unchanged lines", () => openGap(file.path, skip.gap));
  }
  if (skip.imports && skip.imports[0] === i) {
    const count = skip.imports[1] - skip.imports[0] + 1;
    return gapRow(icon("chevronRight", 12), " " + count + " imports", () => { openImports[file.path] = true; render(); });
  }
  return null;
}

function rowKind(file, row) {
  if (row[0] === "+") return file.status === "added" ? "new" : "add";
  return row[0] === "-" ? "del" : "";
}

function lineRow(file, row, i, lang, hot, ran) {
  const isHot = row[0] !== "-" && hot.has(row[2]);
  const oldNo = file.status === "added" ? el("td", { class: "old-no hidden-col" }) : el("td", { class: "old-no", textContent: row[0] === "+" ? "" : row[1] });
  const current = isCurrent(file, row, currentStep()) ? "current" : "";
  return el("tr", { class: ["line", rowKind(file, row), isHot ? "hot" : "", current, coverageClass(file, row, i, ran)].join(" "), dataset: { row: i, line: row[0] === "-" ? "" : row[2] } },
    oldNo, gutter(file, row, i), codeCell(file, row, lang, i));
}

function extraRows(file, row, all, colspan) {
  return extras(file, row, all).map((node) => el("tr", { class: "extra" }, el("td", { colspan }, node)));
}

function inlineRows(file, lang) {
  const hidden = layout(file);
  const all = failures();
  const hot = hotLines(file, all);
  const ran = coverageSets(file);
  return file.rows.flatMap((row, i) => (hidden[i] ? [markerRow(file, hidden, i)] : [lineRow(file, row, i, lang, hot, ran), ...extraRows(file, row, all, 3)]));
}

function pairs(rows) {
  const out = [];
  let i = 0;
  while (i < rows.length) {
    if (rows[i][0] === " ") { out.push([i, i]); i += 1; continue; }
    const dels = [], adds = [];
    while (i < rows.length && rows[i][0] === "-") { dels.push(i); i += 1; }
    while (i < rows.length && rows[i][0] === "+") { adds.push(i); i += 1; }
    for (let k = 0; k < Math.max(dels.length, adds.length); k += 1) out.push([dels[k] ?? null, adds[k] ?? null]);
  }
  return out;
}

function splitSide(file, index, which, lang, hot) {
  if (index === null) return [el("td", { class: "old-no empty-side" }), el("td", { class: "code empty-side" })];
  const row = file.rows[index];
  const left = which === "left";
  const kind = row[0] === " " ? "" : left ? "del" : "add";
  const cls = kind + (!left && hot.has(row[2]) ? " hot" : "");
  const target = lineKey(file.path, left && row[0] !== " " ? row : [" ", row[1], row[2]]);
  return [
    el("td", { class: "old-no " + cls }, el("button", { class: "line-no", onclick: () => { state.composer = target; render(); } }, String(left ? row[1] : row[2]))),
    el("td", { class: "code " + cls }, highlight(row[3], lang)),
  ];
}

function splitRows(file, lang) {
  const hidden = layout(file);
  const all = failures();
  const hot = hotLines(file, all);
  const out = [];
  let lastGap = null;
  pairs(file.rows).forEach(([left, right]) => {
    const anchor = right ?? left;
    const gap = hidden[anchor] && hidden[anchor].gap !== undefined ? hidden[anchor].gap : null;
    if (gap !== null && lastGap !== gap) out.push(gapRow(icon("chevronDown", 12), " Show unchanged lines", () => openGap(file.path, gap), true));
    lastGap = gap;
    if (gap !== null) return;
    out.push(el("tr", { class: "line split-line", dataset: { row: anchor, line: right !== null ? file.rows[right][2] : "" } }, splitSide(file, left, "left", lang, hot), splitSide(file, right, "right", lang, hot)));
    [left, right].filter((x, k) => x !== null && (k === 1 || file.rows[x][0] === "-")).forEach((index) => out.push(...extraRows(file, file.rows[index], all, 4)));
  });
  return out;
}

function toolbar(file) {
  const parts = file.path.split("/");
  const starts = changeStarts(file.rows);
  const at = cursor[file.path] ?? -1;
  const viewed = state.review.viewed[file.path] === file.digest;
  const select = el("select", { class: "file-select", title: "Changed files", onchange: (event) => openFile(event.target.value) },
    state.files.map((f) => el("option", { value: f.path, selected: f.path === file.path, textContent: f.path })));
  return el("div", { class: "code-bar" },
    el("div", { class: "crumbs" }, parts.map((part, i) => [i ? el("span", { class: "sep", textContent: "/" }) : null, el("span", { class: i === parts.length - 1 ? "crumb last" : "crumb", textContent: part })]),
      el("span", { class: "badge " + file.status, textContent: { added: "NEW", deleted: "DELETED" }[file.status] || "MODIFIED" }),
      el("span", { class: "diffstat" }, el("span", { class: "plus", textContent: "+" + file.added }), " ", el("span", { class: "minus", textContent: "−" + file.removed }))),
    el("div", { class: "code-tools" },
      select,
      file.status === "modified" ? el("span", { class: "nav" },
        el("button", { class: "icon-button", title: "Previous change", disabled: !starts.length, onclick: () => jump(file, -1) }, icon("chevronUp", 14)),
        el("span", { class: "muted", textContent: starts.length ? `${Math.max(at, 0) + 1}/${starts.length}` : "0/0" }),
        el("button", { class: "icon-button", title: "Next change", disabled: !starts.length, onclick: () => jump(file, 1) }, icon("chevronDown", 14))) : null,
      file.status === "modified" ? el("span", { class: "segmented" },
        el("button", { class: state.diffMode === "inline" ? "on" : "", title: "Inline diff", onclick: () => setMode("inline") }, icon("inline", 14)),
        el("button", { class: state.diffMode === "split" ? "on" : "", title: "Side-by-side diff", onclick: () => setMode("split") }, icon("split", 14))) : null,
      coverageTool(file),
      el("label", { class: "viewed-box" + (viewed ? " on" : "") }, el("input", { type: "checkbox", checked: viewed, onchange: (event) => setViewed(file, event.target.checked) }), "Viewed")));
}

// Show or hide the lines the recorded tests ran; or which test's lines are shown.
function coverageTool(file) {
  if (!hasCoverage() || !followed(file.path)) return null;
  if (state.linesFor) {
    return el("span", { class: "lines-chip", title: "Lines this test ran" }, icon("flask", 11), short(state.linesFor.split(".").pop(), 26), el("button", { class: "icon-button", title: "Show the lines every test ran", onclick: () => { state.linesFor = null; render(); } }, icon("close", 11)));
  }
  const on = !state.coverageHidden;
  return el("button", { class: "icon-button" + (on ? " on" : ""), title: on ? "Hide which lines the recorded tests ran" : "Show which lines the recorded tests ran", onclick: () => { state.coverageHidden = on; render(); } }, icon("flask", 14));
}

function setMode(mode) { state.diffMode = mode; localStorage.setItem("prove-it-diff", mode); render(); }

function jump(file, step) {
  const starts = changeStarts(file.rows);
  if (!starts.length) return;
  cursor[file.path] = ((cursor[file.path] ?? -1) + step + starts.length) % starts.length;
  state.focus = { path: file.path, row: starts[cursor[file.path]] };
  render();
}

// Failing checks that cover this file, when their output names no line in it.
function coverBanner(file) {
  const covering = nodes().filter((node) => (node.files || []).includes(file.path)).flatMap((node) => nodeFailures(node));
  const named = new Set(failures().filter((f) => f.where.some(([p]) => p === file.path)).map((f) => f.key));
  const shown = covering.filter((f, i) => !named.has(f.key) && covering.findIndex((g) => g.key === f.key) === i);
  if (!shown.length) return "";
  return el("div", { class: "cover-banner" },
    el("span", { class: "status failed" }, icon("x", 12)),
    el("span", {}, `${shown.length} failing ${shown.length === 1 ? "check covers" : "checks cover"} this file: `),
    shown.map((f, i) => [i ? ", " : "", el("button", { class: "link", textContent: f.name, title: f.message, onclick: () => showCase(f) })]));
}

// The row to scroll to, from a failure or a change jump, opened if it was hidden.
function focusRow(file) {
  const focus = state.focus;
  if (!focus || focus.path !== file.path) return -1;
  const target = focus.row ?? file.rows.findIndex((row) => row[0] !== "-" && row[2] === focus.line);
  if (target >= 0) reveal(file, target);
  return target;
}

// quiet: playback moves the line often, so only scroll when it leaves the view, and do not flash.
function scrollTo(body, target, quiet) {
  const row = body.querySelector(`tr[data-row="${target}"]`);
  if (!row) return;
  const box = body.getBoundingClientRect();
  const at = row.getBoundingClientRect();
  if (quiet && at.top >= box.top + 40 && at.bottom <= box.bottom - 40) return;
  row.scrollIntoView({ block: "center" });
  if (quiet) return;
  row.classList.add("flash");
  setTimeout(() => row.classList.remove("flash"), 1600);
}

export function renderCode() {
  const body = $("code-body");
  const file = fileByPath(state.currentFile);
  if (!file) {
    $("code-bar").replaceChildren();
    body.replaceChildren(el("p", { class: "empty", textContent: state.files.length ? "Pick a file on the left." : "No changed code since the base commit." }));
    return;
  }
  const target = focusRow(file);
  const quiet = Boolean(state.focus && state.focus.quiet);
  const scroll = body.scrollTop;
  $("code-bar").replaceChildren(toolbar(file));
  body.replaceChildren(coverBanner(file), codeTable(file));
  if (quiet || target < 0) body.scrollTop = scroll;
  if (target >= 0) scrollTo(body, target, quiet);
  if (state.focus && state.focus.path === file.path) state.focus = null;
}

function codeTable(file) {
  const lang = language(file.path);
  const split = state.diffMode === "split" && file.status === "modified";
  return el("table", { class: "code-table" + (split ? " split" : "") + (file.status === "added" ? " new-file" : "") }, el("tbody", {}, split ? splitRows(file, lang) : inlineRows(file, lang)));
}

// Callouts under a line are as wide as the panel. The panel is hidden behind other tabs
// and resized by dragging, so follow its size instead of measuring once per render.
new ResizeObserver(([entry]) => {
  if (entry.contentRect.width) $("code-body").style.setProperty("--pane", entry.contentRect.width + "px");
}).observe($("code-body"));

onRender(renderCode);
