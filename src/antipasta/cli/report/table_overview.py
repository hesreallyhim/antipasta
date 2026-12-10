"""The overview: one line per category, the files to start with, and a hint.

Shown when no focus is set; the per-category tables live in ``table``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import click

from antipasta.cli.report.measures import (
    file_over_count,
    gated_measurements,
    num,
    project_metric,
    project_over_count,
)
from antipasta.core.model.taxonomy import CATEGORY_IDS, METRIC_CATEGORIES
from antipasta.core.store.snapshot import collect_most_complex_functions


@dataclass
class Context:
    """Everything a table needs besides its rows."""

    snapshot: dict[str, Any]
    previous: dict[str, Any] | None
    change_label: str
    width: int
    color: bool

    @property
    def gates(self) -> dict[str, Any]:
        gates = self.snapshot.get("gates", {})
        return gates if isinstance(gates, dict) else {}


@dataclass
class _Summary:
    """One overview line."""

    name: str
    units: int
    over: int
    where: str
    delta: float | None = None


def _file_locator(snapshot: dict[str, Any], metric: str, label: str, lowest: bool = False) -> str:
    best: tuple[float, str] | None = None
    for entry in snapshot.get("files", []):
        value = num(entry.get("metrics", {}).get(metric))
        if value is None:
            continue
        if best is None or (value < best[0] if lowest else value > best[0]):
            best = (value, str(entry.get("path", "")))
    if best is None:
        return ""
    shown = f"{best[0]:.1f}" if lowest else f"{best[0]:g}"
    return f"{best[1]} ({label} {shown})"


def _function_locator(snapshot: dict[str, Any]) -> str:
    rows = collect_most_complex_functions(snapshot, 1)
    if not rows:
        return ""
    row = rows[0]
    detail = ", ".join(
        f"{label} {row[key]:g}"
        for label, key in (("cyc", "cyclomatic"), ("cog", "cognitive"))
        if row[key] is not None
    )
    return f"{row['name']}  {row['path']}:{row['line']} ({detail})"


def _module_locator(snapshot: dict[str, Any]) -> str:
    get = project_metric("distance_from_main_sequence")
    best: tuple[float, str] | None = None
    for entry in snapshot.get("project", []):
        value = get(entry)
        if value is not None and (best is None or value > best[0]):
            best = (value, str(entry.get("subject", "")))
    return f"{best[1]} (D {best[0]:.2f})" if best else ""


def _files_with(snapshot: dict[str, Any], key: str) -> int:
    return sum(
        1 for e in snapshot.get("files", []) if num(e.get("metrics", {}).get(key)) is not None
    )


def _modules_with(snapshot: dict[str, Any], key: str) -> int:
    get = project_metric(key)
    return sum(1 for e in snapshot.get("project", []) if get(e) is not None)


def _project_rows_in(snapshot: dict[str, Any], category: str) -> int:
    metrics = (m for e in snapshot.get("project", []) for m in e.get("metrics", []))
    return sum(1 for m in metrics if METRIC_CATEGORIES.get(str(m.get("type", ""))) == category)


def _maintainability_units(snapshot: dict[str, Any]) -> int:
    """Count files and project measurements remaining after MI retirement."""
    files = sum(
        any(METRIC_CATEGORIES.get(key) == "Maintainability" for key in entry.get("metrics", {}))
        for entry in snapshot.get("files", [])
    )
    return files + _project_rows_in(snapshot, "Maintainability")


_UNIT_COUNTERS: dict[str, Callable[[dict[str, Any]], int]] = {
    "loc": lambda s: _files_with(s, "lines_of_code"),
    "maintainability": _maintainability_units,
    "complexity": lambda s: sum(len(e.get("functions", [])) for e in s.get("files", [])),
    "solid": lambda s: _modules_with(s, "instability"),
}


def _units(snapshot: dict[str, Any], cid: str) -> int:
    """How many units a category measured: files, functions, modules, or project rows."""
    counter = _UNIT_COUNTERS.get(cid)
    return counter(snapshot) if counter else _project_rows_in(snapshot, CATEGORY_IDS[cid])


def _over_in(snapshot: dict[str, Any], gates: dict[str, Any], cid: str) -> int:
    language_gates = gates.get("languages", {})
    project_gates = gates.get("project", {})
    files = sum(file_over_count(e, language_gates, [cid]) for e in snapshot.get("files", []))
    project = sum(project_over_count(e, project_gates, [cid]) for e in snapshot.get("project", []))
    return int(files + project)


# The "Where" column: for each category, a locator for the unit holding the
# highest value (the lowest, where a low value is the one to look at).
_WHERE: dict[str, Callable[[dict[str, Any]], str]] = {
    "loc": lambda s: _file_locator(s, "lines_of_code", "lines"),
    "complexity": _function_locator,
    "maintainability": lambda s: _file_locator(s, "marker_density", "markers/1k lines"),
    "solid": _module_locator,
}


def _summaries(ctx: Context) -> list[_Summary]:
    """One overview line per category that measured something."""
    measured = []
    for cid, name in CATEGORY_IDS.items():
        units = _units(ctx.snapshot, cid)
        if units == 0:
            continue
        over = _over_in(ctx.snapshot, ctx.gates, cid)
        delta = None
        if ctx.previous is not None:
            delta = float(over - _over_in(ctx.previous, ctx.gates, cid))
        locate = _WHERE.get(cid)
        where = locate(ctx.snapshot) if locate else ""
        measured.append(_Summary(name, units, over, where, delta))
    return measured


def _paint(text: str, hot: bool, color: bool) -> str:
    return click.style(text, fg="red") if color and hot else text


def _delta_text(delta: float | None) -> str:
    if delta is None:
        return ""
    return "0" if delta == 0 else f"{delta:+.0f}"


def _overview_table(summaries: list[_Summary], ctx: Context) -> list[str]:
    has_change = ctx.previous is not None
    name_w = max(len("Category"), *(len(s.name) for s in summaries))
    units_w = max(len("Units"), *(len(str(s.units)) for s in summaries))
    over_w = max(len("Over"), *(len(str(s.over)) for s in summaries))
    delta_w = max(len("Δ"), *(len(_delta_text(s.delta)) for s in summaries))

    def line(name: str, units: str, over: str, delta: str, where: str, hot: bool = False) -> str:
        cells = [
            name.ljust(name_w),
            units.rjust(units_w),
            _paint(over.rjust(over_w), hot, ctx.color),
        ]
        if has_change:
            cells.append(delta.rjust(delta_w))
        cells.append(where)
        return "  ".join(cells).rstrip()

    header = line("Category", "Units", "Over", "Δ", "Where")
    rule = "-" * len(header)
    lines = [header, rule]
    lines.extend(
        line(s.name, str(s.units), str(s.over), _delta_text(s.delta), s.where, s.over > 0)
        for s in summaries
    )
    total_over = sum(s.over for s in summaries)
    total_delta = sum(s.delta or 0 for s in summaries) if has_change else None
    lines.extend((
        rule,
        line("TOTAL", "", str(total_over), _delta_text(total_delta), "", total_over > 0),
    ))
    return lines


def _file_pressure(entry: dict[str, Any], language_gates: dict[str, Any]) -> tuple[float, str]:
    """The measurement furthest past its threshold in a file, as (ratio, description)."""
    highest: tuple[float, str] = (0.0, "")
    for metric, value, gate, function in gated_measurements(entry, language_gates):
        threshold = float(gate["threshold"]) or 1.0
        higher_is_better = gate["comparison"] in (">=", ">")
        ratio = (threshold / value if value else 2.0) if higher_is_better else value / threshold
        if ratio > highest[0]:
            where = f" in {function}" if function else ""
            highest = (
                ratio,
                f"{metric.replace('_', ' ')} {value:g}{where} (threshold {threshold:g})",
            )
    return highest


def _where_to_start(ctx: Context, limit: int = 5) -> list[str]:
    language_gates = ctx.gates.get("languages", {})
    ranked = []
    for entry in ctx.snapshot.get("files", []):
        over = file_over_count(entry, language_gates, [])
        ratio, description = _file_pressure(entry, language_gates)
        if over > 0 or ratio >= 0.9:
            ranked.append((over, ratio, str(entry.get("path", "")), description))
    ranked.sort(key=lambda item: (-item[0], -item[1], item[2]))
    if not ranked:
        return ["Where to start: nothing is over or near a threshold."]
    lines = ["Where to start"]
    for over, _ratio, path, description in ranked[:limit]:
        count = _paint(f"{int(over)} over", True, ctx.color) if over else "near"
        lines.append(f"  {path}  {count}  {description}")
    return lines


def overview(ctx: Context) -> str:
    summaries = _summaries(ctx)
    if not summaries:
        return "No files analyzed."
    parts = (
        "\n".join(_overview_table(summaries, ctx)),
        "\n".join(_where_to_start(ctx)),
        "Full tables: antipasta --focus complexity (or loc, solid, maintainability).",
    )
    return "\n\n".join(parts)
