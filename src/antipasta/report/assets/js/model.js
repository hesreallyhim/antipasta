// Snapshot access, the metric taxonomy, project[] buckets, shared mutable
// state, and the format / DOM / tooltip helpers used by every later file.
// html.py concatenates assets/js/*.js in order into one strict-mode closure.

// Old snapshots remain readable, but retired MI never contributes to a view.
const RETIRED_METRIC = "maintainability_index";
function withoutRetiredMetric(metrics) {
  const kept = { ...(metrics || {}) };
  delete kept[RETIRED_METRIC];
  return kept;
}
function activeFile(entry) {
  return { ...entry, metrics: withoutRetiredMetric(entry.metrics),
    functions: (entry.functions || []).map((fn) => ({ ...fn, metrics: withoutRetiredMetric(fn.metrics) })),
    classes: (entry.classes || []).map((cls) => ({ ...cls, metrics: withoutRetiredMetric(cls.metrics) })),
    violations: (entry.violations || []).filter((v) => v.type !== RETIRED_METRIC) };
}
const DATA = window.ANTIPASTA_DATA || {};
const files = (DATA.files || []).map(activeFile);
const fileByPath = new Map(files.map((f) => [f.path, f]));
const indexByPath = new Map(files.map((f, i) => [f.path, i]));
const coverage = Object.fromEntries(Object.entries(DATA.language_coverage || {})
  .map(([language, metrics]) => [language, metrics.filter((key) => key !== RETIRED_METRIC)]));
const project = (DATA.project || []).map((entry) => ({ ...entry,
  metrics: (entry.metrics || []).filter((m) => m.type !== RETIRED_METRIC),
  violations: (entry.violations || []).filter((v) => v.type !== RETIRED_METRIC) }));
const summary = DATA.summary || {};
const totalFiles = summary.total_files ?? files.length;
const baseline = DATA.baseline || null;
const baselineAddedFiles = new Set(baseline ? baseline.files_added : []);
function languageOfPath(p) { const f = fileByPath.get(p); return f ? f.language : ""; }
// "the previous run" for the cached comparison, "baseline <file>" when pinned.
function describeBaseline() {
  if (!baseline) return "";
  return baseline.implicit ? "the previous run" : `baseline ${baseline.label}`;
}
const baselineName = describeBaseline();

// Mutable state shared across files. A pinned --baseline opens in delta view;
// the cached previous run is only offered as a toggle.
const state = {
  focus: new Set(), // CATS ids the reader chose to show; empty = everything
  baselineMode: Boolean(baseline) && !baseline.implicit,
  selectedIndex: null, // files[] index open in the detail panel
};
function comparing() { return state.baselineMode && Boolean(baseline); }
function isShown(catId) { return state.focus.size === 0 || state.focus.has(catId); }
// The one selected category, or null: views that only make sense one at a time key off this.
function soloCat() { return state.focus.size === 1 ? [...state.focus][0] : null; }
function shownViolations(f) { return (f.violations || []).filter((v) => isShown(categoryOf(v.type))); }

const CANONICAL_METRICS = [
  "cyclomatic_complexity", "cognitive_complexity",
  "halstead_volume", "halstead_difficulty", "halstead_effort",
  "halstead_time", "halstead_bugs", "lines_of_code",
  "logical_lines_of_code", "source_lines_of_code", "comment_lines",
  "blank_lines",
];
const PRESSURE_METRIC = "pressure";
// Deltas and directory maxima have no composite; pressure reads as cyclomatic there.
function concreteMetric(key) { return key === PRESSURE_METRIC ? "cyclomatic_complexity" : key; }

// ===== metric categories =================================================
// The Category column of docs/supported_metrics.md, mirrored by
// core/model/taxonomy.py; test_dashboard_taxonomy.py parses these two
// literals, so keep their shape. `needs` explains an empty bucket.
const CATS = [
  { id: "loc", name: "Lines of code", src: "files" },
  { id: "complexity", name: "Complexity", src: "files · thresholds" },
  { id: "solid", name: "SOLID", src: "files · project" },
  { id: "maintainability", name: "Maintainability", src: "files · project" },
  { id: "test", name: "Test quality", src: "coverage · git", needs: "a coverage.py artifact or git history" },
  { id: "vcs", name: "VCS", src: "git history", needs: "mined git history" },
  { id: "experimental", name: "Experimental", src: "project",
    needs: "an experimental config block or --experimental" },
];
const CAT_BY_ID = Object.fromEntries(CATS.map((c) => [c.id, c]));

const METRIC_CAT = {
  lines_of_code: "loc", logical_lines_of_code: "loc", source_lines_of_code: "loc",
  comment_lines: "loc", blank_lines: "loc",
  cyclomatic_complexity: "complexity", halstead_volume: "complexity", halstead_difficulty: "complexity",
  halstead_effort: "complexity", halstead_time: "complexity", halstead_bugs: "complexity",
  function_statements: "complexity", cognitive_complexity: "complexity", function_arity: "complexity",
  message_chain_depth: "solid", boolean_flag_parameters: "solid", global_state_reach: "solid",
  lack_of_cohesion: "solid", weighted_methods_per_class: "solid", coupling_between_objects: "solid",
  depth_of_inheritance_tree: "solid", number_of_children: "solid", directory_children: "solid",
  efferent_coupling: "solid", afferent_coupling: "solid", instability: "solid", dependency_cycles: "solid",
  stable_dependencies_violations: "solid", deferred_imports: "solid", abstractness: "solid",
  distance_from_main_sequence: "solid", dependency_inversion: "solid", layering_violations: "solid",
  single_responsibility_index: "solid",
  marker_density: "maintainability", comment_density: "maintainability", naming_antipatterns: "maintainability",
  duplication_ratio: "maintainability", clone_occurrences: "maintainability",
  hotspot: "maintainability",
  assertions_per_test: "test", mock_call_assertions: "test", big_literal_assertions: "test",
  test_churn_ratio: "test", co_churn_multiplicity: "test", suite_redundancy_index: "test", blast_radius: "test",
  code_churn: "vcs", change_coupling: "vcs",
  expression_flatness: "experimental", pipeline_linearity: "experimental",
  narrative_mixed_functions: "experimental", narrator_budget_exceeded: "experimental",
  computer_budget_exceeded: "experimental", step_down_ordering: "experimental", name_clarity: "experimental",
};
function categoryOf(metricKey) { return METRIC_CAT[metricKey] || null; }

// ===== format helpers ====================================================
function metricLabel(key) {
  if (key === PRESSURE_METRIC) return "Pressure (composite)";
  const text = String(key).replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
function fmt(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  if (Math.abs(value) >= 1000) return Math.round(value).toLocaleString();
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
}
function fmtDelta(value) {
  if (value === null || value === undefined) return "—";
  const text = fmt(Math.abs(value));
  return value >= 0 ? `+${text}` : `−${text}`;
}
function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
function mean(values) { return values.length ? values.reduce((a, x) => a + x, 0) / values.length : null; }
function baseName(p) { return String(p).split("/").pop(); }
function plural(n, word) { return `${n} ${word}${n === 1 ? "" : "s"}`; }
// "N over threshold": the count of measurements past their configured threshold.
function overThreshold(n) { return `${n} over threshold`; }
function topCountLabel(total, cap) { return total > cap ? `(top ${cap} of ${total})` : `(${total})`; }

// ===== DOM helpers =======================================================
// el("div", { class: "x" }, "text", childNode, ...): null / false children are skipped.
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  for (const c of children) if (c != null && c !== false) node.append(c);
  return node;
}
const SVGNS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs, text) {
  const node = document.createElementNS(SVGNS, tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}
function emptyNote(svg, text) { svg.append(svgEl("text", { class: "empty-note", x: 24, y: 40 }, text)); }
function chip(text, cls) { return el("span", { class: "chip" + (cls ? ` ${cls}` : "") }, text); }
function clear(node) { while (node && node.firstChild) node.removeChild(node.firstChild); }
function byId(id) { return document.getElementById(id); }
function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// ===== tooltip ===========================================================
const tooltip = byId("tooltip");
function ttRow(table, label, value, over) {
  table.append(el("tr", null, el("td", null, label), el("td", over ? { class: "over" } : null, value)));
}
function positionTooltip(event) {
  const pad = 14, rect = tooltip.getBoundingClientRect();
  let x = event.clientX + pad, y = event.clientY + pad;
  if (x + rect.width > window.innerWidth - 8) x = event.clientX - rect.width - pad;
  if (y + rect.height > window.innerHeight - 8) y = event.clientY - rect.height - pad;
  tooltip.style.left = `${Math.max(4, x)}px`;
  tooltip.style.top = `${Math.max(4, y)}px`;
}
// Replace the tooltip with a path line plus `parts` (falsy entries skipped) at the cursor.
function openTooltip(event, path, parts) {
  clear(tooltip);
  tooltip.append(el("div", { class: "tt-path" }, path));
  for (const p of parts) if (p) tooltip.append(p);
  tooltip.hidden = false;
  positionTooltip(event);
}
function hideTooltip() { tooltip.hidden = true; }

// ===== project[] buckets =================================================
function bucketProject() {
  const out = Object.fromEntries(CATS.map((c) => [c.id, []]));
  for (const row of project) {
    for (const m of row.metrics || []) {
      const bucket = out[METRIC_CAT[m.type]];
      if (bucket) bucket.push({ subject: row.subject, type: m.type, value: m.value,
        details: m.details, line: m.line_number, fn: m.function_name });
    }
  }
  return out;
}
const buckets = bucketProject();
function bucketByType(bucket, type) { return bucket.filter((u) => u.type === type); }
function valuesOf(bucket, type) {
  return bucketByType(bucket, type).map((u) => u.value).filter((v) => v !== null && v !== undefined);
}
// The `limit` largest units of one type, optionally only those above `floor`.
function topUnits(bucket, type, limit, floor = -Infinity) {
  return bucketByType(bucket, type).filter((u) => u.value != null && u.value > floor)
    .sort((a, b) => b.value - a.value).slice(0, limit);
}
function solidMetric(subject, type) {
  for (const u of buckets.solid) if (u.subject === subject && u.type === type) return u.value;
  return null;
}
// One {s, x: instability, y: abstractness} point per module with both metrics.
function mainSeqPoints() {
  const by = {};
  for (const u of buckets.solid) {
    if (u.type !== "instability" && u.type !== "abstractness") continue;
    (by[u.subject] = by[u.subject] || {})[u.type] = u.value;
  }
  return Object.entries(by).map(([s, o]) => ({ s, x: o.instability, y: o.abstractness }))
    .filter((p) => p.x != null && p.y != null);
}
// Every metric key measured in this run; file-level only unless `withFunctions`.
function measuredMetricKeys(withFunctions) {
  const seen = new Set();
  for (const f of files) {
    for (const k of Object.keys(f.metrics)) seen.add(k);
    if (withFunctions) for (const fn of [...(f.functions || []), ...(f.classes || [])]) for (const k of Object.keys(fn.metrics)) seen.add(k);
  }
  return seen;
}
