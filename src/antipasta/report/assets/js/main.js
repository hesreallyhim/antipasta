// Focus mode, the color-by options, the treemap / dependency-graph switch,
// theme toggle, footer and boot.

// ===== spatial viz switch ================================================
// Treemap unless SOLID is the one category shown; its relational metrics get the graph.
function renderSpatialViz() {
  const solid = soloCat() === "solid" && importGraph.edges.length > 0;
  byId("treemap-panel").hidden = solid;
  byId("graph-panel").hidden = !solid;
  byId("metric-picker-wrap").hidden = solid;
  byId("spatial-title").textContent = solid ? "Dependency map" : "Spatial map";
  const note = byId("spatial-note");
  if (note) note.hidden = solid;
  if (solid) renderGraphMode();
  else renderTreemapView();
}

// ===== color-by options ==================================================
// Canonical metrics in their fixed order first, then any others alphabetically.
function orderedMetrics(keys) {
  const ordered = CANONICAL_METRICS.filter((k) => keys.has(k));
  return ordered.concat([...keys].filter((k) => !ordered.includes(k)).sort());
}
function focusMetricOptions() {
  const keys = measuredMetricKeys(!soloCat());
  const scoped = new Set([...keys].filter((k) => isShown(categoryOf(k))));
  return [PRESSURE_METRIC, ...orderedMetrics(scoped)];
}
function focusOptionLabel(key) {
  const solo = soloCat();
  if (key === PRESSURE_METRIC) return solo ? `${CAT_BY_ID[solo].name} pressure` : "Pressure (composite)";
  return metricLabel(key);
}
function rebuildMetricOptions() {
  clear(metricSelect);
  for (const key of focusMetricOptions()) metricSelect.append(el("option", { value: key }, focusOptionLabel(key)));
  metricSelect.value = PRESSURE_METRIC;
}

// ===== showing / silencing categories ====================================
// The pills are multi-select toggles: click adds or removes a category, "All"
// shows everything. The selection drives every count and score on the page.
function focusPill(label, active, disabled, title, onClick) {
  const pill = el("button", { class: "fpill", type: "button", title }, label);
  if (active) pill.classList.add("active");
  if (disabled) { pill.classList.add("disabled"); pill.disabled = true; }
  else pill.addEventListener("click", onClick);
  return pill;
}
function renderFocusBar() {
  const bar = byId("focus-bar");
  clear(bar);
  bar.append(focusPill("All", state.focus.size === 0, false, "Show every category", () => setFocus([])));
  for (const c of CATS) {
    const on = state.focus.has(c.id), has = hasData(c.id);
    const title = !has ? `${c.name} — no data this run` : on ? `Silence ${c.name}` : `Show ${c.name}`;
    bar.append(focusPill(c.name, on, !has && !on, title, () => toggleFocus(c.id)));
  }
}
function applySectionFocus() {
  byId("spatial-rail").hidden = !isShown("solid");
  byId("cat-focus-note").textContent = state.focus.size
    ? `showing ${shownNames()} — click a pill to add or remove a category; “All” restores everything`
    : "click pills to show only the categories you care about and silence the rest";
}
// Everything that depends on the selection, in page order.
function applyFocus() {
  OVERALL = overallHealth();
  renderTopbar();
  renderHero();
  renderKPIs();
  renderFixList();
  renderFocusBar();
  renderCategoryGrid();
  rebuildMetricOptions();
  renderSpatialViz();
  renderMovedChart();
  renderToSimplify();
  applySectionFocus();
}
function setFocus(ids) {
  state.focus = new Set(ids);
  persistFocus();
  applyFocus();
}
function toggleFocus(catId) {
  const next = new Set(state.focus);
  if (next.has(catId)) next.delete(catId); else next.add(catId);
  setFocus([...next]);
}
// The selection sticks: the URL hash for sharing, local storage for the next report.
const FOCUS_KEY = "antipasta-focus";
function persistFocus() {
  const ids = [...state.focus].join(",");
  try { localStorage.setItem(FOCUS_KEY, ids); } catch (e) { /* no storage */ }
  try { history.replaceState(null, "", ids ? `#focus=${ids}` : location.pathname + location.search); } catch (e) { /* file:// */ }
}
function parseFocusIds(text) {
  return String(text || "").split(",").map((s) => s.trim()).filter((id) => CAT_BY_ID[id]);
}
// Snapshot `focus` first, then the URL hash (#focus=loc,complexity), then local storage.
function initialFocus() {
  const fromData = Array.isArray(DATA.focus) ? DATA.focus.filter((id) => CAT_BY_ID[id]) : [];
  if (fromData.length) return fromData;
  const m = /(?:^#|[#&])focus=([a-z,]*)/.exec(location.hash || "");
  if (m) return parseFocusIds(m[1]);
  try { return parseFocusIds(localStorage.getItem(FOCUS_KEY)); } catch (e) { return []; }
}
// Lock the fix-list to its initial height so changing the selection — which
// usually yields fewer rows — doesn't shove the sections below it up/down.
function lockFixListHeight() {
  const ol = byId("fix-list");
  if (ol) ol.style.minHeight = ol.offsetHeight + "px";
}

// ===== theme, baseline toggle, footer ====================================
// Gauges and rings read their colors at draw time, so a theme change redraws the page.
function reRenderThemedVisuals() { applyFocus(); renderArchWatchlist(); }
function initTheme() {
  const root = document.documentElement;
  try { const saved = localStorage.getItem("antipasta-theme"); if (saved) root.dataset.theme = saved; } catch (e) { /* offline / no storage */ }
  byId("theme-toggle").addEventListener("click", () => {
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    try { localStorage.setItem("antipasta-theme", next); } catch (e) { /* ignore */ }
    reRenderThemedVisuals();
  });
}
function initBaselineToggle() {
  if (!baseline) return;
  const wrap = byId("baseline-toggle-wrap"), toggle = byId("baseline-toggle");
  wrap.hidden = false; toggle.checked = state.baselineMode;
  byId("baseline-toggle-label").textContent = baseline.implicit ? "vs previous run" : "vs baseline";
  wrap.title = `Color tiles by change vs ${baselineName}`;
  toggle.addEventListener("change", () => {
    state.baselineMode = toggle.checked;
    recolorTreemap(selectedMetricNow()); renderLegend(selectedMetricNow());
    renderHero();
  });
}
function renderFooter() {
  byId("foot").textContent = `antipasta v${DATA.tool_version} · schema v${DATA.schema_version} · analyzed ${DATA.root} at ${DATA.generated_at}`;
}

// ===== boot ==============================================================
function boot() {
  initTheme();
  initGraph();
  state.focus = new Set(initialFocus());
  metricSelect.addEventListener("change", () => {
    const metric = selectedMetricNow();
    recolorTreemap(metric); renderLegend(metric); renderCoverageChips(metric);
  });
  initBaselineToggle();
  renderArchWatchlist();
  renderFooter();
  applyFocus();
  lockFixListHeight();
}

boot();
