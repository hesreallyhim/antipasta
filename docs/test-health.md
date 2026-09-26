# Test-suite health

Three producers measure the state of a test suite. Static test smells come from the structural runner and appear in any `antipasta` run over a test tree. Coverage-matrix analytics come from `antipasta test-health` and need a coverage.py artifact. Two history-based signals come from `antipasta vcs` and are described in [`vcs-mining.md`](vcs-mining.md).

## Static test smells

The structural runners emit these rows only for test functions in test-looking files (`tests/`, `test/` and `__tests__/` directories, `test_*` names, and the `_test`, `.test` and `.spec` suffixes), so they appear when a test tree is analyzed and never mix with source metrics. A Python test is a `test_*` function; a JavaScript test is the callback of `it(...)` or `test(...)`, and its row is named by the test's title. All three are single-walk counts over the statements the function owns directly:

- `assertions_per_test`: plain `assert` statements plus mock-style assert calls. A test with thirty assertions is a change detector rather than a specification.
- `mock_call_assertions`: calls whose name starts with `assert_called`, `assert_awaited`, `assert_not_called`, or `assert_has_calls`, and in JavaScript the `toHaveBeenCalled*`, `toBeCalled*` and sinon `called*` matchers. These pin the implementation rather than the contract.
- `big_literal_assertions`: assertions that compare against an inline dict, list, set, or tuple literal with eight or more elements. Comparing against a large inline structure is hand-rolled snapshot testing.

The `testing` preset gates these; see [`presets.md`](presets.md).

## Coverage-matrix analytics

`antipasta test-health` reads a coverage.py data file recorded with dynamic contexts (`pytest --cov --cov-context=test`, default path `.coverage`). It ingests the artifact and runs nothing itself. From the resulting test-by-line matrix it derives:

- `suite_redundancy_index`: one minus the greedy set-cover size divided by the suite size. This is the share of tests that add no line coverage the rest of the suite does not already provide. The row's details carry the test count, the cover size, and a sample of the tests whose unique-coverage ratio (lines only this test covers, divided by the lines it covers) is zero. Those tests are redundancy candidates, not conclusions: line subsumption is not semantic redundancy, and the details say so.
- `blast_radius` per file: the number of distinct tests that execute it, the direct predictor of how many tests break when the file changes.

Each section lists at most 15 rows. The `coverage` package is an optional runtime dependency (present wherever pytest-cov is); when it is absent, the loader raises a message saying so.
