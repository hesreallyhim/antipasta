"""Fixed-width table layout for the terminal report: columns, rows, cells, lines."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import click

Getter = Callable[[dict[str, Any]], float | None]


@dataclass(frozen=True)
class Column:
    """One numeric column: how to read it from an entry and how to summarize it."""

    header: str
    category: str  # taxonomy id; "" means always shown
    get: Getter
    metric: str = ""  # metric key used for the over-threshold check
    decimals: int = 0
    summary: str = "sum"  # how the column summarizes: "sum" | "max" | "min" | "none"


# ----------------------------------------------------------------------------
# layout


@dataclass
class Row:
    name: str
    values: list[float | None]
    over: list[bool]
    over_count: float
    delta: float | None = None


def _fmt(value: float | None, decimals: int, missing: str = "-") -> str:
    if value is None:
        return missing
    return f"{value:.{decimals}f}" if decimals else f"{value:.0f}"


def _fmt_delta(value: float | None, decimals: int) -> str:
    if value is None:
        return ""
    if value == 0:
        return "0"
    return f"{value:+.{decimals}f}" if decimals else f"{value:+.0f}"


def summarize(
    rows: list[Row], columns: tuple[Column, ...]
) -> tuple[list[float | None], list[float | None]]:
    """Return each column's sum and its bound, one per column, either may be None.

    A column summarizes as a sum, as its highest value, as its lowest value, or
    not at all; the bound is that highest or lowest value.
    """
    totals: list[float | None] = []
    bounds: list[float | None] = []
    for index, column in enumerate(columns):
        values = [v for row in rows if (v := row.values[index]) is not None]
        pick = {"max": max, "min": min}.get(column.summary)
        totals.append(sum(values) if values and column.summary == "sum" else None)
        bounds.append(pick(values) if values and pick else None)
    return totals, bounds


def _truncate_left(text: str, width: int) -> str:
    return text if len(text) <= width else "…" + text[-(width - 1) :]


@dataclass
class _Layout:
    """Column widths for one table and the line painter that uses them."""

    name_width: int
    widths: list[int]
    color: bool

    def line(self, name: str, cells: list[str], flags: list[bool] | None = None) -> str:
        out = [name.ljust(self.name_width)]
        for i, cell in enumerate(cells):
            text = cell.rjust(self.widths[i])
            if self.color and flags and i < len(flags) and flags[i]:
                text = click.style(text, fg="red")
            out.append("  " + text)
        return "".join(out).rstrip()

    @property
    def rule(self) -> str:
        return "-" * (self.name_width + sum(w + 2 for w in self.widths))


def _body_cells(
    rows: list[Row], columns: tuple[Column, ...], summary: bool, has_change: bool
) -> list[list[str]]:
    body = []
    for row in rows:
        cells = [_fmt(v, c.decimals) for v, c in zip(row.values, columns, strict=True)]
        if summary:
            cells.append(_fmt(row.over_count, 0))
        if summary and has_change:
            cells.append(_fmt_delta(row.delta, 0))
        body.append(cells)
    return body


def _summary_cells(
    rows: list[Row],
    columns: tuple[Column, ...],
    change_values: list[float | None] | None,
    change_over: float | None,
    has_change: bool,
) -> tuple[list[str], list[str], list[str]]:
    """The total, bound and change rows' cells (the change row is empty without a comparison)."""
    totals, bounds = summarize(rows, columns)
    total_cells = [_fmt(v, c.decimals, "") for v, c in zip(totals, columns, strict=True)]
    total_cells.append(_fmt(sum(r.over_count for r in rows), 0))
    bound_cells = [_fmt(v, c.decimals, "") for v, c in zip(bounds, columns, strict=True)]
    bound_cells.append("")
    change_cells: list[str] = []
    if has_change and change_values is not None:
        change_cells = [
            _fmt_delta(v, c.decimals) for v, c in zip(change_values, columns, strict=True)
        ]
        change_cells.append(_fmt_delta(change_over, 0))
    if has_change:
        for cells in (total_cells, bound_cells, change_cells):
            cells.append("")
    return total_cells, bound_cells, change_cells


def _layout(
    title: str,
    headers: list[str],
    labels: list[str],
    rows: list[Row],
    cell_rows: list[list[str]],
    width: int,
    color: bool,
) -> _Layout:
    widths = [len(h) for h in headers]
    for cells in cell_rows:
        for i, cell in enumerate(cells):
            widths[i] = max(widths[i], len(cell))
    numeric_width = sum(w + 2 for w in widths)
    longest_name = max((len(r.name) for r in rows), default=0)
    name_width = max(len(title), 12, min(longest_name, width - numeric_width), *map(len, labels))
    return _Layout(name_width, widths, color)


def _headers(columns: tuple[Column, ...], summary: bool, has_change: bool) -> list[str]:
    headers = [c.header for c in columns]
    if summary:
        headers.append("Over")
    if summary and has_change:
        headers.append("\u0394")
    return headers


def render_table(
    title: str,
    columns: tuple[Column, ...],
    rows: list[Row],
    *,
    change_label: str | None,
    change_values: list[float | None] | None,
    change_over: float | None,
    width: int,
    color: bool,
    summary: bool = True,
    unit: str = "file",
    bound_label: str = "Highest",
) -> str:
    """Lay out one table: header, rows, rule, total and bound rows, change row."""
    has_change = change_label is not None
    headers = _headers(columns, summary, has_change)
    body = _body_cells(rows, columns, summary, has_change)
    total_cells, bound_cells, change_cells = _summary_cells(
        rows, columns, change_values, change_over, has_change
    )
    total_label = f"TOTAL ({len(rows)} {unit}{'s' if len(rows) != 1 else ''})"
    summary_rows = [total_cells, bound_cells, change_cells] if summary else []
    layout = _layout(
        title,
        headers,
        [total_label, bound_label, change_label or ""],
        rows,
        [*body, *summary_rows],
        width,
        color,
    )
    lines = [layout.line(title, headers), layout.rule]
    for row, cells in zip(rows, body, strict=True):
        flags = [*row.over, row.over_count > 0]
        lines.append(layout.line(_truncate_left(row.name, layout.name_width), cells, flags))
    if summary:
        lines += _summary_lines(
            layout, total_label, total_cells, bound_cells, bound_label, change_cells, change_label
        )
    return "\n".join(lines)


def _summary_lines(
    layout: _Layout,
    total_label: str,
    total_cells: list[str],
    bound_cells: list[str],
    bound_label: str,
    change_cells: list[str],
    change_label: str | None,
) -> list[str]:
    lines = [layout.rule, layout.line(total_label, total_cells)]
    if any(bound_cells):
        lines.append(layout.line(bound_label, bound_cells))
    if change_cells:
        lines.append(layout.line(change_label or "", change_cells))
    return lines
