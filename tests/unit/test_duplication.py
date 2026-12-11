"""Tests for the duplication deriver (track A, pydry engine)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from antipasta.cli.report.analysis import collect_files
from antipasta.core.derive.duplication import derive_duplication, pydry_available
from antipasta.core.model.config import AntipastaConfig, DuplicationConfig
from antipasta.core.model.derivation import DerivationInput
from antipasta.core.model.metrics import MetricResult, MetricType
from antipasta.core.model.violations import FileReport, ProjectReport
from antipasta.engine import MetricAggregator

# The twins call a builtin so pydry's trivial-body rule (call-free bodies of
# three statements or fewer) does not filter them out.
TWIN_A = "def alpha(x):\n    y = abs(x) + 1\n    z = y * 2\n    return z\n"
TWIN_B = "def beta(q):\n    w = abs(q) + 1\n    v = w * 2\n    return v\n"
LONER = "def gamma(n):\n    return n - 1\n"


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, source in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source)


def _file_report(root: Path, rel: str, sloc: float) -> FileReport:
    return FileReport(
        file_path=root / rel,
        language="python",
        metrics=[
            MetricResult(
                file_path=root / rel,
                metric_type=MetricType.SOURCE_LINES_OF_CODE,
                value=sloc,
            )
        ],
        violations=[],
    )


def _derive(root: Path, config: AntipastaConfig) -> list[ProjectReport]:
    reports = [_file_report(root, "a.py", 4.0), _file_report(root, "b.py", 6.0)]
    return derive_duplication(
        DerivationInput(file_reports=reports, facts_by_file={}, root=root, config=config)
    )


class TestDuplicationDeriver:
    def test_pydry_runtime_dependency_is_available(self) -> None:
        assert pydry_available()

    def test_disabled_without_config(self, tmp_path: Path) -> None:
        _write(tmp_path, {"a.py": TWIN_A, "b.py": TWIN_B})

        assert _derive(tmp_path, AntipastaConfig()) == []

    def test_twins_form_a_clone_group(self, tmp_path: Path) -> None:
        _write(tmp_path, {"a.py": TWIN_A, "b.py": TWIN_B + "\n" + LONER})
        config = AntipastaConfig(duplication=DuplicationConfig())

        reports = _derive(tmp_path, config)

        groups = [r for r in reports if r.subject.startswith("clone-group:")]
        assert len(groups) == 1
        assert groups[0].metrics[0].value == 2.0
        members = (groups[0].metrics[0].details or {})["members"]
        assert any("alpha" in m for m in members)
        assert any("beta" in m for m in members)

    def test_per_file_ratio_rows(self, tmp_path: Path) -> None:
        _write(tmp_path, {"a.py": TWIN_A, "b.py": TWIN_B})
        config = AntipastaConfig(duplication=DuplicationConfig())

        reports = _derive(tmp_path, config)

        a_report = next(r for r in reports if r.subject == "a.py")
        assert a_report.metrics[0].metric_type is MetricType.DUPLICATION_RATIO
        assert a_report.metrics[0].value == 1.0  # the whole file is one clone

    def test_ratio_gate(self, tmp_path: Path) -> None:
        _write(tmp_path, {"a.py": TWIN_A, "b.py": TWIN_B})
        config = AntipastaConfig(duplication=DuplicationConfig(max_ratio=0.5))

        reports = _derive(tmp_path, config)

        a_report = next(r for r in reports if r.subject == "a.py")
        assert a_report.has_violations

    def test_no_clones_no_reports(self, tmp_path: Path) -> None:
        _write(tmp_path, {"a.py": TWIN_A, "b.py": LONER})
        config = AntipastaConfig(duplication=DuplicationConfig())

        assert _derive(tmp_path, config) == []

    def test_explicit_file_selection_never_scans_unselected_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import pydry.scan

        scan = Mock(side_effect=AssertionError("must not scan the analysis root"))
        monkeypatch.setattr(pydry.scan, "scan_functions", scan)
        _write(tmp_path, {"a.py": TWIN_A, "excluded.py": TWIN_B})
        config = AntipastaConfig(duplication=DuplicationConfig())

        result = MetricAggregator(config).analyze([tmp_path / "a.py"], root=tmp_path)

        assert not any(
            metric.metric_type in {MetricType.CLONE_OCCURRENCES, MetricType.DUPLICATION_RATIO}
            for report in result.project_reports
            for metric in report.metrics
        )
        scan.assert_not_called()

    @pytest.mark.parametrize("min_count", [2, 3])
    def test_ignored_directory_cannot_create_or_enlarge_clone_groups(
        self, tmp_path: Path, min_count: int
    ) -> None:
        _write(tmp_path, {"a.py": TWIN_A, "b.py": TWIN_B, "excluded/c.py": TWIN_B})
        config = AntipastaConfig(
            duplication=DuplicationConfig(min_count=min_count),
            ignore_patterns=["excluded/**"],
            use_gitignore=False,
        )
        files = collect_files((tmp_path,), config, tmp_path)
        result = MetricAggregator(config).analyze(files, root=tmp_path)
        clones = [
            row
            for report in result.project_reports
            for row in report.metrics
            if row.metric_type is MetricType.CLONE_OCCURRENCES
        ]
        if min_count == 3:
            assert clones == []
            return
        assert len(clones) == 1
        assert clones[0].value == 2.0
        assert all("excluded" not in member for member in (clones[0].details or {})["members"])
        ratios = {
            str(row.file_path)
            for report in result.project_reports
            for row in report.metrics
            if row.metric_type is MetricType.DUPLICATION_RATIO
        }
        assert ratios == {"a.py", "b.py"}

    def test_unavailable_engine_reports_once(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import antipasta.core.derive.duplication as duplication_module

        monkeypatch.setattr(duplication_module, "pydry_available", lambda: False)
        _write(tmp_path, {"a.py": TWIN_A})
        config = AntipastaConfig(duplication=DuplicationConfig())

        reports = derive_duplication(
            DerivationInput(file_reports=[], facts_by_file={}, root=tmp_path, config=config)
        )

        assert len(reports) == 1
        assert "unavailable" in (reports[0].metrics[0].details or {})
