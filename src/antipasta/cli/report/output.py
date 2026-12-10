"""Publish report files without exposing a partially written dashboard."""

from __future__ import annotations

from contextlib import suppress
import os
from pathlib import Path
import stat
import tempfile

import click


def write_report_file(path: Path, payload: str) -> None:
    """Replace the destination only after writing the complete UTF-8 payload.

    Resolve symlinks to retain the existing behavior of writing their target.
    The temporary file lives beside that target so replacement is atomic.
    Existing file permissions are retained; new reports are private by default.
    """
    temporary: Path | None = None
    try:
        target = path.resolve()
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else None
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        if mode is not None:
            temporary.chmod(mode)
        os.replace(temporary, target)
    except OSError as exc:
        raise click.ClickException(f"Cannot write report {path}: {exc}") from exc
    finally:
        if temporary is not None:
            # Retain the original write error if cleanup also fails.
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
