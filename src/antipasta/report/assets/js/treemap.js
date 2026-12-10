// Treemap: tile fills (pressure, one metric, or delta vs baseline), the
// color-by picker, its legend and coverage chips, and the file / directory
// tooltips.

const metricSelect = byId("metric-select");
function selectedMetricNow() { return metricSelect.value; }
const svgTM = d3.select("#treemap");
const WIDTH = 960, HEIGHT = 560;
let leafSelection = null, selectedTile = null;

let RAMP, REGRESS, IMPROVE, NEUTRAL_FILL, NEW_FILE_FILL, UNCHANGED_FILL;
function refreshRamps() {
  RAMP = d3.scaleLinear().domain([0, 0.55, 0.85, 1.15])
    .range([cssVar("--sev-good"), cssVar("--sev-ok"), cssVar("--sev-warn"), cssVar("--sev-bad")]).clamp(true);
  REGRESS = d3.scaleLinear().domain([0, 1]).range([cssVar("--surface-2"), cssVar("--sev-bad")]).clamp(true);
  IMPROVE = d3.scaleLinear().domain([0, 1]).range([cssVar("--surface-2"), cssVar("--sev-good")]).clamp(true);
  NEUTRAL_FILL = cssVar("--sev-none-soft");
  NEW_FILE_FILL = cssVar("--accent-soft");
  UNCHANGED_FILL = cssVar("--line-2");
}

// ===== tile fills ========================================================
const deltaScaleCache = {};
function deltaScale(metricKey) {
  if (!(metricKey in deltaScaleCache)) {
    let max = 0;
    for (const deltas of Object.values(baseline.file_deltas)) {
      const dd = deltas[metricKey];
      if (dd !== undefined && dd !== null) max = Math.max(max, Math.abs(dd));
    }
    deltaScaleCache[metricKey] = max;
  }
  return deltaScaleCache[metricKey];
}
function baselineDelta(fileEntry, metricKey) {
  const deltas = baseline.file_deltas[fileEntry.path];
  return deltas ? deltas[metricKey] : undefined;
}
function deltaFill(fileEntry, metricKey) {
  if (baselineAddedFiles.has(fileEntry.path)) return NEW_FILE_FILL;
  const dm = concreteMetric(metricKey);
  const delta = baselineDelta(fileEntry, dm);
  if (delta === undefined || delta === null || delta === 0) return UNCHANGED_FILL;
  const worse = metricDirection(dm, fileEntry.language) === "min" ? -delta : delta;
  const scale = deltaScale(dm);
  return (worse > 0 ? REGRESS : IMPROVE)(scale > 0 ? Math.abs(worse) / scale : 0);
}
function metricTileFill(fileEntry, metricKey) {
  if (metricKey === PRESSURE_METRIC) {
    const solo = soloCat();
    const p = solo ? filePressureForCat(fileEntry, solo) : filePressure(fileEntry);
    return p === null ? NEUTRAL_FILL : RAMP(p);
  }
  const value = fileEntry ? fileEntry.metrics[metricKey] : undefined;
  if (value === undefined || value === null) return NEUTRAL_FILL;
  return RAMP(badness(metricKey, value, fileEntry.language));
}
function tileFill(fileEntry, metricKey) {
  return comparing() ? deltaFill(fileEntry, metricKey) : metricTileFill(fileEntry, metricKey);
}

// ===== layout + drawing ==================================================
function activeTreemapNodes() {
  const nodes = (DATA.treemap || []).map((node) => node.aggregate ? { ...node,
    aggregate: { ...node.aggregate, violations: 0,
      metrics_max: withoutRetiredMetric(node.aggregate.metrics_max) } } : node);
  const byId = new Map(nodes.map((node) => [node.id, node]));
  for (const leaf of nodes) {
    if (leaf.file_index == null) continue;
    const count = (files[leaf.file_index]?.violations || []).length;
    const seen = new Set();
    let parent = byId.get(leaf.parent);
    while (parent && !seen.has(parent.id)) {
      seen.add(parent.id);
      if (parent.aggregate) parent.aggregate.violations += count;
      parent = byId.get(parent.parent);
    }
  }
  return nodes;
}
function buildHierarchy() {
  const rootNode = d3.stratify().id((d) => d.id).parentId((d) => d.parent)(activeTreemapNodes());
  rootNode.sum((d) => d.value || 0);
  rootNode.sort((a, b) => b.value - a.value);
  d3.treemap().size([WIDTH, HEIGHT]).paddingInner(2)
    .paddingTop((d) => (d.depth > 0 ? 16 : 4)).paddingLeft(3).paddingRight(3).paddingBottom(3).round(true)(rootNode);
  return rootNode;
}
function truncate(label, width) {
  const maxChars = Math.floor(width / 6.2);
  if (maxChars <= 1) return "";
  return label.length > maxChars ? label.slice(0, Math.max(1, maxChars - 1)) + "…" : label;
}
function sizeRect(sel) {
  return sel.attr("x", (d) => d.x0).attr("y", (d) => d.y0)
    .attr("width", (d) => Math.max(0, d.x1 - d.x0)).attr("height", (d) => Math.max(0, d.y1 - d.y0));
}
function labelAt(sel, cls) {
  sel.append("text").attr("class", cls).attr("x", (d) => d.x0 + 4).attr("y", (d) => d.y0 + 12)
    .text((d) => truncate(d.data.label, d.x1 - d.x0 - 8));
}
function drawDirGroups(dirs) {
  const groups = svgTM.selectAll("g.dir").data(dirs).join("g").attr("class", "dir");
  sizeRect(groups.append("rect").attr("class", "dir-rect"))
    .on("mousemove", (event, d) => showDirTooltip(event, d, selectedMetricNow())).on("mouseleave", hideTooltip);
  labelAt(groups, "dir-label");
}
function drawLeafGroups(leaves, selectedMetric) {
  const groups = svgTM.selectAll("g.leaf").data(leaves).join("g").attr("class", "leaf");
  const fileOf = (d) => files[d.data.file_index];
  leafSelection = sizeRect(groups.append("rect").attr("class", "tile"))
    .attr("fill", (d) => tileFill(fileOf(d), selectedMetric))
    .on("mousemove", (event, d) => showTooltip(event, fileOf(d), selectedMetricNow())).on("mouseleave", hideTooltip)
    .on("click", (event, d) => selectFile(d.data.file_index, event.currentTarget));
  labelAt(groups.filter((d) => d.x1 - d.x0 > 56 && d.y1 - d.y0 > 16), "tile-label");
  const badged = groups.filter((d) => shownViolations(fileOf(d)).length > 0);
  badged.append("circle").attr("class", "badge").attr("cx", (d) => d.x1 - 9).attr("cy", (d) => d.y0 + 9).attr("r", 7);
  badged.append("text").attr("class", "badge-text").attr("x", (d) => d.x1 - 9).attr("y", (d) => d.y0 + 12)
    .text((d) => shownViolations(fileOf(d)).length);
}
function renderTreemap(selectedMetric) {
  refreshRamps();
  clear(svgTM.node());
  if (!files.length || !DATA.treemap || !DATA.treemap.length) {
    emptyNote(svgTM.node(), "No analyzable files found.");
    return;
  }
  let rootNode;
  try { rootNode = buildHierarchy(); }
  catch (err) { emptyNote(svgTM.node(), `Treemap error: ${err.message}`); return; }
  drawDirGroups(rootNode.descendants().filter((d) => d.children && d.depth > 0));
  drawLeafGroups(rootNode.leaves().filter((d) => d.data.file_index != null), selectedMetric);
  // re-mark the currently selected tile after a re-render.
  if (state.selectedIndex !== null) markSelectedTile(state.selectedIndex, null);
}
function recolorTreemap(selectedMetric) {
  refreshRamps();
  if (leafSelection) leafSelection.attr("fill", (d) => tileFill(files[d.data.file_index], selectedMetric));
}
// Outline one tile: the given node, or the tile of `fileIndex` when called from elsewhere.
function markSelectedTile(fileIndex, tileNode) {
  if (selectedTile) selectedTile.classList.remove("selected");
  selectedTile = tileNode || null;
  if (!selectedTile && leafSelection) {
    leafSelection.filter((d) => d.data.file_index === fileIndex).each(function () { selectedTile = this; });
  }
  if (selectedTile) selectedTile.classList.add("selected");
}

// ===== coverage chips + legend ===========================================
function renderCoverageChips(selectedMetric) {
  const box = byId("coverage-chips");
  clear(box);
  if (selectedMetric === PRESSURE_METRIC) return;
  for (const [lang, metrics] of Object.entries(coverage)) {
    const has = metrics.includes(selectedMetric);
    const c = chip(has ? `${lang} · ${metrics.length} metrics` : `${lang} · no ${metricLabel(selectedMetric).toLowerCase()}`,
      has ? "" : "missing");
    c.title = `${lang} coverage: ${metrics.map(metricLabel).join(", ")}`;
    box.append(c);
  }
}
function legendLabels(selectedMetric, gate, mixed) {
  if (comparing()) return ["improved", "regressed vs baseline"];
  if (selectedMetric === PRESSURE_METRIC) return ["safe", "over threshold"];
  if (gate) {
    return [gate.direction === "min" ? "high (good)" : "low (good)",
      `${gate.direction === "min" ? "below" : "over"} threshold (${fmt(gate.threshold)})`];
  }
  if (mixed) return ["within threshold", "over threshold (varies by language)"];
  return ["low", "high (relative scale, no threshold)"];
}
function renderLegend(selectedMetric) {
  const { gate, mixed } = sharedGate(selectedMetric);
  byId("legend-bar").classList.toggle("delta", comparing());
  byId("tm-metric-name").textContent = metricLabel(selectedMetric).toLowerCase();
  const [low, high] = legendLabels(selectedMetric, gate, mixed);
  byId("legend-low").textContent = low;
  byId("legend-high").textContent = high;
}
function renderTreemapView() {
  const m = selectedMetricNow();
  renderTreemap(m);
  renderLegend(m);
  renderCoverageChips(m);
}

// ===== file / directory tooltips =========================================
function fileTooltipTable(fileEntry) {
  const table = el("table");
  ttRow(table, "Language", fileEntry.language);
  for (const [label, value, over] of canonicalMetricRows(fileEntry)) ttRow(table, label, value, over);
  return table;
}
function baselineTooltipNote(fileEntry, selectedMetric) {
  if (!comparing()) return null;
  if (baselineAddedFiles.has(fileEntry.path)) return el("div", { class: "tt-note" }, "New file — not in baseline");
  const dm = concreteMetric(selectedMetric);
  const delta = baselineDelta(fileEntry, dm);
  const label = metricLabel(dm).toLowerCase();
  return el("div", { class: "tt-note" },
    delta === undefined || delta === null ? `No ${label} change vs baseline` : `Δ ${label} vs baseline: ${fmtDelta(delta)}`);
}
function showTooltip(event, fileEntry, selectedMetric) {
  const missing = selectedMetric !== PRESSURE_METRIC && !(selectedMetric in fileEntry.metrics);
  const violations = shownViolations(fileEntry).length;
  openTooltip(event, fileEntry.path, [
    fileTooltipTable(fileEntry),
    baselineTooltipNote(fileEntry, selectedMetric),
    missing && el("div", { class: "tt-note" }, `No ${metricLabel(selectedMetric).toLowerCase()} data for ${fileEntry.language} — shown neutral`),
    violations > 0 && el("div", { class: "tt-alert" }, overThreshold(violations)),
    fileEntry.error && el("div", { class: "tt-alert" }, `Analysis error: ${fileEntry.error}`),
  ]);
}
function dirTooltipTable(agg, selectedMetric) {
  const table = el("table");
  ttRow(table, "Files", String(agg.files));
  ttRow(table, "Total size", `${fmt(agg.value)} lines`);
  if (agg.violations > 0) ttRow(table, "Violations", String(agg.violations));
  const key = concreteMetric(selectedMetric);
  const highest = agg.metrics_max ? agg.metrics_max[key] : undefined;
  if (highest) {
    ttRow(table, `Highest ${metricLabel(key).toLowerCase()}`, `${fmt(highest.value)} — ${baseName(highest.path)}`,
      isOverThreshold(key, highest.value, languageOfPath(highest.path)));
  }
  return table;
}
function showDirTooltip(event, node, selectedMetric) {
  const agg = node.data.aggregate;
  if (!agg) return;
  openTooltip(event, node.data.parent === null ? node.data.label : node.data.id, [
    dirTooltipTable(agg, selectedMetric),
    agg.violations > 0 && el("div", { class: "tt-alert" }, `${overThreshold(agg.violations)} in this directory`),
  ]);
}
