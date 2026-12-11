# Roadmap

Informal, and in rough order of payoff. The product focus is a dashboard that stays current in any project using Antipasta: run that project’s checks, regenerate the HTML report, and inspect LOC and complexity changes in the browser. Stabilize the reporting-only model and its breaking changes before expanding the metric set.

## Stabilization release

The next release targets **2.0.0** because the reporting CLI, configuration, exit-status contract, and MI removal break 1.x compatibility. Release Please owns the version bump. See [the migration guide](migration-2.0.md) and [stabilization verification](stabilization-review.md). Complete that work before expanding the metric set.

## JavaScript and TypeScript toward parity

The structural rows and the whole project layer (import graph, class registry) already work for JavaScript. What is missing is what the report is built around: thresholds. JavaScript has one default gate (cyclomatic) where Python has five, so a JavaScript project gets an overview with little to say.

1. Cognitive complexity from the tree-sitter tree (the Sonar rules; a short walk beside `expressions.py`).
2. Halstead measures from the same tree, extending the Complexity category. The retired maintainability index is not a language-parity goal.
3. The derivers synthesize `.py` paths for project subjects and split module names on dots, so a TypeScript module can be labeled with a Python path in the treemap and a file like `user.service.ts` reads as a package. Module identity should not be a dotted string.
4. Weighted methods per class (lizard's rows carry no class name), a clone detector that is not Python-only, more assertion libraries for the test smells, and caching statement discovery, which is recomputed per metric.

## Dashboard and terminal report

- The [dashboard workflow](dashboard-workflow.md) integrates report regeneration into a consuming project’s existing checks. The CLI safely replaces report files, and a reusable pre-commit hook exposes dashboard generation. Antipasta’s own `make check-dashboard` is one instance of this integration. Further live-dashboard work should build on this loop, keeping LOC and complexity easy to inspect.
- Explore replacement maintainability measurements after the current stabilization work; do not introduce another index as part of MI retirement.

- Compute the scores in Python so the terminal report and the page share one model and the weights become configurable; then render the static panels in Python and keep JavaScript for the treemap, the graph and the tooltips. Both in `proposals.md`.
- Treemap directory tooltips should respect the focused categories.
- `--focus solid` on a sub-package shows zero coupling for most modules because imports resolve outside the root.
- A CDN option for d3, if the library ever has a second user.

## Test health

`antipasta test-health` reads coverage.py data only. Ingesting an lcov or istanbul file would extend it to JavaScript suites.

## Housekeeping

- The coverage `omit` entries for the private planning directories in `pyproject.toml`.
- Four functions sit at cyclomatic 10 in the self-check; nothing is over, but there is no headroom.
