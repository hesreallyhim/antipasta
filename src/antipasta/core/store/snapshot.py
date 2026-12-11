"""Snapshot builder for the report command.

See docs/report-formats.md for the snapshot layout.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from antipasta import __version__
from antipasta.core.model.config import AntipastaConfig
from antipasta.core.model.gates import resolve_gates
from antipasta.core.model.metrics import CLASS_METRICS, MetricResult
from antipasta.core.model.violations import FileReport, ProjectReport, summarize_reports
from antipasta.core.store.treemap import build_treemap_nodes

# Snapshot layout version; the keys are described in docs/report-formats.md.
SCHEMA_VERSION = 2


#: ``details["type"]`` values that mark file-level aggregate rows emitted by
#: runners (they carry a function-count/aggregate, not a real function).
_AGGREGATE_ROW_TYPES = frozenset({"average", "file_maximum"})


def build_snapshot(
    reports: list[FileReport],
    config: AntipastaConfig,
    *,
    root: Path | None = None,
    summary: dict[str, Any] | None = None,
    project_reports: list[ProjectReport] | None = None,
    import_graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a JSON-serializable snapshot of an analysis run.

    Args:
        reports: File reports produced by :class:`MetricAggregator`.
        config: The configuration the analysis ran with (used for thresholds
            and, when ``summary`` is not supplied, the summary computation).
        root: Directory the report paths should be shown relative to.
            Defaults to the current working directory.
        summary: Pre-computed summary (from ``execute_analysis``).  When
            omitted it is recomputed via ``MetricAggregator.generate_summary``.
        project_reports: Project-/directory-scoped reports from the
            derivation stage (empty until derivers register).

    Returns:
        The snapshot dictionary (see ``schema_version`` 2 layout).
    """
    root_path = (root or Path.cwd()).resolve()
    files = [
        _build_file_entry(report, root_path)
        for report in sorted(reports, key=lambda r: str(r.file_path))
    ]
    if summary is None:
        summary = summarize_reports(reports)

    # Machine-neutral root when possible: snapshots get committed to git
    # (metrics history), and an absolute path would churn across machines.
    try:
        root_label = str(root_path.relative_to(Path.cwd()))
    except ValueError:
        root_label = str(root_path)

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tool_version": __version__,
        "root": root_label,
        "summary": summary,
        "thresholds": _build_thresholds(config),
        "language_coverage": _build_language_coverage(files),
        "gates": resolve_gates(config, (entry["language"] for entry in files)),
        "focus": list(config.focus),
        "files": files,
        "project": [report.to_dict() for report in (project_reports or [])],
        "treemap": build_treemap_nodes(files, root_label=root_path.name or str(root_path)),
        "import_graph": import_graph or {"modules": {}, "edges": []},
    }


def _build_file_entry(report: FileReport, root: Path) -> dict[str, Any]:
    """Build the per-file snapshot entry."""
    functions = _group_subjects(report.metrics, class_scope=False)
    classes = _group_subjects(report.metrics, class_scope=True)
    return {
        "path": _relative_posix_path(report.file_path, root),
        "language": report.language,
        "error": report.error,
        "metrics": {
            metric.metric_type.value: metric.value
            for metric in report.metrics
            if metric.function_name is None
        },
        "violations": _build_violations(report, functions, classes),
        "functions": functions,
        "classes": classes,
    }


def _relative_posix_path(file_path: Path, root: Path) -> str:
    """Return ``file_path`` relative to ``root`` (POSIX separators) when possible."""
    try:
        return file_path.resolve().relative_to(root).as_posix()
    except ValueError:
        return file_path.as_posix()


def _qualified_name(metric: MetricResult) -> str:
    """Normalize the naming conventions of the different metric producers."""
    name = metric.function_name or ""
    classname = (metric.details or {}).get("classname")
    return f"{classname}::{name}" if classname and "::" not in name else name


def _select_subject_rows(metrics: list[MetricResult], class_scope: bool) -> list[MetricResult]:
    """Separate function and class rows, excluding file-level aggregates."""
    return [
        metric
        for metric in metrics
        if metric.function_name is not None
        and (metric.metric_type in CLASS_METRICS) == class_scope
        and (metric.details or {}).get("type") not in _AGGREGATE_ROW_TYPES
    ]


def _positioned_names(rows: list[MetricResult]) -> dict[tuple[str, int], set[str]]:
    """Index qualified spellings by bare name AND position, never name alone."""
    names: dict[tuple[str, int], set[str]] = {}
    for metric in rows:
        if metric.line_number is not None:
            name = _qualified_name(metric)
            key = (name.rsplit("::", 1)[-1], metric.line_number)
            names.setdefault(key, set()).add(name)
    return names


def _located_key(
    metric: MetricResult, names: dict[tuple[str, int], set[str]]
) -> tuple[str, int | None]:
    """Prefer the qualified spelling seen at this same source position."""
    name = _qualified_name(metric)
    if name == "(anonymous)":
        name = _anonymous_alias(metric.line_number, names)
    if metric.line_number is not None and "::" not in name:
        candidates = names.get((name, metric.line_number), set())
        qualified = {candidate for candidate in candidates if "::" in candidate}
        if len(qualified) == 1:
            name = next(iter(qualified))
    return name, metric.line_number


def _anonymous_alias(line: int | None, names: dict[tuple[str, int], set[str]]) -> str:
    """Use a callback's descriptive name when its source position is unique."""
    aliases = {
        candidate
        for (_, position), candidates in names.items()
        if position == line
        for candidate in candidates
        if candidate != "(anonymous)"
    }
    return next(iter(aliases)) if len(aliases) == 1 else "(anonymous)"


def _compatible_name(name: str, candidate: str) -> bool:
    return candidate == name or ("::" not in name and candidate.rsplit("::", 1)[-1] == name)


def _unlocated_key(
    metric: MetricResult, located: set[tuple[str, int | None]]
) -> tuple[str, int | None] | None:
    """Merge old/unlocated rows only when their owner is unambiguous."""
    name = _qualified_name(metric)
    candidates = {key for key in located if _compatible_name(name, key[0])}
    if len(candidates) == 1:
        return next(iter(candidates))
    # An ambiguous legacy row must not overwrite one function's metrics or
    # fabricate an extra function. Current producers retain source positions.
    return None if candidates else (name, None)


def _group_subjects(metrics: list[MetricResult], *, class_scope: bool) -> list[dict[str, Any]]:
    """Group one scope by qualified name and source position.

    Different declarations sharing a name remain separate entries. Source
    positions join bare structural rows to qualified complexity rows without
    conflating a global function with a same-named method.
    """
    rows = _select_subject_rows(metrics, class_scope)
    names = _positioned_names(rows)
    located = {_located_key(metric, names) for metric in rows if metric.line_number is not None}
    subjects: dict[tuple[str, int | None], dict[str, Any]] = {}
    for metric in rows:
        key = (
            _located_key(metric, names)
            if metric.line_number is not None
            else _unlocated_key(metric, located)
        )
        if key is not None:
            entry = subjects.setdefault(key, {"name": key[0], "line": key[1], "metrics": {}})
            entry["metrics"][metric.metric_type.value] = metric.value
    return sorted(
        subjects.values(), key=lambda row: (row["line"] is None, row["line"] or 0, row["name"])
    )


def _build_violations(
    report: FileReport, functions: list[dict[str, Any]], classes: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Keep the same scope and canonical name on metrics and their violations."""
    rows = []
    for violation in report.violations:
        row = violation.to_dict()
        if violation.function_name is None:
            row["scope"] = "file"
        else:
            is_class = violation.metric_type in CLASS_METRICS
            row["scope"] = "class" if is_class else "function"
            subjects = classes if is_class else functions
            match = matching_subject(violation.function_name, violation.line_number, subjects)
            if match is not None:
                row["function"] = match["name"]
        rows.append(row)
    return rows


def matching_subject(
    name: str, line: int | None, subjects: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Resolve a legacy bare violation name only when the subject is unique."""
    candidates = [
        subject
        for subject in subjects
        if _compatible_name(name, subject["name"]) or name == "(anonymous)"
    ]
    positioned = [
        subject for subject in candidates if line is not None and subject.get("line") == line
    ]
    if positioned:
        candidates = positioned
    return candidates[0] if len(candidates) == 1 else None


def _build_thresholds(config: AntipastaConfig) -> dict[str, dict[str, Any]]:
    """Map metric types to the global default threshold and direction.

    These are the ``defaults`` block only; the per-language gates actually in
    force are in the ``gates`` block. Kept so older readers keep working.
    ``direction`` is ``"max"`` when values at or below the threshold are good
    and ``"min"`` when values at or above the threshold are good.
    """
    defaults = config.defaults
    return {
        "cyclomatic_complexity": {
            "threshold": float(defaults.max_cyclomatic_complexity),
            "direction": "max",
        },
        "cognitive_complexity": {
            "threshold": float(defaults.max_cognitive_complexity),
            "direction": "max",
        },
        "halstead_volume": {
            "threshold": float(defaults.max_halstead_volume),
            "direction": "max",
        },
        "halstead_difficulty": {
            "threshold": float(defaults.max_halstead_difficulty),
            "direction": "max",
        },
        "halstead_effort": {
            "threshold": float(defaults.max_halstead_effort),
            "direction": "max",
        },
    }


def _build_language_coverage(files: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Compute which metric types were actually observed for each language.

    The HTML report uses this to label per-language coverage: a metric a
    language's runners never produce renders as neutral rather than as passing.
    """
    coverage: dict[str, set[str]] = {}
    for entry in files:
        seen = coverage.setdefault(entry["language"], set())
        seen.update(entry["metrics"])
        for subject in [*entry["functions"], *entry["classes"]]:
            seen.update(subject["metrics"])
    return {language: sorted(metrics) for language, metrics in sorted(coverage.items())}


def collect_most_complex_functions(snapshot: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Rank functions by ``max(cyclomatic, cognitive)`` complexity, highest first.

    Functions with neither complexity metric are excluded.  Ties are broken
    by path/name for deterministic output.
    """
    rows: list[dict[str, Any]] = []
    for entry in snapshot["files"]:
        for function in entry["functions"]:
            cyclomatic = function["metrics"].get("cyclomatic_complexity")
            cognitive = function["metrics"].get("cognitive_complexity")
            candidates = [v for v in (cyclomatic, cognitive) if v is not None]
            if not candidates:
                continue
            rows.append({
                "score": max(candidates),
                "cyclomatic": cyclomatic,
                "cognitive": cognitive,
                "name": function["name"],
                "path": entry["path"],
                "line": function["line"],
            })

    rows.sort(key=lambda r: (-r["score"], r["path"], r["name"]))
    return rows[: limit if limit > 0 else len(rows)]
