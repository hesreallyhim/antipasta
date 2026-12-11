"""Content-addressed metric cache.

Entries are keyed by analyzer fingerprint, language, extraction context, and file bytes and store
path-independent rows. See docs/caching.md for the correctness properties, locations,
and switches.
"""

from __future__ import annotations

from functools import lru_cache
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import sys

from antipasta.__version__ import __version__
from antipasta.core.model.detector import is_test_path
from antipasta.core.model.metrics import FactRow, MetricResult, MetricType

# Entry format version, folded into the fingerprint: bumping it makes every
# older entry a miss. See docs/caching.md.
# Version 5 includes path context and normalized declaration identities.
_ENTRY_VERSION = 5
_ANALYZER_PACKAGES = (
    "radon",
    "complexipy",
    "lizard",
    "tree-sitter",
    "tree-sitter-javascript",
    "tree-sitter-typescript",
)


@lru_cache(maxsize=1)
def _fingerprint() -> str:
    """The analyzer-environment fingerprint folded into every cache key."""
    parts = [
        f"entry=v{_ENTRY_VERSION}",
        f"antipasta={__version__}",
        f"python={sys.version_info.major}.{sys.version_info.minor}",
        # The metric roster: a new runner introduces new metric types, so
        # folding the enum in makes stale pre-runner entries miss naturally
        # (found the hard way: Phase-1 rows were absent for cache hits).
        "metrics=" + ",".join(sorted(member.value for member in MetricType)),
    ]
    for package in _ANALYZER_PACKAGES:
        try:
            parts.append(f"{package}={importlib.metadata.version(package)}")
        except importlib.metadata.PackageNotFoundError:
            parts.append(f"{package}=absent")
    return ";".join(parts)


def _default_cache_dir() -> Path:
    env_dir = os.environ.get("ANTIPASTA_CACHE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    xdg = os.environ.get("XDG_CACHE_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "antipasta"


class MetricsCache:
    """Content-addressed store for per-file metric collection results."""

    def __init__(self, cache_dir: Path | None = None, enabled: bool = True) -> None:
        """Initialize the cache.

        Args:
            cache_dir: Store location (default: see module docstring)
            enabled: Master switch; ANTIPASTA_NO_CACHE=1 also disables
        """
        self.cache_dir = cache_dir if cache_dir is not None else _default_cache_dir()
        no_cache_env = os.environ.get("ANTIPASTA_NO_CACHE", "").strip()
        self.enabled = enabled and no_cache_env not in ("1", "true", "yes")

    def key_for(self, content: bytes, language: str, file_path: Path) -> str:
        """Cache identity includes the parser suffix and test-path classification.

        Renames remain reusable when these extraction inputs are unchanged.
        The suffix also distinguishes TSX from TypeScript and lizard's modes.
        """
        hasher = hashlib.sha256()
        hasher.update(_fingerprint().encode())
        hasher.update(b"\x00")
        hasher.update(language.encode())
        hasher.update(b"\x00")
        context = (file_path.suffix.lower(), is_test_path(file_path.as_posix()))
        hasher.update(json.dumps(context).encode())
        hasher.update(b"\x00")
        hasher.update(content)
        return hasher.hexdigest()

    def get(
        self, key: str, file_path: Path
    ) -> tuple[list[MetricResult], list[FactRow], list[str]] | None:
        """Look up a collection result, rehydrated against ``file_path``.

        Returns None on any miss condition: disabled, absent, corrupt, or an
        entry-version mismatch.
        """
        if not self.enabled:
            return None
        try:
            data = json.loads(self._entry_path(key).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            return None
        if not isinstance(data, dict) or data.get("v") != _ENTRY_VERSION:
            return None
        try:
            metrics = [MetricResult.from_dict(file_path, item) for item in data["metrics"]]
            facts = [FactRow.from_dict(item) for item in data["facts"]]
            errors = [str(item) for item in data["errors"]]
        except (KeyError, TypeError, ValueError):
            return None
        return metrics, facts, errors

    def put(
        self,
        key: str,
        metrics: list[MetricResult],
        facts: list[FactRow],
        errors: list[str],
    ) -> None:
        """Store a collection result. Error-bearing results are not cached."""
        if not self.enabled or errors:
            return
        entry_path = self._entry_path(key)
        payload = json.dumps({
            "v": _ENTRY_VERSION,
            "errors": errors,
            "metrics": [metric.to_dict() for metric in metrics],
            "facts": [fact.to_dict() for fact in facts],
        })
        try:
            entry_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = entry_path.with_name(f"{entry_path.name}.tmp-{os.getpid()}")
            temp_path.write_text(payload, encoding="utf-8")
            os.replace(temp_path, entry_path)
        except OSError:
            # Best-effort store: a failed write is a future miss, nothing more.
            return

    def clear(self) -> None:
        """Remove the whole store; it is otherwise unbounded."""
        shutil.rmtree(self.cache_dir, ignore_errors=True)

    def _entry_path(self, key: str) -> Path:
        # Two-character sharding keeps directory listings sane at scale.
        return self.cache_dir / key[:2] / f"{key}.json"
