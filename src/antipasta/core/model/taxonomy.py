"""The metric categories: the Category column of docs/supported_metrics.md.

Kept explicit so an installed wheel never needs a documentation checkout. The
terminal table, the dashboard (its own copy, checked by a test), and the
``focus`` setting all group metrics by these categories.
"""

from __future__ import annotations

CATEGORY_METRICS: dict[str, tuple[str, ...]] = {
    "Lines of code": (
        "lines_of_code",
        "logical_lines_of_code",
        "source_lines_of_code",
        "comment_lines",
        "blank_lines",
    ),
    "Complexity": (
        "cyclomatic_complexity",
        "halstead_volume",
        "halstead_difficulty",
        "halstead_effort",
        "halstead_time",
        "halstead_bugs",
        "function_statements",
        "cognitive_complexity",
        "function_arity",
    ),
    "SOLID": (
        "message_chain_depth",
        "boolean_flag_parameters",
        "global_state_reach",
        "lack_of_cohesion",
        "weighted_methods_per_class",
        "coupling_between_objects",
        "depth_of_inheritance_tree",
        "number_of_children",
        "directory_children",
        "efferent_coupling",
        "afferent_coupling",
        "instability",
        "dependency_cycles",
        "stable_dependencies_violations",
        "deferred_imports",
        "abstractness",
        "distance_from_main_sequence",
        "dependency_inversion",
        "layering_violations",
        "single_responsibility_index",
    ),
    "Maintainability": (
        "marker_density",
        "comment_density",
        "naming_antipatterns",
        "duplication_ratio",
        "clone_occurrences",
        "maintainability_index",
        "hotspot",
    ),
    "Test quality": (
        "assertions_per_test",
        "mock_call_assertions",
        "big_literal_assertions",
        "test_churn_ratio",
        "co_churn_multiplicity",
        "suite_redundancy_index",
        "blast_radius",
    ),
    "VCS": (
        "code_churn",
        "change_coupling",
    ),
    "Experimental": (
        "expression_flatness",
        "pipeline_linearity",
        "narrative_mixed_functions",
        "narrator_budget_exceeded",
        "computer_budget_exceeded",
        "step_down_ordering",
        "name_clarity",
    ),
}
CATEGORIES = tuple(CATEGORY_METRICS)
METRIC_CATEGORIES = {
    metric: category for category, metrics in CATEGORY_METRICS.items() for metric in metrics
}

#: Short ids for the categories, used by ``focus`` in configuration, on the
#: command line, in the snapshot, and as the dashboard's bucket ids.
CATEGORY_IDS: dict[str, str] = {
    "loc": "Lines of code",
    "complexity": "Complexity",
    "solid": "SOLID",
    "maintainability": "Maintainability",
    "test": "Test quality",
    "vcs": "VCS",
    "experimental": "Experimental",
}
CATEGORY_ID_OF = {name: cid for cid, name in CATEGORY_IDS.items()}


def focused_categories(focus: list[str] | None) -> tuple[str, ...]:
    """Category names selected by a list of ids; empty focus means every category."""
    if not focus:
        return CATEGORIES
    return tuple(name for cid, name in CATEGORY_IDS.items() if cid in focus)


def metric_in_focus(metric: str, focus: list[str] | None) -> bool:
    """Whether a metric belongs to a focused category (or nothing is focused)."""
    return not focus or CATEGORY_ID_OF.get(METRIC_CATEGORIES.get(metric, ""), "") in focus
