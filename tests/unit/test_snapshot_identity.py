"""Scope and source identity remain consistent across producers and snapshots."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from antipasta.core.model.config import AntipastaConfig, LanguageConfig, MetricConfig
from antipasta.core.model.metrics import MetricType
from antipasta.core.store.snapshot import build_snapshot
from antipasta.core.store.snapshot_diff import diff
from antipasta.engine import MetricAggregator


def _snapshot(path: Path, source: str) -> dict[str, Any]:
    path.write_text(source)
    config = AntipastaConfig(
        ignore_patterns=[],
        use_gitignore=False,
        languages=[
            LanguageConfig(
                name="python",
                metrics=[
                    MetricConfig(type=MetricType.CYCLOMATIC_COMPLEXITY, threshold=1),
                ],
            )
        ],
    )
    result = MetricAggregator(config).analyze([path], root=path.parent)
    assert len(result.file_reports) == 1
    assert result.file_reports[0].error is None
    return build_snapshot(result.file_reports, config, root=path.parent)


PYTHON_SOURCE = """def run(x):
    return x + 1

class A:
    def run(self, x, y):
        if x:
            return x + y
        return y * 2

class B:
    def run(self):
        return 0
"""


def test_global_and_methods_keep_their_own_metrics_and_violations(tmp_path: Path) -> None:
    snapshot = _snapshot(tmp_path / "module.py", PYTHON_SOURCE)
    entry = snapshot["files"][0]
    functions = {row["name"]: row for row in entry["functions"]}
    assert set(functions) == {"run", "A::run", "B::run"}
    assert [functions[name]["line"] for name in functions] == [1, 5, 11]
    assert functions["run"]["metrics"]["function_arity"] == 1
    assert functions["A::run"]["metrics"]["function_arity"] == 2
    assert functions["B::run"]["metrics"]["function_arity"] == 0
    assert functions["run"]["metrics"]["halstead_volume"] > 0
    assert (
        functions["A::run"]["metrics"]["halstead_volume"]
        > functions["run"]["metrics"]["halstead_volume"]
    )
    assert functions["B::run"]["metrics"]["halstead_volume"] == 0
    assert entry["violations"][0]["function"] == "A::run"
    assert entry["violations"][0]["scope"] == "function"
    assert {row["name"] for row in entry["classes"]} == {"A", "B"}
    assert entry["classes"][0]["metrics"]["weighted_methods_per_class"] == 2


def test_class_and_function_with_same_name_remain_separate(tmp_path: Path) -> None:
    snapshot = _snapshot(
        tmp_path / "module.py", "def A():\n    pass\nclass A:\n    def run(self):\n        pass\n"
    )
    entry = snapshot["files"][0]
    assert {row["name"] for row in entry["functions"]} == {"A", "A::run"}
    assert {row["name"] for row in entry["classes"]} == {"A"}
    assert "weighted_methods_per_class" not in entry["functions"][0]["metrics"]


def test_method_history_survives_line_shifts_without_stealing_global_metrics(
    tmp_path: Path,
) -> None:
    path = tmp_path / "module.py"
    old = _snapshot(path, PYTHON_SOURCE)
    new = _snapshot(path, "\n\n" + PYTHON_SOURCE.replace("if x:", "if x and y:"))
    change = diff(old, new)
    assert [(row.name, row.line, row.score_delta) for row in change.function_deltas] == [
        ("A::run", 7, 1)
    ]
    assert not change.violation_changes.added
    assert not change.violation_changes.removed


def test_same_named_callbacks_are_distinct_and_merge_across_js_runners(tmp_path: Path) -> None:
    snapshot = _snapshot(
        tmp_path / "sample.js",
        "it('same', () => { if (ready) work(); });\nit('same', () => { if (other) done(); });\n",
    )
    functions = snapshot["files"][0]["functions"]
    assert [(row["name"], row["line"]) for row in functions] == [("same", 1), ("same", 2)]
    assert all(
        "cyclomatic_complexity" in row["metrics"] and "function_statements" in row["metrics"]
        for row in functions
    )


def test_duplicate_callback_history_does_not_overwrite_earlier_declaration(tmp_path: Path) -> None:
    path = tmp_path / "sample.js"
    source = (
        "it('same', () => { if (ready) work(); });\nit('same', () => { if (other) done(); });\n"
    )
    old = _snapshot(path, source)
    new = _snapshot(path, source.replace("if (ready)", "if (ready && enabled)"))
    changes = diff(old, new)
    assert [(row.name, row.line, row.score_delta) for row in changes.function_deltas] == [
        ("same", 1, 1)
    ]


def test_same_bare_name_violation_does_not_flag_another_method(tmp_path: Path) -> None:
    path = tmp_path / "module.py"
    source = PYTHON_SOURCE.replace(
        "if x:\n            return x + y\n        return y * 2", "return x + y"
    )
    old = _snapshot(path, source)
    new = _snapshot(path, PYTHON_SOURCE)
    changes = diff(old, new)
    assert [(row.name, row.new_violation) for row in changes.function_deltas] == [("A::run", True)]
    assert [row.function for row in changes.violation_changes.added if row.function] == ["A::run"]


DECORATED_SOURCE = """@wrap
@other(flag=True)
def run(x):
    return 1 if x else 0

class A:
    @classmethod
    @decorate(
        option=True,
    )
    async def run(cls, x):
        if x:
            return 1
        return 0

class B:
    @staticmethod
    def run(x):
        return x + 1
"""


def test_decorated_functions_merge_all_producers_at_the_declaration(tmp_path: Path) -> None:
    snapshot = _snapshot(tmp_path / "decorated.py", DECORATED_SOURCE)
    functions = snapshot["files"][0]["functions"]
    assert [(row["name"], row["line"]) for row in functions] == [
        ("run", 3),
        ("A::run", 11),
        ("B::run", 18),
    ]
    for function in functions:
        assert {
            "cyclomatic_complexity",
            "cognitive_complexity",
            "function_arity",
            "halstead_volume",
        } <= function["metrics"].keys()


def test_adding_decorators_does_not_split_function_history(tmp_path: Path) -> None:
    path = tmp_path / "decorated.py"
    old = _snapshot(path, DECORATED_SOURCE)
    source = "\n\n@extra\n" + DECORATED_SOURCE.replace(
        "    @classmethod\n", "    @classmethod\n    @extra\n"
    ).replace("if x:", "if x and enabled:")
    new = _snapshot(path, source)
    changes = diff(old, new)
    assert [(row.name, row.line, row.score_delta) for row in changes.function_deltas] == [
        ("A::run", 15, 1)
    ]
    assert all(not row.functions_added and not row.functions_removed for row in changes.file_deltas)
