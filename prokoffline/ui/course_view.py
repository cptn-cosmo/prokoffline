"""Course page: player + lesson details on the left, lesson list on the right."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMessageBox, QScrollArea, QSplitter, QStackedWidget,
    QTextBrowser, QVBoxLayout, QWidget,
)

from .. import icons, theme
from ..api import Attachment, Course, Lesson, ProkoClient, format_duration, format_size, resolve_stream
from ..downloads import DownloadItem, DownloadManager, Kind, State
from ..library import Library
from ..settings import Settings
from ..workers import run_async
from .player import Player
from .widgets import Chip, HoverFrame, Ring, Spinner, button, label, set_prop, tool


def open_path(path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class StatusButton(QWidget):
    """Download button that morphs into a progress ring / done check."""

    clicked = Signal()
    cancel = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)
        self.btn = tool("download", "Download for offline", theme.MUTED, 17, self)
        self.btn.setFixedSize(30, 30)
        self.btn.clicked.connect(self._click)
        self.ring = Ring(22, self)
        self.ring.move(4, 4)
        self.ring.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.ring.hide()
        self.state = "idle"

    def _click(self):
        if self.state == "idle":
            self.clicked.emit()
        elif self.state == "busy":
            self.cancel.emit()

    def set_state(self, state: str, progress: float = 0.0):
        self.state = state
        if state == "done":
            self.ring.hide()
            self.btn.setIcon(icons.icon("check-circle", theme.SUCCESS))
            self.btn.setToolTip("Available offline")
            self.btn.setCursor(Qt.CursorShape.ArrowCursor)
        elif state == "busy":
            self.ring.show()
            self.ring.set_value(progress)
            self.btn.setIcon(icons.icon("x", theme.MUTED, size=12))
            self.btn.setIconSize(QSize(10, 10))
            self.btn.setToolTip(f"Downloading… {progress:.0%} — click to cancel")
            self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        elif state == "none":
            self.ring.hide()
            self.btn.setIcon(icons.icon("file", theme.MUTED))
            self.btn.setToolTip("No video in this lesson")
        else:
            self.ring.hide()
            self.btn.setIcon(icons.icon("download", theme.MUTED, active=theme.TEXT))
            self.btn.setIconSize(QSize(17, 17))
            self.btn.setToolTip("Download for offline")
            self.btn.setCursor(Qt.CursorShape.PointingHandCursor)


class LessonRow(HoverFrame):
    download = Signal(object)
    cancel = Signal(object)

    def __init__(self, lesson: Lesson, parent=None):
        super().__init__(parent)
        self.lesson = lesson
        self.setObjectName("LessonRow")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 9, 8, 9)
        lay.setSpacing(10)
        self.num = label(f"{lesson.number:02d}", "LessonNum")
        self.num.setFixedWidth(24)
        lay.addWidget(self.num, 0, Qt.AlignmentFlag.AlignTop)
        mid = QVBoxLayout()
        mid.setSpacing(3)
        self.title = label(lesson.title, "LessonTitle", wrap=True)
        mid.addWidget(self.title)
        meta = []
        if lesson.vimeo_id and lesson.duration:
            meta.append(format_duration(lesson.duration))
        elif not lesson.vimeo_id:
            meta.append("Reading / files")
        if lesson.attachments:
            meta.append(f"{len(lesson.attachments)} file{'s' if len(lesson.attachments) > 1 else ''}")
        self.meta = label("  ·  ".join(meta), "LessonMeta")
        mid.addWidget(self.meta)
        lay.addLayout(mid, 1)
        self.status = StatusButton()
        self.status.clicked.connect(lambda: self.download.emit(self.lesson))
        self.status.cancel.connect(lambda: self.cancel.emit(self.lesson))
        lay.addWidget(self.status, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_watched(self, watched: bool):
        if watched:
            self.num.setPixmap(icons.pixmap("check", theme.SUCCESS, 16))
        else:
            self.num.setText(f"{self.lesson.number:02d}")


class AttachmentRow(QFrame):
    def __init__(self, att: Attachment, parent=None):
        super().__init__(parent)
        self.att = att
        self.setObjectName("AttachmentRow")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 9, 9)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("video" if att.content_type.startswith("video") else "file", theme.TEXT_2, 18))
        lay.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(att.filename, "LessonTitle"))
        self.info = label(format_size(att.size) if att.size else "", "LessonMeta")
        col.addWidget(self.info)
        lay.addLayout(col, 1)
        self.open_btn = button("Open", "Ghost", "folder", theme.TEXT_2)
        self.action = button("Download", None, "download")
        lay.addWidget(self.open_btn)
        lay.addWidget(self.action)


class CourseView(QWidget):
    back = Signal()
    course_updated = Signal(object)

    def __init__(self, client: ProkoClient, library: Library, downloads: DownloadManager,
                 settings: Settings, parent=None):
        super().__init__(parent)
        self.client, self.library, self.dl, self.settings = client, library, downloads, settings
        self.course: Course | None = None
        self.current: Lesson | None = None
        self.rows: dict[str, LessonRow] = {}
        self._lesson_att_rows: list[tuple[AttachmentRow, Lesson | None]] = []
        self._course_att_rows: list[tuple[AttachmentRow, Lesson | None]] = []
        self.online = True
        self._load_token = 0
        self.setObjectName("Page")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- top bar
        bar = QFrame()
        bar.setStyleSheet(f"border-bottom:1px solid {theme.BORDER};")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(18, 12, 18, 12)
        bl.setSpacing(10)
        back = tool("back", "Back to library", theme.TEXT_2)
        back.clicked.connect(self.back)
        bl.addWidget(back)
        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        self.crumb = label("MY COURSES", "Eyebrow")
        tcol.addWidget(self.crumb)
        self.title = label("", "H3")
        tcol.addWidget(self.title)
        bl.addLayout(tcol, 1)
        self.offline_chip = Chip("", "ChipSuccess")
        bl.addWidget(self.offline_chip)
        self.folder_btn = button("Folder", "Ghost", "folder", theme.TEXT_2)
        self.folder_btn.clicked.connect(self._open_folder)
        bl.addWidget(self.folder_btn)
        self.dl_all = button("Download course", "Primary", "download", "#ffffff")
        self.dl_all.clicked.connect(self._download_all)
        bl.addWidget(self.dl_all)
        root.addWidget(bar)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        loading = QWidget()
        ll = QVBoxLayout(loading)
        ll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ll.addWidget(Spinner(34), 0, Qt.AlignmentFlag.AlignCenter)
        self.loading_text = label("Loading lessons…", "Muted")
        ll.addWidget(self.loading_text, 0, Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(loading)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)

        # ---- left: player + details
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left = QWidget()
        self.left_lay = QVBoxLayout(left)
        self.left_lay.setContentsMargins(0, 0, 0, 30)
        self.left_lay.setSpacing(0)
        self.player = Player(self.settings)
        self.player.setMinimumHeight(300)
        self.player.ended.connect(self._on_ended)
        self.player.request_next.connect(lambda: self._step(1))
        self.player.request_prev.connect(lambda: self._step(-1))
        self.player_holder = QWidget()
        ph = QVBoxLayout(self.player_holder)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.addWidget(self.player, 1)
        self.left_lay.addWidget(self.player_holder)

        details = QWidget()
        dl = QVBoxLayout(details)
        dl.setContentsMargins(32, 24, 32, 0)
        dl.setSpacing(8)
        self.section = label("", "Eyebrow")
        dl.addWidget(self.section)
        self.lesson_title = label("", "H2", wrap=True)
        dl.addWidget(self.lesson_title)
        self.lesson_meta = label("", "Muted")
        dl.addWidget(self.lesson_meta)
        dl.addSpacing(6)
        self.files_head = label("LESSON FILES", "SectionHeader")
        dl.addWidget(self.files_head)
        self.files_box = QVBoxLayout()
        self.files_box.setSpacing(8)
        dl.addLayout(self.files_box)
        dl.addSpacing(10)
        self.desc = QTextBrowser()
        self.desc.setOpenExternalLinks(True)
        self.desc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.desc.document().documentLayout().documentSizeChanged.connect(
            lambda s: self.desc.setFixedHeight(int(s.height()) + 10))
        dl.addWidget(self.desc)
        self.course_files_head = label("COURSE FILES", "SectionHeader")
        dl.addSpacing(6)
        dl.addWidget(self.course_files_head)
        self.course_files_box = QVBoxLayout()
        self.course_files_box.setSpacing(8)
        dl.addLayout(self.course_files_box)
        self.left_lay.addWidget(details)
        self.left_lay.addStretch(1)
        left_scroll.setWidget(left)
        self.left_scroll = left_scroll
        left_scroll.viewport().installEventFilter(self)
        split.addWidget(left_scroll)

        # ---- right: lessons
        panel = QFrame(objectName="LessonPanel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        ph2 = QHBoxLayout()
        ph2.setContentsMargins(20, 16, 16, 10)
        ph2.addWidget(label("Lessons", "H3"))
        ph2.addStretch(1)
        self.progress_lbl = label("", "Muted")
        ph2.addWidget(self.progress_lbl)
        pl.addLayout(ph2)
        ls = QScrollArea()
        ls.setWidgetResizable(True)
        ls.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_host = QWidget()
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(10, 0, 10, 20)
        self.list_lay.setSpacing(2)
        ls.setWidget(self.list_host)
        self.lesson_scroll = ls
        pl.addWidget(ls, 1)
        panel.setMinimumWidth(320)
        split.addWidget(panel)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([900, 380])
        self.stack.addWidget(split)

        self.dl.changed.connect(self._on_download)
        self.settings.changed.connect(self._on_setting)

    # ---- sizing: keep the player 16:9

    # The viewport is resized by window resizes *and* splitter drags, and only
    # gets its real width after layout, so follow its resize events.
    def eventFilter(self, obj, e):
        if obj is self.left_scroll.viewport() and e.type() == QEvent.Type.Resize:
            self._fit_player()
        return super().eventFilter(obj, e)

    def _fit_player(self):
        vp = self.left_scroll.viewport()
        w, h = vp.width(), vp.height()
        if w <= 0 or not self.player.parent():  # detached while fullscreen
            return
        target = int(w * 9 / 16) + 64  # 16:9 video + controls bar
        if h > 0:
            target = min(target, max(260, int(h * 0.78)))  # keep the lesson title in view
        if self.player_holder.height() != target:
            self.player_holder.setFixedHeight(target)

    # ---- loading

    def open(self, course: Course, online: bool):
        self.online = online
        if self.course and self.course.id != course.id:
            self.player.stop()
        self.course = course
        self.title.setText(course.title)
        self._load_token += 1
        token = self._load_token
        cached = self.library.load_course(course)
        if cached and cached.has_content:
            # instant from disk; refresh in background when online
            cached.cover = cached.cover or course.cover
            self._show(cached)
        elif course.has_content:
            self._show(course)
        else:
            self.stack.setCurrentIndex(0)
            self.loading_text.setText("Loading lessons…")
        if online:
            run_async(lambda: self.client.load_content(course),
                      lambda c: token == self._load_token and self._loaded(c),
                      lambda e: token == self._load_token and self._load_failed(e))
        elif not (cached and cached.has_content):
            self.loading_text.setText("This course hasn't been downloaded yet — connect to load it.")

    def _loaded(self, course: Course):
        if self.library.course_dir(course).exists():
            self.library.save_course(course)
        keep = self.current.id if self.current else None
        self._show(course, keep)
        self.course_updated.emit(course)

    def _load_failed(self, e: Exception):
        if self.course and self.course.has_content:
            return
        self.loading_text.setText(f"Couldn't load lessons: {e}")

    def _show(self, course: Course, keep_lesson: str | None = None):
        self.course = course
        self.title.setText(course.title)
        self.stack.setCurrentIndex(1)
        # rebuild list
        while self.list_lay.count():
            it = self.list_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.rows.clear()
        section = None
        for lesson in course.lessons:
            if lesson.section and lesson.section != section:
                section = lesson.section
                h = label(section.upper(), "SectionHeader", wrap=True)
                h.setContentsMargins(10, 16, 10, 6)
                self.list_lay.addWidget(h)
            row = LessonRow(lesson)
            row.clicked.connect(lambda l=lesson: self.select(l))
            row.download.connect(self._download_lesson)
            row.cancel.connect(self._cancel_lesson)
            row.set_watched(self.settings.watched(lesson.id))
            self.list_lay.addWidget(row)
            self.rows[lesson.id] = row
        self.list_lay.addStretch(1)
        self._refresh_states()

        self._fill_files(self.course_files_box, course.attachments, None)
        self.course_files_head.setVisible(bool(course.attachments))

        target = None
        if keep_lesson:
            target = next((l for l in course.lessons if l.id == keep_lesson), None)
        if target is None:
            target = next((l for l in course.lessons if l.vimeo_id and not self.settings.watched(l.id)),
                          course.lessons[0] if course.lessons else None)
        if target:
            self.select(target, autoplay=False, reload=keep_lesson is None or self.current is None)

    # ---- lesson selection / playback

    def select(self, lesson: Lesson, autoplay: bool = True, reload: bool = True):
        prev = self.current
        self.current = lesson
        for lid, row in self.rows.items():
            set_prop(row, "selected", lid == lesson.id)
        row = self.rows.get(lesson.id)
        if row:
            self.lesson_scroll.ensureWidgetVisible(row, 0, 60)
        self.section.setText(lesson.section.upper())
        self.lesson_title.setText(lesson.title)
        meta = [f"Lesson {lesson.number} of {len(self.course.lessons)}"]
        if lesson.duration:
            meta.append(format_duration(lesson.duration, long=True))
        self.lesson_meta.setText("  ·  ".join(meta))
        self.desc.setHtml(f"<style>p{{margin:0 0 10px 0; line-height:150%;}} a{{color:{theme.ACCENT};}}</style>"
                          + (lesson.description or ""))
        self.desc.setVisible(bool(lesson.description))
        self._fill_files(self.files_box, lesson.attachments, lesson)
        self.files_head.setVisible(bool(lesson.attachments))
        if reload or not prev or prev.id != lesson.id:
            self._play(lesson, autoplay)

    def _play(self, lesson: Lesson, autoplay: bool):
        course = self.course
        if not lesson.vimeo_id:
            self.player.stop()
            self.player.show_message("This lesson has no video — see the lesson files below.")
            return
        local = self.library.video_path(course, lesson)
        q = self.settings.quality
        if local.is_file():
            self.player.load(lesson.id, QUrl.fromLocalFile(str(local)), "● OFFLINE", q, autoplay)
            return
        if not self.online:
            self.player.stop()
            self.player.show_message("You're offline and this lesson isn't downloaded yet.")
            return
        self.player.stop()
        self.player.show_message("", busy=True)
        vid = lesson.vimeo_id
        run_async(lambda: resolve_stream(vid),
                  lambda url: self.current is lesson and self.player.load(lesson.id, QUrl(url), "STREAMING", q, autoplay),
                  lambda e: self.current is lesson and self.player.show_message(f"Couldn't start the stream.\n{e}"))

    def _step(self, d: int):
        if not self.course or not self.current:
            return
        ls = self.course.lessons
        i = next((k for k, l in enumerate(ls) if l.id == self.current.id), -1) + d
        while 0 <= i < len(ls) and not ls[i].vimeo_id:
            i += d
        if 0 <= i < len(ls):
            self.select(ls[i])

    def _on_ended(self):
        if self.current and self.current.id in self.rows:
            self.rows[self.current.id].set_watched(True)
        if self.settings.autoplay:
            self._step(1)

    def _on_setting(self, key: str):
        if key == "watched":
            for lid, row in self.rows.items():
                row.set_watched(self.settings.watched(lid))

    # ---- files

    @property
    def att_rows(self) -> list[tuple[AttachmentRow, Lesson | None]]:
        return self._lesson_att_rows + self._course_att_rows

    def _fill_files(self, box: QVBoxLayout, atts: list[Attachment], lesson: Lesson | None):
        while box.count():
            it = box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        rows: list[tuple[AttachmentRow, Lesson | None]] = []
        for a in atts:
            row = AttachmentRow(a)
            row.action.clicked.connect(lambda _=False, a=a, l=lesson: self._file_action(a, l))
            row.open_btn.clicked.connect(lambda _=False, a=a, l=lesson:
                                         open_path(self.library.attachment_path(self.course, l, a)))
            box.addWidget(row)
            rows.append((row, lesson))
        if box is self.files_box:
            self._lesson_att_rows = rows
        else:
            self._course_att_rows = rows
        for row, l in rows:
            self._update_att_row(row, l)

    def _update_att_row(self, row: AttachmentRow, lesson: Lesson | None, item: DownloadItem | None = None):
        a, c = row.att, self.course
        item = item or self.dl.active_for(Kind.FILE, c, lesson, a)
        size = format_size(a.size) if a.size else ""
        if self.library.has_attachment(c, lesson, a):
            row.info.setText(f"{size}  ·  Saved")
            row.action.hide()
            row.open_btn.show()
        elif item and item.active:
            row.open_btn.hide()
            row.action.show()
            row.action.setText(f"{item.progress:.0%}  Cancel")
            row.action.setIcon(icons.icon("x", theme.TEXT))
            row.info.setText(size)
        else:
            row.open_btn.hide()
            row.action.show()
            row.action.setText("Download")
            row.action.setIcon(icons.icon("download", theme.TEXT))
            row.action.setEnabled(self.online)
            row.info.setText(size + ("  ·  failed, try again" if item and item.state is State.FAILED else ""))

    def _file_action(self, a: Attachment, lesson: Lesson | None):
        item = self.dl.active_for(Kind.FILE, self.course, lesson, a)
        if item:
            self.dl.cancel(item)
        else:
            self.dl.download_attachment(self.course, lesson, a)
        for row, l in self.att_rows:
            if row.att.id == a.id:
                self._update_att_row(row, l)

    # ---- downloads

    def _download_lesson(self, lesson: Lesson):
        if not self.online:
            return
        self.dl.download_video(self.course, lesson)
        self._refresh_states()

    def _cancel_lesson(self, lesson: Lesson):
        item = self.dl.active_for(Kind.VIDEO, self.course, lesson)
        if item:
            self.dl.cancel(item)

    def _download_all(self):
        if not self.course:
            return
        n = self.dl.download_course(self.course, files=True)
        self._refresh_states()
        if not n:
            QMessageBox.information(self, "Download course", "Everything in this course is already offline.")

    def _open_folder(self):
        if self.course:
            d = self.library.course_dir(self.course)
            d.mkdir(parents=True, exist_ok=True)
            open_path(d)

    def _on_download(self, item: DownloadItem):
        if not self.course or item.course.id != self.course.id:
            return
        if item.kind is Kind.VIDEO and item.lesson and item.lesson.id in self.rows:
            self._row_state(self.rows[item.lesson.id], item)
            if item.state is State.DONE:
                self._refresh_header()
        elif item.kind is Kind.FILE:
            for row, l in self.att_rows:
                if row.att.id == item.attachment.id:
                    self._update_att_row(row, l, item)

    def _row_state(self, row: LessonRow, item: DownloadItem | None = None):
        l = row.lesson
        if not l.vimeo_id:
            row.status.set_state("none")
        elif self.library.has_video(self.course, l):
            row.status.set_state("done")
        else:
            item = item if item and item.active else self.dl.active_for(Kind.VIDEO, self.course, l)
            if item:
                row.status.set_state("busy", item.progress)
            else:
                row.status.set_state("idle")
                row.status.setEnabled(self.online)

    def _refresh_states(self):
        for row in self.rows.values():
            self._row_state(row)
        self._refresh_header()

    def _refresh_header(self):
        c = self.course
        if not c:
            return
        total = len(self.library.video_lessons(c))
        done = self.library.downloaded_count(c)
        watched = sum(1 for l in c.lessons if self.settings.watched(l.id))
        self.progress_lbl.setText(f"{watched}/{len(c.lessons)} watched")
        self.offline_chip.setText("Offline ready" if total and done == total else f"{done}/{total} offline")
        self.offline_chip.setVisible(done > 0)
        self.dl_all.setEnabled(self.online and done < total or bool(self.online and c.attachments))
        self.dl_all.setText("Download course" if done < total else "Get missing files")

    def set_online(self, online: bool):
        self.online = online
        self._refresh_states()
