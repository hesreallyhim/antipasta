"""Opt-in dashboard rendering tests using Playwright’s isolated headless Chromium.

Run with ``make test-browser``. Ordinary tests never discover or launch a browser.
An explicitly requested browser run fails if its dependency or browser is missing.
"""

from __future__ import annotations

from html import unescape
import json
from pathlib import Path
import re
from typing import Any

import pytest

from antipasta.core.model.config import AntipastaConfig, ComparisonOperator
from antipasta.core.model.metrics import MetricResult, MetricType
from antipasta.core.model.violations import FileReport, Violation
from antipasta.core.store.snapshot import build_snapshot
from antipasta.core.store.treemap import build_treemap_nodes
from antipasta.report import render_report

pytestmark = pytest.mark.browser

#: Element ids whose rendered text must be non-empty for a populated snapshot.
_HEADLINE_IDS = [
    "meta-line",
    "overall-score",
    "hero-summary",
    "kpi-strip",
    "fix-list",
    "focus-bar",
    "cat-grid",
    "archlist",
    "simplify-total",
    "simplify-table",
    "foot",
]


def _metric(path: str, metric: MetricType, value: float, fn: str | None = None) -> MetricResult:
    return MetricResult(file_path=Path(path), metric_type=metric, value=value, function_name=fn)


def _report(path: str, language: str, cyclomatic: float) -> FileReport:
    metrics = [
        _metric(path, MetricType.LINES_OF_CODE, 120),
        _metric(path, MetricType.SOURCE_LINES_OF_CODE, 100),
        _metric(path, MetricType.CYCLOMATIC_COMPLEXITY, cyclomatic, "run"),
    ]
    violations = []
    if language == "python":
        metrics += [
            _metric(path, MetricType.MARKER_DENSITY, 2),
            _metric(path, MetricType.COMMENT_DENSITY, 20),
            _metric(path, MetricType.HALSTEAD_VOLUME, 500),
            _metric(path, MetricType.COGNITIVE_COMPLEXITY, 20, "run"),
        ]
    if cyclomatic > 10:
        violations.append(
            Violation(
                file_path=Path(path),
                metric_type=MetricType.CYCLOMATIC_COMPLEXITY,
                value=cyclomatic,
                threshold=10,
                comparison=ComparisonOperator.LE,
                message=f"{path} (run): Cyclomatic Complexity is {cyclomatic} (threshold: <= 10)",
                function_name="run",
            )
        )
    return FileReport(
        file_path=Path(path), language=language, metrics=metrics, violations=violations
    )


def _snapshot() -> dict[str, Any]:
    reports = [
        _report("pkg/clean.py", "python", 3),
        _report("pkg/busy.py", "python", 14),
        _report("web/app.js", "javascript", 12),
    ]
    return build_snapshot(reports, AntipastaConfig.generate_default(), root=Path.cwd())


def _render_in_browser(html: str, tmp_path: Path) -> tuple[str, str]:
    page = tmp_path / "report.html"
    page.write_text(html, encoding="utf-8")
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            tab = browser.new_page(viewport={"width": 1400, "height": 1000})
            tab.on("pageerror", lambda error: errors.append(f"CONSOLE ERROR {error}"))
            tab.on(
                "console",
                lambda message: (
                    errors.append(f"CONSOLE ERROR {message.text}")
                    if message.type == "error"
                    else None
                ),
            )
            tab.goto(page.resolve().as_uri(), wait_until="load")
            return tab.content(), "\n".join(errors)
        finally:
            browser.close()


def _console_errors(stderr: str) -> list[str]:
    # Chromium logs page console output as CONSOLE(<line>) "..." with a
    # severity prefix; keychain/GPU chatter from the browser itself is not
    # page output and carries no CONSOLE marker.
    return [line for line in stderr.splitlines() if "CONSOLE" in line and "ERROR" in line]


def _text_of(dom: str, element_id: str) -> str:
    start = dom.find(f'id="{element_id}"')
    assert start >= 0, f"missing #{element_id}"
    fragment = dom[start:].split(">", 1)[1][:20000]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment)).strip()


def test_dashboard_boots_without_console_errors(tmp_path: Path) -> None:
    dom, stderr = _render_in_browser(render_report(_snapshot()), tmp_path)
    assert _console_errors(stderr) == []
    for element_id in _HEADLINE_IDS:
        assert _text_of(dom, element_id), f"#{element_id} rendered empty"
    assert "2 over threshold" in _text_of(dom, "hero-summary")


def test_legacy_snapshot_without_gates_block_still_renders(tmp_path: Path) -> None:
    snapshot = _snapshot()
    del snapshot["gates"]
    dom, stderr = _render_in_browser(render_report(json.loads(json.dumps(snapshot))), tmp_path)
    assert _console_errors(stderr) == []
    assert _text_of(dom, "overall-score")
    legend = _text_of(dom, "legend")
    assert "over threshold" in legend or "over gate" in legend


def _dashboard_state(snapshot: dict[str, Any], tmp_path: Path) -> dict[str, Any]:
    """Read rendered UI state, rather than matching text inside script sources."""
    probe = """<script>
const read = (id) => document.getElementById(id).textContent;
const result = {
  score: read("overall-score"), hero: read("hero-summary"),
  kpis: read("kpi-strip"), categories: read("cat-grid"),
  options: [...document.querySelectorAll("#metric-select option")].map((o) => o.value),
  tiles: [...document.querySelectorAll("#treemap .tile")].map((t) => t.getAttribute("fill"))
};
const output = document.createElement("pre");
output.id = "dashboard-state";
output.textContent = JSON.stringify(result);
document.body.append(output);
</script>"""
    page = render_report(snapshot).replace("</body>", probe + "</body>")
    dom, stderr = _render_in_browser(page, tmp_path)
    assert _console_errors(stderr) == []
    match = re.search(r'<pre id="dashboard-state">(.*?)</pre>', dom, re.DOTALL)
    assert match is not None
    result: dict[str, Any] = json.loads(unescape(match.group(1)))
    return result


def test_retired_mi_cannot_change_dashboard_scores_or_loc_complexity_views(tmp_path: Path) -> None:
    snapshot = _snapshot()
    current = _dashboard_state(snapshot, tmp_path)
    assert "lines_of_code" in current["options"]
    assert "cyclomatic_complexity" in current["options"]
    assert len(current["tiles"]) == 3
    assert "total SLOC" in current["categories"]
    assert "markers per 1,000 lines" in current["categories"]

    for entry in snapshot["files"]:
        entry["metrics"]["maintainability_index"] = 0
        entry["violations"].append({
            "type": "maintainability_index",
            "value": 0,
            "threshold": 50,
            "comparison": ">=",
            "message": "Retired maintainability index warning",
        })
    snapshot["language_coverage"]["python"].append("maintainability_index")
    snapshot["gates"]["languages"]["python"]["maintainability_index"] = {
        "threshold": 50,
        "comparison": ">=",
    }
    snapshot["treemap"] = build_treemap_nodes(snapshot["files"])
    legacy = _dashboard_state(snapshot, tmp_path)
    assert legacy == current
    assert "maintainability_index" not in legacy["options"]
