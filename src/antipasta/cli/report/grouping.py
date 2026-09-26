"""The ``--by directory|module`` table: file, function and line-count aggregates."""

from __future__ import annotations

from collections import defaultdict
import os
from pathlib import Path
import statistics
from typing import Any

from antipasta.core.model.metrics import MetricType

LOC_METRICS = [
    MetricType.LINES_OF_CODE.value,
    MetricType.LOGICAL_LINES_OF_CODE.value,
    MetricType.SOURCE_LINES_OF_CODE.value,
    MetricType.COMMENT_LINES.value,
    MetricType.BLANK_LINES.value,
]
LOCATION_WIDTH = 30
COLUMN_WIDTHS = [30, 8, 10, 12, 10]
EXTRA_COLUMN_WIDTH = 15
SEPARATOR = "=" * 60
DERIVED_AVERAGES = ("avg_file_loc", "avg_function_loc")

Bucket = dict[str, Any]


def format_grouped_table(reports: list[Any], by: str, root: Path) -> str:
    """Render the grouped statistics table for ``by`` in ``directory`` or ``module``."""
    groups = group_by_directory(reports, root) if by == "directory" else group_by_module(reports)
    lines = ["", SEPARATOR, f"CODE METRICS BY {by.upper()}", SEPARATOR, ""]
    headers = _headers(groups)
    lines.extend((_row(headers), "-" * sum(len(header) + 3 for header in headers)))
    lines.extend(_row(_cells(location, data, headers)) for location, data in sorted(groups.items()))
    return "\n".join(lines)


# Grouping


def _new_bucket() -> Bucket:
    return {"files": [], "function_names": set(), "metrics": defaultdict(list)}


def _record(bucket: Bucket, report: Any) -> None:
    """Record a report's function names and line-count metric values."""
    bucket["files"].append(report)
    for metric in report.metrics:
        if metric.function_name:
            bucket["function_names"].add(metric.function_name)
        if metric.metric_type.value in LOC_METRICS:
            bucket["metrics"][metric.metric_type.value].append(metric.value)


def _file_loc(report: Any) -> int:
    return next(
        (
            m.value
            for m in report.metrics
            if m.metric_type == MetricType.LINES_OF_CODE and m.function_name is None
        ),
        0,
    )


def _entry(bucket: Bucket, *, per_file: bool) -> Bucket:
    """One table row: counts, line totals and the average of each recorded metric.

    Directory rows average one value per file (``per_file``); module rows
    average every recorded value.
    """
    files = bucket["files"]
    unique = list({id(report): report for report in files}.values())
    locs = [loc for loc in map(_file_loc, files) if loc > 0]
    entry: Bucket = {"file_count": len(unique), "function_count": len(bucket["function_names"])}
    entry["avg_file_loc"] = int(statistics.mean(locs)) if locs else 0
    entry["total_loc"] = sum(locs)
    for name, values in bucket["metrics"].items():
        if values:
            sample = values[: len(unique)] if per_file else values
            entry[f"avg_{name}"] = statistics.mean(sample)
    return entry


def group_by_module(reports: list[Any]) -> dict[str, Bucket]:
    """Group by Python package, walking up through ``__init__.py`` files."""
    buckets: dict[str, Bucket] = defaultdict(_new_bucket)
    for report in reports:
        _record(buckets[_module_name(report.file_path)], report)
    return {name: _entry(bucket, per_file=False) for name, bucket in buckets.items()}


def _module_name(file_path: Path) -> str:
    parts: list[str] = []
    current = file_path.parent
    while current != current.parent and (current / "__init__.py").exists():
        parts.insert(0, current.name)
        current = current.parent
    return ".".join(parts) if parts else "<root>"


def group_by_directory(reports: list[Any], root: Path, depth: int = 1) -> dict[str, Bucket]:
    """Group by directory, rolling every file up into its ancestors."""
    if not reports:
        return {}
    buckets: dict[Path, Bucket] = defaultdict(_new_bucket)
    for report in reports:
        for ancestor in _ancestors(report.file_path.parent):
            _record(buckets[ancestor], report)
    base = _common_base(reports, root)
    results: dict[str, Bucket] = {}
    for directory, bucket in buckets.items():
        relative = _relative(directory, base)
        if relative is None or len(relative.parts) >= depth:
            continue
        label = base.name or "." if relative == Path(".") else str(relative)
        results[_truncate(label)] = _entry(bucket, per_file=True)
    return results


def _ancestors(directory: Path) -> list[Path]:
    chain = [directory]
    while chain[-1] != chain[-1].parent:
        chain.append(chain[-1].parent)
    return chain


def _common_base(reports: list[Any], root: Path) -> Path:
    try:
        return Path(os.path.commonpath([str(report.file_path.parent) for report in reports]))
    except ValueError:
        return root


def _relative(directory: Path, base: Path) -> Path | None:
    try:
        return directory.relative_to(base)
    except ValueError:
        return None


# Rendering


def _truncate(text: str, width: int = LOCATION_WIDTH) -> str:
    return text if len(text) <= width else "..." + text[-(width - 3) :]


def _average_keys(keys: set[str]) -> list[str]:
    return sorted(key for key in keys if key.startswith("avg_") and key not in DERIVED_AVERAGES)


def _headers(groups: dict[str, Bucket]) -> list[str]:
    headers = ["Location", "Files", "Functions"]
    if any("avg_file_loc" in data for data in groups.values()):
        headers.append("Avg File LOC")
    if any("total_loc" in data for data in groups.values()):
        headers.append("Total LOC")
    all_keys = {key for data in groups.values() for key in data}
    headers.extend(
        key.replace("avg_", "Avg ").replace("_", " ").title() for key in _average_keys(all_keys)
    )
    return headers


def _cells(location: str, data: Bucket, headers: list[str]) -> list[str]:
    cells = [
        _truncate(location),
        str(data.get("file_count", 0)),
        str(data.get("function_count", 0)),
    ]
    if "Avg File LOC" in headers:
        cells.append(f"{data.get('avg_file_loc', 0):.1f}")
    if "Total LOC" in headers:
        cells.append(f"{data.get('total_loc', 0):,}")
    cells.extend(f"{data[key]:.2f}" for key in _average_keys(set(data)))
    return cells


def _row(values: list[str]) -> str:
    widths = COLUMN_WIDTHS[: min(5, len(values))]
    widths += [EXTRA_COLUMN_WIDTH] * max(0, len(values) - 5)
    return " ".join(
        str(value).ljust(width)[:width] for value, width in zip(values, widths, strict=True)
    )
