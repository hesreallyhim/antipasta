"""Abstract base runner for all language-specific metric runners."""

from __future__ import annotations

from abc import ABC, abstractmethod
import importlib
from pathlib import Path

from antipasta.core.model.metrics import FileMetrics


class BaseRunner(ABC):
    """Abstract base class for metric runners."""

    _available: bool | None = None

    @abstractmethod
    def analyze(self, file_path: Path, content: str | None = None) -> FileMetrics:
        """Analyze a file and return metrics.

        Args:
            file_path: Path to the file to analyze
            content: Optional file content (if already loaded)

        Returns:
            FileMetrics object containing all calculated metrics
        """

    @abstractmethod
    def is_available(self) -> bool:
        """Check if this runner is available (dependencies installed).

        Returns:
            True if the runner can be used
        """

    @property
    @abstractmethod
    def supported_metrics(self) -> list[str]:
        """List of metric types supported by this runner.

        Returns:
            List of MetricType values as strings
        """

    def _probe_module(self, module: str) -> bool:
        """Cached check that the optional dependency ``module`` imports cleanly."""
        if self._available is None:
            try:
                importlib.import_module(module)
                self._available = True
            except ImportError:
                self._available = False
        return self._available

    @staticmethod
    def _load_content(file_path: Path, content: str | None, language: str) -> str | FileMetrics:
        """Return ``content`` (reading the file if None), or an error FileMetrics."""
        if content is not None:
            return content
        try:
            return file_path.read_text()
        except Exception as read_error:
            return FileMetrics(
                file_path=file_path,
                language=language,
                metrics=[],
                error=f"Failed to read file: {read_error}",
            )
