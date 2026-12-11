"""Release identities must agree before publishing any distribution."""

from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
from unittest.mock import Mock
import zipfile

from packaging.version import Version
import pytest

from scripts import release_validation as release

ROOT = Path(__file__).resolve().parents[2]


def _wheel(path: Path, version: str, name: str = "antipasta") -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"{name}-{version}.dist-info/METADATA", f"Name: {name}\nVersion: {version}\n"
        )


def _sdist(path: Path, version: str) -> None:
    data = f"Name: antipasta\nVersion: {version}\n".encode()
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo(f"antipasta-{version}/PKG-INFO")
        member.size = len(data)
        archive.addfile(member, io.BytesIO(data))


def _git(project: Path, *arguments: str) -> str:
    return subprocess.check_output(
        ["git", *arguments],
        cwd=project,
        text=True,
        env={
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_EDITOR": "true",
            "GIT_TERMINAL_PROMPT": "0",
        },
        timeout=15,
    ).strip()


def _commit(project: Path) -> str:
    _git(project, "add", ".")
    _git(
        project,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "core.hooksPath=/dev/null",
        "commit",
        "--no-gpg-sign",
        "-qm",
        "fixture",
    )
    return _git(project, "rev-parse", "HEAD")


@pytest.fixture
def candidate(tmp_path: Path) -> tuple[Path, Path, str]:
    (tmp_path / "src/antipasta").mkdir(parents=True)
    (tmp_path / "src/antipasta/__version__.py").write_text('__version__ = "2.0.0rc1"\n')
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "antipasta"\nversion = "2.0.0rc1"\n'
    )
    (tmp_path / ".gitignore").write_text("dist/\n")
    dist = tmp_path / "dist"
    dist.mkdir()
    _wheel(dist / "antipasta-2.0.0rc1-py3-none-any.whl", "2.0.0rc1")
    _sdist(dist / "antipasta-2.0.0rc1.tar.gz", "2.0.0rc1")
    _git(tmp_path, "init", "--quiet")
    commit = _commit(tmp_path)
    _git(tmp_path, "tag", "v2.0.0rc1")
    return tmp_path, dist, commit


@pytest.mark.parametrize("version", ["2.0.0rc1", "2.0.0b2", "2.0.0.dev3", "2.0.0.post1", "2.0.0"])
def test_runtime_version_info_accepts_pep440_prereleases(version: str) -> None:
    source = (ROOT / "src/antipasta/__version__.py").read_text()
    assignment = next(line for line in source.splitlines() if line.startswith("__version__ ="))
    source = source.replace(assignment, f"__version__ = {version!r}")
    namespace: dict[str, object] = {}
    exec(compile(source, "__version__.py", "exec"), namespace)
    assert namespace["__version__"] == version
    assert namespace["__version_info__"] == (2, 0, 0)


def test_release_accepts_matching_prerelease_tag(candidate: tuple[Path, Path, str]) -> None:
    project, dist, commit = candidate
    assert release.validate_release(project, dist, commit, "v2.0.0rc1", "pypi") == Version(
        "2.0.0rc1"
    )


def test_testpypi_accepts_untagged_branch(candidate: tuple[Path, Path, str]) -> None:
    project, dist, commit = candidate
    assert release.validate_release(project, dist, commit, "", "testpypi") == Version("2.0.0rc1")


@pytest.mark.parametrize("tag", ["", "v2.0.0"])
def test_production_requires_matching_version_tag(
    candidate: tuple[Path, Path, str], tag: str
) -> None:
    with pytest.raises(ValueError, match="tag"):
        release.validate_release(*candidate, tag, "pypi")


def test_release_rejects_wrong_checked_out_commit(candidate: tuple[Path, Path, str]) -> None:
    project, dist, _ = candidate
    with pytest.raises(ValueError, match="tested commit"):
        release.validate_release(project, dist, "0" * 40, "v2.0.0rc1", "pypi")


def test_release_rejects_tag_pointing_to_other_commit(candidate: tuple[Path, Path, str]) -> None:
    project, dist, _ = candidate
    (project / "extra.txt").write_text("changed\n")
    commit = _commit(project)
    with pytest.raises(ValueError, match="tag does not point"):
        release.validate_release(project, dist, commit, "v2.0.0rc1", "pypi")


def test_release_rejects_mutated_sources(candidate: tuple[Path, Path, str]) -> None:
    project, _, _ = candidate
    with (project / "pyproject.toml").open("a") as stream:
        stream.write("# changed after tests\n")
    with pytest.raises(ValueError, match="Tracked sources changed"):
        release.validate_release(*candidate, "v2.0.0rc1", "pypi")


@pytest.mark.parametrize("artifact", ["wheel", "sdist", "source", "project"])
def test_release_rejects_version_disagreement(
    candidate: tuple[Path, Path, str], artifact: str
) -> None:
    project, dist, _ = candidate
    if artifact == "wheel":
        _wheel(next(dist.glob("*.whl")), "2.0.0rc2")
    elif artifact == "sdist":
        _sdist(next(dist.glob("*.tar.gz")), "2.0.0rc2")
    else:
        path = project / (
            "pyproject.toml" if artifact == "project" else "src/antipasta/__version__.py"
        )
        path.write_text(path.read_text().replace("2.0.0rc1", "2.0.0rc2"))
    with pytest.raises(ValueError, match="versions disagree"):
        release.validate_release(*candidate, "v2.0.0rc1", "pypi")


def test_wheel_metadata_is_authoritative_and_identity_checked(tmp_path: Path) -> None:
    wheel = tmp_path / "misleading-filename.whl"
    _wheel(wheel, "2.0.0rc1")
    assert release.wheel_version(wheel) == Version("2.0.0rc1")
    _wheel(wheel, "2.0.0rc1", name="unrelated")
    with pytest.raises(ValueError, match="Expected antipasta"):
        release.wheel_version(wheel)


@pytest.mark.parametrize("target", ["pypi", "testpypi"])
def test_download_retries_exact_version_without_cross_index_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    wheel = tmp_path / "antipasta-2.0.0rc1-py3-none-any.whl"
    _wheel(wheel, "2.0.0rc1")
    run = Mock(
        side_effect=[
            subprocess.CompletedProcess([], 1, "", "not propagated"),
            subprocess.CompletedProcess([], 0, "", ""),
        ]
    )
    sleep = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(time, "sleep", sleep)
    assert release.download_published(Version("2.0.0rc1"), target, tmp_path, attempts=2) == wheel
    command = run.call_args.args[0]
    assert "antipasta==2.0.0rc1" in command
    assert "--no-deps" in command
    assert "--isolated" in command
    assert command[command.index("--index-url") + 1] == release.INDEX_URLS[target]
    assert "--extra-index-url" not in command
    sleep.assert_called_once_with(10)


def test_download_fails_after_bounded_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = Mock(return_value=subprocess.CompletedProcess([], 1, "", "not found"))
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(time, "sleep", Mock())
    with pytest.raises(RuntimeError, match="Could not fetch antipasta==2.0.0rc1"):
        release.download_published(Version("2.0.0rc1"), "testpypi", tmp_path, attempts=2)
    assert run.call_count == 2


def test_verification_rejects_published_bytes_different_from_tested_artifact(
    candidate: tuple[Path, Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    project, dist, _ = candidate
    remote = project / "remote.whl"
    remote.write_bytes(next(dist.glob("*.whl")).read_bytes())
    with zipfile.ZipFile(remote, "a") as archive:
        archive.writestr("different-code.py", "value = 42\n")
    monkeypatch.setattr(release, "download_published", Mock(return_value=remote))
    smoke = Mock()
    monkeypatch.setattr(release, "smoke_wheel", smoke)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "release_validation",
            "verify",
            "--version",
            "2.0.0rc1",
            "--target",
            "testpypi",
            "--dist",
            str(dist),
        ],
    )
    with pytest.raises(ValueError, match="differs from the tested artifact"):
        release.main()
    smoke.assert_not_called()
