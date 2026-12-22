// The left sidebar: the feature flow (a vertical map of the parts) and the files.

import { $, el, svg, icon, state, nodes, nodeStatus, kindOf, statusIcon, short, plural, openComments, onRender } from "./core.js";
import { selectNode, openFile } from "./app.js";
import { partCoverage } from "./explain.js";

const STATUS_WORDS = { passed: "Passed", failed: "Failed", stale: "Passed before the last change", idle: "Not exercised" };

// Nodes in the order calls flow: each box after the boxes that call it.
export function flowOrder() {
  const all = nodes();
  const edges = diagramEdges();
  const incoming = Object.fromEntries(all.map((node) => [node.id, 0]));
  const forward = edges.filter((edge) => all.findIndex((n) => n.id === edge.from) < all.findIndex((n) => n.id === edge.to));
  forward.forEach((edge) => { incoming[edge.to] += 1; });
  const order = [];
  const ready = all.filter((node) => !incoming[node.id]);
  while (ready.length) {
    const node = ready.shift();
    order.push(node);
    forward.filter((edge) => edge.from === node.id).forEach((edge) => {
      incoming[edge.to] -= 1;
      if (!incoming[edge.to]) ready.push(all.find((n) => n.id === edge.to));
    });
  }
  return order.concat(all.filter((node) => !order.includes(node)));
}

function diagramEdges() { return (state.spec.diagram && state.spec.diagram.edges) || []; }

function seenText(look) {
  if (look.status === "stale") return "older code";
  if (look.status === "idle") return look.hit ? "seen" : "Not exercised";
  return look.hit === "ok" ? "seen in the trace" : "";
}

// Changed lines of this part that no recorded test ran.
function unrunText(node) {
  const missed = partCoverage(node).missed;
  return missed && missed.length ? el("span", { class: "unrun-text", title: "Changed lines no recorded test ran" }, plural(missed.length, "line") + " not run") : null;
}

function meta(node, look) {
  if (look.status === "failed") return el("span", { class: "fail-text", textContent: plural(look.failing.length || 1, "failure") });
  const files = (node.files || []).length;
  const text = [files ? plural(files, "file") : "", look.tests ? plural(look.tests, "test") : "", seenText(look)].filter(Boolean).join(" · ");
  const unrun = unrunText(node);
  return unrun ? [text, text ? " · " : "", unrun] : text;
}

function cardClass(node, look) {
  const picked = state.selectedNode;
  return ["flow-card", look.status, picked === node.id ? "selected" : "", picked && picked !== node.id ? "faded" : "", state.lastHit === node.id ? "pulse" : ""].join(" ");
}

function card(node, look, onePick) {
  const comments = openComments("node:" + node.id).length;
  const files = node.files || [];
  return el("button", {
    class: cardClass(node, look),
    title: [(node.label || node.id) + " · " + STATUS_WORDS[look.status], ...files].join("\n"),
    onclick: onePick,
  },
  el("span", { class: "kind" }, icon(kindOf(node), 16)),
  el("span", { class: "flow-text" },
    el("span", { class: "flow-name", textContent: node.label || node.id }),
    el("span", { class: "flow-meta" }, meta(node, look), look.changed.length ? el("span", { class: "changed-dot", title: "Code changed" }) : null, comments ? el("span", { class: "count-chip" }, icon("comment", 11), comments) : null)),
  statusIcon(look.status, 14));
}

function edgeLabel(link, back) {
  if (link) return link.label || "";
  return back.label ? "↑ " + back.label : "";
}

// The link between two cards in a row: down for a call, up for a call back.
function connector(from, to) {
  const edges = diagramEdges();
  const link = edges.find((edge) => edge.from === from.id && edge.to === to.id);
  const back = edges.find((edge) => edge.from === to.id && edge.to === from.id);
  if (!link && !back) return el("div", { class: "flow-gap" });
  const label = edgeLabel(link, back);
  return el("div", { class: "flow-link" + (link ? "" : " back") }, el("span", { class: "line" }), label ? el("span", { class: "flow-label", textContent: short(label, 28) }) : null, el("span", { class: "arrow" }, icon(link ? "chevronDown" : "chevronUp", 12)));
}

function otherCalls(node, order, position) {
  const edges = diagramEdges();
  const next = order[position + 1];
  const far = edges.filter((edge) => edge.from === node.id && (!next || edge.to !== next.id) && !(order[position - 1] && edge.to === order[position - 1].id));
  if (!far.length) return null;
  return el("div", { class: "flow-also" }, "also calls ", far.map((edge, i) => [i ? ", " : "", el("button", { class: "link", textContent: (order.find((n) => n.id === edge.to) || {}).label || edge.to, onclick: () => selectNode(edge.to) })]));
}

export function renderFlow() {
  const box = $("flow");
  if (!state.spec) return;
  if (!nodes().length) {
    box.replaceChildren(el("p", { class: "empty" }, "No diagram in proof.json. Add ", el("code", { textContent: "diagram" }), " to map the parts of this feature."));
    return;
  }
  const order = flowOrder();
  const items = [];
  order.forEach((node, i) => {
    const look = nodeStatus(node);
    items.push(card(node, look, () => selectNode(node.id)));
    const also = otherCalls(node, order, i);
    if (also) items.push(also);
    if (i < order.length - 1) items.push(connector(node, order[i + 1]));
  });
  box.replaceChildren(...items);
  $("flow-rail").replaceChildren(...order.map((node) => {
    const look = nodeStatus(node);
    return el("button", { class: "rail-node " + look.status + (state.selectedNode === node.id ? " selected" : ""), title: node.label || node.id, onclick: () => selectNode(node.id) }, icon(kindOf(node), 16));
  }));
}

// ---- Files tree ----

function tree(files) {
  const root = { dirs: {}, files: [] };
  files.forEach((file) => {
    const parts = file.path.split("/");
    let at = root;
    parts.slice(0, -1).forEach((part) => { at.dirs[part] = at.dirs[part] || { dirs: {}, files: [] }; at = at.dirs[part]; });
    at.files.push(file);
  });
  return root;
}

function squash(name, node) {
  const dirs = Object.keys(node.dirs);
  if (dirs.length === 1 && !node.files.length) return squash(name + "/" + dirs[0], node.dirs[dirs[0]]);
  return [name, node];
}

const dirOpen = {};

function fileRow(file, depth, nodeFiles) {
  const viewed = state.review.viewed[file.path] === file.digest;
  const failing = (state.failingPaths || new Set()).has(file.path);
  const comments = state.review.comments.filter((c) => !c.resolved && c.target.startsWith("line:" + file.path + ":")).length;
  const name = file.path.split("/").pop();
  return el("button", {
    class: ["tree-file", state.currentFile === file.path ? "selected" : "", nodeFiles && !nodeFiles.has(file.path) ? "faded" : ""].join(" "),
    style: "padding-left:" + (10 + depth * 12) + "px",
    title: file.path,
    onclick: () => openFile(file.path),
  },
  el("span", { class: "file-status " + file.status, textContent: { added: "A", deleted: "D" }[file.status] || "M" }),
  el("span", { class: "tree-name", textContent: name }),
  failing ? el("span", { class: "fail-text", title: "A failure points here" }, icon("x", 12)) : null,
  comments ? el("span", { class: "count-chip" }, icon("comment", 11), comments) : null,
  viewed ? el("span", { class: "viewed", title: "Viewed" }, icon("eye", 12)) : null);
}

function dirRows(name, node, depth, nodeFiles, path) {
  const [label, inner] = squash(name, node);
  const key = path + label;
  const mapped = nodeFiles || new Set(nodes().flatMap((n) => n.files || []));
  const wanted = (f) => f.path === state.currentFile || (mapped.size ? mapped.has(f.path) : !/(^|\/)tests?(\/|$)/.test(key));
  const holds = (n) => n.files.some(wanted) || Object.values(n.dirs).some(holds);
  const open = dirOpen[key] !== undefined ? dirOpen[key] : holds(inner);
  const rows = [el("button", { class: "tree-dir", style: "padding-left:" + (10 + depth * 12) + "px", onclick: () => { dirOpen[key] = !open; renderFiles(); } }, icon(open ? "chevronDown" : "chevronRight", 12), el("span", { textContent: label }), el("span", { class: "muted", textContent: String(countFiles(inner)) }))];
  if (open) rows.push(...treeRows(inner, depth + 1, nodeFiles, key + "/"));
  return rows;
}

function countFiles(node) { return node.files.length + Object.values(node.dirs).reduce((sum, d) => sum + countFiles(d), 0); }

function treeRows(node, depth, nodeFiles, path) {
  const rows = [];
  Object.keys(node.dirs).sort().forEach((name) => rows.push(...dirRows(name, node.dirs[name], depth, nodeFiles, path)));
  node.files.sort((a, b) => a.path.localeCompare(b.path)).forEach((file) => rows.push(fileRow(file, depth, nodeFiles)));
  return rows;
}

export function renderFiles() {
  const selected = state.selectedNode && nodes().find((n) => n.id === state.selectedNode);
  const nodeFiles = selected ? new Set(selected.files || []) : null;
  $("files-count").textContent = state.files.length;
  $("files").replaceChildren(...(state.files.length ? treeRows(tree(state.files), 0, nodeFiles, "") : [el("p", { class: "empty", textContent: "No changed files." })]));
}

// ---- The full diagram, for features with many parts ----

const BOX = { w: 190, h: 54, gapX: 90, gapY: 22, top: 30 };

function place(all) {
  const columns = [];
  const at = {};
  all.forEach((node) => {
    const layer = node.layer || "other";
    let column = columns.find((c) => c.layer === layer);
    if (!column) { column = { layer, count: 0 }; columns.push(column); }
    const index = columns.indexOf(column);
    at[node.id] = { x: index * (BOX.w + BOX.gapX) + 6, y: BOX.top + column.count * (BOX.h + BOX.gapY), column: index };
    column.count += 1;
  });
  return { columns, at };
}

function edgePath(a, b) {
  if (a.column === b.column) {
    const x = a.x + BOX.w / 2, down = b.y > a.y;
    return { d: `M${x},${down ? a.y + BOX.h : a.y} L${x},${down ? b.y : b.y + BOX.h}`, mx: x + 8, my: (a.y + b.y + BOX.h) / 2 };
  }
  const forward = b.column > a.column, shift = forward ? -8 : 8;
  const x1 = forward ? a.x + BOX.w : a.x, x2 = forward ? b.x : b.x + BOX.w;
  const y1 = a.y + BOX.h / 2 + shift, y2 = b.y + BOX.h / 2 + shift, bend = (x2 - x1) / 2;
  return { d: `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`, mx: (x1 + x2) / 2, my: (y1 + y2) / 2 + (forward ? -7 : 16) };
}

export function openGraph() {
  const all = nodes();
  if (!all.length) return;
  const { columns, at } = place(all);
  const rows = Math.max(...columns.map((c) => c.count));
  const width = columns.length * (BOX.w + BOX.gapX) - BOX.gapX + 12;
  const height = BOX.top + rows * (BOX.h + BOX.gapY);
  const drawing = svg("svg", { viewBox: `0 0 ${width} ${height}`, class: "graph", role: "img", "aria-label": "Feature diagram" },
    svg("defs", {}, svg("marker", { id: "arrowhead", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, svg("path", { d: "M0,0 L10,5 L0,10 z", class: "arrowhead" }))));
  columns.forEach((column, i) => { const t = svg("text", { class: "g-column", x: i * (BOX.w + BOX.gapX) + 6, y: 14 }); t.textContent = column.layer; drawing.append(t); });
  diagramEdges().forEach((edge) => {
    const line = edgePath(at[edge.from], at[edge.to]);
    const g = svg("g", { class: "g-edge" }, svg("path", { d: line.d, "marker-end": "url(#arrowhead)" }));
    if (edge.label) { const t = svg("text", { x: line.mx, y: line.my, "text-anchor": "middle" }); t.textContent = short(edge.label, 26); g.append(t); }
    drawing.append(g);
  });
  all.forEach((node) => {
    const p = at[node.id];
    const look = nodeStatus(node);
    const name = svg("text", { x: p.x + 38, y: p.y + 23, class: "g-name" }); name.textContent = short(node.label || node.id, 20);
    const sub = svg("text", { x: p.x + 38, y: p.y + 40, class: "g-sub" }); sub.textContent = STATUS_WORDS[look.status];
    const kind = icon(kindOf(node), 18); kind.setAttribute("x", p.x + 12); kind.setAttribute("y", p.y + 18);
    const g = svg("g", { class: "g-node " + look.status + (state.selectedNode === node.id ? " selected" : "") }, svg("rect", { x: p.x, y: p.y, width: BOX.w, height: BOX.h, rx: 8 }), kind, name, sub);
    g.addEventListener("click", () => { closeGraph(); selectNode(node.id); });
    drawing.append(g);
  });
  const overlay = el("div", { class: "overlay", id: "graph-overlay", onclick: (event) => { if (event.target.id === "graph-overlay") closeGraph(); } },
    el("div", { class: "dialog wide" },
      el("div", { class: "dialog-head" }, el("strong", { textContent: "Feature diagram" }), el("span", { class: "muted", textContent: "Click a part to open it" }), el("button", { class: "icon-button", title: "Close", onclick: closeGraph }, icon("close"))),
      el("div", { class: "graph-body" }, drawing)));
  document.body.append(overlay);
}

export function closeGraph() { const node = $("graph-overlay"); if (node) node.remove(); }

onRender(() => { renderFlow(); renderFiles(); });
