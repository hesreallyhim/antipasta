"""Previous-run comparison identity for the report."""

from pathlib import Path

from antipasta.core.model.config import AntipastaConfig
from antipasta.core.store.snapshot_cache import SnapshotCache


def snapshot_cache_for(
    root: Path, paths: tuple[Path, ...], config: AntipastaConfig
) -> SnapshotCache:
    """Compare like selections while allowing values, gates and files to change.

    Directory membership may evolve naturally between runs. Explicit file
    selections and filtering policies must match, and worktrees never share a
    last-run slot. Thresholds are intentionally absent: tables evaluate both
    snapshots with current thresholds.
    """
    directories = sorted(str(path.resolve()) for path in paths if path.is_dir())
    selection = {
        "root": str(root.resolve()),
        "files": sorted(str(path.resolve()) for path in paths if not path.is_dir()),
        "directories": directories or ([str(root.resolve())] if not paths else []),
        "ignore_patterns": config.ignore_patterns,
        "use_gitignore": config.use_gitignore,
        "languages": {language.name: language.extensions for language in config.languages},
        "experimental_narrative": config.experimental_enabled("narrative"),
    }
    return SnapshotCache(root, selection)
