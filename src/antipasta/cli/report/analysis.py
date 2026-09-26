"""File collection and analysis for the report command."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import click

from antipasta.core.model.config import AntipastaConfig
from antipasta.core.model.detector import LanguageDetector
from antipasta.engine import MetricAggregator

SOURCE_GLOBS = ("**/*.py", "**/*.js", "**/*.mjs", "**/*.cjs", "**/*.ts", "**/*.jsx", "**/*.tsx")


def analysis_root(paths: tuple[Path, ...]) -> Path:
    """The common root of every target: a directory itself, a file's parent."""
    if not paths:
        return Path.cwd()
    anchors = [path.resolve() if path.is_dir() else path.resolve().parent for path in paths]
    return Path(os.path.commonpath([str(anchor) for anchor in anchors]))


def collect_files(paths: tuple[Path, ...], config: AntipastaConfig, root: Path) -> list[Path]:
    """Files named explicitly are always analyzed; directories are walked with the ignore rules."""
    detector = LanguageDetector(ignore_patterns=config.ignore_patterns, base_dir=root)
    if config.use_gitignore:
        gitignore = root / ".gitignore"
        if gitignore.exists():
            detector.add_gitignore(gitignore)
    targets = paths or (root,)
    collected: set[Path] = set()
    for target in targets:
        if target.is_dir():
            collected.update(_directory_files(target, detector))
        else:
            collected.add(target)
    if not collected:
        raise click.ClickException("No files found to analyze")
    return sorted(collected)


def _directory_files(directory: Path, detector: LanguageDetector) -> list[Path]:
    return [
        path
        for pattern in SOURCE_GLOBS
        for path in directory.glob(pattern)
        if not detector.should_ignore(path)
    ]


def enable_experimental_features(config: AntipastaConfig, features: tuple[str, ...]) -> None:
    """Switch on the experimental features named on the command line."""
    for feature in features:
        config.enable_experimental(feature)


def execute_analysis(
    file_paths: list[Path], config: AntipastaConfig, root: Path | None = None
) -> dict[str, Any]:
    """Run the engine over ``file_paths`` and summarize the result.

    ``root`` anchors project-scoped derivation (module names, directory subjects).
    """
    aggregator = MetricAggregator(config)
    result = aggregator.analyze(file_paths, root=root)
    summary = aggregator.generate_summary(result.file_reports)
    _fold_project_findings(summary, result.project_reports)
    return {
        "reports": result.file_reports,
        "project_reports": result.project_reports,
        "summary": summary,
        "import_graph": result.import_graph,
    }


def _fold_project_findings(summary: dict[str, Any], project_reports: list[Any]) -> None:
    """Fold project-scoped violations into the summary counts."""
    project_violations = sum(report.violation_count for report in project_reports)
    if not project_violations:
        return
    summary["total_violations"] += project_violations
    summary["success"] = False
    by_type = summary["violations_by_type"]
    for report in project_reports:
        for violation in report.violations:
            key = violation.metric_type.value
            by_type[key] = by_type.get(key, 0) + 1
