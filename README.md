![antipasta banner](assets/antipasta-banner.png)

# antipasta

antipasta ("NO" to "spaghetti code") turns measurements of Python, JavaScript and TypeScript into an offline HTML dashboard. Explore file sizes, function complexity and structural metrics, compare runs, and regenerate the dashboard as part of local checks. The same measurements are also available as terminal tables and JSON snapshots.

## Install

```bash
pip install antipasta
```

Requires Python 3.11 or newer. For a development checkout, clone the repository and run `make install-dev` (see [CONTRIBUTING](./CONTRIBUTING.md) for more detail).

```bash
antipasta --html --open  # analyze the current project and open its dashboard
```

Configuration is optional - without additional setup, thresholds reflect benchmarking results on well-known libraries.

Running `antipasta` without output flags renders a terminal overview:

```
Category         Units  Over  Where
-----------------------------------
Lines of code        2     0  pricing.py (lines 48)
Complexity           4     2  checkout  pricing.py:23 (cyc 16, cog 18)
SOLID                2     0
Maintainability      2     0
-----------------------------------
TOTAL                      2

Where to start
  pricing.py  2 over  cyclomatic complexity 16 in checkout (threshold 10)

Full tables: antipasta --focus complexity (or loc, solid, maintainability).
```

The output displays: one line for each family of metrics; a measure of units (files, functions or modules); the number of units exceeding the default or configured thresholds; and file locators indicating where issues were identified.

After some refactoring, the next run adds a column with the change since the previous run:

```
Category         Units  Over   Δ  Where
---------------------------------------
Lines of code        2     0   0  pricing.py (lines 47)
Complexity           5     1  -1  checkout  pricing.py:27 (cyc 13, cog 15)
SOLID                2     0   0
Maintainability      2     0   0
---------------------------------------
TOTAL                      1  -1

Where to start
  pricing.py  1 over  cyclomatic complexity 13 in checkout (threshold 10)

Full tables: antipasta --focus complexity (or loc, solid, maintainability).
```

The previous run is evaluated with the current thresholds, so a threshold change does not appear as a delta.

`--focus` shows the full table for one or more categories:

```bash
antipasta --focus complexity
```

```
Showing: Complexity

Complexity
Name               Cyc  Cog  Diff  Volume  Fns  Over   Δ
--------------------------------------------------------
pricing.py          13   15   5.8     590    3     1  -1
inventory.py         2    1   1.8      27    2     0   0
--------------------------------------------------------
TOTAL (2 files)                              5     1
Highest             13   15   5.8     590
Δ vs previous run   -3   -3  -0.8    -131   +1    -1
```

Each category has its own columns, sorted by the column that matters most for that category, with `TOTAL` for the summed columns, `Highest` for columns with a meaningful maximum, and the change since the previous run. The category ids are `loc`, `complexity`, `solid`, `maintainability`, `test`, `vcs` and `experimental`; the flag is repeatable, and a `focus:` list in the configuration sets a standing selection. The selection also carries into the snapshot and the dashboard.

Other options: `--top N` lists the N most complex functions; `--by directory` or `--by module` groups the table by folder or Python package; `-e PATTERN` excludes files for one run; `-q` suppresses progress output.

## The dashboard

```bash
antipasta --html --open
```

`--html` writes `./antipasta-report.html` (or the `-o` file) and `--open` opens it in a browser. The page is a single file with d3 inlined, so it works from a `file://` URL without a network.

It shows a health score and grade, the files with the most measurements over threshold, one panel per metric category, a treemap (tile area is source lines, tile color is the selected metric), sortable per-function tables, and a module dependency graph when SOLID is focused. Files are colored in Healthy, Watch and Critical bands by how far past their thresholds they sit. The health model and the page layout are described in [`docs/html-report.md`](docs/html-report.md).

Keep the dashboard current in any project by adding Antipasta after that project's checks. For a Python project using pytest and pytest-cov, for example:

```bash
venv/bin/pytest --cov=src && venv/bin/antipasta . --html --focus loc --focus complexity
```

Reload the open dashboard after each successful run. Antipasta replaces the report only after it has finished writing the new file. The [dashboard workflow guide](docs/dashboard-workflow.md) provides a reusable Makefile and pre-commit setup for your repository; it does not require an Antipasta source checkout.

## Comparing runs

Without flags, the table and the dashboard compare with the previous run over the same selection, kept in a local cache (`antipasta config path` prints its location). Each analysis root has its own slot, so runs over `src/` and `tests/` do not overwrite each other. The first run has no delta column.

To compare against a fixed snapshot instead:

```bash
antipasta src/ --html --save-baseline            # also writes antipasta-report.baseline.json
antipasta src/ --html --baseline antipasta-report.baseline.json
```

With `--baseline`, the delta column is computed against that file and the dashboard opens in delta view, with tiles colored by change and a chart of the functions that moved. `--json -o snapshot.json` writes the snapshot for other tools. Snapshot keys and the diff rules are in [`docs/report-formats.md`](docs/report-formats.md).

## History and coverage

Two categories are computed from artifacts other than source and have their own commands:

```bash
antipasta vcs                                   # churn, change coupling and hotspots from the last 90 days of git history
antipasta vcs --window 30 --format json

pytest --cov=src --cov-context=test             # record which test covered which line
antipasta test-health --coverage-file .coverage # redundant tests and blast radius from those contexts
```

Data goes to stdout and diagnostics to stderr, as with the report. See [`docs/vcs-mining.md`](docs/vcs-mining.md) and [`docs/test-health.md`](docs/test-health.md).

## Configuration

Configuration is YAML and resolves in layers, later ones winning: built-in defaults, the user file (`~/.config/antipasta/config.yaml`, or the XDG and `%APPDATA%` equivalents), a project `.antipasta.yaml` in the analysis root, and `-c/--config FILE`.

```bash
antipasta config generate --project --non-interactive   # write .antipasta.yaml with the defaults
antipasta config generate --preset readable             # start from a preset, interactively
antipasta config view --sources                         # the merged result, and which layer set each key
antipasta config validate
antipasta config path
```

The generated file sets thresholds per language and metric, ignore patterns and `use_gitignore`. Presets (`balanced`, `readable`, `compact`, `architecture`, `testing`) are smaller starting points. Experimental metric families, currently the narrative index, run only with `--experimental narrative` or an `experimental:` block.

Layers, merge rules and environment variables: [`docs/configuration.md`](docs/configuration.md). Presets: [`docs/presets.md`](docs/presets.md).

## Metrics

The table and the dashboard use seven categories:

- Lines of code: physical, source and logical lines, comments and blanks.
- Complexity: cyclomatic and cognitive complexity, Halstead volume, difficulty and effort, function arity and statement counts.
- SOLID: afferent and efferent coupling, instability, message chain depth, boolean flag parameters, global state reach, class cohesion, the import graph.
- Maintainability: comment and marker density, naming checks, and duplication when a `duplication` block is configured.
- Test quality, VCS and Experimental: from `antipasta test-health`, `antipasta vcs` and the opt-in families.

Every metric with its scope, range, default threshold and producer is in [`docs/supported_metrics.md`](docs/supported_metrics.md); the ones antipasta defines itself are explained in [`docs/project_defined_metrics.md`](docs/project_defined_metrics.md).

## Limits

- Python has every metric. JavaScript and TypeScript have line counts and cyclomatic complexity (through lizard) and the structural rows (through a tree-sitter parse, JSX and TSX included); Halstead and cognitive complexity are Python-only.
- Health scoring happens in the browser; the terminal table has no score.
- The previous-run comparison needs the local cache. On a fresh machine or with `ANTIPASTA_NO_CACHE=1` there is no delta column.
- `--by` applies to the terminal table only; combining it with `--html` or `--json` is an error.

## Documentation

Every page is listed in the [docs index](docs/README.md). The most used are [`supported_metrics.md`](docs/supported_metrics.md), [`configuration.md`](docs/configuration.md) and [`html-report.md`](docs/html-report.md).

## Project Structure

<!-- treestamp:start -->
<!-- treestamp:config
count_mode = "both"
excluded_paths = [".antipasta.yaml", ".coveragerc", ".editorconfig", ".github", ".gitignore", ".pre-commit-config.yaml", ".python-version", "CHANGELOG.md", "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "LICENSE", "Makefile", "README.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "assets", "docs", "metrics", "pyproject.toml", "src/antipasta/__init__.py", "src/antipasta/__version__.py", "src/antipasta/cli/__init__.py", "src/antipasta/core/__init__.py", "src/antipasta/experimental", "src/antipasta/hooks", "src/antipasta/py.typed", "src/antipasta/report", "src/antipasta/runners/__init__.py", "src/antipasta/schemas", "tests", "tox.ini"]
-->
```sh
./
└── src/
    └── antipasta/
        ├── cli/
        │   ├── config/ (4 files, 2 folders)
        │   ├── report/ (10 files)
        │   ├── main.py
        │   ├── test_health.py
        │   ├── validation_utils.py
        │   └── vcs.py
        ├── core/
        │   ├── derive/ (7 files)
        │   ├── mining/ (3 files)
        │   ├── model/ (14 files)
        │   └── store/ (7 files)
        ├── runners/
        │   ├── javascript/ (2 files, 1 folder)
        │   ├── python/ (3 files, 1 folder)
        │   ├── typescript/ (1 file)
        │   └── base.py
        └── engine.py
```
<!-- treestamp:end -->


## Contributing

Fork, branch, add tests for new behavior, make sure `make test` passes, and open a pull request with a conventional-commit title. Setup and the release process are in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE). The bundled d3 library (ISC) and the runtime dependencies are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Acknowledgments

[Radon](https://github.com/rubik/radon) and [complexipy](https://github.com/rohaquinlop/complexipy) for the Python complexity metrics, [lizard](https://github.com/terryyin/lizard) and [tree-sitter](https://tree-sitter.github.io/tree-sitter/) with its JavaScript and TypeScript grammars for JavaScript and TypeScript, [pydry](https://pypi.org/project/pydry-cli/) for clone detection, and [d3](https://d3js.org/) for the dashboard.
