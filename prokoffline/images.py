"""Async image loading with a persistent disk cache (works offline once seen)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRectF, Qt, QUrl
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .api import USER_AGENT
from .paths import cache_dir


class ImageLoader(QObject):
    def __init__(self):
        super().__init__()
        self.nam = QNetworkAccessManager(self)
        self.dir = cache_dir() / "images"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._mem: dict[str, QImage] = {}
        self._waiting: dict[str, list[Callable[[QImage], None]]] = {}

    def _path(self, url: str) -> Path:
        return self.dir / (hashlib.sha1(url.encode()).hexdigest() + ".img")

    def load(self, url: str | None, cb: Callable[[QImage], None], fallback: Path | None = None) -> None:
        if not url:
            if fallback and fallback.is_file():
                img = QImage(str(fallback))
                if not img.isNull():
                    cb(img)
            return
        if url in self._mem:
            cb(self._mem[url])
            return
        p = self._path(url)
        if p.is_file():
            img = QImage(str(p))
            if not img.isNull():
                self._mem[url] = img
                cb(img)
                return
        if url in self._waiting:
            self._waiting[url].append(cb)
            return
        self._waiting[url] = [cb]
        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"User-Agent", USER_AGENT.encode())
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        reply = self.nam.get(req)
        reply.finished.connect(lambda r=reply, u=url, fb=fallback: self._done(r, u, fb))

    def _done(self, reply: QNetworkReply, url: str, fallback: Path | None):
        cbs = self._waiting.pop(url, [])
        data = bytes(reply.readAll().data()) if reply.error() == QNetworkReply.NetworkError.NoError else b""
        reply.deleteLater()
        img = QImage.fromData(data) if data else QImage()
        if img.isNull():
            if fallback and fallback.is_file():
                img = QImage(str(fallback))
            if img.isNull():
                return
        else:
            try:
                self._path(url).write_bytes(data)
            except OSError:
                pass
        self._mem[url] = img
        for cb in cbs:
            cb(img)

    def save_copy(self, url: str | None, dest: Path) -> None:
        """Copy a cached image to dest (used for offline course covers)."""
        if not url:
            return

        def write(img: QImage):
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    img.save(str(dest), "JPG", 90)
            except OSError:
                pass

        self.load(url, write)


def rounded(img: QImage, w: int, h: int, radius: float, dpr: float = 2.0,
            corners: str = "all") -> QPixmap:
    """Scale-to-fill and clip with rounded corners. corners: 'all' | 'top'."""
    pw, ph = int(w * dpr), int(h * dpr)
    scaled = img.scaled(pw, ph, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
    x = (scaled.width() - pw) // 2
    y = (scaled.height() - ph) // 2
    out = QPixmap(pw, ph)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    r = radius * dpr
    if corners == "top":
        path.addRoundedRect(QRectF(0, 0, pw, ph + r), r, r)
    else:
        path.addRoundedRect(QRectF(0, 0, pw, ph), r, r)
    p.setClipPath(path)
    p.drawImage(0, 0, scaled, x, y, pw, ph)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out
