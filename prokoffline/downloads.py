"""Download queue for lesson videos (via yt-dlp) and attachments (signed URLs)."""

from __future__ import annotations

import itertools
import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import requests
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from .api import VIMEO_REFERER, Attachment, Course, Lesson, ProkoClient, _QuietLogger, vimeo_url
from .library import Library
from .settings import Settings
from .workers import on_gui


class State(str, Enum):
    QUEUED = "Queued"
    RUNNING = "Downloading"
    MERGING = "Finishing"
    DONE = "Done"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


class Kind(str, Enum):
    VIDEO = "video"
    FILE = "file"


_ids = itertools.count(1)


@dataclass(eq=False)
class DownloadItem:
    kind: Kind
    course: Course
    lesson: Lesson | None
    target: Path
    attachment: Attachment | None = None
    id: int = field(default_factory=lambda: next(_ids))
    state: State = State.QUEUED
    done_bytes: int = 0
    total_bytes: int = 0
    speed: float = 0.0
    eta: float | None = None
    error: str = ""
    cancel_event: threading.Event = field(default_factory=threading.Event)

    @property
    def title(self) -> str:
        if self.kind is Kind.FILE and self.attachment:
            return self.attachment.filename
        return self.lesson.title if self.lesson else self.course.title

    @property
    def subtitle(self) -> str:
        if self.lesson:
            return f"{self.course.title}  ·  Lesson {self.lesson.number}"
        return self.course.title

    @property
    def progress(self) -> float:
        if self.state is State.DONE:
            return 1.0
        return self.done_bytes / self.total_bytes if self.total_bytes else 0.0

    @property
    def active(self) -> bool:
        return self.state in (State.QUEUED, State.RUNNING, State.MERGING)

    def key(self) -> tuple:
        return (self.kind, self.course.id, self.lesson.id if self.lesson else None,
                self.attachment.id if self.attachment else None)


class _Cancelled(Exception):
    pass


class DownloadManager(QObject):
    added = Signal(object)
    changed = Signal(object)
    finished = Signal(object)  # DONE / FAILED / CANCELLED
    counts_changed = Signal(int)  # number of active items

    def __init__(self, client: ProkoClient, library: Library, settings: Settings):
        super().__init__()
        self.client, self.library, self.settings = client, library, settings
        self.items: list[DownloadItem] = []
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(settings.concurrent)
        settings.changed.connect(self._on_setting)

    def _on_setting(self, key: str):
        if key == "concurrent":
            self.pool.setMaxThreadCount(self.settings.concurrent)

    # ---- queries

    def active_count(self) -> int:
        return sum(1 for i in self.items if i.active)

    def find(self, kind: Kind, course: Course, lesson: Lesson | None, att: Attachment | None = None):
        key = (kind, course.id, lesson.id if lesson else None, att.id if att else None)
        for it in reversed(self.items):
            if it.key() == key:
                return it
        return None

    def active_for(self, kind, course, lesson, att=None) -> DownloadItem | None:
        it = self.find(kind, course, lesson, att)
        return it if it and it.active else None

    # ---- enqueue

    def download_video(self, course: Course, lesson: Lesson) -> DownloadItem | None:
        if not lesson.vimeo_id or self.library.has_video(course, lesson):
            return None
        if self.active_for(Kind.VIDEO, course, lesson):
            return None
        self.library.save_course(course)
        item = DownloadItem(Kind.VIDEO, course, lesson, self.library.video_path(course, lesson))
        return self._enqueue(item)

    def download_attachment(self, course: Course, lesson: Lesson | None, att: Attachment):
        if self.library.has_attachment(course, lesson, att):
            return None
        if self.active_for(Kind.FILE, course, lesson, att):
            return None
        self.library.save_course(course)
        item = DownloadItem(
            Kind.FILE, course, lesson, self.library.attachment_path(course, lesson, att), att,
            total_bytes=att.size,
        )
        return self._enqueue(item)

    def download_course(self, course: Course, files: bool = True) -> int:
        n = 0
        for lesson in course.lessons:
            if self.download_video(course, lesson):
                n += 1
            if files:
                for a in lesson.attachments:
                    if self.download_attachment(course, lesson, a):
                        n += 1
        if files:
            for a in course.attachments:
                if self.download_attachment(course, None, a):
                    n += 1
        return n

    def _enqueue(self, item: DownloadItem) -> DownloadItem:
        self.items.append(item)
        self.added.emit(item)
        self.counts_changed.emit(self.active_count())
        self.pool.start(_Job(self, item))
        return item

    def cancel(self, item: DownloadItem) -> None:
        if not item.active:
            return
        item.cancel_event.set()
        if item.state is State.QUEUED:
            item.state = State.CANCELLED
            self._emit_finished(item)

    def cancel_all(self) -> None:
        for it in list(self.items):
            self.cancel(it)

    def retry(self, item: DownloadItem) -> DownloadItem | None:
        if item.active:
            return None
        self.items.remove(item)
        if item.kind is Kind.VIDEO and item.lesson:
            return self.download_video(item.course, item.lesson)
        if item.attachment:
            return self.download_attachment(item.course, item.lesson, item.attachment)
        return None

    def clear_finished(self) -> list[DownloadItem]:
        gone = [i for i in self.items if not i.active]
        self.items = [i for i in self.items if i.active]
        return gone

    # ---- worker → GUI

    def _emit_changed(self, item):
        self.changed.emit(item)

    def _emit_finished(self, item):
        self.changed.emit(item)
        self.finished.emit(item)
        self.counts_changed.emit(self.active_count())


class _Job(QRunnable):
    def __init__(self, mgr: DownloadManager, item: DownloadItem):
        super().__init__()
        self.mgr, self.item = mgr, item
        self._last_emit = 0.0

    def _changed(self, force: bool = False):
        now = time.monotonic()
        if force or now - self._last_emit > 0.25:
            self._last_emit = now
            on_gui(self.mgr._emit_changed, self.item)

    def run(self):
        it = self.item
        if it.cancel_event.is_set():
            return
        it.state = State.RUNNING
        self._changed(True)
        try:
            it.target.parent.mkdir(parents=True, exist_ok=True)
            if it.kind is Kind.VIDEO:
                self._video()
            else:
                self._file()
            it.state = State.DONE
            it.done_bytes = it.total_bytes or it.done_bytes
            it.speed, it.eta = 0, None
        except _Cancelled:
            it.state = State.CANCELLED
        except Exception as e:  # noqa: BLE001
            if it.cancel_event.is_set():
                it.state = State.CANCELLED
            else:
                it.state = State.FAILED
                it.error = _clean_error(e)
        on_gui(self.mgr._emit_finished, it)

    # ---- attachment

    def _file(self):
        it = self.item
        assert it.attachment
        url = self.mgr.client.attachment_url(it.attachment, it.course.id)
        part = it.target.with_name(it.target.name + ".part")
        t0, got = time.monotonic(), 0
        with requests.get(url, stream=True, timeout=60, headers={"User-Agent": "Mozilla/5.0"}) as r:
            r.raise_for_status()
            it.total_bytes = int(r.headers.get("content-length") or it.total_bytes or 0)
            with open(part, "wb") as f:
                for chunk in r.iter_content(256 * 1024):
                    if it.cancel_event.is_set():
                        raise _Cancelled
                    f.write(chunk)
                    got += len(chunk)
                    it.done_bytes = got
                    dt = max(1e-3, time.monotonic() - t0)
                    it.speed = got / dt
                    it.eta = (it.total_bytes - got) / it.speed if it.total_bytes and it.speed else None
                    self._changed()
        os.replace(part, it.target)

    # ---- video

    def _video(self):
        import yt_dlp

        it = self.item
        assert it.lesson and it.lesson.vimeo_id
        q = self.mgr.settings.quality
        stem = str(it.target.with_suffix(""))
        progress: dict[str, tuple[int, int]] = {}

        def hook(d):
            if it.cancel_event.is_set():
                raise _Cancelled
            fn = d.get("info_dict", {}).get("format_id") or d.get("filename") or "?"
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                progress[fn] = (int(d.get("downloaded_bytes") or 0), int(total))
                it.done_bytes = sum(a for a, _ in progress.values())
                it.total_bytes = sum(b for _, b in progress.values())
                it.speed = float(d.get("speed") or 0)
                it.eta = d.get("eta")
                self._changed()
            elif d["status"] == "finished":
                done = int(d.get("total_bytes") or d.get("downloaded_bytes") or 0)
                progress[fn] = (done, done)

        def pp_hook(d):
            if d.get("status") == "started" and it.state is State.RUNNING:
                it.state = State.MERGING
                self._changed(True)

        opts = {
            "format": f"bv*[height<={q}]+ba/b[height<={q}]/bv*+ba/b",
            "format_sort": ["res", "br"],
            "outtmpl": stem + ".%(ext)s",
            "merge_output_format": "mp4",
            "http_headers": {"Referer": VIMEO_REFERER},
            "progress_hooks": [hook],
            "postprocessor_hooks": [pp_hook],
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "logger": _QuietLogger(),
            "concurrent_fragment_downloads": 4,
            "retries": 10,
            "fragment_retries": 10,
            "continuedl": True,
            "overwrites": False,
        }
        if shutil.which("ffmpeg") is None:
            opts["format"] = f"b[height<={q}]/b"
        elif self.mgr.settings.subtitles:
            opts.update(
                writesubtitles=True,
                subtitleslangs=["en.*", "en"],
                postprocessors=[{"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False}],
            )
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([vimeo_url(it.lesson.vimeo_id)])
        except yt_dlp.utils.DownloadError as e:
            if it.cancel_event.is_set() or isinstance(getattr(e, "exc_info", [None, None])[1], _Cancelled):
                raise _Cancelled from e
            raise
        if not it.target.is_file():
            # yt-dlp may have picked a different container
            cands = [p for p in it.target.parent.glob(it.target.stem + ".*")
                     if p.suffix in (".mp4", ".mkv", ".webm", ".mov")]
            if not cands:
                raise RuntimeError("Download finished but the video file is missing")
            os.replace(cands[0], it.target)
        for sub in it.target.parent.glob(it.target.stem + ".*.vtt"):
            sub.unlink(missing_ok=True)


def _clean_error(e: Exception) -> str:
    msg = str(e).replace("ERROR: ", "").strip()
    return msg.splitlines()[0][:300] if msg else e.__class__.__name__
