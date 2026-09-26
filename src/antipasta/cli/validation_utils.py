"""Metric range constraints read from the ``MetricThresholds`` schema, for config prompts."""

from typing import Any

from antipasta.core.model.metric_models import MetricThresholds


def get_metric_constraints(metric_type: str) -> tuple[float | None, float | None]:
    """Get min/max constraints for a metric from Pydantic schema.

    Args:
        metric_type: The metric type to get constraints for

    Returns:
        Tuple of (min_value, max_value), either can be None
    """
    schema_properties = _get_metric_schema_properties()

    if not _is_valid_metric_type(metric_type, schema_properties):
        return (None, None)

    resolved_schema = _resolve_property_schema(schema_properties[metric_type])
    return _extract_range_constraints(resolved_schema)


def _get_metric_schema_properties() -> dict[str, Any]:
    """Extract properties from MetricThresholds schema."""
    schema: dict[str, dict[str, Any]] = MetricThresholds.model_json_schema()
    return schema.get("properties", {})


def _is_valid_metric_type(metric_type: str, schema_properties: dict[str, Any]) -> bool:
    """Check if metric type exists in schema properties."""
    return metric_type in schema_properties


def _resolve_property_schema(prop_schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve anyOf schemas to get the actual property schema.

    Handles Optional fields that use anyOf with null type.
    """
    if "anyOf" not in prop_schema:
        return prop_schema

    return _extract_non_null_schema_from_any_of(prop_schema["anyOf"])


def _extract_non_null_schema_from_any_of(any_of_schemas: list[dict[str, Any]]) -> dict[str, Any]:
    """Find and return the non-null schema from anyOf list."""
    for sub_schema in any_of_schemas:
        if sub_schema.get("type") != "null":
            return sub_schema

    # Fallback to first schema if no non-null found
    return any_of_schemas[0] if any_of_schemas else {}


def _extract_range_constraints(schema: dict[str, Any]) -> tuple[float | None, float | None]:
    """Extract minimum and maximum constraints from schema."""
    min_val = _get_minimum_constraint(schema)
    max_val = _get_maximum_constraint(schema)
    return (min_val, max_val)


def _get_minimum_constraint(schema: dict[str, Any]) -> float | None:
    """Extract minimum constraint, checking both inclusive and exclusive bounds."""
    min_val: float | None = schema.get("minimum")
    if min_val is not None:
        return min_val
    return schema.get("exclusiveMinimum")


def _get_maximum_constraint(schema: dict[str, Any]) -> float | None:
    """Extract maximum constraint, checking both inclusive and exclusive bounds."""
    max_val: float | None = schema.get("maximum")
    if max_val is not None:
        return max_val
    return schema.get("exclusiveMaximum")
