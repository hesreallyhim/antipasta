# Configuration

Configuration is YAML. The JSON schema in `src/antipasta/schemas/metrics-config.schema.json` describes every key; `antipasta config generate` writes a starting file. This page covers where configuration comes from and how the `config` subcommands relate. For the preset system, see [`presets.md`](presets.md).

## Layers

The report and the `config` subcommands resolve the effective configuration from these layers, later ones taking precedence:

1. Shipped defaults (`AntipastaConfig.generate_default()`).
2. The user configuration file: `$XDG_CONFIG_HOME/antipasta/config.yaml`, or `~/.config/antipasta/config.yaml` when the variable is unset; `%APPDATA%\antipasta\config.yaml` on Windows.
3. Entries in the user file's `projects:` map whose key (an absolute repository path) contains the analysis root, applied parent-first so the most specific path wins. This map is accepted only in the user file; `view` and `validate` warn when it appears in a project file.
4. The project file: `.antipasta.yaml` in the analysis root, falling back to the current directory. `ANTIPASTA_CONFIG` names a replacement project file, and `--config` overrides both. When either is given and the file does not exist, resolution fails rather than silently continuing.
5. `--exclude PATTERN` on the command line, which adds to the ignore patterns for one run. Thresholds cannot be overridden from the command line; they live in the configuration files.

Each layer expands its own preset before merging. Scalars and nested blocks merge by key. Lists replace inherited lists, except that `languages` merges by language name while each supplied language's `metrics` list replaces its inherited gates; omitting a metric from that list removes its gate. Every layer is validated against the values it inherits, so a higher layer cannot hide invalid input in a lower one. Unknown top-level keys produce warnings rather than errors.

## Choosing what to see

The tool is multi-purpose, and a reader who only cares about one thing should not have to read the rest. `focus` lists the metric categories to report on, by id: `loc`, `complexity`, `solid`, `maintainability`, `test`, `vcs`, `experimental` (the Category column of [`supported_metrics.md`](supported_metrics.md)). Empty means everything.

```yaml
focus: [loc, complexity]
```

`--focus ID` on the command line (repeatable) overrides the configured list for one run. The terminal table then shows only those categories and counts only their measurements in the footer, the snapshot records the selection under `focus`, and the dashboard opens showing those categories with the rest silenced (the reader can still change the selection on the page).

## The config subcommands

- `config generate` writes a configuration file: the user file by default, `.antipasta.yaml` in the current directory with `--project`, or `--output PATH`. It prompts for thresholds unless `--non-interactive`, and `--preset NAME` applies a preset.
- `config validate [FILE]` validates one file, or, without an argument, both active layers for the analysis root (`--directory`). It reports the non-fatal key warnings and a summary of languages and gates.
- `config view` prints the effective merged configuration for the analysis root (`--format yaml|json|table|summary`), or an explicit file's raw YAML with `--path` and `--format raw`. `--sources` writes the layer that supplied each key to stderr, which is the way to see where a value came from.
- `config path` prints the user file, project file, cache directory, and previous-run snapshot locations resolved on this machine.

## Migrating configurations that used MI

The maintainability index is retired. Remove `defaults.min_maintainability_index` and any `type: maintainability_index` entries from every active configuration layer, including user settings and project overrides. Validation names the retired setting if one remains. Other thresholds and the `maintainability` focus category remain available; that category now shows individual measurements rather than MI. No replacement composite is configured automatically.

Previously saved JSON baselines remain usable. The retired metric is omitted from current dashboard views, and its removal is not counted as an improvement in code. Metric caches are invalidated automatically; no cache deletion is necessary.

## Environment variables

- `ANTIPASTA_CONFIG`: path of the project configuration file, overridden by `--config`.
- `ANTIPASTA_CACHE_DIR`: cache directory; otherwise `$XDG_CACHE_HOME/antipasta` or `~/.cache/antipasta`. See [`caching.md`](caching.md).
- `ANTIPASTA_NO_CACHE`: `1`, `true`, or `yes` disables the metric cache and the previous-run snapshot.
- `ANTIPASTA_JOBS`: number of worker processes for metric collection; the default is the CPU count for 32 or more files and sequential collection below that. See [`architecture.md`](architecture.md).
- `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, and `APPDATA` are used as described above.
