"""The terminal report: the overview, or one full table per focused category.

Built only from the public snapshot shape; see docs/report-formats.md. The
overview lives in ``table_overview``; the layout in ``table_layout``.
"""

from __future__ import annotations

from dataclasses import dataclass
import shutil
from typing import Any

from antipasta.cli.report.measures import (
    file_metric,
    file_over_count,
    function_count,
    function_max,
    is_over,
    num,
    project_metric,
    project_over_count,
)
from antipasta.cli.report.table_layout import Column, Getter, Row, render_table, summarize
from antipasta.cli.report.table_overview import Context, overview
from antipasta.core.model.taxonomy import CATEGORY_IDS, focused_categories
from antipasta.core.store.snapshot import collect_most_complex_functions

# ----------------------------------------------------------------------------
# one table per category


@dataclass(frozen=True)
class CategoryTable:
    """How a category renders when focused: its columns, unit, and row order."""

    title: str
    columns: tuple[Column, ...]
    unit: str  # "file" or "module"
    ascending: bool = False  # sort ascending when a low first-column value is the one to act on
    bound_label: str = "Highest"  # names the summary row under TOTAL


def _col(
    header: str, cid: str, get: Getter, metric: str, decimals: int = 0, summary: str = "sum"
) -> Column:
    return Column(header, cid, get, metric, decimals, summary)


CATEGORY_TABLES: dict[str, CategoryTable] = {
    "loc": CategoryTable(
        "Name",
        (
            _col("Lines", "loc", file_metric("lines_of_code"), "lines_of_code"),
            _col("SLOC", "loc", file_metric("source_lines_of_code"), "source_lines_of_code"),
            _col("LLOC", "loc", file_metric("logical_lines_of_code"), "logical_lines_of_code"),
            _col("Comment", "loc", file_metric("comment_lines"), "comment_lines"),
            _col("Blank", "loc", file_metric("blank_lines"), "blank_lines"),
        ),
        "file",
    ),
    "complexity": CategoryTable(
        "Name",
        (
            _col(
                "Cyc",
                "complexity",
                function_max("cyclomatic_complexity"),
                "cyclomatic_complexity",
                0,
                "max",
            ),
            _col(
                "Cog",
                "complexity",
                function_max("cognitive_complexity"),
                "cognitive_complexity",
                0,
                "max",
            ),
            _col(
                "Diff",
                "complexity",
                file_metric("halstead_difficulty"),
                "halstead_difficulty",
                1,
                "max",
            ),
            _col(
                "Volume", "complexity", file_metric("halstead_volume"), "halstead_volume", 0, "max"
            ),
            _col("Fns", "complexity", function_count, ""),
        ),
        "file",
    ),
    "maintainability": CategoryTable(
        "Name",
        (
            _col(
                "MI",
                "maintainability",
                file_metric("maintainability_index"),
                "maintainability_index",
                1,
                "min",
            ),
            # Neither density summarizes usefully across files: a sum of
            # percentages is meaningless, and one file's value says nothing
            # about the set.
            _col(
                "Comment%",
                "maintainability",
                file_metric("comment_density"),
                "comment_density",
                1,
                "none",
            ),
            _col(
                "Markers",
                "maintainability",
                file_metric("marker_density"),
                "marker_density",
                1,
                "none",
            ),
        ),
        "file",
        ascending=True,
        bound_label="Lowest",
    ),
    "solid": CategoryTable(
        "Module",
        (
            _col(
                "D",
                "solid",
                project_metric("distance_from_main_sequence"),
                "distance_from_main_sequence",
                2,
                "max",
            ),
            _col("I", "solid", project_metric("instability"), "instability", 2, "max"),
            _col("Ca", "solid", project_metric("afferent_coupling"), "afferent_coupling", 0, "max"),
            _col("Ce", "solid", project_metric("efferent_coupling"), "efferent_coupling", 0, "max"),
            _col(
                "SDV",
                "solid",
                project_metric("stable_dependencies_violations"),
                "stable_dependencies_violations",
            ),
        ),
        "module",
    ),
}
_NO_TABLE = {
    "test": "measured by `antipasta test-health`",
    "vcs": "measured by `antipasta vcs`",
    "experimental": "shown in the dashboard when enabled",
}


def _file_rows(
    snapshot: dict[str, Any], gates: dict[str, Any], columns: tuple[Column, ...], focus: list[str]
) -> list[Row]:
    """One row per file; ``gates`` (the current run's) apply to every value."""
    language_gates = gates.get("languages", {})
    rows = []
    for entry in snapshot.get("files", []):
        per_language = language_gates.get(str(entry.get("language", "")), {})
        values = [c.get(entry) for c in columns]
        over = [
            is_over(per_language.get(c.metric), v) for c, v in zip(columns, values, strict=True)
        ]
        count = file_over_count(entry, language_gates, focus)
        rows.append(Row(str(entry.get("path", "")), values, over, count))
    return rows


def _module_rows(
    snapshot: dict[str, Any], gates: dict[str, Any], columns: tuple[Column, ...], focus: list[str]
) -> list[Row]:
    project_gates = gates.get("project", {})
    rows = []
    for entry in snapshot.get("project", []):
        values = [c.get(entry) for c in columns]
        if all(v is None for v in values):
            continue
        over = [
            is_over(project_gates.get(c.metric), v) for c, v in zip(columns, values, strict=True)
        ]
        count = project_over_count(entry, project_gates, focus)
        rows.append(Row(str(entry.get("subject", "")), values, over, count))
    return rows


def _sorted(rows: list[Row], ascending: bool) -> list[Row]:
    """Sort by the first column, the row to act on first; rows without a value go last, by name."""

    def key(row: Row) -> tuple[bool, float, str]:
        value = row.values[0]
        magnitude = 0.0 if value is None else (value if ascending else -value)
        return (value is None, magnitude, row.name)

    return sorted(rows, key=key)


def _attach_changes(rows: list[Row], previous_rows: list[Row]) -> None:
    before = {row.name: row for row in previous_rows}
    for row in rows:
        old = before.get(row.name)
        row.delta = row.over_count - old.over_count if old else None


def _change_row(
    rows: list[Row], previous_rows: list[Row], columns: tuple[Column, ...]
) -> tuple[list[float | None], float]:
    """Per-column change of the summary (sum or bound) and of the over-threshold total."""
    now_t, now_b = summarize(rows, columns)
    old_t, old_b = summarize(previous_rows, columns)
    values: list[float | None] = []
    for column, nt, nb, ot, ob in zip(columns, now_t, now_b, old_t, old_b, strict=True):
        now, old = (nt, ot) if column.summary == "sum" else (nb, ob)
        values.append(now - old if now is not None and old is not None else None)
    over_change = sum(r.over_count for r in rows) - sum(r.over_count for r in previous_rows)
    return values, over_change


def _category_rows(
    cid: str, spec: CategoryTable, ctx: Context, snapshot: dict[str, Any]
) -> list[Row]:
    build = _module_rows if spec.unit == "module" else _file_rows
    return _sorted(build(snapshot, ctx.gates, spec.columns, [cid]), spec.ascending)


def _category_table(cid: str, ctx: Context) -> str:
    spec = CATEGORY_TABLES.get(cid)
    if spec is None:
        return f"{CATEGORY_IDS[cid]}: no table; {_NO_TABLE.get(cid, 'nothing measured')}."
    rows = _category_rows(cid, spec, ctx, ctx.snapshot)
    if not rows:
        return f"{CATEGORY_IDS[cid]}: nothing measured."
    change_values, change_over, label = None, None, None
    if ctx.previous is not None:
        previous_rows = _category_rows(cid, spec, ctx, ctx.previous)
        _attach_changes(rows, previous_rows)
        change_values, change_over = _change_row(rows, previous_rows, spec.columns)
        label = ctx.change_label
    table = render_table(
        spec.title,
        spec.columns,
        rows,
        change_label=label,
        change_values=change_values,
        change_over=change_over,
        width=ctx.width,
        color=ctx.color,
        unit=spec.unit,
        bound_label=spec.bound_label,
    )
    return f"{CATEGORY_IDS[cid]}\n{table}"


# ----------------------------------------------------------------------------
# entry points


def format_snapshot_table(
    snapshot: dict[str, Any],
    *,
    previous: dict[str, Any] | None = None,
    change_label: str = "Δ vs previous run",
    width: int | None = None,
    color: bool = False,
) -> str:
    """Render the terminal report: an overview, or one table per focused category.

    Both snapshots are evaluated with the current run's thresholds.
    """
    ctx = Context(
        snapshot,
        previous,
        change_label,
        width or shutil.get_terminal_size(fallback=(100, 24)).columns,
        color,
    )
    focus = [str(item) for item in snapshot.get("focus", [])]
    if not focus:
        return overview(ctx)
    parts = ["Showing: " + ", ".join(focused_categories(focus))]
    parts.extend(_category_table(cid, ctx) for cid in CATEGORY_IDS if cid in focus)
    return "\n\n".join(parts)


def _function_label(row: dict[str, Any]) -> str:
    location = f"{row['path']}:{row['line']}" if row["line"] is not None else str(row["path"])
    return f"{row['name']}  {location}"


def format_top_functions(snapshot: dict[str, Any], limit: int) -> str:
    """The N most complex functions, ranked by the larger of cyclomatic and cognitive."""
    rows = collect_most_complex_functions(snapshot, limit)
    if not rows:
        return "No function-level complexity data available."
    columns = (
        Column("Cyc", "", lambda r: num(r.get("cyclomatic")), "", 0, "max"),
        Column("Cog", "", lambda r: num(r.get("cognitive")), "", 0, "max"),
    )
    table_rows = [
        Row(_function_label(row), [c.get(row) for c in columns], [False, False], 0.0)
        for row in rows
    ]
    return render_table(
        f"Functions to simplify (top {len(rows)})",
        columns,
        table_rows,
        change_label=None,
        change_values=None,
        change_over=None,
        width=shutil.get_terminal_size(fallback=(100, 24)).columns,
        color=False,
        summary=False,
    )
