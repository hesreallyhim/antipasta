"""The Makefile's self-report target reports; it never gates on thresholds."""

from __future__ import annotations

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
