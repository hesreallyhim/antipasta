"""Real pipeline regressions for complete source and dependency inventories."""

from pathlib import Path

import pytest

from antipasta.cli.report.analysis import collect_files
from antipasta.core.model.config import AntipastaConfig
from antipasta.core.model.detector import SOURCE_EXTENSIONS
from antipasta.engine import MetricAggregator


@pytest.mark.parametrize("warm", [False, True])
def test_dependency_graph_keeps_constants_and_empty_modules(tmp_path: Path, warm: bool) -> None:
    sources = {
        "app.py": "import constants\nimport empty\n",
        "constants.py": "VALUE = 1\n",
        "empty.py": "",
    }
    files = []
    for name, content in sources.items():
        path = tmp_path / name
        path.write_text(content)
        files.append(path)
    engine = MetricAggregator(AntipastaConfig())
    if warm:
        engine.analyze(files, root=tmp_path)
    result = engine.analyze(files, root=tmp_path)
    assert result.import_graph is not None
    modules = result.import_graph["modules"]
    edges = result.import_graph["edges"]
    assert isinstance(modules, dict)
    assert isinstance(edges, list)
    assert set(modules) == {"app", "constants", "empty"}
    assert sorted(edges) == [["app", "constants"], ["app", "empty"]]
    constants = next(report for report in result.project_reports if report.subject == "constants")
    metrics = {metric.metric_type.value: metric.value for metric in constants.metrics}
    assert metrics["afferent_coupling"] == 1


@pytest.mark.parametrize(
    "sources",
    [
        {"pkg/__init__.py": "from . import child\n", "pkg/child.py": "VALUE = 1\n"},
        {
            "pkg/index.ts": 'export { value } from "./child";\n',
            "pkg/child.ts": "export const value = 1;\n",
        },
        {
            "pkg/nested/__init__.py": "from .. import child\n",
            "pkg/child.py": "VALUE = 1\n",
        },
    ],
)
def test_package_entrypoint_imports_resolve_from_package_directory(
    tmp_path: Path, sources: dict[str, str]
) -> None:
    files = []
    for name, content in sources.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        files.append(path)
    result = MetricAggregator(AntipastaConfig()).analyze(files, root=tmp_path)
    assert result.import_graph is not None
    parent = "pkg.nested" if "pkg/nested/__init__.py" in sources else "pkg"
    assert result.import_graph["edges"] == [[parent, "pkg.child"]]


def test_directory_discovery_uses_supported_source_extensions(tmp_path: Path) -> None:
    expected = set()
    for extension in SOURCE_EXTENSIONS:
        path = tmp_path / f"module{extension}"
        path.write_text("")
        expected.add(path)
    upper = tmp_path / "other.MTS"
    upper.write_text("")
    expected.add(upper)
    (tmp_path / "notebook.ipynb").write_text("{}")
    ignored = tmp_path / "ignored.cts"
    ignored.write_text("")
    config = AntipastaConfig(ignore_patterns=["ignored.cts"])
    assert set(collect_files((tmp_path,), config, tmp_path)) == expected


def test_directory_of_module_typescript_files_is_analyzed(tmp_path: Path) -> None:
    for extension in ("mts", "cts"):
        (tmp_path / f"module.{extension}").write_text("export const answer = 42;\n")
    config = AntipastaConfig()
    files = collect_files((tmp_path,), config, tmp_path)
    result = MetricAggregator(config).analyze(files, root=tmp_path)
    assert len(result.file_reports) == 2
    assert all(report.metrics and not report.error for report in result.file_reports)
