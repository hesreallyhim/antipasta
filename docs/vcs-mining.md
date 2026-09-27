# Version-control mining

`antipasta vcs` mines git history for churn, change coupling, hotspots, and two test-suite health signals. It is opt-in: history mining never runs on the default analysis path.

## What one pass produces

A single `git log --numstat` over a time window (`--window`, default 90 days) yields:

- `code_churn` per file: lines added plus deleted, and the commit count.
- `change_coupling`: files that change together, measured as co-commit support. This is the strongest coupling signal static analysis cannot see.
- `hotspot`: churn multiplied by the file's highest cyclomatic complexity. Complexity is joined from a report snapshot supplied with `--snapshot`, so no re-analysis happens.
- `test_churn_ratio`: test lines changed per source line changed.
- `co_churn_multiplicity`: the median number of test files touched per commit that touches source. This measures, from history, how many tests move when the source moves.

## Filters

Two filters keep the numbers about the code. Mining is limited to the files the configuration would analyze (source extensions minus ignore patterns and gitignore), because a generated snapshot or a README would otherwise dominate churn. Commits touching more than `--max-commit-files` paths (default 20) are left out of change coupling: a bulk rename or reformat co-changes everything with everything and says nothing about design. Excluding such commits is standard practice in change-coupling analysis.

## Output

`--format text` prints a readable summary; `--format json` prints project report rows. Data goes to stdout and diagnostics to stderr, as with every other command (see [`report-formats.md`](report-formats.md)).

The mining result is not cached. A 90-day log on a repository of antipasta's size costs tens of milliseconds, so keyed caching has not been needed.
