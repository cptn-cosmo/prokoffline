"""Downloads queue page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QScrollArea, QVBoxLayout, QWidget

from .. import icons, theme
from ..api import format_duration, format_size
from ..downloads import DownloadItem, DownloadManager, Kind, State
from .course_view import open_path
from .widgets import EmptyState, button, label, tool


class DownloadRow(QFrame):
    def __init__(self, item: DownloadItem, mgr: DownloadManager, parent=None):
        super().__init__(parent)
        self.item, self.mgr = item, mgr
        self.setObjectName("DownloadRow")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 12, 12)
        lay.setSpacing(14)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("video" if item.kind is Kind.VIDEO else "file", theme.TEXT_2, 22))
        ic.setFixedWidth(26)
        lay.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(4)
        top = QHBoxLayout()
        self.title = label(item.title, "LessonTitle")
        top.addWidget(self.title, 1)
        self.status = label("", "LessonMeta")
        top.addWidget(self.status)
        col.addLayout(top)
        self.sub = label(item.subtitle, "LessonMeta")
        col.addWidget(self.sub)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        col.addWidget(self.bar)
        lay.addLayout(col, 1)
        self.cancel_btn = tool("x", "Cancel", theme.TEXT_2, 16)
        self.cancel_btn.clicked.connect(lambda: self.mgr.cancel(self.item))
        self.retry_btn = tool("retry", "Retry", theme.TEXT_2, 16)
        self.retry_btn.clicked.connect(self._retry)
        self.open_btn = tool("folder", "Show in folder", theme.TEXT_2, 16)
        self.open_btn.clicked.connect(lambda: open_path(self.item.target.parent))
        for b in (self.retry_btn, self.open_btn, self.cancel_btn):
            lay.addWidget(b)
        self.update_item(item)

    def _retry(self):
        self.mgr.retry(self.item)  # emits `added`; the view replaces this row

    def update_item(self, it: DownloadItem):
        self.item = it
        self.bar.setValue(int(it.progress * 1000))
        self.bar.setObjectName("Success" if it.state is State.DONE else "")
        self.bar.style().unpolish(self.bar)
        self.bar.style().polish(self.bar)
        if it.state is State.RUNNING:
            bits = [f"{it.progress:.0%}"]
            if it.total_bytes:
                bits.append(f"{format_size(it.done_bytes)} of {format_size(it.total_bytes)}")
            if it.speed:
                bits.append(f"{format_size(it.speed)}/s")
            if it.eta:
                bits.append(f"{format_duration(it.eta)} left")
            self.status.setText("  ·  ".join(bits))
        elif it.state is State.FAILED:
            self.status.setText("Failed")
            self.sub.setText(f"{it.subtitle}  —  {it.error}")
            self.sub.setStyleSheet(f"color:{theme.DANGER};")
        else:
            self.status.setText(it.state.value)
            self.sub.setText(it.subtitle)
            self.sub.setStyleSheet("")
        self.bar.setVisible(it.state not in (State.CANCELLED, State.FAILED))
        self.cancel_btn.setVisible(it.active)
        self.retry_btn.setVisible(it.state in (State.FAILED, State.CANCELLED))
        self.open_btn.setVisible(it.state is State.DONE)


class DownloadsView(QWidget):
    def __init__(self, mgr: DownloadManager, parent=None):
        super().__init__(parent)
        self.mgr = mgr
        self.rows: dict[int, DownloadRow] = {}
        self.setObjectName("Page")
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 34, 40, 0)
        root.setSpacing(18)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(4)
        tl.addWidget(label("QUEUE", "Eyebrow"))
        tl.addWidget(label("Downloads", "H1"))
        self.summary = label("", "Muted")
        tl.addWidget(self.summary)
        head.addLayout(tl)
        head.addStretch(1)
        self.clear_btn = button("Clear finished", "Ghost", "trash", theme.TEXT_2)
        self.clear_btn.clicked.connect(self._clear)
        self.cancel_all = button("Cancel all", None, "x")
        self.cancel_all.clicked.connect(mgr.cancel_all)
        head.addWidget(self.clear_btn, 0, Qt.AlignmentFlag.AlignBottom)
        head.addWidget(self.cancel_all, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        host = QWidget()
        self.lay = QVBoxLayout(host)
        self.lay.setContentsMargins(0, 0, 4, 30)
        self.lay.setSpacing(10)
        self.empty = EmptyState("downloads", "Nothing downloading",
                                "Open a course and hit “Download course”, or the download icon next to a lesson.")
        self.lay.addWidget(self.empty)
        self.lay.addStretch(1)
        self.scroll.setWidget(host)
        root.addWidget(self.scroll, 1)

        mgr.added.connect(self._added)
        mgr.changed.connect(self._changed)
        mgr.counts_changed.connect(lambda _: self._summary())
        self._summary()

    def _added(self, it: DownloadItem):
        # drop stale rows for the same target (e.g. after a retry)
        for k, r in list(self.rows.items()):
            if r.item.key() == it.key() and r.item not in self.mgr.items:
                self.rows.pop(k).deleteLater()
        row = DownloadRow(it, self.mgr)
        self.rows[it.id] = row
        self.lay.insertWidget(self.lay.count() - 1, row)
        self._summary()

    def _changed(self, it: DownloadItem):
        row = self.rows.get(it.id)
        if row:
            row.update_item(it)
        self._summary()

    def _clear(self):
        gone = {i.id for i in self.mgr.clear_finished()}
        for k in list(self.rows):
            if k in gone or not self.rows[k].item.active and self.rows[k].item not in self.mgr.items:
                self.rows.pop(k).deleteLater()
        self._summary()

    def _summary(self):
        items = self.mgr.items
        active = [i for i in items if i.active]
        done = sum(1 for i in items if i.state is State.DONE)
        failed = sum(1 for i in items if i.state is State.FAILED)
        bits = []
        if active:
            running = sum(1 for i in active if i.state is not State.QUEUED)
            bits.append(f"{running} downloading, {len(active) - running} queued")
        if done:
            bits.append(f"{done} finished")
        if failed:
            bits.append(f"{failed} failed")
        self.summary.setText("  ·  ".join(bits) or "All caught up")
        self.empty.setVisible(not self.rows)
        self.cancel_all.setEnabled(bool(active))
        self.clear_btn.setEnabled(len(items) > len(active))
