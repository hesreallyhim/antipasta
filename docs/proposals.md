# Proposals

Ideas that are worth writing down but not worth building for a single user. Each one names the trade-off so it can be picked up later without re-deriving it.

## Optional CDN mode for the HTML report

The report inlines d3 (about 280 KB) so the file renders from any `file://` URL or CI artifact store without a network. That is a portability choice, not a security one: a script loaded from a CDN with a subresource integrity hash has the same integrity guarantee, and the only extra cost of the CDN is that opening the report tells a third party that someone opened a report.

A `--cdn` style option would emit a much smaller file that loads d3 from a CDN with an integrity hash. Self-contained output would remain the default. Worth doing if users start sharing reports where size matters more than offline viewing.

## Compute the dashboard's scores in Python

The health score, the per-category scores, the grade bands, and the ranked fix list are computed in the browser from the snapshot. The Python side already has the snapshot, the resolved gates, the taxonomy, and tests. Moving the scoring into `build_snapshot` as a `dashboard` block would let the terminal table and the HTML report share one model, make the weights configurable, and remove a few hundred lines of JavaScript. The cost is another snapshot schema change and a period where old snapshots need a fallback.

## Render the static panels in Python

Most of the dashboard is static once the data is known: tables, cards, chips, the fix list, the summary sentence. Emitting those as HTML from Python and keeping JavaScript for what needs a browser (the treemap, the dependency graph, tooltips, toggles) would cut the JavaScript further and keep the single-file property. Depends on the scoring proposal above.

## Cognitive complexity for JavaScript and TypeScript

lizard gives JavaScript and TypeScript cyclomatic complexity only, so the cognitive complexity column and its default threshold apply to Python alone. The structural runner now has a tree-sitter tree for every JavaScript and TypeScript file, and the Sonar rules (an increment per branch, loop, catch, ternary and logical-operator sequence, plus one per level of nesting, plus one for recursion) are a short walk over that tree, in a module beside `expressions.py`. The default gate list for JavaScript in `core/model/gates.py` could then include cognitive complexity. This is the next round.
