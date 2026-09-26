# Roadmap

Informal, and in rough order of payoff. None of this blocks a release; the next minor version ships the reporting-only model, the terminal overview, the dashboard as guidance, and the tree-sitter JavaScript runner, and soaks for a while before anything called 2.0.

## JavaScript and TypeScript toward parity

The structural rows and the whole project layer (import graph, class registry) already work for JavaScript. What is missing is what the report is built around: thresholds. JavaScript has one default gate (cyclomatic) where Python has six, so a JavaScript project gets an overview with little to say.

1. Cognitive complexity from the tree-sitter tree (the Sonar rules; a short walk beside `expressions.py`).
2. Halstead measures and the maintainability index from the same tree, which together with the above unlock the missing default gates and the Maintainability category.
3. The derivers synthesize `.py` paths for project subjects and split module names on dots, so a TypeScript module can be labeled with a Python path in the treemap and a file like `user.service.ts` reads as a package. Module identity should not be a dotted string.
4. Weighted methods per class (lizard's rows carry no class name), a clone detector that is not Python-only, more assertion libraries for the test smells, and caching statement discovery, which is recomputed per metric.

## Dashboard and terminal report

- Compute the scores in Python so the terminal report and the page share one model and the weights become configurable; then render the static panels in Python and keep JavaScript for the treemap, the graph and the tooltips. Both in `proposals.md`.
- Treemap directory tooltips should respect the focused categories.
- `--focus solid` on a sub-package shows zero coupling for most modules because imports resolve outside the root.
- A CDN option for d3, if the library ever has a second user.

## Test health

`antipasta test-health` reads coverage.py data only. Ingesting an lcov or istanbul file would extend it to JavaScript suites.

## Housekeeping

- The coverage `omit` entries for the private planning directories in `pyproject.toml`.
- Four functions sit at cyclomatic 10 in the self-check; nothing is over, but there is no headroom.
