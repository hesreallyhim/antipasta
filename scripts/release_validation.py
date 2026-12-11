"""Validate release artifacts and exercise installed wheels before/after publication."""

from __future__ import annotations

import argparse
import ast
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import venv
import zipfile

from packaging.utils import canonicalize_name
from packaging.version import Version

INDEX_URLS = {"pypi": "https://pypi.org/simple", "testpypi": "https://test.pypi.org/simple"}


def metadata_version(metadata: bytes) -> Version:
    """Read the package identity from distribution metadata, never its filename."""
    message = BytesParser().parsebytes(metadata)
    if canonicalize_name(message.get("Name", "")) != "antipasta":
        raise ValueError("Expected antipasta distribution metadata")
    return Version(message["Version"])


def wheel_version(wheel: Path) -> Version:
    with zipfile.ZipFile(wheel) as archive:
        names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if len(names) != 1:
            raise ValueError("Wheel must contain exactly one METADATA file")
        return metadata_version(archive.read(names[0]))


def sdist_version(sdist: Path) -> Version:
    with tarfile.open(sdist) as archive:
        names = [
            member
            for member in archive.getmembers()
            if member.name.count("/") == 1 and member.name.endswith("/PKG-INFO")
        ]
        if len(names) != 1:
            raise ValueError("Source distribution must contain exactly one root PKG-INFO")
        stream = archive.extractfile(names[0])
        if stream is None:
            raise ValueError("Source distribution metadata is not a file")
        return metadata_version(stream.read())


def one_artifact(directory: Path, pattern: str) -> Path:
    matches = list(directory.glob(pattern))
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {pattern} in {directory}")
    return matches[0]


def source_version(project: Path) -> Version:
    tree = ast.parse((project / "src/antipasta/__version__.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets
        ):
            return Version(ast.literal_eval(node.value))
    raise ValueError("Missing source __version__ assignment")


def git_output(project: Path, *arguments: str) -> str:
    return subprocess.check_output(["git", *arguments], cwd=project, text=True).strip()


def validate_release(
    project: Path, dist: Path, expected_commit: str, tag: str, target: str
) -> Version:
    """Prove that metadata, checked-out commit and production tag agree."""
    version = wheel_version(one_artifact(dist, "*.whl"))
    project_version = Version(
        tomllib.loads((project / "pyproject.toml").read_text())["project"]["version"]
    )
    versions = {
        version,
        project_version,
        source_version(project),
        sdist_version(one_artifact(dist, "*.tar.gz")),
    }
    if len(versions) != 1:
        raise ValueError("Wheel, sdist, project and source versions disagree")
    if git_output(project, "rev-parse", "HEAD") != expected_commit:
        raise ValueError("Checkout does not match the event's tested commit")
    if git_output(project, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Tracked sources changed after checkout")
    if target == "pypi" and not tag:
        raise ValueError("Production publication requires a matching version tag")
    if tag:
        if tag != f"v{version}":
            raise ValueError("Release tag does not match artifact version")
        if git_output(project, "rev-parse", f"refs/tags/{tag}^{{commit}}") != expected_commit:
            raise ValueError("Release tag does not point to the tested commit")
    return version


def smoke_wheel(wheel: Path, expected_version: Version) -> None:
    """Install into a clean environment and run CLI/JSON/HTML outside the source tree."""
    if wheel_version(wheel) != expected_version:
        raise ValueError("Downloaded wheel has the wrong version")
    with tempfile.TemporaryDirectory(prefix="antipasta-wheel-smoke-") as temporary:
        root = Path(temporary)
        environment = root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        binaries = environment / ("Scripts" if os.name == "nt" else "bin")
        python = binaries / ("python.exe" if os.name == "nt" else "python")
        cli = binaries / ("antipasta.exe" if os.name == "nt" else "antipasta")
        subprocess.run(
            [
                str(python),
                "-m",
                "pip",
                "--isolated",
                "install",
                "--index-url",
                INDEX_URLS["pypi"],
                str(wheel.resolve()),
            ],
            check=True,
        )
        project = root / "project"
        project.mkdir()
        (project / "example.py").write_text("def double(value):\n    return value * 2\n")
        (project / "example.ts").write_text(
            "export function double(value: number) { return value * 2; }\n"
        )
        environment_vars = dict(
            os.environ,
            XDG_CONFIG_HOME=str(root / "config"),
            APPDATA=str(root / "config"),
            ANTIPASTA_CACHE_DIR=str(root / "cache"),
        )
        environment_vars.pop("ANTIPASTA_CONFIG", None)
        environment_vars.pop("PYTHONPATH", None)
        environment_vars.pop("PYTHONHOME", None)
        _exercise_install(python, cli, project, environment_vars, expected_version)


def _exercise_install(
    python: Path, cli: Path, project: Path, environment: dict[str, str], version: Version
) -> None:
    verification = (
        "import importlib.metadata, importlib.resources, antipasta, pathlib, sys; "
        "assert importlib.metadata.version('antipasta') == sys.argv[1], 'Metadata mismatch'; "
        "assert antipasta.__version__ == sys.argv[1], 'Wrong imported version'; "
        "assert pathlib.Path(antipasta.__file__).resolve()"
        ".is_relative_to(pathlib.Path(sys.prefix).resolve()), 'Import outside venv'; "
        "package = importlib.resources.files('antipasta'); "
        "assert all(package.joinpath(name).is_file() for name in "
        "['py.typed', 'schemas/metrics-config.schema.json', "
        "'experimental/narrative/wordlist.txt.gz', 'report/assets/template.html', "
        "'report/assets/report.css', 'report/assets/vendor/d3.v7.min.js']), 'Missing asset'"
    )
    subprocess.run(
        [str(python), "-c", verification, str(version)], cwd=project, env=environment, check=True
    )
    subprocess.run([str(cli), "--version"], cwd=project, env=environment, check=True)
    result = subprocess.run(
        [str(cli), ".", "--json"],
        cwd=project,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    snapshot = json.loads(result.stdout)
    if {row["path"] for row in snapshot["files"]} != {"example.py", "example.ts"}:
        raise ValueError("Installed CLI did not analyze the fixture files")
    subprocess.run([str(cli), ".", "--html"], cwd=project, env=environment, check=True)
    html = (project / "antipasta-report.html").read_text()
    if "window.ANTIPASTA_DATA" not in html or "d3" not in html or "example.py" not in html:
        raise ValueError("Installed dashboard is missing packaged content")


def download_published(
    version: Version, target: str, destination: Path, attempts: int = 6, delay: float = 10
) -> Path:
    """Fetch only antipasta from the chosen index, retrying propagation delays."""
    if attempts < 1:
        raise ValueError("At least one download attempt is required")
    for attempt in range(attempts):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "--isolated",
                "download",
                "--no-deps",
                "--no-cache-dir",
                "--only-binary=:all:",
                "--index-url",
                INDEX_URLS[target],
                "--dest",
                str(destination),
                f"antipasta=={version}",
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            wheel = one_artifact(destination, "*.whl")
            if wheel_version(wheel) != version:
                raise ValueError("Index returned the wrong package version")
            return wheel
        print(
            f"Distribution not available on {target}, attempt {attempt + 1}/{attempts}", flush=True
        )
        if attempt + 1 < attempts:
            time.sleep(delay)
    raise RuntimeError(f"Could not fetch antipasta=={version} from {target}: {result.stderr}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate")
    validate.add_argument("--project", type=Path, default=Path.cwd())
    validate.add_argument("--dist", type=Path, default=Path("dist"))
    validate.add_argument("--expected-commit", required=True)
    validate.add_argument("--tag", default="")
    validate.add_argument("--target", choices=INDEX_URLS, required=True)
    validate.add_argument("--github-output", type=Path)
    smoke = subparsers.add_parser("smoke")
    smoke.add_argument("--dist", type=Path, default=Path("dist"))
    verify = subparsers.add_parser("verify")
    verify.add_argument("--version", type=Version, required=True)
    verify.add_argument("--dist", type=Path, default=Path("dist"))
    verify.add_argument("--target", choices=INDEX_URLS, required=True)
    args = parser.parse_args()
    if args.command == "validate":
        version = validate_release(
            args.project, args.dist, args.expected_commit, args.tag, args.target
        )
        if args.github_output:
            with args.github_output.open("a") as output:
                output.write(f"version={version}\ncommit={args.expected_commit}\n")
        print(f"Validated antipasta {version} at {args.expected_commit}")
    elif args.command == "smoke":
        wheel = one_artifact(args.dist, "*.whl")
        smoke_wheel(wheel, wheel_version(wheel))
    else:
        with tempfile.TemporaryDirectory(prefix="antipasta-published-") as temporary:
            wheel = download_published(args.version, args.target, Path(temporary))
            expected = one_artifact(args.dist, "*.whl")
            if (
                hashlib.sha256(wheel.read_bytes()).digest()
                != hashlib.sha256(expected.read_bytes()).digest()
            ):
                raise ValueError("Published wheel differs from the tested artifact")
            smoke_wheel(wheel, args.version)


if __name__ == "__main__":
    main()
