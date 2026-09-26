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
    total: str = "sum"  # "sum" | "max" | "min"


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
    """Return the TOTAL (sums) and WORST (extremes) values, one per column."""
    totals: list[float | None] = []
    worsts: list[float | None] = []
    for index, column in enumerate(columns):
        values = [v for row in rows if (v := row.values[index]) is not None]
        if not values:
            totals.append(None)
            worsts.append(None)
            continue
        totals.append(sum(values) if column.total == "sum" else None)
        worsts.append(
            None if column.total == "sum" else (max if column.total == "max" else min)(values)
        )
    return totals, worsts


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
    """The TOTAL, WORST and change rows' cells (the change row is empty without a comparison)."""
    totals, worsts = summarize(rows, columns)
    total_cells = [_fmt(v, c.decimals, "") for v, c in zip(totals, columns, strict=True)]
    total_cells.append(_fmt(sum(r.over_count for r in rows), 0))
    worst_cells = [_fmt(v, c.decimals, "") for v, c in zip(worsts, columns, strict=True)]
    worst_cells.append("")
    change_cells: list[str] = []
    if has_change and change_values is not None:
        change_cells = [
            _fmt_delta(v, c.decimals) for v, c in zip(change_values, columns, strict=True)
        ]
        change_cells.append(_fmt_delta(change_over, 0))
    if has_change:
        for cells in (total_cells, worst_cells, change_cells):
            cells.append("")
    return total_cells, worst_cells, change_cells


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
) -> str:
    """Lay out one table: header, rows, rule, TOTAL/WORST rows, change row."""
    has_change = change_label is not None
    headers = _headers(columns, summary, has_change)
    body = _body_cells(rows, columns, summary, has_change)
    total_cells, worst_cells, change_cells = _summary_cells(
        rows, columns, change_values, change_over, has_change
    )
    total_label = f"TOTAL ({len(rows)} {unit}{'s' if len(rows) != 1 else ''})"
    summary_rows = [total_cells, worst_cells, change_cells] if summary else []
    layout = _layout(
        title,
        headers,
        [total_label, change_label or ""],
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
            layout, total_label, total_cells, worst_cells, change_cells, change_label
        )
    return "\n".join(lines)


def _summary_lines(
    layout: _Layout,
    total_label: str,
    total_cells: list[str],
    worst_cells: list[str],
    change_cells: list[str],
    change_label: str | None,
) -> list[str]:
    lines = [layout.rule, layout.line(total_label, total_cells)]
    if any(worst_cells):
        lines.append(layout.line("WORST", worst_cells))
    if change_cells:
        lines.append(layout.line(change_label or "", change_cells))
    return lines
    lines.extend((layout.rule, layout.line(total_label, total_cells)))
    if any(worst_cells):
        lines.append(layout.line("WORST", worst_cells))
    if change_cells:
        lines.append(layout.line(change_label or "", change_cells))
    return "\n".join(lines)
