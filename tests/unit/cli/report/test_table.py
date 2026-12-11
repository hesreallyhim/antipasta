"""The terminal report: an overview by default, one full table per focused category.

Assertions read values by column header, not by token position or exact
phrasing, so wording and padding can change without touching the tests.
"""

from __future__ import annotations

import re
from typing import Any

from antipasta.cli.report.table import format_snapshot_table, format_top_functions

GATES = {
    "languages": {
        "python": {
            "cyclomatic_complexity": {"threshold": 10.0, "comparison": "<="},
            "marker_density": {"threshold": 10.0, "comparison": "<="},
            "lines_of_code": {"threshold": 100.0, "comparison": "<="},
        }
    },
    "project": {"stable_dependencies_violations": {"threshold": 0.0, "comparison": "<="}},
}


def _file(path: str, lines: float, cyc: float, markers: float = 0) -> dict[str, Any]:
    return {
        "path": path,
        "language": "python",
        "metrics": {
            "lines_of_code": lines,
            "source_lines_of_code": lines * 0.8,
            "marker_density": markers,
            "comment_density": 20.0,
            "halstead_difficulty": 4.0,
        },
        "functions": [{"name": "run", "line": 1, "metrics": {"cyclomatic_complexity": cyc}}],
        "violations": [],
    }


def _module(subject: str, distance: float, sdv: float = 0) -> dict[str, Any]:
    return {
        "subject": subject,
        "metrics": [
            {"type": "afferent_coupling", "value": 3},
            {"type": "efferent_coupling", "value": 1},
            {"type": "instability", "value": 0.25},
            {"type": "distance_from_main_sequence", "value": distance},
            {"type": "stable_dependencies_violations", "value": sdv},
        ],
        "violations": [],
    }


def _snapshot(
    *files: dict[str, Any], focus: list[str] | None = None, **extra: Any
) -> dict[str, Any]:
    return {"files": list(files), "gates": GATES, "focus": focus or [], "project": [], **extra}


class Table:
    """Read a rendered table by its header: ``table["b.py", "Lines"]``."""

    def __init__(self, text: str, header_prefix: str) -> None:
        self.lines = text.splitlines()
        self.header = next(line for line in self.lines if line.startswith(header_prefix))
        self.spans = {m.group(): (m.start(), m.end()) for m in re.finditer(r"\S+", self.header)}
        self.columns = list(self.spans)

    def row(self, prefix: str) -> str:
        return next(line for line in self.lines if line.startswith(prefix))

    def __getitem__(self, key: tuple[str, str]) -> str:
        prefix, column = key
        row = self.row(prefix)
        start, end = self.spans[column]
        if column == self.columns[-1]:  # the last column is free text
            return row[start:].strip()
        return row[:end].rsplit("  ", 1)[-1].strip() if end <= len(row) else ""

    def order(self, *prefixes: str) -> list[str]:
        return sorted(prefixes, key=lambda p: self.lines.index(self.row(p)))


# ---------------------------------------------------------------------------
# overview


def test_overview_has_one_line_per_measured_category_and_a_total() -> None:
    snapshot = _snapshot(
        _file("b.py", 120, 12, markers=12),
        _file("a.py", 30, 3),
        project=[_module("pkg.core", 1.0, 2)],
    )
    table = Table(format_snapshot_table(snapshot), "Category")
    assert {"Units", "Over", "Where"} <= set(table.columns)
    assert int(table["Lines of code", "Units"]) == 2
    assert int(table["Lines of code", "Over"]) == 1  # b.py is over the lines threshold
    assert "b.py" in table["Lines of code", "Where"]
    assert int(table["Complexity", "Units"]) == 2  # functions, not files
    assert table["Complexity", "Where"].startswith("run")
    assert int(table["SOLID", "Over"]) == 1
    assert "pkg.core" in table["SOLID", "Where"]
    assert "b.py" in table["Maintainability", "Where"]
    assert int(table["TOTAL", "Over"]) == 4


def test_overview_ranks_where_to_start_by_count_then_pressure() -> None:
    snapshot = _snapshot(_file("far.py", 10, 25), _file("near.py", 95, 9), _file("ok.py", 10, 1))
    output = format_snapshot_table(snapshot)
    start = output.index("Where to start")
    entries = [line.strip() for line in output[start:].splitlines()[1:] if line.startswith("  ")]
    assert entries[0].startswith("far.py")
    assert re.search(r"cyclomatic.*25.*run.*10", entries[0])  # metric, value, function, threshold
    assert entries[1].startswith("near.py")
    assert "over" not in entries[1]  # near a threshold, not past it
    assert not any(entry.startswith("ok.py") for entry in entries)


def test_overview_change_column_judges_both_runs_by_current_thresholds() -> None:
    now = _snapshot(_file("a.py", 120, 12, markers=12))
    before = _snapshot(_file("a.py", 120, 12, markers=5), gates={})
    table = Table(format_snapshot_table(now, previous=before), "Category")
    assert "Δ" in table.columns
    assert table["Maintainability", "Δ"] == "+1"  # marker density rose above the threshold
    assert table["Lines of code", "Δ"] == "0"
    assert table["TOTAL", "Δ"] == "+1"
    assert "Δ" not in Table(format_snapshot_table(now), "Category").columns


def test_overview_colors_only_when_asked_and_only_what_is_over() -> None:
    over = _snapshot(_file("a.py", 120, 1))
    assert "\x1b[" not in format_snapshot_table(over)
    assert "\x1b[31m" in format_snapshot_table(over, color=True)
    clean = _snapshot(_file("a.py", 10, 1))
    assert "\x1b[" not in format_snapshot_table(clean, color=True)


def test_empty_snapshot() -> None:
    assert format_snapshot_table(_snapshot()) == "No files analyzed."


# ---------------------------------------------------------------------------
# focused tables


def test_focused_table_has_the_category_columns_sorted_by_the_first_column() -> None:
    output = format_snapshot_table(
        _snapshot(_file("small.py", 30, 3), _file("big.py", 120, 12), focus=["loc"])
    )
    assert "Lines of code" in output.splitlines()[0]
    table = Table(output, "Name")
    assert {"Lines", "SLOC", "Over"} <= set(table.columns)
    assert "Cyc" not in table.columns
    assert table.order("small.py", "big.py") == ["big.py", "small.py"]
    assert int(table["TOTAL", "Lines"]) == 150
    assert int(table["TOTAL", "Over"]) == 1
    assert "Highest" not in output  # every lines-of-code column is a sum


def test_maintainability_reports_remaining_densities_without_a_composite() -> None:
    output = format_snapshot_table(
        _snapshot(
            _file("fine.py", 30, 3),
            _file("rough.py", 120, 12, markers=12),
            focus=["maintainability"],
        )
    )
    table = Table(output, "Name")
    assert table.order("fine.py", "rough.py") == ["rough.py", "fine.py"]
    assert float(table["rough.py", "Markers"]) == 12.0
    assert float(table["fine.py", "Comment%"]) == 20.0
    assert "MI" not in table.columns
    assert "Lowest" not in output
    assert "Highest" not in output


def test_legacy_mi_does_not_affect_terminal_counts_or_recommendations() -> None:
    snapshot = _snapshot(_file("a.py", 10, 1))
    snapshot["files"][0]["metrics"]["maintainability_index"] = 0
    snapshot["gates"] = {
        "languages": {
            "python": {
                "maintainability_index": {"threshold": 50.0, "comparison": ">="},
            }
        },
    }
    output = format_snapshot_table(snapshot)
    assert int(Table(output, "Category")["TOTAL", "Over"]) == 0
    assert "maintainability index" not in output.lower()
    assert "nothing is over or near" in output


def test_legacy_mi_alone_does_not_create_a_maintainability_table() -> None:
    entry = _file("a.py", 10, 1)
    entry["metrics"] = {"maintainability_index": 0}
    output = format_snapshot_table(_snapshot(entry, focus=["maintainability"]))
    assert "Maintainability: nothing measured." in output


def test_two_focused_categories_render_two_tables_in_taxonomy_order() -> None:
    snapshot = _snapshot(
        _file("a.py", 10, 12), project=[_module("pkg.core", 0.6)], focus=["solid", "complexity"]
    )
    output = format_snapshot_table(snapshot)
    assert output.index("Complexity") < output.index("SOLID")
    modules = Table(output, "Module")
    assert {"D", "I", "Ca", "Ce"} <= set(modules.columns)
    assert float(modules["pkg.core", "D"]) == 0.6
    assert int(modules["pkg.core", "Ca"]) == 3


def test_categories_without_a_table_say_where_they_are_measured() -> None:
    output = format_snapshot_table(_snapshot(_file("a.py", 10, 1), focus=["vcs"]))
    assert "VCS" in output
    assert "antipasta vcs" in output
    assert "Name" not in output


def test_focused_table_change_row_reports_sums_and_bounds() -> None:
    now = _snapshot(_file("a.py", 130, 14), _file("new.py", 10, 1), focus=["complexity"])
    before = _snapshot(_file("a.py", 120, 12))
    table = Table(format_snapshot_table(now, previous=before), "Name")
    assert "Δ" in table.columns
    assert table["Δ vs", "Cyc"] == "+2"  # the file's highest cyclomatic rose
    assert table["Δ vs", "Fns"] == "+1"  # one more function
    assert table["Δ vs", "Over"] == "0"  # a.py was already over its threshold
    assert table["a.py", "Δ"] == "0"
    assert table["new.py", "Δ"] == ""  # no previous row to compare with


def test_long_names_are_truncated_from_the_left_to_fit() -> None:
    path = "very/long/package/path/that/keeps/going/module.py"
    output = format_snapshot_table(_snapshot(_file(path, 10, 1), focus=["loc"]), width=60)
    row = next(line for line in output.splitlines() if "module.py" in line)
    assert len(row) <= 60
    assert not row.startswith("very/")


def test_top_functions_is_a_plain_ranked_list() -> None:
    snapshot = _snapshot(_file("a.py", 10, 12), _file("b.py", 10, 3))
    output = format_top_functions(snapshot, 1)
    table = Table(output, "Functions")
    assert {"Cyc", "Cog"} <= set(table.columns)
    rows = [line for line in table.lines[2:] if line.strip()]
    assert len(rows) == 1
    assert "run" in rows[0]
    assert "a.py:1" in rows[0]
    assert "TOTAL" not in output
