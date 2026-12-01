"""Filesystem locations (XDG on Linux, sensible fallbacks elsewhere)."""

from __future__ import annotations

import os
from pathlib import Path

from . import APP_ID


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else Path.home() / default


def data_dir() -> Path:
    p = _xdg("XDG_DATA_HOME", ".local/share") / APP_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = _xdg("XDG_CACHE_HOME", ".cache") / APP_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


def session_file() -> Path:
    return data_dir() / "session.cookies"


def default_library_dir() -> Path:
    videos = _xdg("XDG_VIDEOS_DIR", "Videos")
    return videos / "Proko"
