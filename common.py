#!/usr/bin/env python3
"""Shared project paths and small process helpers.

Every script is run from the project root (the parent of this directory), so
``PROJECT_ROOT`` is the directory that holds ``dataset_extracted``,
``euroc_data``, ``outputs`` and ``deliveries``.

Only the Python standard library is required.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def die(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def resolve_path(path) -> Path:
    """Expand ``~`` and resolve relative paths against the project root."""
    path = Path(path).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def ffmpeg_executable() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        die("ffmpeg was not found on PATH")
    return ffmpeg