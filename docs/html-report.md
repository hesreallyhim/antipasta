# The HTML report

`antipasta PATH --html` writes one self-contained page (`./antipasta-report.html`, or the `--output` file): the CSS, the vendored d3 bundle, the dashboard script, and the JSON snapshot are all inlined, so the file renders from any `file://` URL or CI artifact store without a network. That is a portability choice, not a security measure; see [`proposals.md`](proposals.md) for a CDN variant. The snapshot the page embeds is described in [`report-formats.md`](report-formats.md).

## What the page shows

- A hero card with the overall health score and grade, a one-sentence summary, and the weakest category.
- Four KPI cards: files analyzed, "Over threshold" (the count of measurements past their threshold, and how many files they fall in), the hotspot (the one file carrying the most of them), and the share of files with nothing over threshold.
- "Where to start": files with something over threshold and the project-scope units furthest past their thresholds, ranked by severity times reach, each with a clause saying which metric would move the most. Clicking a file opens its detail panel.
- One panel per metric category that has data. The categories are the Category column of [`supported_metrics.md`](supported_metrics.md) (Lines of code, Complexity, SOLID, Maintainability, Test quality, VCS, Experimental). A category with data but no threshold reads "no threshold". Categories with no data are not given panels; they appear as one line under the grid naming what input each needs.
- A treemap of the analysis root. Tile area is source lines of code, tile color is the selected metric, and a badge marks files with something over threshold. Hovering shows the file's canonical metrics; hovering a directory shows its aggregate and the file with the highest value for the selected metric. When SOLID is focused the treemap gives way to a force-directed module dependency graph, since coupling and instability are relational and do not aggregate by area; packages collapse and expand for a layered drill-down, and a main-sequence plot sits beside it.
- An architecture watchlist of modules far from the main sequence, beside the map.
- A file detail panel with the file's metrics, its measurements over threshold, and a sortable function table.
- "Functions to simplify": the most complex functions across the codebase.
- A light and dark theme toggle, remembered in local storage.

The page labels files Healthy, Watch or Critical by how far past their thresholds they sit. These are display tiers for coloring and sorting; nothing in the tool acts on them.

## Focus

Focus is a multi-select over the categories. Clicking a panel or a focus pill toggles that category; the treemap, the color-by menu, "Where to start", and the breakdown then show only the selected categories. The initial selection comes from the snapshot's `focus` key (set by `--focus` or the `focus:` configuration key, see [`configuration.md`](configuration.md)), then from the URL hash (`#focus=loc,complexity`), then from local storage. Changing the selection on the page updates the hash and local storage, so a focused view can be shared as a link and survives a reload.

## Thresholds and colors

Every threshold the page applies comes from the snapshot's `gates` block, which holds the thresholds actually in force per language: disabled metrics are absent, and project-specific thresholds such as a `lines_of_code` cap are present. A metric with a threshold is colored against it and counts toward "Over threshold". A metric without one is colored on a relative scale (the 90th percentile across files, or the 10th for higher-is-better metrics), never counted, and excluded from the health score. Snapshots written before the `gates` block existed fall back to the global `thresholds` defaults for every language.

## The health model

Health is computed in the browser from the snapshot. Each scored category turns its thresholded measurements into "pressure" values (value divided by threshold, inverted for higher-is-better metrics), and the category score combines the share of units over threshold, how close the rest sit to it, and how far past the threshold the furthest unit is. The overall score is a weighted mean of the scored categories; categories without thresholded data drop out of the weighting rather than counting as perfect. The weights, proximity band, and soft caps for project metrics without thresholds are constants at the top of `assets/js/scoring.js`. Moving this model into Python is recorded in [`proposals.md`](proposals.md).

Configured gates retain all six comparison operators (`<`, `<=`, `>`, `>=`, `==`, `!=`), including zero thresholds. Counts and highlighting use the exact constraint. Pressure remains finite when a ratio is undefined: zero bounds use distance from the bound on a unit scale, equality measures distance from the required value, and an inequality violation has pressure 1.5. Violations at a strict boundary have pressure 1.01 so they contribute to the violation rate. Function and class gates contribute to category health alongside file and project gates; per-function Halstead values remain informational because their file totals are gated. A category uses the configured measurements when present, retaining its existing soft-cap model only when no configured measurements apply.

## Comparing runs

With `--baseline PATH` the page opens in delta view: tiles are colored by change against the baseline snapshot, the hero summary describes regressions and improvements, the second KPI card becomes the net change in measurements over threshold, and regressions and improvements tables list the functions that moved. Without `--baseline`, the page still carries a comparison with the previous cached run for the same selection ([`caching.md`](caching.md)); it opens in the current-state view with a "vs previous run" toggle, and the regressions section appears only when something moved.

## Refresh after local checks

Add `antipasta . --html --focus loc --focus complexity` after your project's checks to keep its dashboard current. The CLI writes the new report to a temporary sibling file and replaces the final output only after writing succeeds. A failed analysis or write leaves an existing report intact. Keep the final file open in a browser and reload it after successful runs; no server is required. Its generation timestamp identifies the analysis being displayed.

The [dashboard workflow guide](dashboard-workflow.md) includes an ordered Makefile recipe, pre-commit integration, and guidance for other test runners. These integrations work in repositories that use Antipasta as a dependency. The dashboard describes source measurements; pytest coverage remains a separate artifact.

## Where the code lives

`report/html.py` assembles the page by replacing markers in `assets/template.html`. The dashboard script is `assets/js/*.js` concatenated in a fixed order and wrapped in one strict-mode closure, so the files share a single scope with no modules and no build step. Each file holds one concern: `model.js` (snapshot access, taxonomy, shared state), `scoring.js` (thresholds, pressure, health, severity), `treemap.js`, `depgraph.js`, `panels.js` (hero, KPIs, "Where to start", category grid, rails), `tables.js` (sortable tables, detail panel, baseline tables), and `main.js` (focus, theme, boot). The taxonomy in `model.js` is a copy of the terminal table's, and `tests/unit/cli/report/test_dashboard_taxonomy.py` keeps the two in step. `tests/integration/test_dashboard_render.py` executes the script in an isolated Playwright Chromium headless shell when explicitly selected with `make test-browser`. It fails on console errors or empty sections; CI requires it. Ordinary test runs skip this browser lane and never discover the user’s installed Chrome.

`assets/vendor/d3.v7.min.js` is the only third-party code; `assets/vendor/VENDORED.md` records its version and how to upgrade it, and `THIRD_PARTY_NOTICES.md` at the repository root carries its ISC license text; the generated page repeats that notice next to the inlined bundle.
