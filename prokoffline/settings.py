"""Typed wrapper around QSettings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Signal

from . import APP_ID
from .paths import default_library_dir

QUALITIES = [1080, 720, 540, 360]


class Settings(QObject):
    changed = Signal(str)

    def __init__(self):
        super().__init__()
        self._s = QSettings(APP_ID, APP_ID)

    def _get(self, key, default, typ):
        v = self._s.value(key, default)
        try:
            if typ is bool:
                return v in (True, "true", "1", 1)
            return typ(v)
        except (TypeError, ValueError):
            return default

    def _set(self, key, value):
        self._s.setValue(key, value)
        self.changed.emit(key)

    @property
    def library_dir(self) -> Path:
        return Path(self._get("library_dir", str(default_library_dir()), str))

    @library_dir.setter
    def library_dir(self, p: Path):
        self._set("library_dir", str(p))

    @property
    def quality(self) -> int:
        return self._get("quality", 1080, int)

    @quality.setter
    def quality(self, q: int):
        self._set("quality", int(q))

    @property
    def concurrent(self) -> int:
        return max(1, min(6, self._get("concurrent", 2, int)))

    @concurrent.setter
    def concurrent(self, n: int):
        self._set("concurrent", int(n))

    @property
    def subtitles(self) -> bool:
        return self._get("subtitles", True, bool)

    @subtitles.setter
    def subtitles(self, v: bool):
        self._set("subtitles", bool(v))

    @property
    def autoplay(self) -> bool:
        return self._get("autoplay", True, bool)

    @autoplay.setter
    def autoplay(self, v: bool):
        self._set("autoplay", bool(v))

    @property
    def volume(self) -> float:
        return self._get("volume", 0.9, float)

    @volume.setter
    def volume(self, v: float):
        self._s.setValue("volume", float(v))

    @property
    def speed(self) -> float:
        return self._get("speed", 1.0, float)

    @speed.setter
    def speed(self, v: float):
        self._s.setValue("speed", float(v))

    # resume positions (seconds) per lesson
    def position(self, lesson_id: str) -> float:
        return self._get(f"positions/{lesson_id}", 0.0, float)

    def set_position(self, lesson_id: str, seconds: float) -> None:
        self._s.setValue(f"positions/{lesson_id}", float(seconds))

    def watched(self, lesson_id: str) -> bool:
        return self._get(f"watched/{lesson_id}", False, bool)

    def set_watched(self, lesson_id: str, v: bool = True) -> None:
        self._s.setValue(f"watched/{lesson_id}", bool(v))
        self.changed.emit("watched")

    def geometry(self):
        return self._s.value("window/geometry")

    def set_geometry(self, g) -> None:
        self._s.setValue("window/geometry", g)
