"""Path-to-module-name helper shared by the derivers."""

from __future__ import annotations

from pathlib import Path

_PACKAGE_FILES = frozenset({"__init__", "index"})


def module_name(file_path: Path, root: Path) -> str | None:
    """Dotted module name of ``file_path`` relative to ``root``; None if outside it."""
    try:
        relative = file_path.resolve().relative_to(root)
    except ValueError:
        return None
    parts = relative.with_suffix("").parts
    if parts and parts[-1] in _PACKAGE_FILES:
        parts = parts[:-1]  # a/__init__.py and a/index.ts both name the package a
    return ".".join(parts) if parts else None
