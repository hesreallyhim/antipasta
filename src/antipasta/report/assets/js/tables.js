// The sortable table builder and its column specs, the bullet bar, the file
// detail panel, the "functions to simplify" table and the baseline dumbbell.

// ===== bullet bar ========================================================
// Tier of a value against a gate: over it is "warn", 1.3× over is "bad".
function gateSeverity(value, gate) {
  return gate && value != null ? sevAbove(gatePressure(value, gate), 1, 1.3) : "none";
}
// Inline bar of one value on a shared 0..max scale. A tick marks the gate and
// the part past it takes the severity color; without a gate it is a plain bar.
function bulletBar(value, gate, max) {
  const pct = (x) => `${(clamp(x / max, 0, 1) * 100).toFixed(1)}%`;
  const T = gate ? gate.threshold : null;
  const split = gate?.direction === "max" && value > T;
  const highlighted = gateViolated(value, gate) && !split;
  const bar = el("span", { class: "bullet", "data-sev": gateSeverity(value, gate) });
  const track = el("span", { class: "bl-track" },
    el("span", { class: `bl-fill${highlighted ? " over" : ""}`, style: `width:${pct(split ? T : value)}` }));
  if (split) {
    track.append(el("span", { class: "bl-fill over", style: `left:${pct(T)};width:calc(${pct(value)} - ${pct(T)})` }));
  }
  if (T != null) track.append(el("span", { class: "bl-tick", style: `left:${pct(T)}` }));
  bar.append(track, el("span", { class: "bl-val" }, fmt(value)));
  return bar;
}
// Shared scale for one bar column: the largest value or 1.25× the gate, whichever is larger.
function barScale(rows, col) {
  let max = 0;
  for (const r of rows) {
    const g = gateFor(col.metric, r.language);
    max = Math.max(max, r[col.key] || 0, g ? g.threshold * 1.25 : 0);
  }
  return max || 1;
}
function withBarScales(columns, rows) {
  return columns.map((col) => (col.bar ? { ...col, max: barScale(rows, col) } : col));
}
// "was 12" beside a bar when the comparison holds an older value.
function wasNote(was, value) {
  if (was == null || was === value) return null;
  return el("span", { class: "bl-was " + (value > was ? "delta-pos" : "delta-neg") }, `was ${fmt(was)}`);
}

// ===== sortable table ====================================================
function cellText(col, value) {
  if (col.delta) return fmtDelta(value);
  if (col.suffix && value != null) return value.toFixed(2) + col.suffix;
  return col.numeric ? fmt(value) : value ?? "—";
}
// Bullet bar plus an optional "was N" note for a bar column.
function barCellParts(col, value, row) {
  const bar = bulletBar(value, gateFor(col.metric, row.language), col.max);
  const was = wasNote(row[col.key + "_was"], value);
  return was ? [bar, was] : [bar];
}
// Over-gate and signed-delta coloring on a cell.
function decorateCell(td, col, value, row) {
  if (col.metric && isOverThreshold(col.metric, value, row.language)) td.classList.add("cell-over");
  if (col.delta && typeof value === "number" && value !== 0) td.classList.add(value > 0 ? "delta-pos" : "delta-neg");
}
function renderSortableTable(table, columns, rows, onRowClick) {
  const sort = { key: null, desc: true };
  const renderHead = () => {
    const thead = table.querySelector("thead"); clear(thead);
    const tr = el("tr");
    for (const col of columns) {
      const th = el("th", { class: col.numeric ? "num" : "" }, col.label);
      if (sort.key === col.key) th.append(el("span", { class: "arrow" }, sort.desc ? "▼" : "▲"));
      th.addEventListener("click", () => {
        sort.desc = sort.key === col.key ? !sort.desc : true; sort.key = col.key; renderBody(); renderHead();
      });
      tr.append(th);
    }
    thead.append(tr);
  };
  const compareRows = (a, b) => {
    const av = a[sort.key], bv = b[sort.key];
    if (av === null || av === undefined) return 1;
    if (bv === null || bv === undefined) return -1;
    const dir = sort.desc ? -1 : 1;
    if (typeof av === "number" && typeof bv === "number") return (av - bv) * dir;
    return String(av).localeCompare(String(bv)) * dir;
  };
  const buildCell = (col, value, row) => {
    const td = el("td", { class: col.numeric ? "num" : "" });
    if (col.bar && value != null) td.append(...barCellParts(col, value, row));
    else td.append(cellText(col, value));
    decorateCell(td, col, value, row);
    return td;
  };
  const buildRow = (row) => {
    const tr = el("tr", null, ...columns.map((col) => buildCell(col, row[col.key], row)));
    if (onRowClick) tr.addEventListener("click", () => onRowClick(row));
    return tr;
  };
  const renderBody = () => {
    const tbody = table.querySelector("tbody"); clear(tbody);
    const sorted = [...rows];
    if (sort.key !== null) sorted.sort(compareRows);
    tbody.append(...sorted.map(buildRow));
  };
  renderHead(); renderBody();
}
// Column specs shared by the function tables. `metric` marks over-gate cells,
// `bar` draws a bullet bar against that metric's gate, `delta` signs values.
const COL = {
  name: { key: "name", label: "Function" },
  path: { key: "path", label: "File" },
  line: { key: "line", label: "Line", numeric: true },
  pressure: { key: "pressure", label: "Pressure", numeric: true, suffix: "×" },
  cyc: { key: "cyclomatic_complexity", label: "Cyclomatic", numeric: true, metric: "cyclomatic_complexity", bar: true },
  cog: { key: "cognitive_complexity", label: "Cognitive", numeric: true, metric: "cognitive_complexity", bar: true },
  volume: { key: "halstead_volume", label: "Volume", numeric: true },
  difficulty: { key: "halstead_difficulty", label: "Difficulty", numeric: true },
};
const FN_ROW_METRICS = ["cyclomatic_complexity", "cognitive_complexity", "halstead_volume", "halstead_difficulty"];
// Old metric values per moved function, keyed "path:name", from the comparison.
function buildWasIndex() {
  const idx = new Map();
  if (!baseline) return idx;
  for (const e of baseline.regressions.concat(baseline.improvements)) idx.set(`${e.path}:${e.name}`, e.deltas);
  return idx;
}
const WAS = buildWasIndex();
function fnRow(fn, fileEntry, fileIndex) {
  const row = { name: fn.name, line: fn.line, path: fileEntry.path, language: fileEntry.language, fileIndex };
  const was = WAS.get(`${fileEntry.path}:${fn.name}`) || {};
  for (const k of FN_ROW_METRICS) {
    row[k] = fn.metrics[k] ?? null;
    row[k + "_was"] = was[k] ? was[k].old : null;
  }
  return row;
}
// The larger of cyclomatic and cognitive pressure against the row's language
// gates; null when neither metric is gated for that language.
function fnPressure(row) {
  let p = null;
  for (const k of FN_PRESSURE_METRICS) {
    const g = gateFor(k, row.language);
    if (g && row[k] != null) p = Math.max(p ?? 0, gatePressure(row[k], g));
  }
  return p;
}
function openRowFile(row) { if (row.fileIndex !== null) openFile(row.fileIndex); }

// ===== detail panel ======================================================
function scrollToDetail() { byId("detail-panel").scrollIntoView({ behavior: "smooth", block: "nearest" }); }
function openFile(fileIndex) { selectFile(fileIndex, null); scrollToDetail(); }
function renderDetailMeta(fileEntry) {
  const meta = byId("detail-meta"); clear(meta);
  for (const [label, value, over] of canonicalMetricRows(fileEntry)) {
    meta.append(el("span", { class: "k" }, label), el("span", { class: "v" + (over ? " cell-over" : "") }, value));
  }
}
function renderDetailViolations(fileEntry) {
  const violationsBox = byId("detail-violations"); clear(violationsBox);
  if ((fileEntry.violations || []).length) {
    violationsBox.append(el("ul", { class: "violation-list" },
      ...fileEntry.violations.map((violation) => el("li", null, violation.message))));
  }
  if (fileEntry.error) violationsBox.append(el("p", { class: "violation-list" }, `Analysis error: ${fileEntry.error}`));
}
function renderDetailFunctions(fileEntry, fileIndex) {
  const rows = (fileEntry.functions || []).map((fn) => fnRow(fn, fileEntry, fileIndex));
  const cols = withBarScales([COL.name, COL.line, COL.cyc, COL.cog, COL.volume, COL.difficulty], rows);
  renderSortableTable(byId("function-table"), cols, rows);
}
function selectFile(fileIndex, tileNode) {
  state.selectedIndex = fileIndex;
  markSelectedTile(fileIndex, tileNode);
  const fileEntry = files[fileIndex];
  byId("detail-section").hidden = false;
  byId("detail-placeholder").hidden = true;
  byId("detail-body").hidden = false;
  byId("detail-path").textContent = `${fileEntry.path} (${fileEntry.language})`;
  renderDetailMeta(fileEntry);
  renderDetailViolations(fileEntry);
  renderDetailFunctions(fileEntry, fileIndex);
}

// ===== functions to simplify =============================================
// Every function with a complexity value, highest pressure first; functions
// in a language with no complexity gate follow, ordered by their raw maximum.
function collectToSimplify() {
  const rows = [];
  files.forEach((fileEntry, index) => {
    for (const fn of fileEntry.functions || []) {
      const row = fnRow(fn, fileEntry, index);
      const values = [row.cyclomatic_complexity, row.cognitive_complexity].filter((v) => v !== null);
      if (values.length) rows.push({ ...row, pressure: fnPressure(row), score: Math.max(...values) });
    }
  });
  rows.sort((a, b) => (b.pressure ?? -1) - (a.pressure ?? -1) || b.score - a.score || a.path.localeCompare(b.path));
  return rows;
}
function renderToSimplify() {
  byId("simplify-section").hidden = !isShown("complexity");
  const all = collectToSimplify(), rows = all.slice(0, 50);
  byId("simplify-total").textContent = topCountLabel(all.length, 50);
  const cols = withBarScales([COL.pressure, COL.name, COL.path, COL.line, COL.cyc, COL.cog, COL.volume], rows);
  renderSortableTable(byId("simplify-table"), cols, rows, openRowFile);
}

// ===== what moved (baseline dumbbell) ====================================
const SHORT_METRIC = { cyclomatic_complexity: "cyc", cognitive_complexity: "cog" };
function movedLabel(entry) {
  return Object.entries(SHORT_METRIC).filter(([k]) => entry.deltas[k])
    .map(([k, s]) => `${s} ${fmt(entry.deltas[k].old)} → ${fmt(entry.deltas[k].new)}`).join(" · ");
}
// Old and new pressure for one moved function: current metrics from files[],
// old ones from the comparison's deltas where a metric changed.
function movedPressures(entry, language, fn) {
  const now = { language }, was = { language };
  for (const k of FN_PRESSURE_METRICS) {
    now[k] = fn.metrics[k] ?? null;
    was[k] = entry.deltas[k] ? entry.deltas[k].old : now[k];
  }
  return [fnPressure(was), fnPressure(now)];
}
function movedRow(entry) {
  const f = fileByPath.get(entry.path);
  const fn = f ? (f.functions || []).find((x) => x.name === entry.name) : null;
  if (!fn) return null;
  const [p0, p1] = movedPressures(entry, f.language, fn);
  if (p0 == null || p1 == null) return null;
  return { entry, p0, p1, fileIndex: indexByPath.get(entry.path) ?? null, label: movedLabel(entry) };
}
const DUMBBELL = { W: 960, rowH: 24, left: 330, right: 190, top: 26, r: 4.5 };
function drawDumbbellAxis(svg, x, maxP, H) {
  for (let p = 0.5; p <= maxP; p += 0.5) {
    const thresh = p === 1;
    svg.append(svgEl("line", { class: thresh ? "db-thresh" : "db-grid", x1: x(p), x2: x(p), y1: DUMBBELL.top - 6, y2: H - 8 }));
    svg.append(svgEl("text", { class: "db-tick", x: x(p), y: DUMBBELL.top - 10, "text-anchor": "middle" },
      thresh ? "threshold" : `${p}×`));
  }
}
function drawDumbbellRow(svg, r, y, x) {
  const g = svgEl("g", { class: "db-row", "data-sev": r.p1 > r.p0 ? "bad" : "good" });
  const name = svgEl("text", { class: "db-name", x: DUMBBELL.left - 14, y: y + 3.5, "text-anchor": "end" });
  name.append(svgEl("tspan", null, r.entry.name), svgEl("tspan", { class: "db-file" }, `  ${baseName(r.entry.path)}:${r.entry.line}`));
  g.append(name,
    svgEl("line", { class: "db-link", x1: x(r.p0), x2: x(r.p1), y1: y, y2: y }),
    svgEl("circle", { class: "db-old", cx: x(r.p0), cy: y, r: DUMBBELL.r }),
    svgEl("circle", { class: "db-new", cx: x(r.p1), cy: y, r: DUMBBELL.r }),
    svgEl("text", { class: "db-label", x: DUMBBELL.W - DUMBBELL.right + 16, y: y + 3.5 }, r.label),
    svgEl("title", null, `${r.entry.path}:${r.entry.line} — ${r.label}`));
  if (r.fileIndex !== null) g.addEventListener("click", () => openFile(r.fileIndex));
  svg.append(g);
}
// One row per moved function: a hollow dot at the old pressure, a filled one
// at the new, joined by a line; the 1× line is the threshold.
function drawDumbbell(svg, rows) {
  clear(svg);
  const H = DUMBBELL.top + rows.length * DUMBBELL.rowH + 8;
  svg.setAttribute("viewBox", `0 0 ${DUMBBELL.W} ${H}`);
  const maxP = Math.max(1.25, ...rows.map((r) => Math.max(r.p0, r.p1))) * 1.08;
  const x = (p) => DUMBBELL.left + (p / maxP) * (DUMBBELL.W - DUMBBELL.left - DUMBBELL.right);
  drawDumbbellAxis(svg, x, maxP, H);
  rows.forEach((r, i) => drawDumbbellRow(svg, r, DUMBBELL.top + (i + 0.5) * DUMBBELL.rowH, x));
}
// Shown when a comparison exists and Complexity is shown; the cached
// comparison rides along on every run, so an empty implicit one stays hidden.
function renderMovedChart() {
  const moved = baseline ? baseline.regressions.concat(baseline.improvements) : [];
  const show = Boolean(baseline) && isShown("complexity") && !(baseline.implicit && !moved.length);
  byId("regressions-section").hidden = !show;
  if (!show) return;
  byId("regressions-heading").textContent = `What moved vs ${baselineName} `;
  byId("regressions-count").textContent = topCountLabel(moved.length, 30);
  const rows = moved.map(movedRow).filter(Boolean).sort((a, b) => (b.p1 - b.p0) - (a.p1 - a.p0)).slice(0, 30);
  const svg = byId("dumbbell");
  if (!rows.length) { clear(svg); svg.setAttribute("viewBox", "0 0 960 60"); emptyNote(svg, "Nothing moved."); return; }
  drawDumbbell(svg, rows);
}
