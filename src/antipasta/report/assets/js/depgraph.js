// Dependency graph (SOLID focus): force-directed module graph with package
// drill-down, the main-sequence plot (also drawn small by the SOLID card's
// drill), the graph's toggle / legend / footer chrome.

function orEmptyGraph(g) { return g && g.edges ? g : { modules: {}, edges: [] }; }
const importGraph = orEmptyGraph(DATA.import_graph);
const GW = 960, GH = 560;

function commonPrefix(names) {
  if (!names.length) return "";
  let parts = names[0].split(".");
  for (const n of names) {
    const p = n.split(".");
    let i = 0;
    while (i < parts.length && i < p.length && parts[i] === p[i]) i++;
    parts = parts.slice(0, i);
  }
  return parts.join(".");
}
const graphRoot = commonPrefix(Object.keys(importGraph.modules));
let graphExpanded = new Set();
let graphMode = "graph";

// ===== graph model =======================================================
function visibleNode(module) {
  const parts = module.split(".");
  let prefix = parts[0];
  for (let i = 1; i < parts.length; i++) {
    if (!graphExpanded.has(prefix)) return prefix;
    prefix += "." + parts[i];
  }
  return prefix;
}
function meanMemberMetric(members, type) {
  return mean(members.map((m) => solidMetric(m, type)).filter((v) => v != null));
}
// members = the modules that collapse into this visible node (one per module),
// so a package's size/aggregates never double-count its own visible children.
function graphNode(id, members) {
  const sloc = members.reduce((s, m) => s + (importGraph.modules[m].sloc || 0), 0);
  const dist = solidMetric(id, "distance_from_main_sequence");
  const inst = solidMetric(id, "instability");
  return {
    id, members: members.length, sloc,
    expandable: members.length > 1 || members[0] !== id,
    dist: dist != null ? dist : meanMemberMetric(members, "distance_from_main_sequence"),
    inst: inst != null ? inst : meanMemberMetric(members, "instability"),
    abst: solidMetric(id, "abstractness"),
    ce: solidMetric(id, "efferent_coupling"), ca: solidMetric(id, "afferent_coupling"),
  };
}
function graphModel() {
  const membersByNode = new Map();
  for (const m of Object.keys(importGraph.modules)) {
    const v = visibleNode(m);
    if (!membersByNode.has(v)) membersByNode.set(v, []);
    membersByNode.get(v).push(m);
  }
  const nodes = [...membersByNode].map(([id, members]) => graphNode(id, members));
  const linkMap = new Map();
  for (const [s, t] of importGraph.edges) {
    const a = visibleNode(s), b = visibleNode(t);
    if (a === b) continue;
    const key = a + " " + b;
    const cur = linkMap.get(key) || { source: a, target: b, weight: 0 };
    cur.weight++;
    linkMap.set(key, cur);
  }
  return { nodes, links: [...linkMap.values()] };
}

// ===== force layout + drawing ============================================
function nodeRadius(d) { return clamp(Math.sqrt(Math.max(1, d.sloc)) * 0.9, 7, 46); }
function runGraphSim(model) {
  const sim = d3.forceSimulation(model.nodes)
    .force("link", d3.forceLink(model.links).id((d) => d.id).distance(92).strength(0.35))
    .force("charge", d3.forceManyBody().strength(-280))
    .force("center", d3.forceCenter(GW / 2, GH / 2))
    .force("collide", d3.forceCollide().radius((d) => nodeRadius(d) + 7))
    .stop();
  for (let i = 0; i < 240; i++) sim.tick();
}
function drawGraphDefs(svg) {
  const marker = svg.append("defs").append("marker")
    .attr("id", "dep-arrow").attr("viewBox", "0 -5 10 10").attr("refX", 9).attr("refY", 0)
    .attr("markerWidth", 6).attr("markerHeight", 6).attr("orient", "auto");
  marker.append("path").attr("d", "M0,-4L8,0L0,4").attr("fill", cssVar("--faint"));
}
function linkIsSdv(l) {
  return l.source.inst != null && l.target.inst != null && l.target.inst - l.source.inst > 0.2;
}
function linkPath(l) {
  const s = l.source, t = l.target;
  const dx = t.x - s.x, dy = t.y - s.y, len = Math.hypot(dx, dy) || 1;
  const tr = nodeRadius(t) + 8;
  const ex = t.x - (dx / len) * tr, ey = t.y - (dy / len) * tr;
  return `M${s.x.toFixed(1)},${s.y.toFixed(1)} L${ex.toFixed(1)},${ey.toFixed(1)}`;
}
function drawGraphLinks(svg, links) {
  const maxW = Math.max(1, ...links.map((l) => l.weight));
  svg.append("g").selectAll("path").data(links).join("path")
    .attr("class", (l) => "dep-link" + (linkIsSdv(l) ? " sdv" : ""))
    .attr("stroke-width", (l) => 0.8 + (l.weight / maxW) * 3.6)
    .attr("marker-end", "url(#dep-arrow)")
    .attr("d", linkPath);
}
function graphNodeLabel(d) {
  const short = d.id.split(".").pop();
  return short.length > 15 ? short.slice(0, 14) + "…" : short;
}
function drawGraphNodes(svg, nodes) {
  const g = svg.append("g").selectAll("g").data(nodes).join("g")
    .attr("class", (d) => "dep-node" + (d.expandable ? " group" : ""))
    .attr("transform", (d) => `translate(${d.x.toFixed(1)},${d.y.toFixed(1)})`)
    .on("mousemove", (e, d) => showGraphTooltip(e, d))
    .on("mouseleave", hideTooltip)
    .on("click", (e, d) => onGraphNodeClick(d));
  g.append("circle").attr("r", nodeRadius).attr("fill", (d) => cssVar("--sev-" + distSeverity(d.dist)));
  g.filter((d) => nodeRadius(d) > 13).append("text")
    .attr("text-anchor", "middle").attr("dy", "0.32em").text(graphNodeLabel);
}
function onGraphNodeClick(d) {
  if (!d.expandable) return;
  graphExpanded.add(d.id);
  renderDepGraph();
}
function resetGraph() {
  graphExpanded = new Set(graphRoot ? [graphRoot] : []);
  renderDepGraph();
}
function showGraphTooltip(event, d) {
  const table = el("table");
  if (d.members > 1) ttRow(table, "Modules", String(d.members));
  ttRow(table, "SLOC", fmt(d.sloc));
  for (const [label, v] of [["Instability", d.inst], ["Abstractness", d.abst],
    ["Distance (D)", d.dist], ["Efferent (Ce)", d.ce], ["Afferent (Ca)", d.ca]]) {
    if (v != null) ttRow(table, label, fmt(v));
  }
  openTooltip(event, d.id, [table, d.expandable && el("div", { class: "tt-note" }, "Click to drill into submodules")]);
}
function renderDepGraph() {
  const svg = d3.select("#depgraph");
  clear(svg.node());
  refreshRamps();
  const model = graphModel();
  if (model.nodes.length) {
    runGraphSim(model);
    drawGraphDefs(svg);
    drawGraphLinks(svg, model.links);
    drawGraphNodes(svg, model.nodes);
  } else {
    emptyNote(svg.node(), "No dependency data — needs Python import facts.");
  }
  updateGraphChrome();
}

// ===== main sequence =====================================================
// Instability / abstractness scatter with Martin's main sequence (A + I = 1).
// `o` sizes the plot: { W, H, pad, dash, r, labelAttrs, pain: [x, y], useless: [x, y] }.
const MAIN_SEQ_FULL = {
  W: GW, H: GH, pad: 46, dash: "6 4", r: 5,
  labelAttrs: { class: "empty-note", "font-size": 12 }, pain: [0.02, 0.05], useless: [0.7, 0.96],
};
const MAIN_SEQ_DRILL = { W: 240, H: 160, pad: 18, dash: "4 3", r: 4, labelAttrs: {}, pain: [0.04, 0.06], useless: [0.62, 0.94] };
function drawMainSequence(svg, pts, o) {
  const px = (x) => o.pad + x * (o.W - 2 * o.pad);
  const py = (y) => (o.H - o.pad) - y * (o.H - 2 * o.pad);
  svg.append(svgEl("rect", { x: o.pad, y: o.pad, width: o.W - 2 * o.pad, height: o.H - 2 * o.pad, fill: "none", stroke: cssVar("--line") }));
  svg.append(svgEl("line", { x1: px(0), y1: py(1), x2: px(1), y2: py(0), stroke: cssVar("--faint"), "stroke-dasharray": o.dash }));
  for (const p of pts) {
    const d = Math.abs(p.x + p.y - 1);
    const c = svgEl("circle", { cx: px(p.x), cy: py(p.y), r: o.r, fill: cssVar("--sev-" + distSeverity(d)), stroke: cssVar("--surface"), "stroke-width": 1 });
    c.append(svgEl("title", null, `${p.s} — I=${fmt(p.x)} A=${fmt(p.y)} D=${fmt(d)}`));
    svg.append(c);
  }
  for (const [[x, y], text] of [[o.pain, "zone of pain"], [o.useless, "zone of uselessness"]]) {
    svg.append(svgEl("text", { x: px(x), y: py(y), ...o.labelAttrs }, text));
  }
}
function renderMainSequence() {
  const svg = byId("depgraph");
  clear(svg);
  const pts = mainSeqPoints();
  if (pts.length) drawMainSequence(svg, pts, MAIN_SEQ_FULL);
  else emptyNote(svg, "No instability / abstractness data.");
  updateGraphChrome();
}

// ===== chrome ============================================================
function renderGraphToggle() {
  const box = byId("graph-mode");
  if (!box) return;
  clear(box);
  for (const [id, label] of [["graph", "Graph"], ["sequence", "Main sequence"]]) {
    const b = el("button", { type: "button" }, label);
    if (graphMode === id) b.classList.add("active");
    b.addEventListener("click", () => { graphMode = id; renderGraphMode(); });
    box.append(b);
  }
}
function legendItem(box, label, color, cls) {
  const dot = el("span", { class: "dot" });
  dot.style.background = color;
  box.append(el("span", { class: cls || "gl" }, dot, label));
}
function renderGraphLegend() {
  const box = byId("graph-legend");
  if (!box) return;
  clear(box);
  const items = graphMode === "sequence"
    ? [["good", "near main sequence"], ["warn", "drifting"], ["bad", "zone of pain/uselessness"]]
    : [["good", "stable"], ["warn", "drifting"], ["bad", "off main sequence"]];
  for (const [sev, label] of items) legendItem(box, label, cssVar("--sev-" + sev));
  if (graphMode === "graph") legendItem(box, "import → less-stable module", cssVar("--sev-bad"), "gl edge");
}
function updateGraphChrome() {
  const btn = byId("graph-reset");
  if (btn) btn.hidden = graphMode !== "graph" || graphExpanded.size <= (graphRoot ? 1 : 0);
  const foot = byId("graph-foot");
  if (foot) {
    foot.textContent = graphMode === "sequence"
      ? "Each dot is a module: x = instability, y = abstractness. The dashed diagonal is Martin's main sequence (A + I = 1); distance from it is the SOLID pressure."
      : "Node area ∝ SLOC · color = distance from main sequence · arrows = imports · click a dashed (package) node to drill into its submodules.";
  }
}
function renderGraphMode() {
  renderGraphToggle();
  renderGraphLegend();
  if (graphMode === "sequence") renderMainSequence();
  else renderDepGraph();
}
function initGraph() {
  graphExpanded = new Set(graphRoot ? [graphRoot] : []);
  const btn = byId("graph-reset");
  if (btn) btn.addEventListener("click", resetGraph);
}
