"""Exercise the shipped hook's behavior in an unrelated consumer repository."""

from __future__ import annotations

import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from typing import Any

import pytest
import yaml

MANIFEST = Path(__file__).resolve().parents[2] / ".pre-commit-hooks.yaml"


def _run(root: Path, *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=90)


@pytest.fixture
def consumer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use the test environment's installation without downloading a second one."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = tmp_path / "consumer"
    root.mkdir()
    monkeypatch.setenv("PRE_COMMIT_HOME", str(tmp_path / "pre-commit-cache"))
    hook = yaml.safe_load(MANIFEST.read_text())[0]
    entry = shlex.split(hook["entry"])
    assert entry.pop(0) == "antipasta"
    hook["entry"] = shlex.join([
        sys.executable,
        "-c",
        "from antipasta.cli.main import main; main()",
        *entry,
    ])
    hook["language"] = "system"
    hook["args"] = ["--focus", "loc", "--focus", "complexity"]
    config = {"fail_fast": True, "repos": [{"repo": "local", "hooks": [hook]}]}
    (root / ".pre-commit-config.yaml").write_text(yaml.safe_dump(config))
    (root / ".gitignore").write_text("antipasta-report.html\n")
    (root / "README.md").write_text("Consumer project\n")
    (root / "first.py").write_text("def first():\n    return 1\n")
    (root / "second.py").write_text("def second():\n    return 2\n")
    for command in (("git", "init", "--quiet"), ("git", "add", ".")):
        result = _run(root, *command)
        assert result.returncode == 0, result.stderr
    return root


def _refresh(root: Path) -> subprocess.CompletedProcess[str]:
    return _run(
        root,
        sys.executable,
        "-m",
        "pre_commit",
        "run",
        "antipasta-dashboard",
        "--hook-stage",
        "manual",
        "--files",
        "README.md",
    )


def _snapshot(root: Path) -> dict[str, Any]:
    html = (root / "antipasta-report.html").read_text()
    payload = html.split("window.ANTIPASTA_DATA = ", 1)[1]
    snapshot: dict[str, Any] = json.JSONDecoder().raw_decode(payload)[0]
    return snapshot


def test_hook_refreshes_whole_consumer_project_for_non_source_changes(consumer: Path) -> None:
    result = _refresh(consumer)
    assert result.returncode == 0, result.stdout + result.stderr
    snapshot = _snapshot(consumer)
    assert {file["path"] for file in snapshot["files"]} == {"first.py", "second.py"}
    assert snapshot["focus"] == ["loc", "complexity"]

    (consumer / "second.py").write_text(
        "def second(value):\n    if value:\n        return 2\n    return 0\n"
    )
    result = _refresh(consumer)
    assert result.returncode == 0, result.stdout + result.stderr
    updated = _snapshot(consumer)
    old = next(file for file in snapshot["files"] if file["path"] == "second.py")
    new = next(file for file in updated["files"] if file["path"] == "second.py")
    assert new["metrics"]["lines_of_code"] > old["metrics"]["lines_of_code"]


@pytest.mark.parametrize(
    ("filename", "content"),
    [(".antipasta.yaml", b"defaults: [\n"), ("second.py", b"\xff\xfe\x00")],
)
def test_hook_preserves_previous_dashboard_on_failure(
    consumer: Path, filename: str, content: bytes
) -> None:
    result = _refresh(consumer)
    assert result.returncode == 0, result.stdout + result.stderr
    report = consumer / "antipasta-report.html"
    previous = report.read_bytes()
    (consumer / filename).write_bytes(content)
    result = _refresh(consumer)
    assert result.returncode != 0, result.stdout + result.stderr
    assert report.read_bytes() == previous


def test_failed_check_prevents_report_hook_with_fail_fast(consumer: Path) -> None:
    config_path = consumer / ".pre-commit-config.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["repos"][0]["hooks"].insert(
        0,
        {
            "id": "failing-check",
            "name": "Failing check",
            "entry": shlex.join([sys.executable, "-c", "raise SystemExit(1)"]),
            "language": "system",
            "pass_filenames": False,
            "always_run": True,
        },
    )
    config_path.write_text(yaml.safe_dump(config))
    report = consumer / "antipasta-report.html"
    report.write_text("previous dashboard")
    result = _run(
        consumer,
        sys.executable,
        "-m",
        "pre_commit",
        "run",
        "--hook-stage",
        "manual",
        "--all-files",
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert "Refresh Antipasta dashboard" not in result.stdout
    assert report.read_text() == "previous dashboard"
