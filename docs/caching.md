# Caching

antipasta keeps two caches under one directory: a content-addressed store of per-file metric results, and the previous-run snapshot the `report` command compares against.

## Location and switches

The cache directory is `$ANTIPASTA_CACHE_DIR` when set, else `$XDG_CACHE_HOME/antipasta`, else `~/.cache/antipasta`. `antipasta config path` prints the resolved location. Setting `ANTIPASTA_NO_CACHE=1` (or `true`, `yes`) disables both caches for a run; nothing is read or written.

The metric store is unbounded. Entries are a few kilobytes each, so it grows slowly; `MetricsCache.clear()` removes the directory to reclaim the space.

## The metric cache

Static extraction depends on file content, the parser selected by the filename extension, and whether the path is classified as a test. An entry is keyed by a sha256 over the analyzer fingerprint, the language, the lowercase extension, the test-path classification, and the file bytes, and stores path-independent metric rows and fact rows. Warm runs skip the parsers entirely, including the process pool, since only cache misses are dispatched to workers.

Properties the store maintains:

- The fingerprint folds in the antipasta version, the Python major.minor version, the versions of the analyzer packages (radon, complexipy, lizard, tree-sitter and its two grammars), and an entry-format version. Upgrading any of these makes old entries natural misses; there is no manual invalidation step and no migration code.
- Entries never store the file path. Metric rows are rehydrated against the path being analyzed, so renames and repository clones still hit when the extension and test classification remain the same. Moving into a test directory or changing parser mode produces a miss.
- Results carrying runner errors are never cached. An error may be transient (a missing analyzer, an unreadable file) and must be observed again.
- The cache is best-effort. Unreadable or corrupt entries are treated as misses and failed writes are ignored. Writes are atomic (temporary file plus rename), so concurrent runs can share a directory.

## The previous-run snapshot

The report saves the snapshot of each complete analysis under `<cache dir>/snapshots/`, one slot per analysis root per repository checkout (worktrees never share a slot). The next run over the same selection loads it and shows deltas in the terminal table and the HTML report.

The snapshot file itself is a normal, portable JSON snapshot. A small sidecar records the selection it was made for (root, the files and directories named, ignore patterns, gitignore handling) and a content digest. A mismatched selection, a damaged file, or a different `schema_version` is a miss, so unrelated runs are never compared; thresholds are deliberately not part of the selection, because both snapshots are evaluated with the current thresholds. Cache I/O never turns a successful analysis into an error.

An explicit `--baseline FILE` replaces the cached previous run for that invocation. See [`report-formats.md`](report-formats.md).
