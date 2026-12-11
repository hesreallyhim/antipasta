"""Pure diff logic between two report snapshots.

``diff`` compares a baseline snapshot against a current one and returns a
:class:`~antipasta.core.store.snapshot_diff_types.SnapshotDiff`. See
docs/report-formats.md for the constraints.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from antipasta.core.model.metrics import CLASS_METRICS
from antipasta.core.store.snapshot import matching_subject
from antipasta.core.store.snapshot_diff_types import (
    DEFAULT_EPSILON,
    FileDelta,
    FunctionDelta,
    MetricDelta,
    SnapshotDiff,
    ViolationChanges,
    ViolationRecord,
)

__all__ = [
    "DEFAULT_EPSILON",
    "FileDelta",
    "FunctionDelta",
    "MetricDelta",
    "SnapshotDiff",
    "ViolationChanges",
    "ViolationRecord",
    "diff",
]

#: Metrics feeding the per-function complexity score (mirrors the report UI).
_SCORE_METRICS = ("cyclomatic_complexity", "cognitive_complexity")


def diff(
    old: dict[str, Any], new: dict[str, Any], *, epsilon: float = DEFAULT_EPSILON
) -> SnapshotDiff:
    """Diff two snapshots; ``old`` is the baseline, ``new`` the current run."""
    old_files = _index_files(old)
    new_files = _index_files(new)

    file_deltas: list[FileDelta] = []
    function_deltas: list[FunctionDelta] = []
    for path in sorted(old_files.keys() & new_files.keys()):
        file_delta, fn_deltas = _diff_file(path, old_files[path], new_files[path], epsilon)
        if file_delta is not None:
            file_deltas.append(file_delta)
        function_deltas.extend(fn_deltas)
    function_deltas.sort(key=lambda fd: (-fd.score_delta, fd.path, fd.name))

    return SnapshotDiff(
        files_added=sorted(new_files.keys() - old_files.keys()),
        files_removed=sorted(old_files.keys() - new_files.keys()),
        file_deltas=file_deltas,
        function_deltas=function_deltas,
        violation_changes=_diff_violations(old_files, new_files),
        warnings=_schema_warnings(old, new),
    )


def _schema_warnings(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Warn (once) when the two snapshots use different schema versions."""
    old_schema = old.get("schema_version")
    new_schema = new.get("schema_version")
    if old_schema == new_schema:
        return []
    return [
        f"baseline snapshot has schema_version {old_schema!r} but the current "
        f"snapshot has {new_schema!r}; diffing the fields that match"
    ]


def _index_files(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index a snapshot's file entries by path, skipping malformed entries."""
    files = snapshot.get("files") or []
    return {
        entry["path"]: entry
        for entry in files
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    }


def _numeric_metrics(entry: dict[str, Any]) -> dict[str, float]:
    """Extract the numeric metric values from a file or function entry."""
    metrics = entry.get("metrics") or {}
    return {
        key: float(value)
        for key, value in metrics.items()
        if isinstance(value, int | float) and not isinstance(value, bool)
    }


def _diff_metrics(
    old_entry: dict[str, Any], new_entry: dict[str, Any], epsilon: float
) -> list[MetricDelta]:
    """Deltas for metrics present (and numeric) in both entries, above epsilon."""
    old_metrics = _numeric_metrics(old_entry)
    new_metrics = _numeric_metrics(new_entry)
    deltas = [
        MetricDelta(
            metric=key,
            old_value=old_metrics[key],
            new_value=new_metrics[key],
            delta=new_metrics[key] - old_metrics[key],
        )
        for key in sorted(old_metrics.keys() & new_metrics.keys())
    ]
    return [d for d in deltas if abs(d.delta) > epsilon]


FunctionKey = tuple[str, int | None]


def _function_rows(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Ignore malformed rows and legacy class rows stored as functions."""
    rows = []
    for fn in entry.get("functions") or []:
        if not isinstance(fn, dict) or not isinstance(fn.get("name"), str):
            continue
        metrics = fn.get("metrics") or {}
        if metrics and set(metrics).issubset(CLASS_METRICS):
            continue
        rows.append(fn)
    return rows


def _paired_functions(
    old_entry: dict[str, Any], new_entry: dict[str, Any]
) -> tuple[dict[FunctionKey, dict[str, Any]], dict[FunctionKey, dict[str, Any]]]:
    """Match unique names across moves; require positions for repeated names.

    A repeated callback name is not a stable identity by itself. If those
    declarations move, report churn rather than guessing their correspondence.
    """
    old_rows, new_rows = _function_rows(old_entry), _function_rows(new_entry)
    duplicates = {
        name
        for rows in (old_rows, new_rows)
        for name, count in Counter(fn["name"] for fn in rows).items()
        if count > 1
    }
    return _index_functions(old_rows, duplicates), _index_functions(new_rows, duplicates)


def _index_functions(
    rows: list[dict[str, Any]], duplicates: set[str]
) -> dict[FunctionKey, dict[str, Any]]:
    return {(fn["name"], fn.get("line") if fn["name"] in duplicates else None): fn for fn in rows}


def _function_label(key: FunctionKey) -> str:
    name, line = key
    return name if line is None else f"{name} [line {line}]"


def _complexity_score(fn: dict[str, Any]) -> float | None:
    """``max(cyclomatic, cognitive)`` — the report's function ranking score."""
    metrics = _numeric_metrics(fn)
    values = [metrics[key] for key in _SCORE_METRICS if key in metrics]
    return max(values) if values else None


def _is_current_violation(violation: Any) -> bool:
    """Retirement of MI must not appear as a resolved code-quality issue."""
    return isinstance(violation, dict) and violation.get("type") != "maintainability_index"


def _violating_functions(
    entry: dict[str, Any], functions: dict[FunctionKey, dict[str, Any]]
) -> set[FunctionKey]:
    """Identify exact function owners, including historical bare-name rows."""
    keys = set()
    for violation in entry.get("violations") or []:
        if not _is_current_violation(violation) or violation.get("type") in CLASS_METRICS:
            continue
        match = _violation_function(violation, functions)
        if match is not None:
            keys.add(match)
    return keys


def _violation_function(
    violation: dict[str, Any], functions: dict[FunctionKey, dict[str, Any]]
) -> FunctionKey | None:
    name = violation.get("function")
    if not isinstance(name, str) or violation.get("type") in CLASS_METRICS:
        return None
    match = matching_subject(name, violation.get("line_number"), list(functions.values()))
    return next((key for key, fn in functions.items() if fn is match), None)


def _diff_file(
    path: str,
    old_entry: dict[str, Any],
    new_entry: dict[str, Any],
    epsilon: float,
) -> tuple[FileDelta | None, list[FunctionDelta]]:
    """Diff one file present in both snapshots.

    Returns the file-level delta (or ``None`` when nothing changed) and the
    per-function deltas for functions present on both sides.
    """
    metric_deltas = _diff_metrics(old_entry, new_entry, epsilon)
    old_functions, new_functions = _paired_functions(old_entry, new_entry)
    functions_added = sorted(
        _function_label(key) for key in new_functions.keys() - old_functions.keys()
    )
    functions_removed = sorted(
        _function_label(key) for key in old_functions.keys() - new_functions.keys()
    )

    old_violating = _violating_functions(old_entry, old_functions)
    new_violating = _violating_functions(new_entry, new_functions)
    function_deltas = []
    for key in sorted(old_functions.keys() & new_functions.keys(), key=_function_label):
        newly_violating = key in new_violating - old_violating
        fn_delta = _diff_function(
            path, old_functions[key], new_functions[key], newly_violating, epsilon
        )
        if fn_delta is not None:
            function_deltas.append(fn_delta)

    file_delta = None
    if metric_deltas or functions_added or functions_removed:
        file_delta = FileDelta(
            path=path,
            metric_deltas=metric_deltas,
            functions_added=functions_added,
            functions_removed=functions_removed,
        )
    return file_delta, function_deltas


def _diff_function(
    path: str,
    old_fn: dict[str, Any],
    new_fn: dict[str, Any],
    new_violation: bool,
    epsilon: float,
) -> FunctionDelta | None:
    """Delta for one function present in both snapshots.

    ``None`` when the function has no comparable complexity score on both
    sides, or when the score change is within epsilon and no new violation
    appeared.
    """
    old_score = _complexity_score(old_fn)
    new_score = _complexity_score(new_fn)
    if old_score is None or new_score is None:
        return None
    score_delta = new_score - old_score
    if abs(score_delta) <= epsilon and not new_violation:
        return None
    line = new_fn.get("line")
    return FunctionDelta(
        path=path,
        name=str(new_fn.get("name")),
        line=line if isinstance(line, int) else None,
        old_score=old_score,
        new_score=new_score,
        score_delta=score_delta,
        metric_deltas=_diff_metrics(old_fn, new_fn, epsilon),
        new_violation=new_violation,
    )


def _violation_records(
    files: dict[str, dict[str, Any]], other_files: dict[str, dict[str, Any]]
) -> dict[tuple[str, str, str], str]:
    """Index violations by ``(path, metric, function)``, mapping to messages.

    Line numbers are deliberately not part of the identity: code above a
    function moving it down the file must not read as a new violation.
    """
    records: dict[tuple[str, str, str], str] = {}
    for path, entry in files.items():
        functions, _ = _paired_functions(entry, other_files.get(path, {}))
        for violation in entry.get("violations") or []:
            if not _is_current_violation(violation):
                continue
            function = _violation_function(violation, functions)
            name = (
                _function_label(function)
                if function is not None
                else str(violation.get("function"))
            )
            key = (path, str(violation.get("type")), name)
            records[key] = str(violation.get("message"))
    return records


def _diff_violations(
    old_files: dict[str, dict[str, Any]], new_files: dict[str, dict[str, Any]]
) -> ViolationChanges:
    """Violations added and removed, including those in added/removed files."""
    old_records = _violation_records(old_files, new_files)
    new_records = _violation_records(new_files, old_files)
    return ViolationChanges(
        added=_to_records(new_records.keys() - old_records.keys(), new_records),
        removed=_to_records(old_records.keys() - new_records.keys(), old_records),
    )


def _to_records(
    keys: set[tuple[str, str, str]], source: dict[tuple[str, str, str], str]
) -> list[ViolationRecord]:
    """Materialize sorted :class:`ViolationRecord` rows for the given keys."""
    return [
        ViolationRecord(
            path=path,
            metric=metric,
            function=None if function == "None" else function,
            message=source[(path, metric, function)],
        )
        for path, metric, function in sorted(keys)
    ]
