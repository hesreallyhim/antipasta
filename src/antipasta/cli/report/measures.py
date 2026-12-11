"""Reading measurements out of snapshot entries and comparing them with gates."""

from __future__ import annotations

from collections.abc import Callable
from sys import float_info
from typing import Any

from antipasta.core.model.config import ComparisonOperator
from antipasta.core.model.gates import INFORMATIONAL_FUNCTION_METRICS
from antipasta.core.model.taxonomy import METRIC_CATEGORIES, metric_in_focus
from antipasta.core.model.violations import violates_threshold

Getter = Callable[[dict[str, Any]], float | None]


def file_metric(key: str) -> Getter:
    return lambda entry: num(entry.get("metrics", {}).get(key))


def function_max(key: str) -> Getter:
    def get(entry: dict[str, Any]) -> float | None:
        values = [
            v
            for fn in entry.get("functions", [])
            if (v := num(fn.get("metrics", {}).get(key))) is not None
        ]
        return max(values) if values else None

    return get


def function_count(entry: dict[str, Any]) -> float | None:
    return float(len(entry.get("functions", [])))


def measurement_max(key: str) -> Getter:
    """Largest measured value across the scopes represented by a table row."""

    def get(entry: dict[str, Any]) -> float | None:
        metrics = entry.get("metrics", {})
        if isinstance(metrics, list):
            return project_metric(key)(entry)
        if key in INFORMATIONAL_FUNCTION_METRICS:
            return num(metrics.get(key))
        values = [num(metrics.get(key))]
        for row in [*entry.get("functions", []), *entry.get("classes", [])]:
            values.append(num(row.get("metrics", {}).get(key)))
        present = [v for v in values if v is not None]
        return max(present) if present else None

    return get


def project_metric(key: str) -> Getter:
    def get(entry: dict[str, Any]) -> float | None:
        for metric in entry.get("metrics", []):
            if metric.get("type") == key:
                return num(metric.get("value"))
        return None

    return get


def num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


# thresholds


def is_over(gate: dict[str, Any] | None, value: float | None) -> bool:
    if gate is None or value is None:
        return False
    return violates_threshold(
        value, float(gate["threshold"]), ComparisonOperator(gate["comparison"])
    )


def gate_pressure(value: float, gate: dict[str, Any]) -> float:
    """Finite severity: exactly violated constraints exceed one, including strict/zero gates."""
    threshold, comparison = float(gate["threshold"]), gate["comparison"]
    if comparison == "!=":
        return 1.5 if is_over(gate, value) else 0.0
    if threshold == 0:
        return 1 + max(abs(value), 0.01) if is_over(gate, value) else 0.0
    raw = min(_directional_pressure(value, threshold, comparison), float_info.max)
    return max(1.01, raw) if is_over(gate, value) else max(0.0, min(1.0, raw))


def _directional_pressure(value: float, threshold: float, comparison: str) -> float:
    scale = max(abs(threshold), 1.0)
    if comparison == "==":
        return 1.0 + abs(value - threshold) / scale if value != threshold else 0.0
    if comparison in (">", ">="):
        return threshold / value if threshold > 0 and value > 0 else 1 + (threshold - value) / scale
    return value / threshold if threshold > 0 else 1 + (value - threshold) / scale


def gated_measurements(
    entry: dict[str, Any], language_gates: dict[str, Any]
) -> list[tuple[str, float, dict[str, Any], str]]:
    """Every (metric, value, gate, function name) in a file that has a gate."""
    gates = language_gates.get(str(entry.get("language", "")), {})
    found = _gated_values(entry.get("metrics", {}), gates, "")
    for fn in [*entry.get("functions", []), *entry.get("classes", [])]:
        metrics = {
            k: v
            for k, v in fn.get("metrics", {}).items()
            if k not in INFORMATIONAL_FUNCTION_METRICS
        }
        found.extend(_gated_values(metrics, gates, str(fn.get("name", ""))))
    return found


def _gated_values(
    metrics: dict[str, Any], gates: dict[str, Any], subject: str
) -> list[tuple[str, float, dict[str, Any], str]]:
    return [
        (metric, value, gates[metric], subject)
        for metric, raw in metrics.items()
        if metric in METRIC_CATEGORIES and metric in gates and (value := num(raw)) is not None
    ]


def file_over_count(
    entry: dict[str, Any], language_gates: dict[str, Any], focus: list[str]
) -> float:
    """Measurements over threshold in one file, compared with the gates given.

    Counting from values rather than the stored list lets a previous run be
    evaluated with the current thresholds, so a threshold change never shows up as
    a change in the code.
    """
    return float(
        sum(
            1
            for metric, value, gate, _ in gated_measurements(entry, language_gates)
            if metric_in_focus(metric, focus) and is_over(gate, value)
        )
    )


def project_over_count(entry: dict[str, Any], gates: dict[str, Any], focus: list[str]) -> float:
    count = 0
    for metric in entry.get("metrics", []):
        key = str(metric.get("type", ""))
        if metric_in_focus(key, focus) and is_over(gates.get(key), num(metric.get("value"))):
            count += 1
    return float(count)
