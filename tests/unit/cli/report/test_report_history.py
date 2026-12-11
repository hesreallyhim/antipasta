"""Exercise the default table and previous-run cache through the public command."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner
import pytest

from antipasta.cli.report import report
from antipasta.core.model.config_paths import snapshot_path
from antipasta.core.model.violations import FileReport

SIMPLE = "def work(a, b):\n    return 0\n"
BRANCH = "def work(a, b):\n    if a:\n        return 1\n    return 0\n"
TWO_BRANCHES = (
    "def work(a, b):\n    if a:\n        return 1\n    if b:\n        return 2\n    return 0\n"
)


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "sample.py"
    path.write_text(SIMPLE)
    return path


def total_line(output: str) -> str:
    return next(line for line in output.splitlines() if line.startswith("TOTAL"))


def change_line(output: str) -> str:
    return next(line for line in output.splitlines() if line.startswith("Δ vs "))


def over_total(output: str) -> int:
    return int(total_line(output).split()[1])


def has_change(output: str) -> bool:
    return "Δ" in output.splitlines()[0]


def test_first_run_table_then_cached_delta(source: Path) -> None:
    runner = CliRunner()
    first = runner.invoke(report, [str(source)])
    assert first.exit_code == 0, first.output
    assert first.stdout.startswith("Category")
    assert not has_change(first.stdout)
    assert total_line(first.stdout).split() == ["TOTAL", "0"]
    source.write_text(BRANCH)
    second = runner.invoke(report, [str(source), "--focus", "complexity"])
    assert second.exit_code == 0, second.output
    # cyclomatic complexity of the one function went from 1 to 2 (the Cyc column)
    assert change_line(second.stdout).split()[4] == "+1"
    snapshot = json.loads(snapshot_path(source.parent).read_text())
    assert snapshot["schema_version"] == 2
    assert snapshot["files"][0]["functions"][0]["metrics"]["cyclomatic_complexity"] == 2


def test_current_thresholds_apply_to_both_runs(source: Path) -> None:
    source.write_text(BRANCH)
    config = source.parent / ".antipasta.yaml"
    runner = CliRunner()
    config.write_text("defaults:\n  max_cyclomatic_complexity: 1\n")
    first = runner.invoke(report, [str(source)])
    assert first.exit_code == 0, first.output
    assert over_total(first.stdout) >= 1
    config.write_text("defaults:\n  max_cyclomatic_complexity: 10\n")
    second = runner.invoke(report, [str(source)])
    assert second.exit_code == 0, second.output
    # The previous run is evaluated with the current thresholds: nothing changed.
    assert total_line(second.stdout).split() == ["TOTAL", "0", "0"]


def test_explicit_baseline_wins_over_cache(source: Path) -> None:
    baseline = source.parent / "baseline.json"
    runner = CliRunner()
    first = runner.invoke(report, [str(source), "--format", "json", "-o", str(baseline)])
    assert first.exit_code == 0, first.output
    source.write_text(BRANCH)
    assert runner.invoke(report, [str(source)]).exit_code == 0
    source.write_text(TWO_BRANCHES)
    final = runner.invoke(
        report, [str(source), "--baseline", str(baseline), "--focus", "complexity"]
    )
    assert final.exit_code == 0, final.output
    assert change_line(final.stdout).split()[4] == "+2"


def test_selection_changes_suppress_delta(source: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(report, [str(source)]).exit_code == 0
    directory = runner.invoke(report, [str(source.parent)])
    assert directory.exit_code == 0, directory.output
    assert not has_change(directory.stdout)


def test_json_stays_pristine_while_cache_is_updated(source: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(report, [str(source)]).exit_code == 0
    source.write_text(BRANCH)
    result = runner.invoke(report, [str(source), "--format", "json"])
    assert result.exit_code == 0, result.output
    snapshot = json.loads(result.stdout)
    assert "baseline" not in snapshot
    assert "selection" not in snapshot
    assert json.loads(snapshot_path(source.parent).read_text()) == snapshot


def test_cache_corruption_and_deletion_reset_delta(source: Path) -> None:
    runner = CliRunner()
    assert runner.invoke(report, [str(source)]).exit_code == 0
    path = snapshot_path(source.parent)
    path.write_text("not json")
    corrupt = runner.invoke(report, [str(source)])
    assert corrupt.exit_code == 0, corrupt.output
    assert not has_change(corrupt.stdout)
    path.unlink()
    deleted = runner.invoke(report, [str(source)])
    assert deleted.exit_code == 0, deleted.output
    assert not has_change(deleted.stdout)


@pytest.mark.parametrize("grouping", [None, "directory", "module"])
def test_failed_analysis_does_not_replace_previous_snapshot(
    source: Path, monkeypatch: pytest.MonkeyPatch, grouping: str | None
) -> None:
    runner = CliRunner()
    assert runner.invoke(report, [str(source)]).exit_code == 0
    path = snapshot_path(source.parent)
    previous = path.read_bytes()
    command = importlib.import_module("antipasta.cli.report.command")
    results = {
        "reports": [
            FileReport(
                file_path=source,
                language="python",
                metrics=[],
                violations=[],
                error="parser failed",
            )
        ],
        "summary": {"total_files": 1, "total_violations": 0, "success": True},
    }
    monkeypatch.setattr(command, "execute_analysis", lambda *args, **kwargs: results)
    args = [str(source)]
    if grouping:
        args.extend(["--by", grouping])
    failed = runner.invoke(report, args)
    assert failed.exit_code == 1, failed.output
    assert path.read_bytes() == previous


def test_cache_write_failure_does_not_fail_report(source: Path) -> None:
    with patch(
        "antipasta.core.store.snapshot_cache._atomic_write", side_effect=OSError("read-only")
    ):
        result = CliRunner().invoke(report, [str(source)])
    assert result.exit_code == 0, result.output
    assert "TOTAL" in result.stdout


def test_invalid_yaml_config_is_clean_error(source: Path) -> None:
    (source.parent / ".antipasta.yaml").write_text("languages: [\n")
    result = CliRunner().invoke(report, [str(source)])
    assert result.exit_code == 1
    assert "Invalid YAML" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("write_output", [False, True])
def test_grouped_explicit_baseline_summary_stream(source: Path, write_output: bool) -> None:
    baseline = source.parent / "baseline.json"
    runner = CliRunner()
    assert (
        runner.invoke(report, [str(source), "--format", "json", "-o", str(baseline)]).exit_code == 0
    )
    source.write_text(BRANCH)
    args = [str(source), "--by", "directory", "--baseline", str(baseline)]
    if write_output:
        args.extend(["-o", str(source.parent / "grouped.txt")])
    result = runner.invoke(report, args)
    assert result.exit_code == 0, result.output
    summary_stream = result.stdout if write_output else result.stderr
    assert "Baseline diff vs" in summary_stream
    assert "Regressed functions" in summary_stream


def test_html_carries_previous_run_as_implicit_baseline(source: Path) -> None:
    runner = CliRunner()
    page = source.parent / "antipasta-report.html"
    first = runner.invoke(report, [str(source), "--html"])
    assert first.exit_code == 0, first.output
    assert '"baseline":' not in page.read_text()
    source.write_text(BRANCH)
    second = runner.invoke(report, [str(source), "--html"])
    assert second.exit_code == 0, second.output
    assert '"label":"previous run"' in page.read_text()
    assert '"implicit":true' in page.read_text()
    # The cached comparison never leaks into the JSON snapshot.
    third = runner.invoke(report, [str(source), "--format", "json"])
    assert "baseline" not in third.stdout
