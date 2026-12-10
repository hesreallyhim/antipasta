# Keep your project's dashboard current

Antipasta's dashboard can be regenerated as part of any project's development workflow. Run your existing checks, then run `antipasta . --html`. Keep the resulting file open and reload it after a successful run to inspect LOC, complexity, and changes since the previous analysis. This works with an installed Antipasta package; you do not need to develop Antipasta itself.

Antipasta writes a completed report to the final output path atomically. If analysis or writing fails, the previous report remains available with its original generation timestamp. The report command does not run your test suite or decide which checks should precede it; your project's task runner or hooks supply that ordering.

## An ordered Makefile workflow

Install Antipasta alongside your project's development tools in its `venv`. The example below assumes a Python project with source in `src/`, pytest, and pytest-cov. Adapt the test command and source path to your project, and keep dependency versions in your usual development requirements or lockfile.

Add these targets to your project's Makefile. Recipe lines must start with a tab:

```make
VENV_DIR ?= venv
PYTEST ?= $(VENV_DIR)/bin/pytest
ANTIPASTA ?= $(VENV_DIR)/bin/antipasta
REPORT_PATH ?= .
REPORT_OUTPUT ?= antipasta-report.html
REPORT_ARGS ?= --focus loc --focus complexity

.PHONY: help dashboard check-dashboard

help:  ## Show available targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "%-20s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

dashboard:  ## Refresh the dashboard without running checks
	$(ANTIPASTA) "$(REPORT_PATH)" --html -o "$(REPORT_OUTPUT)" $(REPORT_ARGS)

check-dashboard:  ## Run tests with coverage, then refresh the dashboard
	$(PYTEST) --cov=src --cov-report=term-missing --cov-report=html
	$(ANTIPASTA) "$(REPORT_PATH)" --html -o "$(REPORT_OUTPUT)" $(REPORT_ARGS)
```

Run `make check-dashboard` after a change. Its recipe stops if pytest fails, leaving the dashboard from the last successful run. Add formatting, lint, or type-check commands before pytest if those are part of your checks. Keep the commands in one recipe: listing independent prerequisite targets would allow `make -j` to run them in parallel.

Use `make dashboard` when you want fresh measurements without rerunning tests. `REPORT_PATH`, `REPORT_OUTPUT`, and `REPORT_ARGS` configure the report:

```sh
make check-dashboard REPORT_PATH=src REPORT_OUTPUT=dashboard.html
make dashboard REPORT_ARGS='--focus loc --focus complexity --open'
```

The initial focus may be overridden by an existing URL hash or saved browser selection; use the dashboard controls or clear those selections if needed. `--save-baseline` also works with these targets and writes its sidecar alongside the final output file. See [comparing runs](html-report.md#comparing-runs).

Ignore generated artifacts in your repository, adjusting the output filename if needed:

```gitignore
/antipasta-report.html
/htmlcov/
/.coverage
```

Coverage is a separate report at `htmlcov/index.html`. Running pytest-cov before Antipasta does not import coverage into the dashboard; [test-health](test-health.md) is the separate coverage-analysis command.

## Run the same workflow through pre-commit

To run your checks and dashboard refresh when committing, add this local hook to your project's `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: local
    hooks:
      - id: check-dashboard
        name: Check project and refresh dashboard
        entry: make check-dashboard
        language: system
        pass_filenames: false
        always_run: true
        require_serial: true
        stages: [pre-commit, manual]
```

Install the hooks with `venv/bin/pre-commit install`, or invoke this hook explicitly:

```sh
venv/bin/pre-commit run check-dashboard --hook-stage manual --all-files
```

Use `stages: [manual]` if you prefer to opt into each run. The Make recipe supplies the dependency between successful tests and regeneration. It analyzes the configured project path rather than only the filenames passed by Git. During a commit, pre-commit temporarily hides unstaged changes to tracked files; use `make check-dashboard` directly to inspect your working tree. See the [pre-commit documentation](https://pre-commit.com/#pre-commit-configyaml---hooks).

### A report-only hook

Antipasta also provides the reusable hook `antipasta-dashboard` in [`.pre-commit-hooks.yaml`](../.pre-commit-hooks.yaml). It installs Antipasta into a pre-commit Python environment and runs `antipasta --html` once per invocation. Configure `args`, for example `[., --focus, loc, --focus, complexity]`, to select your project's analysis path and dashboard focus.

The hook manifest is new in this unreleased change. When referencing `https://github.com/hesreallyhim/antipasta` from a consumer's pre-commit configuration, pin a published commit or release containing the manifest; the existing 1.2.0 release does not provide this hook.

The report-only hook does not run tests. If you place it after separate check hooks and require those checks to pass first, set top-level `fail_fast: true`; pre-commit otherwise continues after a failed hook. The combined Make hook above keeps that sequencing within one task. See [pre-commit's `fail_fast` setting](https://pre-commit.com/#pre-commit-configyaml---top-level).

## Other test runners and CI

The integration point is the same for JavaScript, TypeScript, or another task runner: append `antipasta . --html` after the project's successful checks. For example, with Antipasta on `PATH`, `npm test && antipasta . --html --focus loc --focus complexity` generates the dashboard only when the tests pass. A CI job can run the same command and retain the HTML as an artifact.

This workflow regenerates the report file; it does not start a file watcher or automatically reload browser tabs. Antipasta's own [contributor workflow](../CONTRIBUTING.md#refresh-the-dashboard-after-local-checks) uses this integration to inspect its source.
