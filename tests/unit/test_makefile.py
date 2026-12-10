"""The Makefile's self-report target reports; it never gates on thresholds."""

from __future__ import annotations

import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import pytest

MAKEFILE = Path(__file__).resolve().parents[2] / "Makefile"


def _make(target: str, fake_cli: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    make = shutil.which("make")
    if make is None:
        pytest.skip("make is not installed")
    return subprocess.run(
        [
            make,
            "-f",
            str(MAKEFILE),
            "-o",
            "install",
            target,
            f"ANTIPASTA={shlex.join([sys.executable, str(fake_cli)])}",
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("target", ["self-check", "metrics", "report"])
def test_self_report_targets_run_the_report_without_gating_flags(
    tmp_path: Path, target: str
) -> None:
    fake_cli = tmp_path / "antipasta.py"
    fake_cli.write_text(
        "import sys\n"
        "assert sys.argv[1:] == ['src/antipasta'], sys.argv[1:]\n"
        "print('cyclomatic_complexity [function] | over=1 | example.py:1 too_complex')\n"
        "print('Over threshold: 1')\n"
    )
    result = _make(target, fake_cli, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "example.py:1 too_complex" in result.stdout
    assert "Over threshold: 1" in result.stdout


def test_analysis_failure_still_fails_the_target(tmp_path: Path) -> None:
    fake_cli = tmp_path / "antipasta.py"
    fake_cli.write_text(
        "import sys\nprint('Error: Analysis failed', file=sys.stderr)\nsys.exit(1)\n"
    )
    result = _make("self-check", fake_cli, tmp_path)
    assert result.returncode != 0
    assert "Analysis failed" in result.stderr


def _workflow_tools(tmp_path: Path) -> dict[str, str]:
    """Fake the external tools while exercising the real Make recipes."""
    script = tmp_path / "tools.py"
    script.write_text(
        "import json, pathlib, sys\n"
        "step = sys.argv[1]\n"
        "with pathlib.Path('steps.jsonl').open('a') as log:\n"
        "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if step == 'pytest':\n"
        "    pathlib.Path('.coverage/.coverage').write_text('coverage data')\n"
        "if step == 'antipasta':\n"
        "    output = sys.argv[sys.argv.index('-o') + 1]\n"
        "    pathlib.Path(output).write_text('fresh dashboard')\n"
        "if pathlib.Path('fail-step').exists():\n"
        "    if pathlib.Path('fail-step').read_text() == step:\n"
        "        sys.exit(7)\n"
    )
    return {
        variable: shlex.join([sys.executable, str(script), name])
        for variable, name in (
            ("RUFF", "ruff"),
            ("MYPY", "mypy"),
            ("PYTEST", "pytest"),
            ("ANTIPASTA", "antipasta"),
        )
    }


def _workflow_make(
    tmp_path: Path, target: str, overrides: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    make = shutil.which("make")
    if make is None:
        pytest.skip("make is not installed")
    variables = _workflow_tools(tmp_path) | (overrides or {})
    return subprocess.run(
        [
            make,
            "-j4",
            "-f",
            str(MAKEFILE),
            "-o",
            "install-dev",
            "-o",
            "install",
            target,
            *(f"{key}={value}" for key, value in variables.items()),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )


def _steps(tmp_path: Path) -> list[list[str]]:
    return [json.loads(line) for line in (tmp_path / "steps.jsonl").read_text().splitlines()]


def test_dashboard_runs_checks_in_order_even_with_parallel_make(tmp_path: Path) -> None:
    result = _workflow_make(tmp_path, "check-dashboard")
    assert result.returncode == 0, result.stdout + result.stderr
    steps = _steps(tmp_path)
    assert [step[0] for step in steps] == ["ruff", "ruff", "mypy", "pytest", "antipasta"]
    assert steps[0][1:3] == ["format", "--check"]
    assert steps[1][1:3] == ["check", "--no-fix"]
    assert "--cov-branch" in steps[3]
    assert (tmp_path / ".coverage").read_text() == "coverage data"
    assert (tmp_path / "antipasta-report.html").read_text() == "fresh dashboard"


@pytest.mark.parametrize("failed_step", ["ruff", "mypy", "pytest"])
def test_failed_check_preserves_previous_dashboard(tmp_path: Path, failed_step: str) -> None:
    (tmp_path / "fail-step").write_text(failed_step)
    report = tmp_path / "antipasta-report.html"
    report.write_text("previous dashboard")
    result = _workflow_make(tmp_path, "check-dashboard")
    assert result.returncode != 0
    assert _steps(tmp_path)[-1][0] == failed_step
    assert report.read_text() == "previous dashboard"


def test_test_cov_propagates_failure_after_cleanup(tmp_path: Path) -> None:
    (tmp_path / "fail-step").write_text("pytest")
    result = _workflow_make(tmp_path, "test-cov")
    assert result.returncode != 0
    assert "Error 7" in result.stderr
    assert (tmp_path / ".coverage").read_text() == "coverage data"
    assert not (tmp_path / ".coverage.tmp").exists()


@pytest.mark.parametrize("target", ["check-dashboard", "report-html"])
def test_dashboard_report_paths_and_focus_can_be_overridden(tmp_path: Path, target: str) -> None:
    result = _workflow_make(
        tmp_path,
        target,
        {
            "REPORT_PATH": "my source",
            "REPORT_OUTPUT": "my dashboard.html",
            "REPORT_ARGS": "--focus loc --focus complexity",
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    arguments = _steps(tmp_path)[-1]
    expected_output = "my dashboard.html"
    if target == "check-dashboard":
        assert arguments[4].startswith("my dashboard.html.tmp.")
        expected_output = arguments[4]
    assert arguments == [
        "antipasta",
        "my source",
        "--html",
        "-o",
        expected_output,
        "--focus",
        "loc",
        "--focus",
        "complexity",
    ]
    assert (tmp_path / "my dashboard.html").read_text() == "fresh dashboard"


def test_dashboard_analysis_failure_fails_workflow(tmp_path: Path) -> None:
    (tmp_path / "fail-step").write_text("antipasta")
    report = tmp_path / "antipasta-report.html"
    report.write_text("previous dashboard")
    result = _workflow_make(tmp_path, "check-dashboard")
    assert result.returncode != 0
    assert _steps(tmp_path)[-1][0] == "antipasta"
    assert report.read_text() == "previous dashboard"
    assert not list(tmp_path.glob("antipasta-report.html.tmp.*"))
