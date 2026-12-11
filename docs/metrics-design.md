# Metrics design notes

Design decisions behind the project-scope derivers in `core/derive`. Definitions and value ranges are in [`supported_metrics.md`](supported_metrics.md); expanded descriptions of the project-defined metrics are in [`project_defined_metrics.md`](project_defined_metrics.md).

## Lack of cohesion

`lack_of_cohesion` follows the connected-components formulation (LCOM4 in the literature). Methods are nodes, connected when they share state or call one another, and the value is the number of responsibility clusters: a class with a value of 3 is three classes wearing one name.

Two methods are connected when:

- both touch the same field through `self`, `cls` or `this`;
- one calls the other, or reads a property the other defines;
- both call the same inherited method. State reached through a base class is still shared state; `email.message.MIMEPart`, for example, reaches its payload only through `Message` methods.

The following do not count as clusters:

- dunder methods other than `__init__` (protocol plumbing);
- stub methods and abstract declarations. They touch nothing by definition, so an interface with fifty declared methods is not fifty responsibilities;
- a stateless method that touches no field and shares nothing. A helper parked on the class is not a reason for the class to change; these are reported separately in details as `stateless_methods`;
- a cluster consisting only of `__init__` or `constructor` (setup, not a responsibility).

With these rules, 37 of 1,022 classes across the standard library, click, pydantic and packaging have more than one component, and they are the splits a maintainer would recognize: `unittest.TestCase` into instance lifecycle and class-level cleanup, pydantic's `BaseModel` into construction, dumping and schema groups.

## Import graph

The import-graph deriver builds the module dependency graph from the raw import facts and derives the coupling metrics per module: efferent and afferent coupling, instability, dependency cycles (an iterative strongly-connected-components pass), stable-dependencies violations, and package-level rollups. Extraction stays path-independent; all resolution happens in the deriver, where the module table is known.

Resolution is an approximation, labeled where it matters. Targets are matched longest-prefix-first against the analyzed module set. Relative imports resolve directly. Absolute imports resolve only through the analyzed package's own name when the root is a package: `antipasta src/pkg` makes `pkg.core.x` resolve to `core.x`, while `import subprocess` inside `pkg` stays external even if `pkg/subprocess.py` exists. A non-package root such as `antipasta src` matches absolute imports as written. Imports that resolve outside the analyzed set are external and count toward nothing.

Only imports that execute at module import time are dependency edges. Imports deferred into function bodies or guarded by `TYPE_CHECKING` are how Python code breaks cycles on purpose; counting them as edges would report cycles that never occur. They are surfaced separately as `deferred_imports`.

Thresholds are opt-in. Rows are informational until an `import_graph` block exists in configuration. With one, cycles count as over threshold unless `forbid_cycles` is false, and stable-dependencies violations have the threshold `max_stable_dependencies_violations` (default 0).

## Duplication

Clone detection uses pydry, the project's companion engine (PyPI package `pydry-cli`, import name `pydry`). It finds exact structural duplicates after syntax-tree normalization, that is, Type-2 clones where local names and constants can be normalized away.

Unlike the other derivers, this one runs only when a `duplication` block is present in configuration. Only the selected, successfully analyzed Python files are re-parsed on each run and passed to pydry as explicit function profiles; it does not scan the root again. File selections and exclusions therefore apply to clone detection as well. The default command path does not pay for this optional pass. The block's keys:

- `min_count` (default 2): the smallest clone group that is reported.
- `min_statements` (default 2): bodies with fewer statements never form a clone group.
- `ignore_trivial` (default true): skip stubs, accessors, and call-free boilerplate (pydry's trivial rule).
- `normalize_local_names` (default true) and `normalize_constants` (default false): which differences the normalization erases before comparison.
- `max_ratio` (optional): when set, the per-file duplicated-lines ratio must stay at or below it; without it the rows stay informational.

The dependency is probed before use so that a broken environment yields a diagnostic row instead of a crashed run.

## Module tree shape and layering

The tree-shape deriver consumes only the analyzed file list, with no parsing and no per-file facts, and emits one `directory_children` row per directory. It is a size fact for the report and never a gate: benchmarking against the standard library and common packages showed flat packages of thirty modules to be ordinary, and a child count cannot distinguish a missing layer from a wide one. Children are counted from paths, so the metric is language-agnostic. `__init__.py` and `__main__.py` do not count as children, and the `tree_shape.exclude` patterns remove directories from the count.

The layering check lives in the same module and runs against the import facts. `tree_shape.layers` lists layers top to bottom, for example `[cli, report, runners, core]`. A module in an earlier layer may import later layers; a later layer importing an earlier one is an upward-import violation. Modules whose top segment matches no layer are ignored. Without a configured order there is nothing to compute; no ordering is invented.
