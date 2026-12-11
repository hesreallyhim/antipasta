# Contributing

This project welcomes contributions. You may open an issue to request a new feature or report a bug.

If you plan to make a more substantial PR, it is recommended that you open an issue first to discuss the proposed change.

For all contributors, please be sure that you have read the Code of Conduct.

## Local Setup

antipasta is a Python project. The local default Python version is recorded in `.python-version`; use Python 3.11 unless you are intentionally testing another supported version.

Create the project virtual environment and install development dependencies:

```sh
make install-dev
```

The Makefile creates and uses a local `venv/` directory and installs against `constraints/development.txt`, the tested development dependency baseline. CI and tox use the same constraints; a separate CI lane tests the latest compatible dependencies. Refresh constraints in a clean environment and validate both Python versions before updating them. You do not need to activate it for the documented Make targets.

To install the repository's pre-commit hooks:

```sh
make install-hooks
```

## Common Commands

Show available Make targets:

```sh
make help
```

Format code:

```sh
make format
```

Run linting, type checking, and tests in the local virtual environment:

```sh
make check
```

Run the test suite without launching a browser:

```sh
make test
```

For dashboard browser tests, run `make install-browser` once, then `make test-browser`. These use Playwright's dedicated Chromium headless shell; ordinary test and coverage runs skip them. Explicit browser runs require that setup, and CI runs them before building the package.

Python 3.11 and 3.12 are the currently verified support baseline. The package permits newer Python versions, but they are not yet part of the supported CI matrix. Node.js 24 is used for JavaScript scoring-contract tests; CI requires Node, while local runs skip those tests when it is absent.

Run CI-parity checks through tox, including Python 3.11, Python 3.12, linting, type checking, isolated browser tests, and package validation:

```sh
make check-ci
```

## Refresh the dashboard after local checks

This repository uses Antipasta to inspect itself. For setup in your own application or library, see the [dashboard workflow guide](docs/dashboard-workflow.md). The commands below are the Antipasta repository’s instance of that workflow.

After the initial `make install-dev`, run:

```sh
make check-dashboard
```

This runs formatting and lint checks, type checks, and pytest with branch coverage, in that order. If they succeed, it generates a new dashboard and replaces `antipasta-report.html` only after analysis succeeds. Keep that file open in a browser and reload it after each successful run to see current LOC, complexity, and the other measurements. A failed check or analysis leaves the previous dashboard in place; its generation timestamp still identifies the previous successful report. Coverage remains available separately in `htmlcov/index.html`.

The target uses the existing virtual environment without reinstalling dependencies. To change the analyzed path, output file, or initial focus:

```sh
make check-dashboard REPORT_PATH=src REPORT_OUTPUT=local-dashboard.html REPORT_ARGS='--focus loc --focus complexity'
```

The repository includes an opt-in [manual pre-commit hook](https://pre-commit.com/#confining-hooks-to-run-at-certain-stages) for the same workflow:

```sh
venv/bin/pre-commit run check-dashboard --hook-stage manual --all-files
```

To run it automatically on commits, change that hook's `stages` to `[pre-commit, manual]` in `.pre-commit-config.yaml`, then run `make install-hooks`. The hook runs the complete checks once, without passing staged filenames to pytest or the report. During a commit, pre-commit temporarily hides unstaged changes, so that generated report describes the staged tree; use `make check-dashboard` directly for the current working tree. Keep generated HTML and coverage outputs ignored rather than committing them.

## Before Opening a Pull Request

Before opening a pull request, run:

```sh
make format
make check-ci
```

If you are iterating quickly, `make test-fast` can run the tests most likely to be affected by your recent changes. If its cache appears stale after switching branches, run `make test-fast-clean`.

Keep pull requests focused. If a change affects behavior, include or update tests that demonstrate the expected behavior.

## Maintainers - Release Process

antipasta uses Release Please for normal releases. Contributors do not need to bump versions, edit release notes, create tags, or publish packages manually.

The next release is explicitly configured as 2.0.0 to reflect the documented breaking changes. After that release, remove the one-time `release-as` override from `.github/release-please-config.json` so later releases follow their commit history. See [the migration guide](docs/migration-2.0.md).

Use conventional commit-style PR titles because the squash commit message is what Release Please uses to decide the next version:

- `fix: ...` for patch releases
- `feat: ...` for minor releases
- `feat!: ...` or a `BREAKING CHANGE:` footer for major releases
- `docs: ...`, `test: ...`, `refactor: ...`, `ci: ...`, and `chore: ...` for changes that usually should not create a release by themselves

After changes are merged to `main`, the Release Please workflow opens or updates a release PR. That PR owns the version bump, `CHANGELOG.md`, and release metadata. When the release PR is merged, Release Please creates the GitHub release, and the PyPI publishing workflow publishes the package using trusted publishing.

For maintainers, the usual release checklist is:

```sh
make check-ci
```

Then review the Release Please PR, confirm the version and changelog are correct, merge it, and monitor the `Publish to PyPI` workflow. For a packaging smoke test before a production release, use the manual `Publish to PyPI` workflow with the `testpypi` target.

The publishing workflow checks source and distribution versions against the tested commit, exercises the installed wheel outside the checkout, and verifies that the published wheel matches the tested artifact. Manual production dispatch requires a matching version tag. Before the first release, confirm release-app credentials, environment approvals, and trusted-publisher settings with a TestPyPI rehearsal.

The older local upload flow is not the preferred path. Avoid publishing directly from a workstation unless the automated release pipeline is unavailable and the reason is documented in the release notes or follow-up issue.
