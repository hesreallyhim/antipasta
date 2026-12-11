"""The report: what ``antipasta [PATH]...`` runs.

Renders one analysis as a terminal table, a JSON snapshot, or an offline HTML
dashboard. Output discipline is described in docs/report-formats.md. The exit
status is 0 unless analysis or output fails; thresholds only color the report.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import webbrowser

import click

from antipasta.cli.report.analysis import (
    analysis_root,
    collect_files,
    enable_experimental_features,
    execute_analysis,
)
from antipasta.cli.report.diff_summary import format_diff_summary
from antipasta.cli.report.grouping import format_grouped_table
from antipasta.cli.report.history import snapshot_cache_for
from antipasta.cli.report.output import write_report_file
from antipasta.cli.report.table import format_snapshot_table, format_top_functions
from antipasta.core.model.config import EXPERIMENTAL_FEATURES, AntipastaConfig
from antipasta.core.model.config_layers import resolve_config
from antipasta.core.model.taxonomy import CATEGORY_IDS
from antipasta.core.store.snapshot import build_snapshot
from antipasta.core.store.snapshot_diff import SnapshotDiff, diff
from antipasta.report.baseline import build_baseline_payload

DEFAULT_HTML_OUTPUT = Path("antipasta-report.html")
FORMATS = ("table", "html", "json")


@click.command(hidden=True)
@click.argument(
    "paths", nargs=-1, metavar="[PATH]...", type=click.Path(exists=True, path_type=Path)
)
@click.option("--html", "html", is_flag=True, help="Write the HTML dashboard (--format html)")
@click.option("--json", "json_", is_flag=True, help="Print the JSON snapshot (--format json)")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(FORMATS, case_sensitive=False),
    default=None,
    help="Output format: terminal table (default), HTML dashboard or JSON snapshot",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(dir_okay=False, path_type=Path),
    help=f"Write to this file (default: stdout; for HTML, ./{DEFAULT_HTML_OUTPUT})",
)
@click.option("--open", "open_browser", is_flag=True, help="Open the HTML report after writing it")
@click.option(
    "--baseline",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Compare with a saved JSON snapshot; HTML opens in 'vs baseline' mode",
)
@click.option(
    "--save-baseline",
    is_flag=True,
    help="Also save this run's snapshot next to the output as <name>.baseline.json",
)
@click.option(
    "--by",
    type=click.Choice(["directory", "module"]),
    help="Group the terminal table by directory or Python module",
)
@click.option("--top", type=int, default=0, help="Also list the N most complex functions")
@click.option(
    "--focus",
    multiple=True,
    type=click.Choice(sorted(CATEGORY_IDS), case_sensitive=False),
    help="Report on these metric categories only (repeatable; overrides the config's focus)",
)
@click.option(
    "--exclude",
    "-e",
    multiple=True,
    help="Skip files matching this pattern, in addition to the configured ignore patterns",
)
@click.option("--config", "-c", type=click.Path(path_type=Path), help="Configuration file to use")
@click.option("--quiet", "-q", is_flag=True, help="Suppress progress and supplementary output")
@click.option(
    "--experimental",
    multiple=True,
    type=click.Choice(sorted(EXPERIMENTAL_FEATURES), case_sensitive=False),
    help="Enable an experimental metric family for this run (repeatable)",
)
def report(
    paths: tuple[Path, ...],
    html: bool,
    json_: bool,
    output_format: str | None,
    output: Path | None,
    open_browser: bool,
    baseline: Path | None,
    save_baseline: bool,
    by: str | None,
    top: int,
    focus: tuple[str, ...],
    exclude: tuple[str, ...],
    config: Path | None,
    quiet: bool,
    experimental: tuple[str, ...],
) -> None:
    """Report code metrics for PATH (files and directories; default: the current directory).

    The terminal table is the default. --html writes a self-contained dashboard
    with no network references; --json prints the snapshot the dashboard is
    built from. stdout carries only the report data; diagnostics go to stderr.

    With --baseline, the report is compared with a saved JSON snapshot (see
    --save-baseline). Without it, the report still compares with the previous
    cached run for the same selection.
    """
    output_format = _resolve_format(html, json_, output_format)
    _validate_grouping(by, output_format)
    output = _resolve_output(output, output_format)
    root = analysis_root(paths)
    final_config = _prepare_config(config, root, exclude)
    enable_experimental_features(final_config, experimental)
    if focus:
        final_config.focus = [item.lower() for item in focus]
    target_files = collect_files(paths, final_config, root)
    if not quiet:
        click.echo(f"Analyzing {len(target_files)} files...", err=True)
    results = execute_analysis(target_files, final_config, root=root)
    if output is not None:
        # Failed analysis may still be printed to stdout for diagnostics, but
        # must never replace a project's last successful dashboard or snapshot.
        _fail_on_analysis_errors(results)

    snapshot = build_snapshot(
        results["reports"],
        final_config,
        root=root,
        summary=results["summary"],
        project_reports=results.get("project_reports"),
        import_graph=results.get("import_graph"),
    )
    cache = snapshot_cache_for(root, paths, final_config)
    previous = _load_baseline_snapshot(baseline) if baseline is not None else cache.load()
    render_snapshot, baseline_diff = _apply_baseline(
        snapshot, baseline, previous, output_format, by
    )
    change_label = f"Δ vs {baseline.name}" if baseline is not None else "Δ vs previous run"
    payload = _report_payload(
        render_snapshot, results, output_format, by, root, previous, change_label
    )
    _emit(payload, output, output_format, open_browser)
    if not any(report.error for report in results["reports"]):
        cache.save(snapshot)

    if save_baseline:
        # The pristine snapshot, never the one carrying an embedded diff.
        _save_baseline_snapshot(snapshot, output)

    _emit_supplementary(snapshot, baseline, baseline_diff, output, quiet, top)
    _fail_on_analysis_errors(results)


def _resolve_format(html: bool, json_: bool, output_format: str | None) -> str:
    """``--html`` and ``--json`` are spellings of ``--format``; they must agree."""
    requested = {name for name, flag in (("html", html), ("json", json_)) if flag}
    if output_format is not None:
        requested.add(output_format.lower())
    if len(requested) > 1:
        raise click.UsageError("Choose one of --html, --json or --format")
    return requested.pop() if requested else "table"


def _resolve_output(output: Path | None, output_format: str) -> Path | None:
    """HTML always goes to a file; the table and the snapshot default to stdout."""
    if output is None and output_format == "html":
        return DEFAULT_HTML_OUTPUT
    return output


def _emit_supplementary(
    snapshot: dict[str, Any],
    baseline: Path | None,
    baseline_diff: SnapshotDiff | None,
    output: Path | None,
    quiet: bool,
    top: int,
) -> None:
    """Print supplementary tables without mixing them into stdout report data."""
    # The delta summary and --top table share stdout only when report data
    # itself went to a file.
    if not quiet and baseline is not None and baseline_diff is not None:
        summary = format_diff_summary(baseline_diff, baseline_label=str(baseline))
        click.echo(summary, err=output is None)

    if not quiet and top > 0:
        table = format_top_functions(snapshot, top)
        click.echo(table, err=output is None)


def _validate_grouping(by: str | None, output_format: str) -> None:
    """Keep aggregation output distinct from the stable snapshot formats."""
    if by and output_format != "table":
        raise click.UsageError("--by only applies to the terminal table")


def _prepare_config(config: Path | None, root: Path, exclude: tuple[str, ...]) -> AntipastaConfig:
    """Resolve layers and add the command-line exclusions; diagnostics go to stderr."""
    try:
        resolved = resolve_config(root=root, config_path=config)
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    for warning in resolved.warnings:
        click.echo(f"Warning: {warning}", err=True)
    return resolved.config.with_ignore_patterns(exclude)


def _report_payload(
    snapshot: dict[str, Any],
    results: dict[str, Any],
    output_format: str,
    by: str | None,
    root: Path,
    previous: dict[str, Any] | None,
    change_label: str,
) -> str:
    """Reuse collected reports for table aggregation, without another analysis."""
    if output_format != "table":
        return _render_payload(snapshot, output_format)
    if by is None:
        return format_snapshot_table(
            snapshot, previous=previous, change_label=change_label, color=True
        )
    return _grouped_table(results, by, root)


def _grouped_table(results: dict[str, Any], by: str, root: Path) -> str:
    """Preserve the existing directory/module statistics display."""
    table = format_grouped_table(results["reports"], by, root)
    count = results["summary"]["total_violations"]
    return table.rstrip() + f"\n\nOver threshold: {count}"


def _fail_on_analysis_errors(results: dict[str, Any]) -> None:
    """An unreadable file or a parser crash is the only failure a report has."""
    errors = [report.error for report in results["reports"] if report.error]
    if errors:
        raise click.ClickException("Analysis failed: " + "; ".join(errors))


def _load_baseline_snapshot(path: Path) -> dict[str, Any]:
    """Read and parse a baseline snapshot, failing with a CLI error rather than a traceback."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise click.ClickException(f"Cannot read baseline snapshot {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise click.ClickException(f"Baseline snapshot {path} is not a JSON object")
    return data


def _apply_baseline(
    snapshot: dict[str, Any],
    baseline: Path | None,
    old: dict[str, Any] | None,
    output_format: str,
    by: str | None = None,
) -> tuple[dict[str, Any], SnapshotDiff | None]:
    """Diff the snapshot against the baseline file or the cached previous run.

    Returns the snapshot to render (for HTML, a copy carrying the embedded
    ``baseline`` payload for "vs baseline" mode) and the diff result.  An
    explicit ``--baseline`` drives every format; the cached previous run only
    feeds the HTML report, where it is marked implicit so the dashboard opens
    in its current-state view.  Schema drift warnings go to stderr.
    """
    if old is None:
        return snapshot, None
    is_html = output_format == "html"
    if baseline is None and not is_html:
        return snapshot, None
    if output_format == "table" and by is None:
        return snapshot, None
    baseline_diff = diff(old, snapshot)
    for warning in baseline_diff.warnings:
        click.echo(f"Warning: {warning}", err=True)
    if is_html:
        if baseline is not None:
            payload = build_baseline_payload(baseline_diff, old, label=baseline.name)
        else:
            payload = build_baseline_payload(
                baseline_diff, old, label="previous run", implicit=True
            )
        snapshot = {**snapshot, "baseline": payload}
    return snapshot, baseline_diff


def _save_baseline_snapshot(snapshot: dict[str, Any], output: Path | None) -> None:
    """Write the JSON snapshot next to the output for a later --baseline run."""
    path = (output or DEFAULT_HTML_OUTPUT).with_suffix(".baseline.json")
    write_report_file(path, json.dumps(snapshot, indent=2))
    click.echo(f"Baseline snapshot written to {path}", err=True)


def _render_payload(snapshot: dict[str, object], output_format: str) -> str:
    """Render the snapshot in the requested format."""
    if output_format == "json":
        return json.dumps(snapshot, indent=2)

    from antipasta.report import render_report

    return render_report(snapshot)


def _emit(payload: str, output: Path | None, output_format: str, open_browser: bool) -> None:
    """Write the payload to the output file or stdout; optionally open it."""
    if output is None:
        click.echo(payload)
        return
    write_report_file(output, payload)
    click.echo(f"Report written to {output}", err=True)
    if open_browser and output_format == "html":
        webbrowser.open(output.resolve().as_uri())
