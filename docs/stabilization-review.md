# Stabilization review follow-up

This work follows the December 10, 2026 review and the merged MI/dashboard changes. The scope is the reproduced correctness defects, local tooling, and release-validation safeguards. The feature roadmap remains separate.

## Findings and regression evidence

| Finding | Resolution | Evidence |
| --- | --- | --- |
| C1: cache order changes measurements | Cache identity includes extension and test-path classification; extraction fingerprint invalidates previous declaration identities. | `test_metrics_cache.py`: cold/warm equivalence in both orders for Python/JS test paths and TS/TSX; safe ordinary renames still reuse entries. |
| C2: scoped gates omitted from reports | All applicable function/class/test gates contribute to terminal and dashboard counts. Per-function Halstead remains informational consistently with the engine. | `test_gate_parity.py`: real engine, snapshot, terminal and executed dashboard JavaScript agree for custom gates. |
| C3: distinct declarations merge | Qualified names and source positions identify declarations, class rows are separate, and decorator positions normalize to the declaration. | `test_snapshot_identity.py` and runner tests: globals/methods, repeated callbacks, class-only rows, decorators and history after line movement. |
| C4: clone scan escapes selected scope | Pydry receives profiles from selected successful Python reports instead of recursively scanning the analysis root. | `test_duplication.py`: explicitly selected files, excluded directories and group minimums after selection. |
| C5: comparisons diverge | All six operators preserve strictness and support zero thresholds; scoring remains finite and satisfied zero caps carry no pressure. | `test_gate_parity.py`: below/at/above boundaries in Python and real JavaScript. |
| C6: constants-only modules vanish | Successful empty fact lists remain in the engine's module inventory. | `test_analysis_scope.py`: constants/empty modules retain edges and coupling on cold and warm runs. |
| C7: relative package imports lose edges | Resolution retains package-entry context for Python and JS/TS. | `test_analysis_scope.py`: package re-exports, nested relative imports and index modules. |
| C8: MTS/CTS discovery omissions | Discovery shares the detector's source extension registry, excluding notebook containers that need a cell extractor. | `test_analysis_scope.py`: complete extension inventory and actual MTS/CTS directory analysis. |
| R1: required checks drift | Live ruleset inspection confirmed stale matrix lint requirements were already removed. Required quick-test now also runs on pull requests, including forks. Browser and latest-dependency jobs feed the required build job. | GitHub `protect-main` ruleset inspected on December 10; workflow triggers and dependencies validated with actionlint. |
| R2: coverage target hides failures | Preserved exit status was fixed in the preceding merged PR and is retained. | `test_makefile.py`: failing checks propagate and preserve the previous dashboard. |
| R3: lint silently repairs files | Ruff defaults to non-mutating checks; validation commands explicitly use `--no-fix`; formatting commands retain `--fix`. | Make/tox/CI commands and a real unused-import lint probe. |
| R4: version policy conflicts with removals | Next release explicitly targets 2.0.0; Release Please owns version changes. | `release-please-config.json` and [migration guide](migration-2.0.md). |
| R5: prerelease parsing fails | PEP 440 parsing provides release-number tuples; publication reads distribution metadata. | `test_release_validation.py`: stable, RC, beta, dev and post versions; wrong versions/tags/commits rejected. |
| Browser launch during ordinary tests | Browser tests require `--run-browser` and use the dedicated Playwright headless shell; system Chrome discovery is removed. Missing dependencies/browsers fail explicit runs. | Ordinary test run skips the browser lane; explicit browser run and missing-browser failure probe. |

## Validation contract

Development installs, tox, and baseline CI use `constraints/development.txt`. Python 3.11 and 3.12 are the tested support baseline. Newer Python versions are permitted by package metadata but remain outside the verified support matrix. A separate CI lane installs current compatible dependencies and treats deprecation warnings as errors.

Release validation runs tests and browser checks before building, then checks source/project/wheel/sdist version agreement, the event commit, a clean checkout, and production tag identity. Installed-wheel smoke tests run outside the source checkout and verify imports, CLI, Python/TypeScript JSON, and packaged HTML resources. Both package indexes receive bounded exact-version download retries and a byte comparison with the tested wheel. TestPyPI package downloads do not use a mixed dependency index.

Integrated local verification:

- `make test`: 705 passed; only the three explicitly opt-in browser tests skipped.
- `make check-ci`: all five tox environments passed (lint, Python 3.11, Python 3.12, isolated browser tests, and package validation).
- `make check-dashboard`: formatting, lint, types, 705 tests and coverage passed; regenerated the dashboard for 102 source files with LOC/complexity selected. Combined statement/branch coverage is 93.86%.
- Clean Python 3.12 baseline, including browsers: 708 passed.
- Current compatible dependencies on Python 3.12: 705 passed, three browser tests intentionally skipped, with deprecation warnings treated as errors; formatting, lint and types passed. Seven deprecated Click filesystem helpers were migrated to pytest fixtures.
- A source archive built both sdist and wheel; wheel contents and release metadata/commit validation passed. The wheel installed and produced CLI, JSON and HTML reports outside the checkout with current runtime dependencies.
- The isolated browser lane passed; forcing a missing browser correctly failed. Actionlint and commit hooks passed.

The baseline and latest dependency environments use separate executions; do not run different mypy versions concurrently against the same cache directory.

## Remaining release operations and product limitations

These changes prepare release validation; they do not publish a package. Hosted Linux CI on the PR, release-app credentials, environment approvals, trusted-publisher settings, and an actual TestPyPI rehearsal still need confirmation when preparing the release. Production dispatch requires a matching version tag. Remove the one-time `release-as` override after 2.0.0 is released.

Known product limitations remain explicit: dependency graphs describe the analyzed root, so imports outside a selected sub-package are external to that graph; project metric subjects still use the existing dotted module/path representation; baseline ranking centers on function complexity and file measurements rather than arbitrary project-level changes such as graph cycles. Broader language parity and a shared Python scoring model remain roadmap work.
