"""Reading measurements out of snapshot entries and comparing them with gates."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from antipasta.core.model.taxonomy import METRIC_CATEGORIES, metric_in_focus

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

#: Function-scope metrics that thresholds apply to (Halstead rows are file-scope only).
_FUNCTION_GATED = ("cyclomatic_complexity", "cognitive_complexity")


def is_over(gate: dict[str, Any] | None, value: float | None) -> bool:
    if gate is None or value is None:
        return False
    threshold, comparison = float(gate["threshold"]), gate["comparison"]
    if comparison in ("<=", "<"):
        return value > threshold if comparison == "<=" else value >= threshold
    if comparison in (">=", ">"):
        return value < threshold if comparison == ">=" else value <= threshold
    return False


def gated_measurements(
    entry: dict[str, Any], language_gates: dict[str, Any]
) -> list[tuple[str, float, dict[str, Any], str]]:
    """Every (metric, value, gate, function name) in a file that has a gate."""
    gates = language_gates.get(str(entry.get("language", "")), {})
    found = []
    for metric, raw in entry.get("metrics", {}).items():
        value = num(raw)
        if metric in METRIC_CATEGORIES and metric in gates and value is not None:
            found.append((metric, value, gates[metric], ""))
    for fn in entry.get("functions", []):
        for metric in _FUNCTION_GATED:
            value = num(fn.get("metrics", {}).get(metric))
            if metric in gates and value is not None:
                found.append((metric, value, gates[metric], str(fn.get("name", ""))))
    return found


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
