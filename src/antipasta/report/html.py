"""Assemble the single-file HTML report.

Everything the page needs (CSS, the vendored d3 bundle, the dashboard
script, and the snapshot data) is inlined so the file renders from any
``file://`` URL or CI artifact store without a network. See
docs/html-report.md.

The dashboard script is ``assets/js/*.js`` concatenated in ``_JS_FILES``
order and wrapped in one strict-mode closure, so the files share a single
script scope with no modules or build step. Each file holds one concern;
the order only matters for top-level constants, since function
declarations hoist across the whole closure.
"""

from __future__ import annotations

from importlib import resources
import json
from typing import Any

_DATA_MARKER = "/*__ANTIPASTA_DATA__*/"
_CSS_MARKER = "/*__ANTIPASTA_CSS__*/"
_D3_MARKER = "/*__D3_JS__*/"
_JS_MARKER = "/*__ANTIPASTA_JS__*/"
_JS_FILES = (
    "model.js",  # snapshot access, taxonomy, buckets, shared state, helpers
    "scoring.js",  # gates, pressure, health, severity, grades
    "treemap.js",  # treemap, color-by legend, file / directory tooltips
    "depgraph.js",  # dependency graph + main sequence
    "panels.js",  # hero, KPIs, fix list, category grid, rails, risk
    "tables.js",  # sortable tables, detail panel, baseline tables
    "main.js",  # focus mode, theme, boot
)


def _read_asset(*parts: str) -> str:
    node = resources.files("antipasta.report") / "assets"
    for part in parts:
        node = node / part
    return node.read_text(encoding="utf-8")


def _report_script() -> str:
    body = "\n".join(_read_asset("js", name) for name in _JS_FILES)
    return '(() => {\n"use strict";\n' + body + "\n})();"


def _encode_snapshot(snapshot: dict[str, Any]) -> str:
    """Serialize the snapshot for embedding in a ``<script>`` element.

    ``</`` inside the JSON could close the element early (``</script``);
    ``<\\/`` is the same string once JSON-decoded.
    """
    return json.dumps(snapshot, separators=(",", ":")).replace("</", "<\\/")


def render_report(snapshot: dict[str, Any]) -> str:
    """Render the snapshot into a self-contained HTML page."""
    return (
        _read_asset("template.html")
        .replace(_CSS_MARKER, _read_asset("report.css"))
        .replace(_D3_MARKER, _read_asset("vendor", "d3.v7.min.js"))
        .replace(_JS_MARKER, _report_script())
        .replace(_DATA_MARKER, _encode_snapshot(snapshot))
    )
