"""Repeated report publication preserves the last complete output on failure."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import stat
import tempfile
from typing import Any
from unittest.mock import Mock

import click
from click.testing import CliRunner
import pytest

from antipasta.cli.main import cli
from antipasta.cli.report import output
from antipasta.core.model.violations import FileReport


def test_replacement_exposes_only_complete_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "dashboard.html"
    destination.write_text("previous dashboard")
    destination.chmod(0o640)
    replace = os.replace

    def inspect_replace(source: Path, target: Path) -> None:
        assert destination.read_text() == "previous dashboard"
        assert source.parent == destination.parent
        assert source.read_text() == "New dashboard: Δ"
        replace(source, target)

    monkeypatch.setattr(os, "replace", inspect_replace)
    output.write_report_file(destination, "New dashboard: Δ")

    assert destination.read_text() == "New dashboard: Δ"
    assert stat.S_IMODE(destination.stat().st_mode) == 0o640
    assert list(tmp_path.iterdir()) == [destination]


def test_replace_failure_preserves_previous_report_and_cleans_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "dashboard.html"
    destination.write_text("previous dashboard")
    monkeypatch.setattr(os, "replace", Mock(side_effect=OSError("replace failed")))

    with pytest.raises(click.ClickException, match="Cannot write report.*replace failed"):
        output.write_report_file(destination, "new dashboard")

    assert destination.read_text() == "previous dashboard"
    assert list(tmp_path.iterdir()) == [destination]


def test_partial_write_failure_preserves_previous_report_and_cleans_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "dashboard.html"
    destination.write_text("previous dashboard")
    create_temporary = tempfile.NamedTemporaryFile

    def failing_temporary(*args: Any, **kwargs: Any) -> Any:
        stream = create_temporary(*args, **kwargs)
        write = stream.write

        def partial_write(payload: str) -> None:
            write(payload[:3])
            raise OSError("disk full")

        monkeypatch.setattr(stream, "write", partial_write)
        return stream

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", failing_temporary)
    with pytest.raises(click.ClickException, match="Cannot write report.*disk full"):
        output.write_report_file(destination, "new dashboard")

    assert destination.read_text() == "previous dashboard"
    assert list(tmp_path.iterdir()) == [destination]


def test_symlink_output_keeps_link_and_replaces_target(tmp_path: Path) -> None:
    target = tmp_path / "real.html"
    target.write_text("previous dashboard")
    link = tmp_path / "dashboard.html"
    link.symlink_to(target.name)

    output.write_report_file(link, "new dashboard")

    assert link.is_symlink()
    assert target.read_text() == link.read_text() == "new dashboard"
    assert set(tmp_path.iterdir()) == {target, link}


@pytest.mark.parametrize("output_format", ["html", "json", "table"])
def test_analysis_failure_preserves_output_and_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output_format: str
) -> None:
    source = tmp_path / "sample.py"
    source.write_text("value = 1\n")
    destination = tmp_path / "dashboard.html"
    destination.write_text("previous report")
    baseline = destination.with_suffix(".baseline.json")
    baseline.write_text("previous baseline")
    command = importlib.import_module("antipasta.cli.report.command")
    failed = FileReport(
        file_path=source, language="python", metrics=[], violations=[], error="parser failed"
    )
    monkeypatch.setattr(command, "execute_analysis", Mock(return_value={"reports": [failed]}))
    browser = Mock()
    monkeypatch.setattr(command.webbrowser, "open", browser)

    result = CliRunner().invoke(
        cli,
        [
            str(source),
            "--format",
            output_format,
            "-o",
            str(destination),
            "--save-baseline",
            "--open",
        ],
    )

    assert result.exit_code == 1
    assert "Analysis failed: parser failed" in result.stderr
    assert destination.read_text() == "previous report"
    assert baseline.read_text() == "previous baseline"
    browser.assert_not_called()


def test_browser_and_baseline_use_final_output_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "sample.py"
    source.write_text("value = 1\n")
    destination = tmp_path / "dashboard.html"
    command = importlib.import_module("antipasta.cli.report.command")
    browser = Mock()
    monkeypatch.setattr(command.webbrowser, "open", browser)

    result = CliRunner().invoke(
        cli, [str(source), "--html", "-o", str(destination), "--open", "--save-baseline"]
    )

    assert result.exit_code == 0, result.output
    browser.assert_called_once_with(destination.as_uri())
    assert "window.ANTIPASTA_DATA" in destination.read_text()
    assert destination.with_suffix(".baseline.json").exists()
    assert not list(tmp_path.glob(".*.tmp"))


def test_output_directory_error_is_reported_cleanly(tmp_path: Path) -> None:
    source = tmp_path / "sample.py"
    source.write_text("value = 1\n")
    destination = tmp_path / "missing" / "dashboard.html"

    result = CliRunner().invoke(cli, [str(source), "--html", "-o", str(destination)])

    assert result.exit_code == 1
    assert "Error: Cannot write report" in result.stderr
    assert not destination.exists()
