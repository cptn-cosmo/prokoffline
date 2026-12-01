"""My Courses grid."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QProgressBar, QScrollArea, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .. import icons, theme
from ..api import Course, format_duration, image_url
from ..images import ImageLoader, rounded
from ..library import Library
from .widgets import Chip, EmptyState, FlowLayout, HoverFrame, Spinner, button, label, tool


class CourseCard(HoverFrame):
    RATIO = 9 / 16

    def __init__(self, course: Course, images: ImageLoader, library: Library, parent=None):
        super().__init__(parent)
        self.course = course
        self.setObjectName("CourseCard")
        self._img: QImage | None = None
        self._last_w = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.cover = QLabel()
        self.cover.setStyleSheet(f"background:{theme.SURFACE_2}; border-top-left-radius:16px;"
                                 "border-top-right-radius:16px;")
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.cover)

        body = QVBoxLayout()
        body.setContentsMargins(18, 14, 18, 16)
        body.setSpacing(6)
        self.title = label(course.title, "H3", wrap=True)
        body.addWidget(self.title)
        self.desc = label(course.short_description, "Muted", wrap=True)
        self.desc.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.desc.setFixedHeight(self.desc.fontMetrics().lineSpacing() * 2 + 2)
        body.addWidget(self.desc)
        body.addStretch(1)

        meta = QHBoxLayout()
        meta.setSpacing(8)
        self.lessons = label("", "Secondary")
        meta.addWidget(self.lessons)
        meta.addStretch(1)
        self.offline = Chip("", "ChipSuccess")
        meta.addWidget(self.offline)
        body.addSpacing(4)
        body.addLayout(meta)
        self.bar = QProgressBar(objectName="Success")
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        body.addWidget(self.bar)
        lay.addLayout(body)
        for w in (self.bar, self.offline):
            sp = w.sizePolicy()
            sp.setRetainSizeWhenHidden(True)
            w.setSizePolicy(sp)

        self.refresh_state(library)
        fallback = library.cover_path(course)
        images.load(image_url("course/cover_image", course.cover, "800x450x1"), self._set_img, fallback)

    def refresh_state(self, library: Library):
        c = self.course
        parts = []
        if c.lessons_count:
            parts.append(f"{c.lessons_count} lessons")
        if c.duration:
            parts.append(format_duration(c.duration, long=True))
        self.lessons.setText("  ·  ".join(parts))
        total = len(library.video_lessons(c)) if c.lessons else 0
        done = library.downloaded_count(c) if c.lessons else 0
        if done:
            self.offline.setText("Offline" if done == total else f"{done}/{total} offline")
            self.offline.show()
            self.bar.setValue(int(1000 * done / max(1, total)))
            self.bar.show()
        else:
            self.offline.hide()
            self.bar.hide()

    def _set_img(self, img: QImage):
        self._img = img
        self._last_w = 0
        self._render()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._render()

    def _render(self):
        w = self.width()
        h = int(w * self.RATIO)
        self.cover.setFixedHeight(h)
        if self._img is not None and w != self._last_w and w > 10:
            self._last_w = w
            self.cover.setPixmap(rounded(self._img, w, h, 16, self.devicePixelRatioF(), "top"))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return int(w * self.RATIO) + 150


class LibraryView(QWidget):
    open_course = Signal(object)
    refresh_requested = Signal()

    def __init__(self, images: ImageLoader, library: Library, parent=None):
        super().__init__(parent)
        self.images, self.library = images, library
        self.cards: list[CourseCard] = []
        self.setObjectName("Page")

        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 0)
        root.setSpacing(22)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(4)
        self.eyebrow = label("YOUR LIBRARY", "Eyebrow")
        tl.addWidget(self.eyebrow)
        tl.addWidget(label("My courses", "H1"))
        self.count = label("", "Muted")
        tl.addWidget(self.count)
        head.addLayout(tl)
        head.addStretch(1)

        search_wrap = QWidget()
        sw = QHBoxLayout(search_wrap)
        sw.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit(placeholderText="Search courses", objectName="Search")
        self.search.setFixedWidth(260)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        sicon = QLabel(self.search)
        sicon.setPixmap(icons.pixmap("search", theme.MUTED, 16))
        sicon.move(13, 12)
        sw.addWidget(self.search)
        head.addWidget(search_wrap, 0, Qt.AlignmentFlag.AlignBottom)
        self.refresh_btn = tool("refresh", "Refresh from proko.com")
        self.refresh_btn.clicked.connect(self.refresh_requested)
        head.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(head)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # loading
        loading = QWidget()
        ll = QVBoxLayout(loading)
        ll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ll.addWidget(Spinner(34), 0, Qt.AlignmentFlag.AlignCenter)
        ll.addWidget(label("Loading your courses…", "Muted"), 0, Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(loading)

        # grid
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.flow = FlowLayout(holder, min_item_width=300, spacing=22)
        self.flow.setContentsMargins(0, 4, 4, 30)
        self.scroll.setWidget(holder)
        self.stack.addWidget(self.scroll)

        # empty / error
        self.empty = EmptyState("library", "No courses yet",
                                "Courses you own on proko.com will show up here.")
        retry = button("Try again", None, "refresh")
        retry.clicked.connect(self.refresh_requested)
        self.empty.actions.addWidget(retry)
        self.stack.addWidget(self.empty)

    def set_loading(self):
        if not self.cards:
            self.stack.setCurrentIndex(0)
        self.refresh_btn.setEnabled(False)

    def set_error(self, title: str, text: str):
        self.refresh_btn.setEnabled(True)
        if self.cards:
            return
        self.empty.title.setText(title)
        self.empty.text.setText(text)
        self.stack.setCurrentIndex(2)

    def set_courses(self, courses: list[Course], offline: bool = False):
        self.refresh_btn.setEnabled(True)
        self.eyebrow.setText("OFFLINE LIBRARY" if offline else "YOUR LIBRARY")
        while self.flow.count():
            it = self.flow.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.cards = []
        for c in courses:
            card = CourseCard(c, self.images, self.library)
            card.clicked.connect(lambda c=card: self.open_course.emit(c.course))
            self.flow.addWidget(card)
            self.cards.append(card)
        n = len(courses)
        self.count.setText(f"{n} course{'s' if n != 1 else ''}" + ("  ·  showing downloaded content" if offline else ""))
        if not courses:
            self.empty.title.setText("No downloaded courses" if offline else "No courses yet")
            self.empty.text.setText("Sign in to browse and download your courses." if offline
                                    else "Courses you own on proko.com will show up here.")
            self.stack.setCurrentIndex(2)
        else:
            self.stack.setCurrentIndex(1)
        self._filter(self.search.text())

    def update_course(self, course: Course):
        for card in self.cards:
            if card.course.id == course.id:
                card.course = course
                card.refresh_state(self.library)

    def refresh_states(self):
        for card in self.cards:
            card.refresh_state(self.library)

    def _filter(self, text: str):
        t = text.strip().lower()
        for card in self.cards:
            c = card.course
            card.setVisible(not t or t in c.title.lower() or t in c.short_description.lower())
        self.flow.invalidate()
