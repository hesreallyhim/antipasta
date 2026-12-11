# Architecture

antipasta turns a directory of source files into metric rows, marks the ones over their configured gates, and renders the result as a terminal table, a JSON snapshot, or a self-contained HTML report. It reports; the exit status never depends on the metrics. This page describes the modules and the design rules they share. For what each metric measures, see [`supported_metrics.md`](supported_metrics.md).

## Module map

- `engine.py`: `MetricAggregator`, the orchestration entry point. Collects per-file metrics and facts (through the cache and, for large file sets, a process pool), runs the derivers, checks gates, and produces `FileReport` and `ProjectReport` objects.
- `cli/`: the click commands. `main.py` is a group whose default command is the report: `antipasta [PATH]...` analyzes the targets, and `config`, `vcs` and `test-health` are the subcommands (`report` survives as a hidden alias). `cli/report` holds file collection and `execute_analysis` (`analysis.py`), the `--by directory|module` table (`grouping.py`), the snapshot, the terminal table, and the previous-run comparison.
- `core/model`: configuration models and their resolution (`config.py`, `config_layers.py`, `config_paths.py`, `presets.py`), language detection, `MetricType`, `MetricResult`, `FactRow`, the deriver protocol (`derivation.py`), gate resolution (`gates.py`), and violation checking.
- `core/derive`: project-scope derivers that run over every file's facts: directory fan-out and layering (`tree_shape.py`), the cross-file class registry with cohesion (`class_registry.py`, `cohesion.py`), the import graph (`import_graph.py`), and duplication (`duplication.py`). Design notes are in [`metrics-design.md`](metrics-design.md).
- `core/mining`: analytics from artifacts other than source: git history (`vcs.py`, see [`vcs-mining.md`](vcs-mining.md)) and coverage.py context data (`coverage_matrix.py`, see [`test-health.md`](test-health.md)).
- `core/store`: the content-addressed metric cache and the previous-run snapshot cache ([`caching.md`](caching.md)); the snapshot builder, treemap node table, and snapshot diff ([`report-formats.md`](report-formats.md)).
- `runners/`: per-file analyzers behind one `BaseRunner` interface. Python uses radon (in-process), complexipy (in-process), and the structural runner, which performs one syntax-tree walk for the per-function structure metrics, the per-file density metrics, and the fact rows. JavaScript and TypeScript share lizard for cyclomatic complexity and line counts plus a structural runner that walks a tree-sitter tree (JavaScript, JSX, TypeScript and TSX grammars) and emits the same metric and fact contracts; a subtree with a parse error loses only its own function rows.
- `report/`: the offline HTML report renderer and its assets (vendored d3). See [`html-report.md`](html-report.md).
- `experimental/`: opt-in metric families that never run by default. See [`experimental_metrics.md`](experimental_metrics.md).
- `schemas/`: the packaged JSON schema for the configuration file.

## Pipeline

1. Collect: the CLI resolves configuration ([`configuration.md`](configuration.md)), gathers files, and detects each file's language.
2. Extract: for each file, every available runner for its language produces metric rows and fact rows. Results are cached by content.
3. Derive: the derivers receive every file's facts plus the directory tree and produce project- and directory-scoped reports.
4. Gate: metric rows are compared against the resolved gates; violations are attached to the reports.
5. Present: the reports become a table, a JSON snapshot, or an HTML report.

## Extraction runs in a process pool

Metric collection is a pure function of file content, so the engine fans it out across a `ProcessPoolExecutor` for large file sets. Processes rather than threads: the parsers are CPU-bound and hold the GIL. Below `PARALLEL_THRESHOLD` (32) files the pool's spawn overhead outweighs the saving, so collection stays sequential. Each worker builds its runner table once after spawn, and the unit of work takes and returns only picklable data. Only cache misses are dispatched, so a warm run skips the pool entirely. The worker count comes from the explicit argument, then `ANTIPASTA_JOBS`, then the CPU count. Violation checking is cheap and depends on configuration, so it always runs in the parent after collection.

## The extract/derive split

Whole-program metrics (dependency cycles, inheritance depth, module tree shape) need information from more than one file, but per-file results must stay cacheable. The split is:

- Extraction produces facts (`FactRow`): raw material such as unresolved import statements, callable signatures, and class declarations, stored in the cache next to the metric rows. Two rules keep facts cacheable: the payload must be reproducible from the file's bytes alone (no location-derived data), and it is independent of configuration (thresholds and profiles never influence extraction). Imports are therefore stored unresolved; resolving `from . import x` depends on the file's location and belongs to derivation.
- Derivation consumes every file's facts plus the live directory tree and produces project- or directory-scoped reports. Derivers are pure functions that perform no I/O beyond reading the tree under the analysis root. They run on every analysis, uncached: derivation is orders of magnitude cheaper than extraction, and recomputing it is what keeps structure-only changes such as renames and moves visible.

The engine registers the built-in derivers; experimental derivers join only when their feature is enabled.

The same rule governs the runners: the structural analyzers are fixed and config-free so their rows are pure functions of file content. Strictness is applied at the threshold layer, never inside extraction.

## Gates have one source

The engine, the terminal table, and the snapshot embedded in the HTML report must agree on which thresholds are in force. `core/model/gates.py` is the single place that answers which `MetricConfig` gates a given metric, so the three consumers cannot drift. A language with no configured entry receives the built-in gate list: Python gets every default gate; JavaScript and TypeScript get cyclomatic complexity only, because lizard produces nothing else and any other gate would never fire.
