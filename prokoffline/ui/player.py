"""Video player built on QMediaPlayer (FFmpeg backend) — streams HLS or plays local files."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction, QActionGroup, QColor, QFont, QImage, QKeySequence, QPainter, QShortcut,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QMenu, QSlider, QStyle, QStyleOptionSlider, QToolButton, QVBoxLayout,
    QWidget,
)

from .. import icons, theme
from ..api import format_duration
from ..settings import Settings
from .widgets import Spinner, label, tool

SPEEDS = [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0]


class SeekSlider(QSlider):
    """Click-to-seek slider."""

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            groove = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, opt,
                                                 QStyle.SubControl.SC_SliderGroove, self)
            x = e.position().x() - groove.x()
            v = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), int(x), groove.width())
            self.setValue(v)
            self.sliderMoved.emit(v)
        super().mousePressEvent(e)


class _VideoArea(QWidget):
    """Paints frames from a QVideoSink with QPainter.

    QVideoWidget is avoided on purpose: on Wayland it creates a native child
    surface and switches the whole top-level window to RHI/OpenGL composition,
    which makes the window decoration flicker (black blocks in the titlebar).
    Painting frames ourselves keeps the window a plain raster surface.
    """

    double_clicked = Signal()
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self._img = QImage()
        self._subtitle = ""
        self.show_subtitles = False
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def _on_frame(self, frame: QVideoFrame):
        if not frame.isValid():
            return
        self._img = frame.toImage()
        self._subtitle = frame.subtitleText() if self.show_subtitles else ""
        self.update()

    def clear(self):
        self._img = QImage()
        self._subtitle = ""
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.GlobalColor.black)
        if self._img.isNull():
            return
        size = self._img.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect(QPoint((self.width() - size.width()) // 2, (self.height() - size.height()) // 2), size)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, size != self._img.size())
        p.drawImage(target, self._img)
        if self._subtitle:
            self._draw_subtitle(p, target)

    def _draw_subtitle(self, p: QPainter, video: QRect):
        f = QFont(self.font())
        f.setPixelSize(max(14, video.height() // 22))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        fm = p.fontMetrics()
        box_w = int(video.width() * 0.86)
        text_rect = fm.boundingRect(QRect(0, 0, box_w, video.height()),
                                    Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, self._subtitle)
        pad = f.pixelSize() // 3
        r = text_rect.adjusted(-pad * 2, -pad, pad * 2, pad)
        r.moveCenter(QPoint(video.center().x(), 0))
        r.moveBottom(video.bottom() - video.height() // 14)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor("#ffffff"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._subtitle)

    def mouseDoubleClickEvent(self, e):
        self.double_clicked.emit()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class Player(QFrame):
    ended = Signal()
    request_prev = Signal()
    request_next = Signal()
    position_changed = Signal(float, float)  # seconds, duration

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setObjectName("Player")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._lesson_id: str | None = None
        self._resume_at = 0.0
        self._seeking = False
        self._fs = False
        self._quality = 1080

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(settings.volume)
        self.player.setAudioOutput(self.audio)
        self.player.setPlaybackRate(settings.speed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.area = _VideoArea()
        self.area.setMinimumHeight(160)
        stack = QVBoxLayout(self.area)
        stack.setContentsMargins(0, 0, 0, 0)
        self.player.setVideoSink(self.area.sink)

        self.overlay = QWidget()
        self.overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        ol = QVBoxLayout(self.overlay)
        ol.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spinner = Spinner(40)
        ol.addWidget(self.spinner, 0, Qt.AlignmentFlag.AlignCenter)
        self.message = label("", "PlayerOverlay", wrap=True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setMaximumWidth(520)
        ol.addWidget(self.message, 0, Qt.AlignmentFlag.AlignCenter)
        stack.addWidget(self.overlay)
        lay.addWidget(self.area, 1)

        # ---- controls
        self.controls = QFrame(objectName="PlayerControls")
        cl = QVBoxLayout(self.controls)
        cl.setContentsMargins(12, 6, 12, 8)
        cl.setSpacing(2)
        self.seek = SeekSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(0, 0)
        self.seek.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.seek.sliderReleased.connect(self._seek_release)
        self.seek.sliderMoved.connect(self._seek_move)
        cl.addWidget(self.seek)

        row = QHBoxLayout()
        row.setSpacing(2)
        C = "#d6dae4"
        self.prev_btn = tool("prev", "Previous lesson (Shift+P)", C, 18)
        self.back_btn = tool("rewind", "Back 10s (J)", C, 18)
        self.play_btn = tool("play", "Play/Pause (Space)", "#ffffff", 22)
        self.fwd_btn = tool("forward", "Forward 10s (L)", C, 18)
        self.next_btn = tool("next", "Next lesson (Shift+N)", C, 18)
        self.prev_btn.clicked.connect(self.request_prev)
        self.next_btn.clicked.connect(self.request_next)
        self.back_btn.clicked.connect(lambda: self.skip(-10))
        self.fwd_btn.clicked.connect(lambda: self.skip(10))
        self.play_btn.clicked.connect(self.toggle)
        for b in (self.prev_btn, self.back_btn, self.play_btn, self.fwd_btn, self.next_btn):
            row.addWidget(b)
        row.addSpacing(8)
        self.time = label("0:00 / 0:00", "TimeLabel")
        row.addWidget(self.time)
        row.addStretch(1)
        self.source_chip = label("", "TimeLabel")
        row.addWidget(self.source_chip)
        row.addSpacing(6)

        self.speed_btn = QToolButton()
        self.speed_btn.setText(self._speed_text(settings.speed))
        self.speed_btn.setToolTip("Playback speed")
        self.speed_btn.setStyleSheet("color:#d6dae4; font-weight:700; padding:4px 8px;")
        self.speed_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.speed_menu = QMenu(self)
        grp = QActionGroup(self)
        for s in SPEEDS:
            a = QAction(self._speed_text(s), self, checkable=True)
            a.setChecked(abs(s - settings.speed) < 1e-3)
            a.triggered.connect(lambda _=False, s=s: self.set_speed(s))
            grp.addAction(a)
            self.speed_menu.addAction(a)
        self.speed_btn.setMenu(self.speed_menu)
        row.addWidget(self.speed_btn)

        self.cc_btn = tool("captions", "Subtitles", C, 18)
        self.cc_btn.setCheckable(True)
        self.cc_btn.toggled.connect(self._toggle_cc)
        self.cc_btn.hide()
        row.addWidget(self.cc_btn)

        self.vol_btn = tool("volume", "Mute (M)", C, 18)
        self.vol_btn.clicked.connect(self.toggle_mute)
        row.addWidget(self.vol_btn)
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(settings.volume * 100))
        self.vol.setFixedWidth(90)
        self.vol.valueChanged.connect(self._set_volume)
        row.addWidget(self.vol)
        self.fs_btn = tool("fullscreen", "Fullscreen (F)", C, 18)
        self.fs_btn.clicked.connect(self.toggle_fullscreen)
        row.addWidget(self.fs_btn)
        cl.addLayout(row)
        lay.addWidget(self.controls)

        self.area.double_clicked.connect(self.toggle_fullscreen)
        self.area.clicked.connect(self.toggle)

        # ---- player signals
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_error)
        self.player.tracksChanged.connect(self._on_tracks)

        self._save_timer = QTimer(self, interval=5000, timeout=self._save_position)
        self._hide_timer = QTimer(self, singleShot=True, interval=2500, timeout=self._autohide)
        self.setMouseTracking(True)
        self.area.setMouseTracking(True)

        self._shortcuts()
        self.show_message("Select a lesson to start watching")

    # ---- shortcuts

    def _shortcuts(self):
        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut

        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.setContext(ctx)
            s.activated.connect(fn)

        sc(Qt.Key.Key_Space, self.toggle)
        sc(Qt.Key.Key_K, self.toggle)
        sc(Qt.Key.Key_J, lambda: self.skip(-10))
        sc(Qt.Key.Key_L, lambda: self.skip(10))
        sc(Qt.Key.Key_Left, lambda: self.skip(-5))
        sc(Qt.Key.Key_Right, lambda: self.skip(5))
        sc(Qt.Key.Key_Up, lambda: self.vol.setValue(self.vol.value() + 5))
        sc(Qt.Key.Key_Down, lambda: self.vol.setValue(self.vol.value() - 5))
        sc(Qt.Key.Key_F, self.toggle_fullscreen)
        sc(Qt.Key.Key_M, self.toggle_mute)
        sc(Qt.Key.Key_Escape, lambda: self._fs and self.toggle_fullscreen())
        sc("Shift+N", self.request_next)
        sc("Shift+P", self.request_prev)
        sc("Shift+>", lambda: self._step_speed(1))
        sc("Shift+<", lambda: self._step_speed(-1))

    # ---- public API

    def show_message(self, text: str, busy: bool = False):
        self.message.setText(text)
        self.message.setVisible(bool(text))
        self.spinner.setVisible(busy)
        self.overlay.setVisible(bool(text) or busy)

    def load(self, lesson_id: str, url: QUrl, source_label: str, quality: int, autoplay: bool = True):
        self._save_position()
        self._lesson_id = lesson_id
        self._quality = quality
        pos = self.settings.position(lesson_id)
        self._resume_at = pos if pos > 5 else 0.0
        self.source_chip.setText(source_label)
        self.cc_btn.hide()
        self.cc_btn.setChecked(False)
        self.area.clear()
        self.show_message("", busy=True)
        self.player.setSource(url)
        if autoplay:
            self.player.play()
        self.setFocus()

    def stop(self):
        self._save_position()
        self.player.stop()
        self.player.setSource(QUrl())
        self.area.clear()
        self._lesson_id = None

    def toggle(self):
        if self.player.source().isEmpty():
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def skip(self, secs: float):
        if self.player.isSeekable():
            p = max(0, self.player.position() + int(secs * 1000))
            self.player.setPosition(min(p, max(0, self.player.duration() - 500)))

    def set_speed(self, s: float):
        self.player.setPlaybackRate(s)
        self.settings.speed = s
        self.speed_btn.setText(self._speed_text(s))
        for a in self.speed_menu.actions():
            a.setChecked(a.text() == self._speed_text(s))

    def _step_speed(self, d: int):
        cur = min(range(len(SPEEDS)), key=lambda i: abs(SPEEDS[i] - self.player.playbackRate()))
        self.set_speed(SPEEDS[max(0, min(len(SPEEDS) - 1, cur + d))])

    def toggle_mute(self):
        self.audio.setMuted(not self.audio.isMuted())
        self.vol_btn.setIcon(icons.icon("mute" if self.audio.isMuted() else "volume", "#d6dae4", active=theme.TEXT))

    def toggle_fullscreen(self):
        win = self.window()
        if not self._fs:
            self._fs = True
            self._restore = (self.parentWidget(), self.parentWidget().layout().indexOf(self)
                             if self.parentWidget() and self.parentWidget().layout() else -1)
            self._was_max = win.isMaximized()
            self.setParent(None)
            self.setWindowFlag(Qt.WindowType.Window, True)
            self.showFullScreen()
            self.fs_btn.setIcon(icons.icon("exit-fullscreen", "#d6dae4", active=theme.TEXT))
            self._hide_timer.start()
        else:
            self._fs = False
            parent, idx = self._restore
            self.setWindowFlag(Qt.WindowType.Window, False)
            self.showNormal()
            if parent is not None and parent.layout() is not None:
                parent.layout().insertWidget(max(0, idx), self, 1)
            self.controls.show()
            self.unsetCursor()
            self.show()
            self.fs_btn.setIcon(icons.icon("fullscreen", "#d6dae4", active=theme.TEXT))
        self.setFocus()

    # ---- internals

    @staticmethod
    def _speed_text(s: float) -> str:
        return f"{s:g}×"

    def _set_volume(self, v: int):
        self.audio.setVolume(v / 100)
        self.settings.volume = v / 100
        if self.audio.isMuted() and v:
            self.toggle_mute()

    def _seek_move(self, v: int):
        self._update_time(v, self.player.duration())

    def _seek_release(self):
        self._seeking = False
        self.player.setPosition(self.seek.value())

    def _on_position(self, ms: int):
        if not self._seeking:
            self.seek.setValue(ms)
        self._update_time(ms, self.player.duration())
        dur = self.player.duration()
        if dur:
            self.position_changed.emit(ms / 1000, dur / 1000)

    def _on_duration(self, ms: int):
        self.seek.setRange(0, ms)
        self._update_time(self.player.position(), ms)

    def _update_time(self, pos, dur):
        self.time.setText(f"{format_duration(pos / 1000)} / {format_duration(dur / 1000)}")

    def _on_state(self, st):
        playing = st == QMediaPlayer.PlaybackState.PlayingState
        self.play_btn.setIcon(icons.icon("pause" if playing else "play", "#ffffff", active="#ffffff"))
        if playing:
            self._save_timer.start()
            if self._fs:
                self._hide_timer.start()
        else:
            self._save_timer.stop()
            self._save_position()
            self.controls.show()
            self.unsetCursor()

    def _on_status(self, st):
        S = QMediaPlayer.MediaStatus
        if st in (S.LoadingMedia, S.StalledMedia, S.BufferingMedia):
            if st != S.BufferingMedia or self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.show_message("", busy=True)
        elif st in (S.LoadedMedia, S.BufferedMedia):
            self.show_message("")
            if self._resume_at:
                dur = self.player.duration() / 1000
                if not dur or self._resume_at < dur - 10:
                    self.player.setPosition(int(self._resume_at * 1000))
                self._resume_at = 0
        elif st == S.EndOfMedia:
            if self._lesson_id:
                self.settings.set_position(self._lesson_id, 0)
                self.settings.set_watched(self._lesson_id)
            self.ended.emit()
        elif st == S.InvalidMedia:
            self.show_message("This video could not be played.")

    def _on_error(self, err, text):
        if err != QMediaPlayer.Error.NoError:
            self.show_message(f"Playback error: {text or err.name}")

    def _on_tracks(self):
        # HLS master playlists expose every rendition: pick the best within quality pref.
        tracks = self.player.videoTracks()
        if len(tracks) > 1:
            best, best_h = -1, -1
            for i, md in enumerate(tracks):
                res = md.value(QMediaMetaData.Key.Resolution)
                h = res.height() if res is not None and hasattr(res, "height") else 0
                if best_h < h <= self._quality or (best == -1 and h > best_h):
                    best, best_h = i, h
            if best >= 0 and best != self.player.activeVideoTrack():
                self.player.setActiveVideoTrack(best)
        subs = self.player.subtitleTracks()
        self.cc_btn.setVisible(bool(subs))
        if subs and not self.cc_btn.isChecked():
            self.player.setActiveSubtitleTrack(-1)

    def _toggle_cc(self, on: bool):
        self.area.show_subtitles = on
        self.player.setActiveSubtitleTrack(0 if on and self.player.subtitleTracks() else -1)
        self.cc_btn.setIcon(icons.icon("captions", theme.ACCENT if on else "#d6dae4", active=theme.TEXT))

    def _save_position(self):
        if self._lesson_id and self.player.duration() > 0:
            pos = self.player.position() / 1000
            dur = self.player.duration() / 1000
            if pos > dur - 15:
                self.settings.set_position(self._lesson_id, 0)
                if dur > 0 and pos / dur > 0.9:
                    self.settings.set_watched(self._lesson_id)
            elif pos > 5:
                self.settings.set_position(self._lesson_id, pos)

    # ---- autohide controls in fullscreen

    def _autohide(self):
        if self._fs and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.controls.hide()
            self.setCursor(Qt.CursorShape.BlankCursor)

    def mouseMoveEvent(self, e):
        self._wake()
        super().mouseMoveEvent(e)

    def event(self, e):
        if e.type() in (QEvent.Type.HoverMove, QEvent.Type.MouseMove):
            self._wake()
        return super().event(e)

    def _wake(self):
        if self._fs:
            self.controls.show()
            self.unsetCursor()
            self._hide_timer.start()

    def closeEvent(self, e):
        if self._fs:
            e.ignore()
            self.toggle_fullscreen()
            return
        super().closeEvent(e)
