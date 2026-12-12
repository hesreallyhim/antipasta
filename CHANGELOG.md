# Changelog

All notable changes to antipasta will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0](https://github.com/hesreallyhim/antipasta/compare/v1.2.0...v2.0.0) (2026-12-12)


### Features

* retire MI dashboard ([#7](https://github.com/hesreallyhim/antipasta/issues/7)) ([39c5c66](https://github.com/hesreallyhim/antipasta/commit/39c5c66a92dc2cbc6a433f5c47d030d6e49bdabb))


### Bug Fixes

* multiple fixes to application logic ([#16](https://github.com/hesreallyhim/antipasta/issues/16)) ([c962f95](https://github.com/hesreallyhim/antipasta/commit/c962f9592a9ddbec74fe2548eb327da9e084f70c))


### Miscellaneous Chores

* **deps:** bump the github-actions group across 1 directory with 4 updates ([#17](https://github.com/hesreallyhim/antipasta/issues/17)) ([c4d519c](https://github.com/hesreallyhim/antipasta/commit/c4d519c0bb87e6e8b85c8184d26ca6d94397bcfa))

## [Unreleased]

### Breaking

* Retired the maintainability index from metric extraction, default thresholds, presets, terminal output and dashboard scoring. Remove `defaults.min_maintainability_index` and `type: maintainability_index` from existing configuration files. Historical snapshots remain readable, and retiring MI does not count as an improvement. Radon's other metrics and the Maintainability category remain available.

* antipasta is a reporting tool, not a gate. `antipasta [PATH]...` runs the report; there is no threshold-based exit status anywhere. Exit status 1 means the analysis itself failed.
* Removed: the `metrics` and `stats` commands, and the report options `--fail-on`, `--files`/`-f`, `--directory`/`-d`, `--threshold`/`-t`, `--include-pattern`/`-i`, `--no-gitignore` and `--force-analyze`. `antipasta report PATH` remains as a hidden alias.
* The Makefile's `metrics*` targets are replaced by `report`, `report-html`, `report-json` and `report-by-module`; `self-check` and `metrics` are aliases for `report`.
* Configuration resolves in layers: shipped defaults, the user configuration directory, then a project `.antipasta.yaml`. `config generate` writes the user layer unless `--project` is given.
* The narrative index is an opt-in experimental family (`experimental: {narrative: {}}` or `--experimental narrative`); the top-level `narrative` config key no longer exists.
* The house-style runners are renamed to structural. `exception_discipline` and the tree-shape `fan_out_min`/`fan_out_max` keys are removed; directory fan-out is reported, not gated.
* pydry-cli 0.1.0 or newer is required. Clone detection now skips trivial bodies by default (`duplication.ignore_trivial`, `duplication.min_statements`).
* plotly and pandas were removed from the dependencies; the DEMOS tree is gone.
* The strictness profile `extreme` is renamed `strict`. Its thresholds are unchanged; `profile: extreme` now fails validation with a message naming the three valid profiles.

### Added

* A reusable `antipasta-dashboard` pre-commit hook and consumer workflow guide integrate dashboard regeneration with any project's existing checks, test runner, or CI. Antipasta's contributor Makefile is one example of this workflow.

* `make check-dashboard` runs formatting, lint, typing, and pytest with branch coverage before atomically refreshing the HTML dashboard. An optional manual pre-commit hook uses the same workflow; failed checks or analysis preserve the previous report.

* `THIRD_PARTY_NOTICES.md` lists the bundled d3 library with its ISC license text and the runtime dependencies with their licenses; it ships in the wheel, and generated HTML reports carry the d3 notice next to the inlined bundle.
* JavaScript and TypeScript structural rows come from a tree-sitter parse. JSX and TSX, object-literal methods, class fields holding arrows, getters, async generators, decorators and type-only imports are recognized; test callbacks are named by their title; the rows follow the Python rules (arity details, flags counted only when branched on, evidence-based module state) and only coupling stays approximate. tree-sitter and its JavaScript and TypeScript grammars are required dependencies.

* Terminal tables scoped by category and scope, with deltas against the previous cached run for the same selection.
* The HTML report compares with the previous cached run without `--baseline`, as a "vs previous run" toggle, and opens in its current-state view.
* The JSON snapshot carries a `gates` block with the resolved per-language and project gates in force for the run.
* Metric configuration presets (`config generate --preset`).
* Module dependency graph in the snapshot and in the dashboard's SOLID focus.
* JavaScript and TypeScript coverage for line counts and cyclomatic complexity through lizard.
* Dashboard browser tests use an isolated Playwright headless shell. They are opt-in locally (`make test-browser`) and required in CI.
* A `focus` setting: `focus: [loc, complexity]` in the configuration, or `--focus ID` (repeatable) for one run, limits the table and the dashboard to those metric categories. The snapshot records the selection; the dashboard also reads it from the URL hash and remembers it in local storage.

### Changed

* Report files are published atomically by the CLI, including when invoked outside the Antipasta repository. Failed analysis or report writing preserves the previous output; browser opening and baseline filenames use the final output path.

* `make test-cov` preserves pytest failures through coverage cleanup, and lint checks no longer modify source files.

* A JavaScript `constructor` counts as setup for cohesion, like `__init__`; `index.ts` names its directory the way `__init__.py` does; `__tests__/` and `test/` directories and the `.mjs`, `.cjs`, `.mts` and `.cts` test suffixes count as test paths.

* The terminal report is an overview by default: one line per metric category (units, count over threshold, change since the previous run, the unit to look at), the files to start with, and a pointer to `--focus`. With a focus it is one aligned table per category, the rows to act on first, with `TOTAL`, `Highest`/`Lowest` and change rows. It replaces the per-metric aggregate lines.

* Running `antipasta` with no command reports on the current directory; several files and directories can be given and are analyzed under their common root. `--html` and `--json` are the short spellings of `--format`; the HTML dashboard defaults to `./antipasta-report.html`. `-e/--exclude PATTERN` adds to the configured ignore patterns.
* The terminal table's footer reads "Over threshold: N" and no longer carries an exit status.
* Reporting vocabulary: the table and the dashboard say "over threshold" where they said "violations" and "gates"; the overview's last column is headed "Where" and names the unit to look at; the dashboard's KPI card is "Over threshold" and its fix list is "Where to start". Categories without data appear as one line under the dashboard's category grid instead of empty panels.
* The dashboard honors the gates actually configured: disabled gates, per-language entries, and project gates such as a `lines_of_code` cap. Ungated metrics no longer feed the health score and are labeled "not gated".
* The dashboard's category panels follow the documented taxonomy (Lines of code, Complexity, SOLID, Maintainability, Test quality, VCS, Experimental); a test keeps the JavaScript copy in step with the terminal taxonomy and the docs.
* Structural metrics (arity, flags, global state, naming antipatterns) measure what reviewers flag; cohesion and abstractness are calibrated against the benchmark corpora.

### Fixed

* Cache identity includes parser extension and test-path classification, so warm and cold analyses agree after renames and across TS/TSX files.
* Clone detection respects the selected files and exclusions. Dependency graphs retain constants-only modules and resolve relative imports from package entrypoints. Directory scans include `.mts` and `.cts` from the shared source extension registry.
* Snapshots preserve distinct function identities and separate class measurements. Terminal and dashboard counts honor configured function/class/test gates and all comparison operators, including strict, equality, and zero thresholds.
* Prerelease versions import correctly. Publication validates tests, installed artifacts, metadata, tags and commit identity before upload, then verifies the exact artifact from either index with retries.

* Inherited thresholds are honored when a project configures only some languages.
* Import graph resolution of absolute imports through the package name; deferred imports no longer form edges.
* Pluralization in dashboard chips and verdicts.

## [1.2.0](https://github.com/hesreallyhim/antipasta/compare/v1.1.2...v1.2.0) (2026-07-07)


### Features

* expand metrics ([#2](https://github.com/hesreallyhim/antipasta/issues/2)) ([e30c4a6](https://github.com/hesreallyhim/antipasta/commit/e30c4a6bd28299b6508462f5b80551f5e564eaa8))
* update to report command ([#1](https://github.com/hesreallyhim/antipasta/issues/1)) ([f9c04d7](https://github.com/hesreallyhim/antipasta/commit/f9c04d7af0c0d465823b69e6335b6b9b30d773e0))

## [1.1.0] - 2025-01-27

### Added
- **CLI Threshold Override Features**
  - Dynamic threshold overrides via command-line arguments
  - Three-letter prefix support for metric names (e.g., "cyc" for cyclomatic_complexity)
  - Validation for CLI override values and operators
  - Enhanced configuration override system (`config_override.py`)

- **Comprehensive Test Coverage**
  - Tests for refactored stats modules
  - Config override validation tests
  - Metrics utility tests
  - Test coverage for all new submodules

### Changed
- **Major Codebase Refactoring** - antipasta now meets its own complexity constraints
  - **Modularization of Large Files**
    - `cli/stats.py` (906 lines) → organized submodules under `cli/stats/`:
      - `aggregation/` - Directory and module aggregation logic
      - `collection/` - Metrics collection and analysis
      - `output/` - Display formatting and output handling
      - `utils.py` - Shared utilities
      - `command.py` - Main command orchestration
    - `cli/config_generate.py` (421 lines) → `cli/config/config_generate/` submodules:
      - `main.py` - Command entry point
      - `interactive_prompts.py` - User interaction logic
      - `language_config.py` - Language-specific configuration
      - `project_config.py` - Project configuration handling
      - `file_operations.py` - File I/O operations
      - `validation.py` - Config validation logic
    - `cli/config_view.py` (242 lines) → `cli/config/config_view/` submodules:
      - `main.py` - Command entry point
      - `display_formats.py` - Format handling (JSON, YAML)
      - `table_display.py` - Table formatting logic
    - `cli/metrics.py` (210 lines) → `cli/metrics/` submodules:
      - `metrics.py` - Main command logic
      - `metrics_utils_*.py` - Specialized utility modules

  - **Complexity Reduction Techniques**
    - Applied Compose Method pattern throughout to reduce cyclomatic complexity
    - Extracted complex conditionals into named functions
    - Replaced nested structures with dictionary dispatch patterns
    - Improved maintainability indices across all modules (target: 50+)
    - Reduced maximum function complexity to meet thresholds

  - **Architecture Improvements**
    - Better separation of concerns throughout the codebase
    - Enhanced modularity and reusability
    - Clear module boundaries and responsibilities
    - Consistent patterns across similar modules

### Fixed
- Type hint issues throughout the codebase
- Test failures after refactoring
- Import path issues after module reorganization

### Technical Improvements
- **Code Quality Metrics**
  - All source code now passes antipasta's own complexity checks
  - Largest files reduced from 900+ lines to under 310 lines
  - Cyclomatic complexity kept within configured thresholds
  - Maintainability index improved across all modules

- **Developer Experience**
  - More intuitive module organization
  - Enhanced code readability and maintainability
  - Better testability through modular design
  - Clearer separation between business logic and presentation

## [1.0.0] - 2025-01-21

### Added
- **Core CLI Commands**
  - `antipasta config generate` - Interactive configuration file generation
  - `antipasta config validate` - Configuration file validation
  - `antipasta config view` - Display configuration in multiple formats (table, JSON, YAML)
  - `antipasta metrics` - Analyze code metrics for specified files
  - `antipasta stats` - Collect and display code metrics statistics with multiple grouping options

- **Metric Analysis**
  - Cyclomatic Complexity analysis via Radon
  - Cognitive Complexity analysis via Complexipy
  - Maintainability Index calculation
  - Halstead metrics (volume, difficulty, effort, time, bugs)
  - Lines of Code metrics (LOC, SLOC, LLOC, comments, blank lines)

- **Configuration System**
  - YAML-based configuration (`.antipasta.yaml`)
  - Language-specific metric thresholds
  - Customizable comparison operators
  - `.gitignore` integration for file filtering
  - Ignore patterns support

- **Statistics Features**
  - Overall statistics across all files
  - Directory-based grouping with depth control
  - Module-based grouping for Python packages
  - Multiple output formats (table, JSON, CSV)
  - Path display styles (relative, parent, full)
  - Metric filtering with prefix shortcuts

- **Developer Experience**
  - Comprehensive test suite (161+ tests)
  - Type hints throughout (Python 3.11+)
  - Modern Python packaging with Hatchling
  - Detailed error messages and helpful warnings
  - Backward compatibility aliases for legacy commands

- **Documentation**
  - Comprehensive README with examples
  - Interactive tutorials in DEMOS/TUTORIAL/
  - Detailed release guide (RELEASE.md)
  - Configuration examples and best practices

### Technical Details
- Built with Click for CLI interface
- Pydantic for configuration validation
- Radon and Complexipy for metric analysis
- Pathspec for gitignore-style pattern matching
- 83% test coverage with pytest

### Notes
- Terminal UI (TUI) feature deferred to post-1.0.0 release
- Initial release focuses on CLI-first experience
- Currently supports Python code analysis (JS/TS support planned)

---

For upgrade instructions and more details, see the [README](README.md).
