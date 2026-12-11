"""Python cognitive complexity runner using complexipy's in-process API.

Complexipy is imported as a library rather than spawned per file; the API also
provides function line numbers.
"""

from __future__ import annotations

import ast
from pathlib import Path

from antipasta.core.model.detector import Language
from antipasta.core.model.metrics import FileMetrics, MetricResult, MetricType
from antipasta.runners.base import BaseRunner


class ComplexipyRunner(BaseRunner):
    """Runner for Python cognitive complexity using Complexipy."""

    @property
    def supported_metrics(self) -> list[str]:
        """List of metrics supported by Complexipy."""
        return [MetricType.COGNITIVE_COMPLEXITY.value]

    def is_available(self) -> bool:
        """Check if Complexipy is available."""
        return self._probe_module("complexipy")

    def analyze(self, file_path: Path, content: str | None = None) -> FileMetrics:
        """Analyze a Python file using Complexipy.

        Args:
            file_path: Path to the Python file
            content: Optional file content (analyzed directly when provided)

        Returns:
            FileMetrics with cognitive complexity metrics
        """
        if not self.is_available():
            return FileMetrics(
                file_path=file_path,
                language=Language.PYTHON.value,
                metrics=[],
                error="Complexipy is not installed. Install with: pip install complexipy",
            )

        return FileMetrics(
            file_path=file_path,
            language=Language.PYTHON.value,
            metrics=self._get_cognitive_complexity(file_path, content),
        )

    def _get_cognitive_complexity(self, file_path: Path, content: str | None) -> list[MetricResult]:
        """Get per-function cognitive complexity plus the file maximum.

        Args:
            file_path: Path to analyze
            content: Optional pre-loaded source (avoids a second disk read)

        Returns:
            List of cognitive complexity metrics
        """
        from complexipy import code_complexity

        try:
            source = content if content is not None else file_path.read_text(encoding="utf-8")
            declaration_lines = _declaration_lines(ast.parse(source))
            result = code_complexity(source)
        except Exception:
            # Unparseable source: match the subprocess era (no metrics).
            return []

        # No path-derived data in details: metric rows must stay
        # path-independent so content-addressed cache entries rehydrate
        # correctly for identical files at different paths (the row's own
        # file_path field carries the location).
        metrics = [
            MetricResult(
                file_path=file_path,
                metric_type=MetricType.COGNITIVE_COMPLEXITY,
                value=float(function.complexity),
                line_number=declaration_lines.get(function.line_start, function.line_start),
                function_name=function.name,
            )
            for function in result.functions
        ]

        # Also add file-level maximum if there are functions
        if metrics:
            max_complexity = max(m.value for m in metrics)
            function_count = len(metrics)  # Count before adding file maximum
            metrics.append(
                MetricResult(
                    file_path=file_path,
                    metric_type=MetricType.COGNITIVE_COMPLEXITY,
                    value=max_complexity,
                    details={
                        "type": "file_maximum",
                        "function_count": function_count,
                    },
                )
            )

        return metrics


def _declaration_lines(module: ast.AST) -> dict[int, int]:
    """Map decorator spans to the declaration line used by other producers.

    Complexipy starts a decorated function at its first decorator. Radon and
    structural extraction use the ``def``/``async def`` line. Match the exact
    AST declaration span, including multiline decorators, without changing
    qualified names or guessing ownership from nearby function names.
    """
    lines: dict[int, int] = {}
    for node in ast.walk(module):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            start = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
            lines.update(dict.fromkeys(range(start, node.lineno + 1), node.lineno))
    return lines
