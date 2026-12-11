# Report formats

`antipasta [PATH]...` renders one analysis as a terminal table (the default), a JSON snapshot (`--json`), or a self-contained HTML page (`--html`); `--format table|json|html` is the long spelling. All three are built from the same snapshot dictionary. The HTML page itself is described in [`html-report.md`](html-report.md).

## Output discipline

stdout carries data only: the table or the JSON snapshot when no `--output` is given. HTML always goes to a file, `./antipasta-report.html` unless `--output` names one, so `--open` has something to open. Everything diagnostic (progress, warnings, errors) goes to stderr. Supplementary tables, the `--top N` ranking and the `--baseline` delta summary, go to stdout when the data was written to a file and to stderr otherwise, so piped data stays clean. `--quiet` suppresses progress and the supplementary tables while preserving the requested data. The `vcs` and `test-health` commands follow the same rule.

## The terminal report

Without a focus, the report is an overview: one line per metric category with the number of units measured (files for lines of code, functions for complexity, modules for SOLID, files and project rows for maintainability, project rows otherwise), the number of measurements past their threshold, the change in that number since the previous run when one is available, and where to look: the unit with the highest value. A `TOTAL` line sums the counts. Categories that measured nothing are omitted. "Where to start" follows: up to five files ranked by how many of their measurements are over threshold and then by how far past it the furthest one is, each with the measurement named. The last line points at `--focus` for the full tables.

With a focus (from configuration or `--focus`), the report is one table per chosen category, in taxonomy order, under a `Showing:` line. Each table has that category's own columns and sorts the rows to act on first: lines of code (`Lines`, `SLOC`, `LLOC`, `Comment`, `Blank`) by size; complexity (`Cyc` and `Cog`, the highest function values in the file, `Diff`, `Volume`, `Fns`) by cyclomatic complexity; maintainability (`Markers`, `Comment%`) by marker density; SOLID (`D`, `I`, `Ca`, `Ce`, `SDV`, one row per module) by distance from the main sequence. Tables end with `TOTAL` for summed columns and `Highest` for columns with a meaningful maximum. The maintainability density columns leave their summaries blank because neither usefully summarizes across files. When a previous snapshot is available, the table includes per-row changes in the `Over` count and a summary change row. Cells over threshold are red when stdout is a terminal. Categories without a file or module table (test quality, VCS, experimental) say where they are measured instead.

Both snapshots are evaluated with the current run's thresholds, so a threshold change never appears as a code change.

## The snapshot

`build_snapshot` in `core/store/snapshot.py` produces the dictionary that `--json` emits and the HTML report embeds. Its top-level keys:

- `schema_version`: currently 2.
- `generated_at`: UTC timestamp of the run.
- `tool_version`: the antipasta version that produced it.
- `root`: the analysis root, relative to the working directory when possible so a committed snapshot does not churn across machines.
- `summary`: total files, files with violations, total violations, violations by metric type, files by language, and a `success` flag (true when there are no violations).
- `thresholds`: the global default thresholds, kept for readers of older snapshots.
- `gates`: the resolved gates in force for the run, per language and for project scope. This is what the table and the HTML report use to color and count violations.
- `language_coverage`: for each analyzed language, the sorted list of metric types actually observed in its rows. The HTML report uses it to render a metric a language's runners never produce as neutral rather than as passing.
- `files`: one entry per file with `path` (POSIX, relative to root), `language`, `error`, file-level `metrics`, `violations`, `functions`, and `classes`. Both scoped lists use `{name, line, metrics}` rows. Function rows merge across producers using qualified names and source positions; a global function and same-named method remain separate. Class metrics never contribute to the function count. Violations carry an explicit `scope` and use the same qualified subject name where it can be resolved. Older snapshots may omit `classes` and violation scopes.
- `project`: project- and directory-scoped reports from the derivation stage.
- `treemap`: the node table for the HTML treemap (below).
- `import_graph`: `modules` and `edges` for the dependency view; empty when no import facts were produced.

The HTML report additionally carries a `baseline` block when a comparison is available: the baseline's label and generation metadata, files added and removed, per-file metric deltas, ranked regressions and improvements, and violation counts added and removed. `implicit` is true when the baseline is the cached previous run rather than a file the user pinned; the dashboard then keeps its current-state view and offers the comparison as a toggle.

## Treemap nodes

The treemap node table is built in Python rather than in the browser because the renderer, `d3.stratify`, rejects any node whose parent is absent. `build_treemap_nodes` therefore emits an explicit `{id, parent, label}` row set with a single root and every intermediate directory present, so a tree of mixed depths never produces an orphan. Leaf rows carry `value` (source lines, falling back to physical lines, falling back to 1) and `file_index` into `files`. Directory rows carry an `aggregate` rollup (file count, total value, violation count, per-metric subtree maxima) so the inner rectangles have data of their own.

## Baselines and diffs

`--baseline FILE` diffs the current snapshot against a saved JSON snapshot; `--save-baseline` writes the current snapshot next to the output as `<name>.baseline.json` for a later run. Without `--baseline`, the report still compares against the cached previous run for the same selection (see [`caching.md`](caching.md)).

`core/store/snapshot_diff.py` performs the comparison. Both inputs are expected in the `schema_version` 2 layout, and the diff is:

- pure: no I/O. A differing `schema_version` is recorded in `SnapshotDiff.warnings`, and the CLI decides where to print it;
- tolerant: every key is read with a default, non-numeric metric values are skipped, and entries without a `path` are ignored, so a best-effort diff is produced even across schema drift;
- compatible with historical data: old snapshots containing the retired maintainability index remain readable. New analyses omit it; its disappearance does not count as an improvement or a resolved violation. Comparing two historical MI values retains their original direction, but the current dashboard omits MI from its views and scoring.

Baseline ranking covers function complexity and file measurements; it does not rank project-level changes such as dependency cycles. The per-function score is the maximum of cyclomatic and cognitive complexity, the same ranking `--top` uses.

Functions with unique qualified names are matched across line shifts. Repeated names, such as two test callbacks with the same title, require matching source positions; if those declarations move, the comparison reports additions/removals rather than guessing which callback changed. Legacy bare violation names are assigned only when their source position or sole matching subject resolves ownership.
