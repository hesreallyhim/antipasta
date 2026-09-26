"""Structural runner for JavaScript and TypeScript: one tree-sitter parse for
the per-function structure metrics, the per-file line and density metrics,
the class-scope rows, the test smells, and the fact rows.

The rules are fixed and config-free so rows are pure functions of file
content; see docs/architecture.md.
"""

from __future__ import annotations

from pathlib import Path

from tree_sitter import Node

from antipasta.core.derive import cohesion
from antipasta.core.model.detector import EXTENSION_MAP, Language, is_test_path
from antipasta.core.model.metrics import FileMetrics, MetricResult, MetricType
from antipasta.runners.base import BaseRunner
from antipasta.runners.javascript.structural import (
    classes,
    comments,
    expressions,
    parameters,
    state,
    structure,
    test_smells,
)
from antipasta.runners.javascript.structural.facts import extract_facts, imported_local_names
from antipasta.runners.javascript.structural.parse import parse
from antipasta.runners.python.structural.comments import (
    comment_density,
    marker_density,
    total_lines,
)


class StructuralRunner(BaseRunner):
    """Runner for JavaScript/TypeScript structural metrics, class facts, and test smells."""

    @property
    def supported_metrics(self) -> list[str]:
        """List of metrics emitted by this runner."""
        return [
            MetricType.LOGICAL_LINES_OF_CODE.value,
            MetricType.COMMENT_LINES.value,
            MetricType.BLANK_LINES.value,
            MetricType.MESSAGE_CHAIN_DEPTH.value,
            MetricType.FUNCTION_ARITY.value,
            MetricType.BOOLEAN_FLAG_PARAMETERS.value,
            MetricType.GLOBAL_STATE_REACH.value,
            MetricType.FUNCTION_STATEMENTS.value,
            MetricType.EXPRESSION_FLATNESS.value,
            MetricType.PIPELINE_LINEARITY.value,
            MetricType.MARKER_DENSITY.value,
            MetricType.COMMENT_DENSITY.value,
            MetricType.LACK_OF_COHESION.value,
            MetricType.COUPLING_BETWEEN_OBJECTS.value,
            MetricType.ASSERTIONS_PER_TEST.value,
            MetricType.MOCK_CALL_ASSERTIONS.value,
            MetricType.BIG_LITERAL_ASSERTIONS.value,
        ]

    def is_available(self) -> bool:
        return self._probe_module("tree_sitter_typescript") and self._probe_module(
            "tree_sitter_javascript"
        )

    def analyze(self, file_path: Path, content: str | None = None) -> FileMetrics:
        """Analyze a JavaScript or TypeScript file."""
        language = EXTENSION_MAP.get(file_path.suffix.lower(), Language.UNKNOWN).value
        loaded = self._load_content(file_path, content, language)
        if isinstance(loaded, FileMetrics):
            return loaded
        root = parse(loaded, file_path)
        functions = structure.functions(root)
        found_classes = structure.classes(root, functions)
        rows = [
            *_line_rows(file_path, loaded, root),
            *_function_rows(file_path, functions, state.module_mutable_names(root)),
            *_class_rows(file_path, found_classes, imported_local_names(root)),
            *_test_smell_rows(file_path, functions),
        ]
        return FileMetrics(
            file_path=file_path,
            language=language,
            metrics=rows,
            facts=extract_facts(root, functions, found_classes),
        )


def _line_rows(file_path: Path, content: str, root: Node) -> list[MetricResult]:
    line_count = total_lines(content)
    comment_count, markers = comments.comment_lines_and_markers(root)
    values: list[tuple[MetricType, float, dict[str, int] | None]] = [
        (MetricType.LOGICAL_LINES_OF_CODE, float(comments.logical_lines(root)), None),
        (MetricType.COMMENT_LINES, float(comment_count), None),
        (MetricType.BLANK_LINES, float(comments.blank_lines(content)), None),
        (
            MetricType.MARKER_DENSITY,
            marker_density(markers, line_count),
            {"markers": markers, "lines": line_count},
        ),
        (
            MetricType.COMMENT_DENSITY,
            comment_density(comment_count, line_count),
            {"comment_lines": comment_count, "lines": line_count},
        ),
    ]
    return [
        MetricResult(file_path=file_path, metric_type=metric_type, value=value, details=details)
        for metric_type, value, details in values
    ]


def _function_rows(
    file_path: Path, functions: list[structure.Function], mutable_names: frozenset[str]
) -> list[MetricResult]:
    rows: list[MetricResult] = []
    for function in functions:
        params = parameters.parameters(function)
        values: list[tuple[MetricType, float]] = [
            (MetricType.MESSAGE_CHAIN_DEPTH, float(expressions.max_chain_depth(function))),
            (MetricType.FUNCTION_ARITY, float(parameters.function_arity(params))),
            (
                MetricType.BOOLEAN_FLAG_PARAMETERS,
                float(parameters.boolean_flag_parameters(function, params)),
            ),
            (
                MetricType.GLOBAL_STATE_REACH,
                float(state.global_state_reach(function, mutable_names)),
            ),
            (MetricType.FUNCTION_STATEMENTS, float(len(structure.own_statements(function)))),
            (MetricType.EXPRESSION_FLATNESS, expressions.expression_flatness(function)),
            (MetricType.PIPELINE_LINEARITY, expressions.pipeline_linearity(function)),
        ]
        rows.extend(
            MetricResult(
                file_path=file_path,
                metric_type=metric_type,
                value=value,
                line_number=function.line,
                function_name=function.name,
                details=parameters.arity_details(params)
                if metric_type is MetricType.FUNCTION_ARITY
                else None,
            )
            for metric_type, value in values
        )
    return rows


def _class_rows(
    file_path: Path, found: list[structure.Class], imported: set[str]
) -> list[MetricResult]:
    """Cohesion for classes with concrete methods; coupling for every class."""
    rows: list[MetricResult] = []
    for cls in found:
        methods = [classes.method_payload(method) for method in cls.methods]
        concrete = cohesion.concrete_methods(methods)
        if concrete:
            clusters = cohesion.cohesion_clusters(methods)
            rows.append(
                MetricResult(
                    file_path=file_path,
                    metric_type=MetricType.LACK_OF_COHESION,
                    value=float(len(clusters)),
                    line_number=cls.line,
                    function_name=cls.name,
                    details={
                        "methods": len(methods),
                        "concrete_methods": len(concrete),
                        "clusters": [cluster[:4] for cluster in clusters[:5]],
                        "stateless_methods": len(cohesion.stateless_methods(methods)),
                    },
                )
            )
        count, coupled = classes.coupling_between_objects(cls, imported)
        rows.append(
            MetricResult(
                file_path=file_path,
                metric_type=MetricType.COUPLING_BETWEEN_OBJECTS,
                value=float(count),
                line_number=cls.line,
                function_name=cls.name,
                details={"approximate": True, "classes": coupled},
            )
        )
    return rows


def _test_smell_rows(file_path: Path, functions: list[structure.Function]) -> list[MetricResult]:
    if not is_test_path(str(file_path)):
        return []
    rows: list[MetricResult] = []
    for function in functions:
        if not test_smells.is_test_function(function):
            continue
        values = [
            (MetricType.ASSERTIONS_PER_TEST, test_smells.assertions_per_test(function)),
            (MetricType.MOCK_CALL_ASSERTIONS, test_smells.mock_call_assertions(function)),
            (MetricType.BIG_LITERAL_ASSERTIONS, test_smells.big_literal_assertions(function)),
        ]
        rows.extend(
            MetricResult(
                file_path=file_path,
                metric_type=metric_type,
                value=float(value),
                line_number=function.line,
                function_name=function.name,
            )
            for metric_type, value in values
        )
    return rows
