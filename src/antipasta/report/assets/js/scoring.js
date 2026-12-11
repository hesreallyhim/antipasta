// Gates, pressure / badness, per-category unit pressures and health scores,
// severity tiers, grades and the severity-badge builder.

// ===== gates =============================================================
// Snapshot "gates" carries the per-language gates in force; older snapshots
// only have the global "thresholds" defaults. All lookups go through gateFor().
const legacyThresholds = DATA.thresholds || {};
const GATE_VIOLATED = {
  "<=": (v, t) => v > t, "<": (v, t) => v >= t,
  ">=": (v, t) => v < t, ">": (v, t) => v <= t,
  "==": (v, t) => v !== t, "!=": (v, t) => v === t,
};
function gateFromComparison(entry) {
  if (!entry || !GATE_VIOLATED[entry.comparison] || !Number.isFinite(entry.threshold)) return null;
  const c = entry.comparison;
  const direction = c.startsWith("<") ? "max" : c.startsWith(">") ? "min" : "exact";
  return { threshold: entry.threshold, comparison: c, direction };
}
function gateViolated(value, gate) {
  return Number.isFinite(value) && Boolean(gate) && GATE_VIOLATED[gate.comparison](value, gate.threshold);
}
// A violated constraint always has pressure > 1, including strict boundaries.
// Zero/negative bounds use a unit-normalized distance; equality uses distance
// from the required value and inequality has no meaningful proximity scale.
function gatePressure(value, gate) {
  if (!Number.isFinite(value) || !gate) return null;
  const T = gate.threshold, c = gate.comparison;
  if (c === "!=") return gateViolated(value, gate) ? 1.5 : 0;
  if (T === 0) return gateViolated(value, gate) ? 1 + Math.max(Math.abs(value), 0.01) : 0;
  const raw = directionalPressure(value, gate);
  return gateViolated(value, gate) ? Math.max(1.01, Math.min(raw, Number.MAX_VALUE)) : clamp(raw, 0, 1);
}
function directionalPressure(value, gate) {
  const T = gate.threshold, scale = Math.max(Math.abs(T), 1);
  if (gate.comparison === "==") return value === T ? 0 : 1 + Math.abs(value - T) / scale;
  if (gate.direction === "min") return T > 0 && value > 0 ? T / value : 1 + (T - value) / scale;
  return T > 0 ? value / T : 1 + (value - T) / scale;
}
function normalizeGates(raw) {
  if (!raw || !raw.languages) return null;
  const out = {};
  for (const [lang, gates] of Object.entries(raw.languages)) {
    out[lang] = {};
    for (const [metric, entry] of Object.entries(gates)) {
      const g = gateFromComparison(entry);
      if (g) out[lang][metric] = g;
    }
  }
  return out;
}
const GATES = normalizeGates(DATA.gates);
function gateFor(metricKey, language) {
  if (metricKey === RETIRED_METRIC) return null;
  if (GATES) { const byLang = GATES[language]; return (byLang && byLang[metricKey]) || null; }
  const th = legacyThresholds[metricKey];
  return th ? gateFromComparison({ ...th, comparison: th.comparison || (th.direction === "min" ? ">=" : "<=") }) : null;
}

// ===== health tunables ===================================================
const HEALTH_WEIGHTS = { complexity: .34, solid: .24, maintainability: .18, loc: .12, experimental: .12, test: .12, vcs: .12 };
const SEV_W = { viol: 0.55, prox: 0.30, excess: 0.15 };
const PROX_LO = 0.70, PROX_HI = 1.00;
const SOFT = {
  // SRI is zero for cohesive classes; above the cap means a heavy split.
  source_lines_of_code: 1000, single_responsibility_index: 3,
  depth_of_inheritance_tree: 5, name_clarity_floor: 0.60,
  distance_tolerance: 0.50,
};
// File-level Halstead metrics contribute to Complexity only where a gate is in force.
const HALSTEAD_FILE_METRICS = ["halstead_volume", "halstead_difficulty", "halstead_effort"];
// Metrics where a higher value is better (mirrors taxonomy.DIRECTIONS).
const HIGHER_IS_BETTER = new Set([
  "name_clarity", "step_down_ordering", "expression_flatness", "pipeline_linearity",
]);

// ===== severity + grades =================================================
const SEV = {
  good: { glyph: "●", word: "Healthy" },
  warn: { glyph: "▲", word: "Watch" },
  bad: { glyph: "■", word: "Critical" },
  none: { glyph: "—", word: "n/a" },
};
function tier(h) {
  if (h === null || h === undefined) return "none";
  if (h >= 85) return "good";
  if (h >= 70) return "warn";
  return "bad";
}
// "bad" above badAbove, "warn" above warnAbove, else "good".
function sevAbove(value, warnAbove, badAbove) {
  return value > badAbove ? "bad" : value > warnAbove ? "warn" : "good";
}
// Distance from the main sequence as the graph and plots color it...
function distSeverity(d) { return d == null ? "none" : sevAbove(d, 0.3, SOFT.distance_tolerance); }
// ...and as the fix list and architecture watchlist rank it.
function distRankSeverity(d) { return d > SOFT.distance_tolerance ? (d >= 0.9 ? "bad" : "warn") : "good"; }
// A file's tier from its violation count and composite pressure.
function fileSeverity(vc, p) {
  if (!(vc > 0 || p > 1)) return "good";
  return p > 1.3 || vc > 3 ? "bad" : "warn";
}
const GRADE_BANDS = [
  [97, "A+"], [93, "A"], [90, "A-"], [87, "B+"], [83, "B"], [80, "B-"],
  [77, "C+"], [73, "C"], [70, "C-"], [67, "D+"], [63, "D"], [60, "D-"],
];
function grade(h) {
  if (h === null || h === undefined) return "—";
  for (const [lo, g] of GRADE_BANDS) if (h >= lo) return g;
  return "F";
}
// <span class=shape>glyph</span> + text, as the status / grade badges show a tier.
function sevParts(t, text) { return [el("span", { class: "shape" }, SEV[t].glyph), text]; }
function sevBadge(attrs, t, text) { return el("span", attrs, ...sevParts(t, text)); }
function statusBadge(t) { return sevBadge({ class: "status" }, t, SEV[t].word); }

// ===== pressure / badness ================================================
// Direction for a metric on a file: its gate if one is in force, else the static policy.
function metricDirection(metricKey, language) {
  const g = gateFor(metricKey, language);
  if (g) return g.direction;
  return HIGHER_IS_BETTER.has(metricKey) ? "min" : "max";
}
// The one gate a legend can quote: null when languages disagree or nothing is gated.
function sharedGate(metricKey) {
  const seen = new Map();
  for (const lang of Object.keys(coverage)) {
    const g = gateFor(metricKey, lang);
    if (g) seen.set(`${g.comparison}:${g.threshold}`, g);
  }
  return { gate: seen.size === 1 ? [...seen.values()][0] : null, mixed: seen.size > 1 };
}
function pressure(value, T, dir) {
  if (value === null || value === undefined) return null;
  if (dir === "min") return value > 0 ? T / value : 2.0;
  return T > 0 ? value / T : null;
}
const relativeScale = {};
function relScale(metricKey, quantile = 0.9) {
  const cacheKey = `${metricKey}@${quantile}`;
  if (!(cacheKey in relativeScale)) {
    const values = files.map((f) => f.metrics[metricKey])
      .filter((v) => v !== undefined && v !== null).sort((a, b) => a - b);
    relativeScale[cacheKey] = values.length
      ? values[Math.min(values.length - 1, Math.floor(values.length * quantile))] : 0;
  }
  return relativeScale[cacheKey];
}
// Pressure against the file's gate; ungated metrics fall back to a relative
// scale (90th percentile, or the 10th for higher-is-better metrics).
function badness(metricKey, value, language) {
  const g = gateFor(metricKey, language);
  if (g) return gatePressure(value, g);
  if (HIGHER_IS_BETTER.has(metricKey)) {
    const floor = relScale(metricKey, 0.1);
    return value <= 0 ? 1.5 : floor > 0 ? Math.min(1.5, floor / value) : 0;
  }
  const scale = relScale(metricKey);
  return scale > 0 ? value / scale : 0;
}
function isOverThreshold(metricKey, value, language) {
  if (value === undefined || value === null) return false;
  const g = gateFor(metricKey, language);
  if (!g) return false;
  return gateViolated(value, g);
}
// Largest badness over a file's metrics; keep(key, "file" | "fn") picks which
// file and function metrics count. null when none qualified.
function maxBadness(fileEntry, keep) {
  let mx = 0, seen = false;
  const consider = (scope) => ([k, v]) => {
    if (v == null || !keep(k, scope)) return;
    seen = true; mx = Math.max(mx, badness(k, v, fileEntry.language));
  };
  Object.entries(fileEntry.metrics).forEach(consider("file"));
  for (const fn of [...(fileEntry.functions || []), ...(fileEntry.classes || [])]) Object.entries(fn.metrics).forEach(consider("fn"));
  return seen ? mx : null;
}
const CANONICAL_SET = new Set(CANONICAL_METRICS);
const FN_PRESSURE_METRICS = new Set(["cyclomatic_complexity", "cognitive_complexity"]);
// Composite per-file pressure across canonical file + function metrics of the shown categories.
function filePressure(fileEntry) {
  return maxBadness(fileEntry, (k, scope) => isShown(categoryOf(k)) &&
    (gateFor(k, fileEntry.language) ? (scope === "file" || !INFORMATIONAL_FUNCTION_METRICS.has(k))
      : (scope === "file" ? CANONICAL_SET : FN_PRESSURE_METRICS).has(k)));
}
// The same, restricted to one category (the treemap when focused on that bucket).
function filePressureForCat(fileEntry, catId) {
  return maxBadness(fileEntry, (k) => categoryOf(k) === catId);
}
function fileRisk(f) { return { vc: shownViolations(f).length, p: filePressure(f) || 0 }; }
// Measurements over threshold in the shown categories, and the files they touch.
function violationTotals() {
  let total = 0, affected = 0;
  for (const f of files) { const n = shownViolations(f).length; total += n; if (n) affected++; }
  return { total, affected, within: totalFiles - affected };
}
// File carrying the most violations, tie-broken by composite pressure.
function topHotspot() {
  let best = null;
  files.forEach((f, i) => {
    const cand = { i, file: f, ...fileRisk(f) };
    if (!best || cand.vc > best.vc || (cand.vc === best.vc && cand.p > best.p)) best = cand;
  });
  return best;
}
// [label, formatted value, over gate] for each canonical metric the file has.
function canonicalMetricRows(f) {
  return CANONICAL_METRICS.filter((k) => k in f.metrics)
    .map((k) => [metricLabel(k), fmt(f.metrics[k]), isOverThreshold(k, f.metrics[k], f.language)]);
}

// ===== per-category unit pressures + health ==============================
function countUnits(bucket, types) {
  // Each metric here is a count of functions or modules: > 0 is over threshold.
  const P = [];
  for (const t of types) for (const v of valuesOf(bucket, t)) P.push(v > 0 ? 1.5 : 0.2);
  return P;
}
function fileComplexityUnits(f) {
  const P = [];
  for (const k of HALSTEAD_FILE_METRICS) {
    const g = gateFor(k, f.language);
    if (f.metrics[k] == null || !g) continue;
    P.push(gatePressure(f.metrics[k], g));
  }
  return P;
}
// Per-function pressure against the gate of the function's language; an
// ungated language contributes no signal rather than a made-up threshold.
function fnMetricUnits(metricKey) {
  const P = [];
  for (const f of files) {
    const g = gateFor(metricKey, f.language);
    if (!g) continue;
    for (const fn of f.functions || []) {
      const v = fn.metrics[metricKey];
      if (v != null) P.push(gatePressure(v, g));
    }
  }
  return P;
}
// Lines of code: a configured lines_of_code gate wins; otherwise the SLOC soft cap.
function locUnits() {
  return files.map((f) => {
    const g = gateFor("lines_of_code", f.language);
    if (g && f.metrics.lines_of_code != null) return gatePressure(f.metrics.lines_of_code, g);
    if (f.metrics.source_lines_of_code == null) return null;
    return pressure(f.metrics.source_lines_of_code, SOFT.source_lines_of_code, "max");
  });
}
function complexityUnits() { // cyclomatic + cognitive (function) + file-level Halstead
  const P = fnMetricUnits("cyclomatic_complexity").concat(fnMetricUnits("cognitive_complexity"));
  for (const f of files) P.push(...fileComplexityUnits(f));
  return P;
}
function solidUnits() { // main-sequence distance + inheritance depth + SDV + SRI
  const b = buckets.solid, P = [];
  for (const v of valuesOf(b, "distance_from_main_sequence")) P.push(pressure(v, SOFT.distance_tolerance, "max"));
  for (const v of valuesOf(b, "depth_of_inheritance_tree")) P.push(pressure(v, SOFT.depth_of_inheritance_tree, "max"));
  for (const v of valuesOf(b, "single_responsibility_index")) P.push(pressure(v, SOFT.single_responsibility_index, "max"));
  return P.concat(countUnits(b, ["stable_dependencies_violations"]));
}
function maintainabilityUnits() { // Existing naming checks; no replacement composite for MI.
  return countUnits(buckets.maintainability, ["naming_antipatterns"]);
}
function experimentalUnits() { // name clarity floor + narrative counts
  const b = buckets.experimental, P = [];
  for (const v of valuesOf(b, "name_clarity")) P.push(v > 0 ? SOFT.name_clarity_floor / v : 2.0);
  return P.concat(countUnits(b,
    ["narrative_mixed_functions", "narrator_budget_exceeded", "computer_budget_exceeded"]));
}
function categoryHealth(P) {
  const units = P.filter((p) => p !== null && p !== undefined);
  const n = units.length;
  if (n === 0) return { health: null, n: 0 };
  const violationRate = units.filter((p) => p > 1).length / n;
  const proximity = units.reduce((s, p) => s + clamp((p - PROX_LO) / (PROX_HI - PROX_LO), 0, 1), 0) / n;
  const highestExcess = clamp(Math.max(...units) - 1, 0, 1);
  const severity = clamp(SEV_W.viol * violationRate + SEV_W.prox * proximity + SEV_W.excess * highestExcess, 0, 1);
  return { health: Math.round(100 * (1 - severity)), n };
}

const UNIT_FN = {
  loc: locUnits, complexity: complexityUnits, solid: solidUnits,
  maintainability: maintainabilityUnits, experimental: experimentalUnits,
};
// Categories with measurements of any kind (file, function or project rows),
// scored or not: an ungated bucket still has numbers to show and can be focused.
function measuredCategories() {
  const seen = new Set();
  for (const k of measuredMetricKeys(true)) { const c = categoryOf(k); if (c) seen.add(c); }
  for (const [cat, bucket] of Object.entries(buckets)) if (bucket.length) seen.add(cat);
  return seen;
}
const MEASURED = measuredCategories();
function hasData(catId) { return MEASURED.has(catId); }
const INFORMATIONAL_FUNCTION_METRICS = new Set([
  "halstead_volume", "halstead_difficulty", "halstead_effort", "halstead_time", "halstead_bugs",
]);
function configuredCategoryUnits(catId) {
  const P = [];
  const add = (metrics, lookup, scoped = false) => {
    for (const [key, value] of Object.entries(metrics)) {
      if (categoryOf(key) !== catId || (scoped && INFORMATIONAL_FUNCTION_METRICS.has(key))) continue;
      const gate = lookup(key);
      if (gate && value != null) P.push(gatePressure(value, gate));
    }
  };
  for (const f of files) {
    const lookup = (key) => gateFor(key, f.language);
    add(f.metrics, lookup);
    for (const row of [...(f.functions || []), ...(f.classes || [])]) add(row.metrics, lookup, true);
  }
  for (const row of project) {
    for (const metric of row.metrics || []) {
      add({ [metric.type]: metric.value }, (key) => gateFromComparison(DATA.gates?.project?.[key]));
    }
  }
  return P;
}
function computeHealth() {
  const out = {};
  for (const c of CATS) {
    const configured = configuredCategoryUnits(c.id);
    out[c.id] = categoryHealth(configured.length ? configured : UNIT_FN[c.id] ? UNIT_FN[c.id]() : []);
  }
  return out;
}
const HEALTH = computeHealth();

// Weighted mean of the shown, scored categories; recomputed when the selection changes.
function overallHealth() {
  let wsum = 0, acc = 0;
  for (const c of CATS) {
    const h = HEALTH[c.id].health;
    if (h === null || !isShown(c.id)) continue;
    wsum += HEALTH_WEIGHTS[c.id]; acc += HEALTH_WEIGHTS[c.id] * h;
  }
  return wsum > 0 ? Math.round(acc / wsum) : null;
}
let OVERALL = overallHealth();
