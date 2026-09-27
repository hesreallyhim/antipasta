// Gauges, the top bar, hero, KPI strip, "where to start", the distribution
// strip, the category grid with its drill and the architecture watchlist.

// ===== SVG gauge / dial builders =========================================
function arcPath(cx, cy, r, a0, a1) {
  // angles in radians, 0 at 12 o'clock, clockwise positive.
  const p = (a) => [cx + r * Math.sin(a), cy - r * Math.cos(a)];
  const [x0, y0] = p(a0), [x1, y1] = p(a1);
  const large = (a1 - a0) > Math.PI ? 1 : 0;
  return `M${x0.toFixed(2)},${y0.toFixed(2)} A${r},${r} 0 ${large} 1 ${x1.toFixed(2)},${y1.toFixed(2)}`;
}
// 270° gauge, ring style. health null -> track only + neutral.
function drawGauge(svg, health, opts) {
  clear(svg);
  const o = opts || {};
  const cx = 50, cy = 50, r = o.r || 40, w = o.w || 9;
  const span = (270 * Math.PI) / 180, start = -span / 2;
  const col = cssVar("--sev-" + tier(health));
  svg.appendChild(svgEl("path", {
    d: arcPath(cx, cy, r, start, start + span), fill: "none",
    stroke: cssVar("--line"), "stroke-width": w, "stroke-linecap": "round",
  }));
  const frac = health === null ? 0 : clamp(health / 100, 0, 1);
  if (frac > 0) {
    svg.appendChild(svgEl("path", {
      class: "gauge-arc", d: arcPath(cx, cy, r, start, start + span * frac), fill: "none",
      stroke: col, "stroke-width": w, "stroke-linecap": "round",
    }));
  }
}
// full-circle ring (0..1 depletion), for the hotspot KPI.
function drawRing(svg, frac, t) {
  clear(svg);
  const cx = 24, cy = 24, r = 18, w = 5;
  const col = cssVar("--sev-" + t);
  svg.setAttribute("viewBox", "0 0 48 48");
  svg.appendChild(svgEl("circle", { cx, cy, r, fill: "none", stroke: cssVar("--line"), "stroke-width": w }));
  const f = clamp(frac, 0, 1);
  if (f > 0.001) {
    const span = 2 * Math.PI * 0.999;
    svg.appendChild(svgEl("path", {
      class: "k-ring-arc", d: arcPath(cx, cy, r, -Math.PI, -Math.PI + span * f),
      fill: "none", stroke: col, "stroke-width": w, "stroke-linecap": "round",
    }));
  }
}
const HERO_GAUGE = { r: 40, w: 10 };
function drawHeroGauge() { drawGauge(byId("overall-gauge"), OVERALL, HERO_GAUGE); }

// ===== top bar ===========================================================
function metaLine() {
  let text = `${DATA.root} · ${plural(files.length, "file")} · antipasta v${DATA.tool_version}`
    + ` · schema v${DATA.schema_version} · ${DATA.generated_at}`;
  if (baseline) text += ` · vs ${baselineName}`;
  if (baseline && baseline.generated_at) text += ` (${baseline.generated_at})`;
  return text;
}
function renderSeverityLegend() {
  const leg = byId("sev-legend");
  clear(leg);
  for (const key of ["good", "warn", "bad", "none"]) {
    const s = sevBadge({ class: "sl", "data-sev": key }, key, SEV[key].word);
    s.style.color = "var(--c)";
    leg.append(s);
  }
}
function violationChip(totals) {
  if (!(totals.total > 0)) return chip("nothing over threshold", "ok");
  return chip(`${overThreshold(totals.total)} · ${plural(totals.affected, "file")}`, "alert");
}
function shownNames() { return CATS.filter((c) => state.focus.has(c.id)).map((c) => c.name).join(", "); }
function renderTopbar() {
  byId("meta-line").textContent = metaLine();
  renderSeverityLegend();
  const chips = byId("summary-chips");
  clear(chips);
  chips.append(chip(plural(totalFiles, "file")));
  for (const [lang, count] of Object.entries(summary.files_by_language || {})) chips.append(chip(`${lang}: ${count}`));
  chips.append(violationChip(violationTotals()));
  if (state.focus.size) chips.append(chip(`showing: ${shownNames()}`, "focus"));
  if (baseline) renderBaselineChips(chips);
}
function renderBaselineChips(chips) {
  const added = baseline.files_added.length, removed = baseline.files_removed.length;
  if (added || removed) chips.append(chip(`files +${added} / −${removed}`));
  const regressed = baseline.regressions.length, improved = baseline.improvements.length;
  chips.append(chip(`${regressed} regressed`, regressed > 0 ? "delta-reg" : "ok"));
  if (improved) chips.append(chip(`${improved} improved`, "delta-imp"));
  if (baseline.violations_added > 0) chips.append(chip(`+${baseline.violations_added} newly over threshold`, "alert"));
}

// ===== hero ==============================================================
function renderHeroScore(t) {
  byId("overall-card").dataset.sev = t;
  byId("overall-score").textContent = OVERALL === null ? "n/a" : OVERALL;
  const badge = byId("overall-grade-badge");
  badge.dataset.sev = t;
  clear(badge);
  badge.append(...sevParts(t, ` ${grade(OVERALL)} · ${SEV[t].word}`));
  drawHeroGauge();
}
function heroSummaryBaseline(summary) {
  const reg = baseline.regressions.length, imp = baseline.improvements.length;
  summary.append(
    reg > 0
      ? `Compared to ${baselineName}: ${reg} function${reg === 1 ? "" : "s"} regressed`
        + (imp ? `, ${imp} improved` : "") + `. `
      : `No regressions vs ${baselineName}` + (imp ? ` — ${imp} improved.` : "."));
  if (baseline.violations_added > 0) summary.append(`${baseline.violations_added} newly over threshold.`);
}
function heroSummaryScored(summary, t) {
  const hot = topHotspot();
  const { total: totalV, affected, within } = violationTotals();
  const band = t === "good" ? "A healthy codebase" : t === "warn" ? "A codebase worth watching" : "A codebase under real pressure";
  summary.append(`${band} — ${within} of ${totalFiles} files within thresholds`);
  if (totalV > 0 && hot && hot.vc === totalV) {
    summary.append(`; everything over threshold (${totalV}) is in `, el("code", null, hot.file.path), ".");
  } else if (totalV > 0) {
    summary.append(`; ${overThreshold(totalV)} across ${plural(affected, "file")}.`);
  } else {
    summary.append(" with nothing over threshold.");
  }
}
function renderHeroSummary(t) {
  const summary = byId("hero-summary");
  clear(summary);
  if (comparing()) heroSummaryBaseline(summary);
  else if (OVERALL === null) summary.textContent = "Not enough measured signal to score this codebase.";
  else heroSummaryScored(summary, t);
}
function renderHeroTrend() {
  const lowestCat = CATS.filter((c) => isShown(c.id)).map((c) => ({ c, h: HEALTH[c.id].health }))
    .filter((x) => x.h !== null).sort((a, b) => a.h - b.h)[0];
  byId("hero-trend").textContent = lowestCat
    ? `lowest-scoring area: ${lowestCat.c.name} (${lowestCat.h}/100 · ${grade(lowestCat.h)})`
    : "no measured categories";
}
function renderHero() {
  const t = tier(OVERALL);
  renderHeroScore(t);
  renderHeroSummary(t);
  renderHeroTrend();
}

// ===== KPI strip =========================================================
function kpiCard(lab, val, sub, sev, valAttrs) {
  const c = el("div", { class: "card kpi" },
    el("div", { class: "k-lab" }, lab),
    el("span", { class: "k-val", ...valAttrs }, val),
    el("div", { class: "k-sub" }, sub));
  if (sev) c.dataset.sev = sev;
  return c;
}
function filesKpiCard() {
  const langs = Object.keys(summary.files_by_language || {});
  return kpiCard("Files analyzed", String(totalFiles),
    langs.length ? `${langs.length} language${langs.length === 1 ? "" : "s"}: ${langs.join(", ")}` : "—", null);
}
function deltaViolationsKpiCard() {
  const net = baseline.violations_added;
  const sub = baseline.regressions.length + " regressed · " + baseline.improvements.length + " improved";
  return kpiCard("Δ over threshold vs baseline", (net >= 0 ? "+" : "−") + Math.abs(net), sub,
    net === 0 ? "none" : net > 0 ? "bad" : "good");
}
function thresholdViolationsKpiCard() {
  const { total, affected } = violationTotals();
  return kpiCard("Over threshold", String(total), affected + " of " + totalFiles + " files affected", sevAbove(total, 0, 5));
}
function violationsKpiCard() {
  return comparing() ? deltaViolationsKpiCard() : thresholdViolationsKpiCard();
}
function hotspotKpiCard() {
  const hot = topHotspot();
  if (!hot) return kpiCard("Primary hotspot", "—", "no files", "none");
  const frac = clamp((hot.p - 0.7) / 0.8, 0, 1);
  const st = fileSeverity(hot.vc, hot.p);
  // The ring reads maintainability index only where that gate is in force;
  // otherwise it shows composite pressure, like the tiles.
  const mi = gatedMi(hot.file);
  const card = kpiCard("Primary hotspot", baseName(hot.file.path), overThreshold(hot.vc) + miSuffix(mi), st,
    { style: "font-size:16px;line-height:1.3;white-space:normal;word-break:break-all" });
  card.classList.add("has-ring");
  const ring = svgEl("svg", { class: "k-ring", viewBox: "0 0 48 48" });
  card.append(ring);
  drawRing(ring, mi != null ? clamp(1 - mi / 100, 0, 1) : frac, st);
  card.append(el("div", { class: "k-ringnum" }, mi != null ? String(Math.round(mi)) : `${Math.round(frac * 100)}%`));
  card.style.cursor = "pointer";
  card.addEventListener("click", () => openFile(hot.i));
  return card;
}
function withinThresholdsKpiCard() {
  const { within } = violationTotals();
  const pct = files.length ? Math.round((within / totalFiles) * 100) : 0;
  return kpiCard("Within thresholds", `${pct}%`, `${within} of ${totalFiles} files`,
    pct >= 90 ? "good" : pct >= 70 ? "warn" : "bad");
}
function renderKPIs() {
  const strip = byId("kpi-strip");
  clear(strip);
  strip.append(filesKpiCard(), violationsKpiCard(), hotspotKpiCard(), withinThresholdsKpiCard());
}

// ===== where to start ====================================================
// "2 functions over the cyclomatic threshold, largest _lex at 16", or for a
// file-level metric "lines of code 1,300 (threshold 1,000)".
function stepClause(type, vs) {
  const low = String(vs[0].comparison).startsWith(">");
  const furthest = vs.reduce((a, b) => ((low ? b.value < a.value : b.value > a.value) ? b : a));
  const label = metricLabel(type).toLowerCase();
  if (!furthest.function) return `${label} ${fmt(furthest.value)} (threshold ${fmt(furthest.threshold)})`;
  const lead = vs.length === 1 ? "1 function over the " : `${vs.length} functions over the `;
  const largest = vs.length === 1 ? "" : "largest ";
  return `${lead}${label} threshold, ${largest}${furthest.function} at ${fmt(furthest.value)}`;
}
// What would move the needle for a file: one clause per metric over threshold, most first.
function fileNextStep(f) {
  const by = new Map();
  for (const v of shownViolations(f)) {
    if (!by.has(v.type)) by.set(v.type, []);
    by.get(v.type).push(v);
  }
  const clauses = [...by.entries()].sort((a, b) => b[1].length - a[1].length).map(([t, vs]) => stepClause(t, vs));
  const more = clauses.length > 3 ? ` · +${clauses.length - 3} more` : "";
  return clauses.slice(0, 3).join(" · ") + more;
}
function fileFixItem(f, i) {
  const { vc, p } = fileRisk(f);
  return {
    kind: "file", index: i,
    score: vc * 10 + p, sev: fileSeverity(vc, p), title: f.path,
    why: fileNextStep(f) + miSuffix(gatedMi(f)),
  };
}
function solidFixItem(u, score, sev, why) {
  return { kind: "cat", cat: "solid", score, sev, title: u.subject, why };
}
// Files with something over threshold in the shown categories, plus SOLID outliers when SOLID is shown.
function buildFixList() {
  const items = [];
  files.forEach((f, i) => { if (shownViolations(f).length) items.push(fileFixItem(f, i)); });
  const solid = isShown("solid") ? buckets.solid : [];
  for (const u of topUnits(solid, "distance_from_main_sequence", 2, SOFT.distance_tolerance)) {
    items.push(solidFixItem(u, 5 + u.value * 3, distRankSeverity(u.value),
      `distance from main sequence ${fmt(u.value)} (tolerance ${SOFT.distance_tolerance}); balance its abstractness against its dependents`));
  }
  for (const u of topUnits(solid, "single_responsibility_index", 1, SOFT.single_responsibility_index)) {
    items.push(solidFixItem(u, 4 + u.value / 5, u.value > 10 ? "bad" : "warn",
      `single-responsibility index ${fmt(u.value)} (soft cap ${SOFT.single_responsibility_index}); a candidate for splitting`));
  }
  items.sort((a, b) => b.score - a.score);
  return items.slice(0, 6);
}
// `top` is the first item's score: the bar shows each row's weight relative to
// it, on a square-root scale so a dominant first row does not flatten the rest.
function fixRow(it, top) {
  const fill = el("span", { class: "fx-fill" });
  fill.style.width = `${clamp(Math.sqrt(it.score / top), 0.04, 1) * 100}%`;
  const li = el("li", { class: "fixrow", "data-sev": it.sev },
    el("span", { class: "fx-rank" }),
    el("div", { class: "fx-main" },
      el("div", { class: "fx-title" }, el("code", null, it.title)),
      el("div", { class: "fx-why" }, it.why)),
    el("span", { class: "fx-bar", title: `weight ${fmt(it.score)} of ${fmt(top)}` }, fill),
    statusBadge(it.sev));
  li.addEventListener("click", () => (it.kind === "file" ? openFile(it.index) : setFocus([it.cat])));
  return li;
}
function renderFixList() {
  const ol = byId("fix-list");
  clear(ol);
  const items = buildFixList();
  if (!items.length) {
    const msg = state.focus.size
      ? `Nothing to start on in ${shownNames()}.`
      : "Nothing over threshold and no architecture outliers.";
    ol.append(el("li", { class: "fixempty" }, msg));
    return;
  }
  ol.append(...items.map((it) => fixRow(it, items[0].score)));
}

// ===== distribution strip ================================================
// One dot per unit on a 0..hi axis; a line marks the threshold and dots past
// it take the severity colors. Units: { v, p (pressure or null), title, index? }.
function stripDot(u, i, hi) {
  const dot = el("span", { class: "ds-dot", "data-sev": u.p == null ? "none" : sevAbove(u.p, 1, 1.3), title: u.title });
  const jitter = ((i * 0.618034) % 1) - 0.5; // deterministic golden-ratio spread, −0.5..0.5
  dot.style.left = `${clamp(u.v / hi, 0, 1) * 100}%`;
  dot.style.top = `${50 + jitter * 64}%`;
  if (u.index != null) dot.addEventListener("click", (ev) => { ev.stopPropagation(); openFile(u.index); });
  return dot;
}
function dotStrip(spec) {
  const strip = el("div", { class: "dotstrip" }, el("span", { class: "ds-axis" }), ...spec.units.map((u, i) => stripDot(u, i, spec.hi)));
  if (spec.T != null) {
    const line = el("span", { class: "ds-line" });
    line.style.left = `${clamp(spec.T / spec.hi, 0, 1) * 100}%`;
    strip.append(line);
  }
  const caption = spec.T != null ? `${spec.label} · threshold ${fmt(spec.T)}` : `${spec.label} · no threshold`;
  return el("div", { class: "c-strip" }, strip, el("div", { class: "ml" }, caption));
}
// `hi` defaults to the largest value or 1.2× the threshold, whichever is larger.
function stripSpec(units, T, label, hi) {
  const top = units.reduce((m, u) => Math.max(m, u.v), 0);
  return { units, T, label, hi: hi || Math.max(top, T ? T * 1.2 : 0) || 1 };
}
function fileStrip(key, T, label, hi) {
  const units = [];
  files.forEach((f, index) => {
    const v = f.metrics[key];
    if (v == null) return;
    units.push({ v, index, p: T ? pressure(v, T, metricDirection(key, f.language)) : null, title: `${f.path} · ${fmt(v)}` });
  });
  return stripSpec(units, T, label, hi);
}
function fnStrip(key, label) {
  const units = [];
  files.forEach((f, index) => {
    const g = gateFor(key, f.language);
    for (const fn of f.functions || []) {
      const v = fn.metrics[key];
      if (v == null) continue;
      units.push({ v, index, p: g ? pressure(v, g.threshold, g.direction) : null, title: `${fn.name} — ${baseName(f.path)}:${fn.line} · ${fmt(v)}` });
    }
  });
  return stripSpec(units, sharedGate(key).gate?.threshold ?? null, label);
}

// ===== category grid =====================================================
// Headline numbers for a metric, counted against each file's own gate.
// `gated` says whether any analyzed language gates the metric at all.
function fnStat(metricKey) {
  let over = 0, gated = false;
  for (const f of files) {
    gated = gated || Boolean(gateFor(metricKey, f.language));
    for (const fn of f.functions || []) if (isOverThreshold(metricKey, fn.metrics[metricKey], f.language)) over++;
  }
  return { over, gated };
}
function fileStat(metricKey) {
  let over = 0, max = 0, min = Infinity, minOver = false, n = 0, gated = false;
  for (const f of files) {
    gated = gated || Boolean(gateFor(metricKey, f.language));
    const v = f.metrics[metricKey];
    if (v == null) continue;
    n++; max = Math.max(max, v);
    const isOver = isOverThreshold(metricKey, v, f.language);
    if (v <= min) { min = v; minOver = isOver; }
    if (isOver) over++;
  }
  return { over, max, min: n ? min : null, minOver, n, gated };
}
function gatedLabel(stat, label) { return stat.gated ? label : `${label} (no threshold)`; }
// Each catMetrics* returns a category panel's headline numbers (`nums`) and
// the distribution strip drawn under them (`strip`, null for none).
function catMetricsLoc() {
  const slocs = files.map((f) => f.metrics.source_lines_of_code).filter((v) => v != null);
  const total = slocs.reduce((a, b) => a + b, 0);
  const largest = slocs.length ? Math.max(...slocs) : 0;
  // The strip follows the health model: a lines_of_code gate wins, else the SLOC soft cap.
  const g = sharedGate("lines_of_code").gate;
  const strip = g ? fileStrip("lines_of_code", g.threshold, "lines of code per file")
    : fileStrip("source_lines_of_code", SOFT.source_lines_of_code, "SLOC per file (soft cap)");
  return { nums: [
    { v: fmt(total), l: "total SLOC", over: false },
    { v: fmt(largest), l: "largest file (SLOC)", over: largest > SOFT.source_lines_of_code },
  ], strip };
}
function catMetricsComplexity() {
  const cyc = fnStat("cyclomatic_complexity");
  const cog = fnStat("cognitive_complexity");
  return { nums: [
    { v: cyc.over, l: gatedLabel(cyc, "functions over cyclomatic"), over: cyc.over > 0 },
    { v: cog.over, l: gatedLabel(cog, "functions over cognitive"), over: cog.over > 0 },
  ], strip: fnStrip("cyclomatic_complexity", "cyclomatic per function") };
}
function catMetricsSolid() {
  const b = buckets.solid;
  const dist = bucketByType(b, "distance_from_main_sequence").filter((u) => u.value != null);
  const off = dist.filter((u) => u.value > SOFT.distance_tolerance).length;
  const sriOut = valuesOf(b, "single_responsibility_index").filter((v) => v > SOFT.single_responsibility_index).length;
  const units = dist.map((u) => ({ v: u.value, p: u.value / SOFT.distance_tolerance, title: `${u.subject} · D ${fmt(u.value)}` }));
  return { nums: [
    { v: off, l: "modules off the main sequence", over: off > 0 },
    { v: sriOut, l: `SRI outliers (>${SOFT.single_responsibility_index})`, over: sriOut > 0 },
  ], strip: stripSpec(units, SOFT.distance_tolerance, "distance from main sequence per module", 1) };
}
function catMetricsMaintainability() {
  const mi = fileStat("maintainability_index");
  const low = mi.gated ? mi.over
    : files.filter((f) => f.metrics.maintainability_index != null && f.metrics.maintainability_index < 50).length;
  const g = sharedGate("maintainability_index").gate;
  return { nums: [
    { v: low, l: mi.gated ? "files under MI threshold" : "files MI < 50 (no threshold)", over: mi.gated && low > 0 },
    { v: mi.min == null ? "—" : fmt(mi.min), l: "lowest MI", over: mi.minOver },
  ], strip: fileStrip("maintainability_index", g ? g.threshold : null, "maintainability index per file", 100) };
}
function catMetricsExperimental() {
  const b = buckets.experimental;
  const clarity = mean(valuesOf(b, "name_clarity"));
  const mixedFns = valuesOf(b, "narrative_mixed_functions").filter((v) => v > 0).length;
  const budget = valuesOf(b, "narrator_budget_exceeded").concat(valuesOf(b, "computer_budget_exceeded"))
    .filter((v) => v > 0).length;
  const stepDown = mean(valuesOf(b, "step_down_ordering"));
  return { nums: [
    { v: clarity == null ? "—" : clarity.toFixed(2), l: "avg name clarity", over: clarity != null && clarity < SOFT.name_clarity_floor },
    { v: mixedFns, l: "mixed-narrative fns", over: mixedFns > 0 },
    { v: budget, l: "budget breaches", over: budget > 0 },
    { v: stepDown == null ? "—" : stepDown.toFixed(2), l: "avg step-down ordering", over: false },
  ], strip: null };
}
const CAT_METRICS_FN = {
  loc: catMetricsLoc, complexity: catMetricsComplexity, solid: catMetricsSolid,
  maintainability: catMetricsMaintainability, experimental: catMetricsExperimental,
};
function catMetrics(catId) {
  const fn = CAT_METRICS_FN[catId];
  return fn ? fn() : { nums: [], strip: null };
}
function catCardHead(c, t, n) {
  const src = n ? `${c.src} · n=${n}` : (hasData(c.id) ? `${c.src} · no threshold` : "unmeasured");
  return el("div", { class: "c-top" },
    el("div", null, el("div", { class: "c-name" }, c.name), el("div", { class: "c-src" }, src)),
    statusBadge(t));
}
function catCardScore(c, t, h) {
  const svg = svgEl("svg", { viewBox: "0 0 100 100" });
  drawGauge(svg, h, soloCat() === c.id ? { r: 40, w: 11 } : { r: 38, w: 9 });
  const score = el("div", { class: "c-score" },
    el("b", null, h === null ? "n/a" : String(h)),
    el("span", null, h !== null ? "/ 100" : (hasData(c.id) ? "no threshold" : "unmeasured")));
  return el("div", { class: "c-score-row" },
    el("div", { class: "dial-wrap" }, el("div", { class: "cat-dial" }, svg), score),
    sevBadge({ class: "grade-badge", "data-sev": t }, t, " " + grade(h)));
}
function catCardMetrics(c) {
  const { nums, strip } = catMetrics(c.id);
  const grid = el("div", { class: "c-metrics" }, ...nums.map((m) =>
    el("div", { class: "m" + (m.over ? " over" : "") }, el("div", { class: "mv" }, String(m.v)), el("div", { class: "ml" }, m.l))));
  return el("div", { class: "c-body" }, grid, strip && strip.units.length ? dotStrip(strip) : null);
}
// SOLID keeps a main-sequence plot behind a "details" toggle.
function catCardDrill(card, c) {
  if (c.id !== "solid") return;
  const drill = el("div", { class: "c-drill", hidden: "" });
  const btn = el("button", { class: "c-more", type: "button", "data-drill": c.id }, "details ›");
  btn.addEventListener("click", (ev) => {
    ev.stopPropagation();
    const open = drill.hasAttribute("hidden");
    if (!open) { drill.setAttribute("hidden", ""); btn.textContent = "details ›"; return; }
    drill.removeAttribute("hidden"); btn.textContent = "hide ‹";
    drawArchQuadrant(drill);
  });
  card.append(btn, drill);
}
function catCard(c) {
  const h = HEALTH[c.id].health, n = HEALTH[c.id].n, t = tier(h);
  const focused = soloCat() === c.id;
  const card = el("div", { class: "card cat", "data-cat": c.id, "data-sev": t },
    el("span", { class: "accent-edge" }), catCardHead(c, t, n), catCardScore(c, t, h));
  if (focused) card.classList.add("focused");
  card.append(catCardMetrics(c));
  catCardDrill(card, c);
  card.classList.add("clickable");
  card.title = focused ? "Click to show everything again" : `Show only ${c.name}`;
  card.addEventListener("click", () => setFocus(focused ? [] : [c.id]));
  return card;
}
// Categories with no data this run take one compact line under the grid
// instead of a greyed-out card each, so the measured cards fill the row.
function unmeasuredItem(c) {
  const why = c.needs ? `needs ${c.needs}` : "no data for this run";
  return el("span", { class: "cat-missing" }, el("b", null, c.name), ` — ${why}`);
}
function renderCategoryGrid() {
  const grid = byId("cat-grid"), strip = byId("cat-unmeasured");
  clear(grid); clear(strip);
  grid.classList.toggle("focused", soloCat() !== null);
  grid.append(...CATS.filter((c) => hasData(c.id) && isShown(c.id)).map(catCard));
  const missing = CATS.filter((c) => !hasData(c.id) && isShown(c.id));
  strip.hidden = missing.length === 0;
  if (missing.length) strip.append(el("span", { class: "cat-missing-label" }, "Not measured this run:"), ...missing.map(unmeasuredItem));
}

// ===== card drill ========================================================
function drawArchQuadrant(container) {
  clear(container);
  const pts = mainSeqPoints();
  if (!pts.length) { container.append(el("p", { class: "drill-note" }, "No instability/abstractness data.")); return; }
  const svg = svgEl("svg", { class: "drill-svg", viewBox: `0 0 ${MAIN_SEQ_DRILL.W} ${MAIN_SEQ_DRILL.H}` });
  drawMainSequence(svg, pts, MAIN_SEQ_DRILL);
  container.append(svg);
  container.append(el("p", { class: "drill-note" }, "x = instability · y = abstractness · dashed = main sequence (A+I=1)"));
}

// ===== architecture watchlist ============================================
function rankRow(sev, name, sub, val, title) {
  const row = el("div", { class: "rank-row", "data-sev": sev },
    el("span", { class: "r-dot" }),
    el("div", { class: "r-main" }, el("div", { class: "r-name" }, name), el("div", { class: "r-sub" }, sub)),
    el("span", { class: "r-val" }, val));
  row.title = title;
  return row;
}
function renderArchWatchlist() {
  const box = byId("archlist");
  clear(box);
  const dist = topUnits(buckets.solid, "distance_from_main_sequence", 6);
  const rows = dist.map((u) => rankRow(distRankSeverity(u.value), baseName(u.subject.replace(/\./g, "/")),
    u.subject, "D " + fmt(u.value), `${u.subject} — distance from main sequence ${fmt(u.value)}`));
  if (rows.length) box.append(el("div", { class: "rank" }, ...rows));
  else box.append(el("div", { class: "rank-empty" }, project.length ? "No main-sequence data." : "n/a — no architecture data for this project."));
}
