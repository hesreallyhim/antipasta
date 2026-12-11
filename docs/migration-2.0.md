# Migrating from Antipasta 1.x to 2.0

Version 2.0 makes Antipasta a reporting tool centered on the HTML dashboard. It also changes CLI and configuration contracts, so this release deliberately advances the major version. The checked-in version remains the previous release until Release Please prepares the release PR.

## Commands and exit status

| Earlier usage | Current usage |
| --- | --- |
| `antipasta metrics PATH` or `antipasta stats PATH` | `antipasta PATH` |
| File/directory flags (`--files`, `--directory`) | Positional paths: `antipasta src tests/example.py` |
| HTML output through the old command | `antipasta . --html --open` |
| Threshold-based CI failure | Inspect JSON with your own policy, if your project needs a gate |
| Repeated manual reports | Add `antipasta . --html` after your project's checks; see [dashboard workflow](dashboard-workflow.md) |

`antipasta report PATH` remains a hidden alias. The old `metrics` and `stats` commands and the flags `--fail-on`, `--threshold`, `--include-pattern`, `--no-gitignore`, and `--force-analyze` are removed. `-e/--exclude` adds ignore patterns for a run. Set `use_gitignore: false` in configuration when needed.

Thresholds color reports and count measurements; they do not fail a command. Exit status 0 means analysis succeeded, 1 means analysis failed, and invalid command usage may return 2. A CI job that previously relied on an over-threshold exit status must adopt its own policy before upgrading. Running pytest before Antipasta still fails on a test failure through the task runner's normal exit-status handling.

## Configuration

Configuration now resolves in layers: shipped defaults, user configuration, project `.antipasta.yaml`, then an explicit `--config` file. `antipasta config path` shows storage locations and `antipasta config view --sources` shows which layer supplied a value. `config generate` writes user configuration by default; use `antipasta config generate --project` to write project configuration.

- Rename `profile: extreme` to `profile: strict`.
- Remove `defaults.min_maintainability_index` and any `type: maintainability_index` entry from every configuration layer. MI is retired, with no replacement index. Historical snapshots remain readable.
- Move an enabled narrative configuration under `experimental: {narrative: {}}`, or opt in with `--experimental narrative`; the old top-level `narrative` key is removed.
- Remove `exception_discipline` and tree-shape `fan_out_min`/`fan_out_max`. Directory fan-out is reported as a measurement.
- Check duplication settings: trivial bodies are skipped by default, controlled by `duplication.ignore_trivial` and `duplication.min_statements`.

Run `antipasta config validate` after editing, then regenerate your dashboard. Caches invalidate automatically when the analyzer contract changes. Keep saved baselines if you need historical comparisons; removed MI measurements are not counted as improvements.

## Development and release checks

For contributors, ordinary `make test` no longer launches any browser. Install the isolated test browser once with `make install-browser` and run `make test-browser` explicitly. This does not change how `antipasta --html --open` opens a report when a user requests it.

The release workflow validates artifacts before publication. An actual TestPyPI rehearsal and production release remain deliberate maintainer operations; local tests do not prove remote credentials or trusted-publisher settings.
