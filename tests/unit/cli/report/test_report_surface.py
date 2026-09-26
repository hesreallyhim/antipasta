"""Behavioral contracts of the command surface: ``antipasta [PATH]...``."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any
from unittest.mock import Mock

from click.testing import CliRunner
import pytest

from antipasta.cli.main import cli
from antipasta.cli.report import report
from antipasta.core.model.violations import FileReport

STRICT_CONFIG = (
    "languages:\n  - name: python\n    metrics:\n"
    "      - type: cyclomatic_complexity\n        threshold: 1\n"
)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """A function with complexity two, so a threshold of one is exceeded."""
    path = tmp_path / "sample.py"
    path.write_text("def branch(flag):\n    if flag:\n        return 1\n    return 0\n")
    return path


def _paths(result_stdout: str) -> list[str]:
    return [file["path"] for file in json.loads(result_stdout)["files"]]


def test_no_path_means_the_current_directory(source: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(source.parent)
    result = CliRunner().invoke(cli, ["--json"])
    assert result.exit_code == 0, result.output
    assert _paths(result.stdout) == ["sample.py"]


def test_multiple_paths_are_analyzed_under_their_common_root(source: Path) -> None:
    package = source.parent / "pkg"
    package.mkdir()
    (package / "a.py").write_text("value = 1\n")
    other = source.parent / "other"
    other.mkdir()
    (other / "b.py").write_text("value = 2\n")
    result = CliRunner().invoke(cli, [str(source), str(package), str(other), "--json"])
    assert result.exit_code == 0, result.output
    assert sorted(_paths(result.stdout)) == ["other/b.py", "pkg/a.py", "sample.py"]


def test_positional_file_does_not_collect_siblings(source: Path) -> None:
    (source.parent / "sibling.py").write_text("value = 1\n")
    result = CliRunner().invoke(cli, [str(source), "--json"])
    assert result.exit_code == 0, result.output
    assert _paths(result.stdout) == ["sample.py"]


def test_exclude_adds_to_the_configured_ignore_patterns(source: Path) -> None:
    (source.parent / "generated.py").write_text("value = 1\n")
    result = CliRunner().invoke(cli, [str(source.parent), "--json", "-e", "generated.py"])
    assert result.exit_code == 0, result.output
    assert _paths(result.stdout) == ["sample.py"]


def test_exit_status_is_zero_when_thresholds_are_exceeded(source: Path) -> None:
    (source.parent / ".antipasta.yaml").write_text(STRICT_CONFIG)
    result = CliRunner().invoke(cli, [str(source.parent), "--json"])
    assert result.exit_code == 0, result.output
    snapshot = json.loads(result.stdout)
    assert snapshot["summary"]["total_violations"] > 0
    assert snapshot["files"][0]["violations"][0]["threshold"] == 1


def test_table_footer_counts_units_over_threshold(source: Path) -> None:
    (source.parent / ".antipasta.yaml").write_text(STRICT_CONFIG)
    result = CliRunner().invoke(cli, [str(source.parent)])
    assert result.exit_code == 0, result.output
    total = next(line for line in result.stdout.splitlines() if line.startswith("TOTAL"))
    assert int(total.split()[1]) >= 1
    assert "Exit status" not in result.stdout


def test_analysis_errors_are_the_only_failure(
    source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command = importlib.import_module("antipasta.cli.report.command")
    failed = FileReport(
        file_path=source, language="python", metrics=[], violations=[], error="parser failed"
    )
    results: dict[str, Any] = {
        "reports": [failed],
        "summary": {"total_files": 1, "total_violations": 0, "success": True},
    }
    monkeypatch.setattr(command, "execute_analysis", lambda *args, **kwargs: results)
    result = CliRunner().invoke(cli, [str(source), "--json"])
    assert result.exit_code == 1
    assert "parser failed" in result.stderr
    assert json.loads(result.stdout)["files"][0]["error"] == "parser failed"


def test_html_defaults_to_a_named_file_in_the_working_directory(
    source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(source.parent)
    result = CliRunner().invoke(cli, [str(source), "--html", "--save-baseline"])
    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    assert "window.ANTIPASTA_DATA" in (source.parent / "antipasta-report.html").read_text()
    saved = json.loads((source.parent / "antipasta-report.baseline.json").read_text())
    assert saved["summary"]["total_files"] == 1


def test_output_flag_names_the_html_file(source: Path) -> None:
    out = source.parent / "custom.html"
    result = CliRunner().invoke(cli, [str(source), "--html", "-o", str(out)])
    assert result.exit_code == 0, result.output
    assert out.exists()


@pytest.mark.parametrize(
    "args",
    [["--html", "--json"], ["--html", "--format", "json"], ["--json", "--format", "table"]],
)
def test_format_spellings_must_agree(source: Path, args: list[str]) -> None:
    result = CliRunner().invoke(cli, [str(source), *args])
    assert result.exit_code == 2
    assert "--format" in result.stderr


def test_format_option_still_selects_json(source: Path) -> None:
    result = CliRunner().invoke(cli, [str(source), "--format", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["summary"]["total_files"] == 1


@pytest.mark.parametrize("output_format", ["html", "json"])
def test_grouping_rejects_snapshot_formats(source: Path, output_format: str) -> None:
    result = CliRunner().invoke(cli, [str(source), f"--{output_format}", "--by", "directory"])
    assert result.exit_code == 2
    assert "--by" in result.stderr


@pytest.mark.parametrize("grouping", ["directory", "module"])
def test_grouping_reuses_single_analysis(
    source: Path, monkeypatch: pytest.MonkeyPatch, grouping: str
) -> None:
    command = importlib.import_module("antipasta.cli.report.command")
    spy = Mock(wraps=command.execute_analysis)
    monkeypatch.setattr(command, "execute_analysis", spy)
    result = CliRunner().invoke(cli, [str(source.parent), "--by", grouping])
    assert result.exit_code == 0, result.output
    assert f"CODE METRICS BY {grouping.upper()}" in result.stdout
    assert spy.call_count == 1


def test_quiet_preserves_report_data(source: Path) -> None:
    result = CliRunner().invoke(cli, [str(source), "--json", "--quiet"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["summary"]["total_files"] == 1
    assert "Analyzing" not in result.stderr


def test_report_alias_matches_the_default_command(source: Path) -> None:
    runner = CliRunner()
    alias = runner.invoke(cli, ["report", str(source), "--json", "--quiet"])
    default = runner.invoke(report, [str(source), "--json", "--quiet"])
    assert alias.exit_code == default.exit_code == 0, alias.output
    assert _paths(alias.stdout) == _paths(default.stdout)


def test_help_lists_subcommands_but_not_the_report_alias() -> None:
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    commands = result.stdout.split("Commands:", 1)[1]
    listed = {line.split()[0] for line in commands.splitlines() if line.strip()}
    assert listed == {"config", "test-health", "vcs"}
    assert "--html" in result.stdout


def test_explicit_missing_config_fails(source: Path) -> None:
    result = CliRunner().invoke(cli, [str(source), "--config", str(source.parent / "missing.yaml")])
    assert result.exit_code == 1
    assert "missing.yaml" in result.stderr
