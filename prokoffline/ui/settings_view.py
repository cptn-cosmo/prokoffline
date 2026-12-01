"""Settings page."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from .. import APP_NAME, __version__, theme
from ..paths import data_dir
from ..settings import QUALITIES, Settings
from .course_view import open_path
from .widgets import button, hline, label


class SettingsView(QWidget):
    sign_out = Signal()
    library_moved = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        root = QVBoxLayout(host)
        root.setContentsMargins(40, 34, 40, 40)
        root.setSpacing(18)
        root.addWidget(label("PREFERENCES", "Eyebrow"))
        root.addWidget(label("Settings", "H1"))

        # --- storage
        card, lay = self._card("Offline library", "Where downloaded lessons and files are stored.")
        row = QHBoxLayout()
        self.path_lbl = label(str(settings.library_dir), "Secondary")
        self.path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.path_lbl, 1)
        b = button("Change…", None, "folder")
        b.clicked.connect(self._pick)
        o = button("Open", "Ghost")
        o.clicked.connect(lambda: open_path(self.s.library_dir))
        row.addWidget(o)
        row.addWidget(b)
        lay.addLayout(row)
        root.addWidget(card)

        # --- downloads
        card, lay = self._card("Downloads", "Applies to new downloads.")
        self.quality = QComboBox()
        for q in QUALITIES:
            self.quality.addItem(f"{q}p" + ("  (best)" if q == 1080 else ""), q)
        self.quality.setCurrentIndex(max(0, QUALITIES.index(settings.quality) if settings.quality in QUALITIES else 0))
        self.quality.currentIndexChanged.connect(lambda i: setattr(self.s, "quality", self.quality.itemData(i)))
        lay.addLayout(self._row("Video quality", "Also used to pick the streaming rendition.", self.quality))
        lay.addWidget(hline())
        self.conc = QComboBox()
        for n in range(1, 7):
            self.conc.addItem(str(n), n)
        self.conc.setCurrentIndex(settings.concurrent - 1)
        self.conc.currentIndexChanged.connect(lambda i: setattr(self.s, "concurrent", i + 1))
        lay.addLayout(self._row("Parallel downloads", "How many files download at once.", self.conc))
        lay.addWidget(hline())
        self.subs = QCheckBox()
        self.subs.setChecked(settings.subtitles)
        self.subs.toggled.connect(lambda v: setattr(self.s, "subtitles", v))
        lay.addLayout(self._row("Embed subtitles", "Store English captions inside downloaded videos.", self.subs))
        root.addWidget(card)

        # --- playback
        card, lay = self._card("Playback", "")
        self.auto = QCheckBox()
        self.auto.setChecked(settings.autoplay)
        self.auto.toggled.connect(lambda v: setattr(self.s, "autoplay", v))
        lay.addLayout(self._row("Autoplay next lesson", "Continue with the next video when one ends.", self.auto))
        lay.addWidget(hline())
        lay.addWidget(label("Shortcuts:  Space/K play · J/L ±10s · ←/→ ±5s · ↑/↓ volume · F fullscreen · "
                            "M mute · Shift+N/P next/previous · Shift+&lt;/&gt; speed", "Muted", wrap=True))
        root.addWidget(card)

        # --- account
        card, lay = self._card("Account", "")
        row = QHBoxLayout()
        self.account = label("", "Secondary")
        row.addWidget(self.account, 1)
        so = button("Sign out", None, "logout")
        so.clicked.connect(self.sign_out)
        row.addWidget(so)
        lay.addLayout(row)
        lay.addWidget(hline())
        row = QHBoxLayout()
        row.addWidget(label(f"{APP_NAME} {__version__}  ·  app data in {data_dir()}", "Muted", wrap=True), 1)
        od = button("Open", "Ghost")
        od.clicked.connect(lambda: open_path(data_dir()))
        row.addWidget(od)
        lay.addLayout(row)
        root.addWidget(card)
        root.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll)

    def set_account(self, text: str):
        self.account.setText(text)

    def _card(self, title: str, sub: str):
        card = QFrame(objectName="Card")
        card.setMaximumWidth(820)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)
        lay.addWidget(label(title, "H3"))
        if sub:
            lay.addWidget(label(sub, "Muted"))
        return card, lay

    def _row(self, title: str, sub: str, w: QWidget):
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title))
        col.addWidget(label(sub, "Muted"))
        row.addLayout(col, 1)
        w.setMinimumWidth(140) if not isinstance(w, QCheckBox) else None
        row.addWidget(w)
        return row

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, "Offline library folder", str(self.s.library_dir))
        if d:
            self.s.library_dir = Path(d)
            self.path_lbl.setText(d)
            self.library_moved.emit()
