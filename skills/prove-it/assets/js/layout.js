// The frame around the panels: header, review bar, right tabs, comments,
// resizable columns, maximize, collapse and the light/dark theme.

import { $, el, fill, icon, state, totals, gaps, plural, failures, reviewedCount, openComments, nodeById, human, onRender, render } from "./core.js";
import { decide, saveComment, resolveComment, focusFailure, openFile, selectNode, showCase } from "./app.js";
import { composer } from "./code.js";

const MODES = { ui: "UI", api: "API", full: "Full stack", script: "Script" };

function stat(kind, iconName, text, onclick) {
  return el(onclick ? "button" : "span", { class: "stat " + kind, onclick }, icon(iconName, 13), text);
}

function featureSelect(spec) {
  if (state.proofs.length < 2) return null;
  const pick = (event) => { location.search = "?feature=" + encodeURIComponent(event.target.value); };
  return el("select", { class: "feature-select", title: "Other proven features", onchange: pick },
    state.proofs.map((item) => el("option", { value: item.feature, selected: item.feature === spec.feature, textContent: item.feature + " · " + (item.verdict || "open").replace("_", " ") })));
}

function headTools(spec) {
  return el("div", { class: "head-tools" },
    el("span", { class: "branch" }, icon("branch", 13), el("span", { textContent: state.git.branch || "working copy" }), el("span", { class: "muted", textContent: "→ " + (state.git.base || "last commit") })),
    el("span", { class: "mode-chip", textContent: MODES[spec.mode] }),
    featureSelect(spec),
    el("button", { class: "icon-button", title: "Light or dark", onclick: toggleTheme }, icon(document.documentElement.dataset.theme === "dark" ? "sun" : "moon", 15)));
}

function headStats() {
  const sum = totals();
  const files = state.files.length;
  const added = state.files.reduce((n, f) => n + f.added, 0);
  const removed = state.files.reduce((n, f) => n + f.removed, 0);
  const checks = () => switchRight("checks");
  const ran = sum.passed + sum.failed + sum.stale;
  return el("div", { class: "stats" },
    ran ? stat(sum.passed ? "passed" : "idle", "check", plural(sum.passed, "check") + " passed", checks) : stat("idle", "dot", "Checks not run yet", checks),
    sum.stale ? stat("stale", "rerun", `${sum.stale} passed before the last change`, checks) : null,
    ran && sum.notRun ? stat("idle", "dot", plural(sum.notRun, "test") + " not run", checks) : null,
    sum.failed ? stat("failed", "x", `${sum.failed} failed`, () => focusFailure(failures()[0], { reproduce: true })) : null,
    stat("", "file", `${files} ${files === 1 ? "file" : "files"} changed`),
    el("span", { class: "stat diffstat" }, el("span", { class: "plus", textContent: "+" + added }), el("span", { class: "minus", textContent: "−" + removed })));
}

export function renderHeader() {
  const spec = state.spec;
  $("header").replaceChildren(
    el("div", { class: "title-row" },
      el("span", { class: "pr-icon" }, icon("pr", 18)),
      el("div", { class: "titles" },
        el("h1", { textContent: spec.title || human(spec.feature) }),
        el("p", { class: "summary", textContent: spec.summary || "" })),
      headTools(spec)),
    headStats());
}

// One line for all checks: "All checks pass" needs every test run on the code as it is.
function checksStat(fails) {
  if (fails.length) return stat("failed", "x", plural(fails.length, "unresolved failure"), () => focusFailure(fails[0], { reproduce: true }));
  const sum = totals();
  if (!sum.passed && !sum.stale) return stat("idle", "dot", "Checks not run");
  const missing = gaps();
  return missing.length ? stat("stale", "rerun", missing.join(", "), () => switchRight("checks")) : stat("passed", "check", "All checks pass");
}

export function renderFooter() {
  const fails = failures();
  const reviewed = reviewedCount();
  const comments = openComments().length;
  const verdict = state.verdict;
  $("footer").replaceChildren(
    el("div", { class: "footer-status" },
      checksStat(fails),
      el("span", { class: "stat" }, icon("eye", 13), `${reviewed}/${state.files.length} files reviewed`),
      el("button", { class: "stat", onclick: () => switchRight("comments") }, icon("comment", 13), `${comments} open ${comments === 1 ? "comment" : "comments"}`),
      verdict ? el("span", { class: "pill " + (verdict.status === "approved" ? "passed" : verdict.status === "changes_requested" ? "failed" : ""), textContent: { approved: "Approved", changes_requested: "Changes requested" }[verdict.status] || verdict.status }) : null),
    el("div", { class: "footer-actions" },
      el("button", { class: "button", onclick: () => reviewDialog("comment") }, icon("comment", 13), "Comment"),
      el("button", { class: "button danger", onclick: () => reviewDialog("changes_requested") }, "Request changes"),
      el("button", { class: "button approve", onclick: () => reviewDialog("approved") }, icon("check", 13), "Approve")));
}

function reviewDialog(kind) {
  const fails = failures();
  const titles = { comment: "Comment on this change", changes_requested: "Request changes", approved: "Approve this change" };
  const note = el("textarea", { rows: 4, placeholder: kind === "approved" ? "Optional note" : "What should change?" });
  const failing = fails.length ? [`${fails.length} ${fails.length === 1 ? "check is" : "checks are"} still failing`] : [];
  const reasons = kind === "approved" ? [...failing, ...gaps()] : [];
  const warn = reasons.map((reason) => el("p", { class: "warn" }, icon("x", 13), ` ${reason}.`));
  const close = () => overlay.remove();
  const submit = async () => {
    const text = note.value.trim();
    if (kind !== "approved" && !text) { note.focus(); return; }
    if (text) await saveComment("change", text);
    if (kind !== "comment") await decide(kind, text);
    close();
  };
  const overlay = el("div", { class: "overlay", onclick: (event) => { if (event.target === overlay) close(); } },
    el("div", { class: "dialog" },
      el("div", { class: "dialog-head" }, el("strong", { textContent: titles[kind] }), el("button", { class: "icon-button", title: "Close", onclick: close }, icon("close"))),
      ...warn, note,
      el("div", { class: "callout-actions" }, el("button", { class: "button", onclick: close }, "Cancel"),
        el("button", { class: "button " + (kind === "approved" ? "approve" : kind === "changes_requested" ? "danger" : "primary"), onclick: submit }, kind === "approved" ? (reasons.length ? "Approve anyway" : "Approve") : kind === "comment" ? "Comment" : "Request changes"))));
  document.body.append(overlay);
  note.focus();
}

function describeTarget(target) {
  const [kind, ...rest] = target.split(":");
  const value = rest.join(":");
  if (kind === "line") { const at = value.lastIndexOf(":"); return { text: value.slice(0, at) + " line " + value.slice(at + 1).replace("-", "old "), go: () => { const n = Number(value.slice(at + 1)); openFile(value.slice(0, at), n > 0 ? n : null); } }; }
  if (kind === "node") return { text: "Part: " + ((nodeById(value) || {}).label || value), go: () => selectNode(value) };
  if (kind === "test") { const failure = failures().find((f) => f.key === value); return { text: "Check: " + human(value.split("::").pop() === "*" ? value.split("::")[0] : value.split("::").pop().split(".").pop()), go: () => (failure ? showCase(failure) : switchRight("checks")) }; }
  if (kind === "shot") return { text: "Screenshot: " + value, go: () => { state.centerTab = "shots"; render(); } };
  return { text: "The whole change", go: null };
}

export function renderComments() {
  const all = state.review.comments;
  const open = all.filter((c) => !c.resolved);
  const done = all.filter((c) => c.resolved);
  const item = (c) => {
    const where = describeTarget(c.target);
    return el("div", { class: "comment card" + (c.resolved ? " resolved" : "") },
      el("div", { class: "comment-head" }, icon("comment", 12), where.go ? el("button", { class: "link", textContent: where.text, onclick: where.go }) : el("strong", { textContent: where.text }), el("span", { class: "grow" }), el("span", { class: "muted", textContent: c.at.replace("T", " ") })),
      el("div", { class: "comment-text", textContent: c.text }),
      el("div", { class: "callout-actions" }, el("button", { class: "link", textContent: c.resolved ? "Reopen" : "Resolve", onclick: () => resolveComment(c.id, !c.resolved) })));
  };
  const pending = state.composer && state.composer.startsWith("shot:") ? state.composer : "change";
  fill($("comments-body"),
    el("div", { class: "checks-head" }, el("strong", { textContent: "COMMENTS" }), el("span", { class: "muted", textContent: `${open.length} open` })),
    el("p", { class: "muted small", textContent: pending === "change" ? "Comment on the whole change. To comment on a line, click its number in the code." : "Comment on " + pending.slice(5) }),
    composer(pending, "Leave a comment", state.composer === pending),
    open.map(item),
    done.length ? el("details", {}, el("summary", { textContent: `${done.length} resolved` }), done.map(item)) : null);
}

export function switchRight(tab) { state.rightTab = tab; render(); }

function renderRightTabs() {
  const tabsList = [["code", "Code", "code"], ["checks", "Checks", "flask"], ["comments", "Comments", "comment"]];
  const sum = totals();
  const done = sum.passed + sum.failed + sum.stale;
  const worst = sum.failed ? "failed" : sum.stale ? "stale" : "passed";
  const comments = openComments().length;
  $("right-tabs").replaceChildren(...tabsList.map(([id, label, iconName]) => el("button", { class: "tab" + (state.rightTab === id ? " on" : ""), onclick: () => switchRight(id) },
    icon(iconName, 14), label,
    id === "checks" && done ? el("span", { class: "tab-count " + worst, textContent: `${sum.passed}/${done}` }) : null,
    id === "comments" && comments ? el("span", { class: "tab-count", textContent: String(comments) }) : null)));
  $("code-pane").hidden = state.rightTab !== "code";
  $("checks-body").hidden = state.rightTab !== "checks";
  $("comments-body").hidden = state.rightTab !== "comments";
  if (state.rightTab === "comments") renderComments();
}

// ---- Columns: drag to resize, double-click a head to maximize, collapse the left ----

const saved = JSON.parse(localStorage.getItem("prove-it-layout") || "{}");
const sizes = { left: saved.left || 22, right: saved.right || 34, collapsed: !!saved.collapsed, max: null };

function applyLayout() {
  const main = $("main");
  main.style.setProperty("--left", sizes.collapsed ? "48px" : sizes.left + "%");
  main.style.setProperty("--right", sizes.right + "%");
  main.classList.toggle("collapsed", sizes.collapsed);
  ["left", "center", "right"].forEach((name) => main.classList.toggle("max-" + name, sizes.max === name));
  localStorage.setItem("prove-it-layout", JSON.stringify({ left: sizes.left, right: sizes.right, collapsed: sizes.collapsed }));
}

export function toggleLeft() { sizes.collapsed = !sizes.collapsed; applyLayout(); }
export function toggleMax(name) { sizes.max = sizes.max === name ? null : name; applyLayout(); }

function drag(handle, side) {
  handle.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    document.body.classList.add("dragging");
    const width = $("main").getBoundingClientRect().width;
    const move = (e) => {
      const x = e.clientX - $("main").getBoundingClientRect().left;
      if (side === "left") { sizes.collapsed = false; sizes.left = Math.min(40, Math.max(14, (x / width) * 100)); }
      else sizes.right = Math.min(60, Math.max(22, 100 - (x / width) * 100));
      applyLayout();
    };
    const up = () => { document.body.classList.remove("dragging"); handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", up); };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
  });
  handle.addEventListener("dblclick", () => { if (side === "left") sizes.left = 22; else sizes.right = 34; applyLayout(); });
}

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("prove-it-theme", next);
  render();
}

export function initLayout() {
  const theme = localStorage.getItem("prove-it-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
  drag($("resize-left"), "left");
  drag($("resize-right"), "right");
  document.querySelectorAll("[data-max]").forEach((head) => head.addEventListener("dblclick", (event) => { if (event.target.closest("button, select, input")) return; toggleMax(head.dataset.max); }));
  $("collapse-left").addEventListener("click", toggleLeft);
  $("expand-left").addEventListener("click", toggleLeft);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { sizes.max = null; applyLayout(); document.querySelectorAll(".overlay").forEach((node) => node.remove()); state.scenarioMenu = false; state.recordMenu = false; render(); }
  });
  document.addEventListener("click", (event) => {
    if ((state.scenarioMenu || state.recordMenu) && !event.target.closest(".menu-holder")) { state.scenarioMenu = false; state.recordMenu = false; render(); }
  });
  applyLayout();
}

onRender(() => { if (!state.spec) return; renderHeader(); renderFooter(); renderRightTabs(); });
