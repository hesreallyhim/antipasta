"""The focus setting narrows every output to the categories a reader cares about."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner
import pytest

from antipasta.cli.main import cli
from antipasta.core.model.config import AntipastaConfig
from antipasta.core.model.taxonomy import CATEGORY_IDS, focused_categories, metric_in_focus


def total_over(output: str) -> int:
    total = next(line for line in output.splitlines() if line.startswith("TOTAL"))
    return (
        int(total.split()[1])
        if total.startswith("TOTAL ") and "(" not in total
        else int(total.split()[-1])
    )


def test_config_accepts_ids_in_any_case_and_rejects_unknown_names() -> None:
    config = AntipastaConfig.model_validate({"focus": ["LOC", "complexity", "loc"]})
    assert config.focus == ["loc", "complexity"]
    with pytest.raises(ValueError, match="unknown focus categories"):
        AntipastaConfig.model_validate({"focus": ["lines"]})


def test_focus_helpers() -> None:
    assert focused_categories([]) == tuple(CATEGORY_IDS.values())
    assert focused_categories(["solid", "loc"]) == ("Lines of code", "SOLID")
    assert metric_in_focus("cyclomatic_complexity", ["complexity"])
    assert not metric_in_focus("cyclomatic_complexity", ["loc"])
    assert metric_in_focus("cyclomatic_complexity", [])


def test_focus_narrows_table_and_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANTIPASTA_NO_CACHE", "1")
    (tmp_path / "sample.py").write_text(
        "def work(a):\n" + "".join(f"    if a == {i}:\n        return {i}\n" for i in range(12))
    )
    runner = CliRunner()
    table = runner.invoke(cli, ["sample.py", "--focus", "loc", "--quiet"])
    assert table.exit_code == 0, table.output
    assert table.stdout.startswith("Showing: Lines of code")
    assert "Cyc" not in table.stdout
    assert total_over(table.stdout) == 0
    everything = runner.invoke(cli, ["sample.py", "--quiet"])
    assert "Showing:" not in everything.stdout
    assert everything.stdout.startswith("Category")
    assert total_over(everything.stdout) > 0
    snapshot = runner.invoke(cli, ["sample.py", "--json", "--focus", "loc", "--focus", "SOLID"])
    assert '"focus": [\n    "loc",\n    "solid"\n  ]' in snapshot.stdout


def test_config_focus_applies_without_the_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANTIPASTA_NO_CACHE", "1")
    (tmp_path / "sample.py").write_text("def work(a):\n    return a\n")
    (tmp_path / ".antipasta.yaml").write_text("focus: [complexity]\n")
    result = CliRunner().invoke(cli, ["sample.py", "--quiet"])
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("Showing: Complexity")
    assert "lines_of_code" not in result.stdout
