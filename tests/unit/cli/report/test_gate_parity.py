"""Engine constraints agree with terminal counts and executable dashboard logic."""

from __future__ import annotations

from importlib import resources
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

import pytest

from antipasta.cli.report.measures import file_over_count, gate_pressure, is_over
from antipasta.cli.report.table import format_snapshot_table
from antipasta.core.model.config import (
    AntipastaConfig,
    ComparisonOperator,
    LanguageConfig,
    MetricConfig,
)
from antipasta.core.model.metrics import MetricResult, MetricType
from antipasta.core.model.violations import check_metric_violation
from antipasta.core.store.snapshot import build_snapshot
from antipasta.engine import MetricAggregator


def _dashboard(snapshot: dict[str, Any], probe: str) -> Any:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required for dashboard JavaScript parity tests")
    assets = resources.files("antipasta.report") / "assets" / "js"
    script = "const window = { ANTIPASTA_DATA: " + json.dumps(snapshot) + " };\n"
    script += (
        "const document = { getElementById: () => null }; const d3 = { select: () => null };\n"
    )
    for name in ("model", "scoring", "tables", "panels", "treemap"):
        script += (assets / f"{name}.js").read_text("utf-8") + "\n"
    script += "console.log(JSON.stringify(" + probe + "));\n"
    result = subprocess.run([node, "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("threshold", [0.0, 2.0])
@pytest.mark.parametrize(
    ("comparison", "expected"),
    [
        ("<", [False, True, True]),
        ("<=", [False, False, True]),
        (">", [True, True, False]),
        (">=", [True, False, False]),
        ("==", [True, False, True]),
        ("!=", [False, True, False]),
    ],
)
def test_comparators_match_engine_terminal_and_dashboard(
    threshold: float, comparison: str, expected: list[bool]
) -> None:
    values = [threshold - 1, threshold, threshold + 1]
    gate = {"threshold": threshold, "comparison": comparison}
    metric_config = MetricConfig(
        type=MetricType.CYCLOMATIC_COMPLEXITY,
        threshold=threshold,
        comparison=ComparisonOperator(comparison),
    )
    for value, violated in zip(values, expected, strict=True):
        metric = MetricResult(Path("example.py"), MetricType.CYCLOMATIC_COMPLEXITY, value)
        assert (check_metric_violation(metric, metric_config) is not None) is violated
        assert is_over(gate, value) is violated
        assert (gate_pressure(value, gate) > 1) is violated
        assert math.isfinite(gate_pressure(value, gate))
    snapshot = {
        "gates": {"languages": {"python": {"cyclomatic_complexity": gate}}},
        "files": [
            {
                "path": "example.py",
                "language": "python",
                "metrics": {},
                "functions": [
                    {"name": str(i), "line": i + 1, "metrics": {"cyclomatic_complexity": value}}
                    for i, value in enumerate(values)
                ],
            }
        ],
        "language_coverage": {"python": ["cyclomatic_complexity"]},
    }
    actual = _dashboard(
        snapshot,
        """({
      values: files[0].functions.map(fn => {
        const v = fn.metrics.cyclomatic_complexity, g = gateFor('cyclomatic_complexity', 'python');
        const colors = [];
        decorateCell({classList: {add: c => colors.push(c)}},
          {metric: 'cyclomatic_complexity'}, v, {language: 'python'});
        return {over: isOverThreshold('cyclomatic_complexity', v, 'python'),
          colored: colors.includes('cell-over'),
          p: gatePressure(v, g), severity: gateSeverity(v, g),
          badness: badness('cyclomatic_complexity', v, 'python')};
      }),
      strip: fnStrip('cyclomatic_complexity', 'Cyclomatic').units.map(u => u.p),
      legend: legendLabels('cyclomatic_complexity',
        sharedGate('cyclomatic_complexity').gate, false),
      count: fnStat('cyclomatic_complexity').over,
      health: HEALTH.complexity,
    })""",
    )
    assert actual["count"] == sum(expected)
    assert actual["health"]["n"] == 3
    assert math.isfinite(actual["health"]["health"])
    assert comparison in actual["legend"][0]
    for row, strip, violated in zip(actual["values"], actual["strip"], expected, strict=True):
        assert row["over"] is violated
        assert row["colored"] is violated
        assert (row["p"] > 1) is violated
        assert row["badness"] == row["p"] == strip
        assert (row["severity"] in ("warn", "bad")) is violated
        assert math.isfinite(row["p"])


@pytest.mark.parametrize(
    ("filename", "source", "metric", "threshold", "comparison", "category"),
    [
        (
            "sample.py",
            "def run():\n    a = 1\n    b = 2\n    return a + b\n",
            "function_statements",
            1,
            "<=",
            "complexity",
        ),
        (
            "sample.py",
            "def run(flag=False):\n    if flag:\n        return 1\n    return 0\n",
            "boolean_flag_parameters",
            0,
            "<=",
            "solid",
        ),
        (
            "sample.py",
            "class A:\n    def run(self):\n        return 1\n",
            "weighted_methods_per_class",
            0,
            "<=",
            "solid",
        ),
        (
            "test_sample.py",
            "def test_run():\n    assert True\n",
            "assertions_per_test",
            2,
            ">=",
            "test",
        ),
    ],
)
def test_custom_scoped_gates_have_consistent_counts(
    tmp_path: Path,
    filename: str,
    source: str,
    metric: str,
    threshold: float,
    comparison: str,
    category: str,
) -> None:
    path = tmp_path / filename
    path.write_text(source)
    config = AntipastaConfig(
        languages=[
            LanguageConfig(
                name="python",
                metrics=[
                    MetricConfig(
                        type=MetricType(metric),
                        threshold=threshold,
                        comparison=ComparisonOperator(comparison),
                    )
                ],
            )
        ]
    )
    reports = MetricAggregator(config).analyze_files([path])
    assert len(reports[0].violations) == 1
    snapshot = build_snapshot(reports, config, root=tmp_path)
    assert snapshot["summary"]["total_violations"] == 1
    assert file_over_count(snapshot["files"][0], snapshot["gates"]["languages"], []) == 1
    overview = format_snapshot_table(snapshot)
    assert re.search(r"^TOTAL\s+1$", overview, re.MULTILINE)
    assert metric.replace("_", " ") in overview
    focused = format_snapshot_table({**snapshot, "focus": [category]}, width=200)
    assert re.search(r"^TOTAL.*\s1$", focused, re.MULTILINE), focused
    actual = _dashboard(
        snapshot,
        """({total: violationTotals().total, pressure: filePressure(files[0]),
      health: HEALTH, overall: overallHealth()})""",
    )
    assert actual["total"] == 1
    assert actual["pressure"] > 1
    assert actual["health"][category]["n"] == 1
    assert actual["health"][category]["health"] < 100
    assert math.isfinite(actual["overall"])


def test_informational_halstead_functions_are_not_counted_twice() -> None:
    entry = {
        "language": "python",
        "metrics": {"halstead_volume": 20},
        "functions": [{"name": "run", "metrics": {"halstead_volume": 20}}],
    }
    gates = {"python": {"halstead_volume": {"threshold": 10, "comparison": "<="}}}
    assert file_over_count(entry, gates, []) == 1
    result = _dashboard({"files": [entry], "gates": {"languages": gates}}, "HEALTH.complexity.n")
    assert result == 1


def test_satisfied_zero_cap_has_no_pressure_or_health_penalty() -> None:
    gate = {"threshold": 0, "comparison": "<="}
    assert gate_pressure(0, gate) == 0
    snapshot = {
        "gates": {"languages": {"python": {"boolean_flag_parameters": gate}}},
        "files": [
            {
                "language": "python",
                "metrics": {},
                "functions": [{"name": "run", "metrics": {"boolean_flag_parameters": 0}}],
            }
        ],
    }
    assert _dashboard(snapshot, "HEALTH.solid") == {"health": 100, "n": 1}


def test_strict_and_inclusive_language_gates_have_no_shared_legend() -> None:
    snapshot = {
        "language_coverage": {"python": ["lines_of_code"], "javascript": ["lines_of_code"]},
        "gates": {
            "languages": {
                "python": {"lines_of_code": {"threshold": 10, "comparison": "<"}},
                "javascript": {"lines_of_code": {"threshold": 10, "comparison": "<="}},
            }
        },
    }
    assert _dashboard(snapshot, "sharedGate('lines_of_code')") == {"gate": None, "mixed": True}
