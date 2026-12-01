"""Main window: sidebar navigation + pages."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .. import APP_NAME, icons, theme
from ..api import AuthRequired, Course, OfflineError, ProkoClient, User
from ..downloads import DownloadManager
from ..images import ImageLoader, rounded
from ..library import Library
from ..paths import session_file
from ..settings import Settings
from ..workers import run_async
from .course_view import CourseView
from .downloads_view import DownloadsView
from .library_view import LibraryView
from .login import LoginView
from .settings_view import SettingsView
from .widgets import label, tool


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setIcon(icons.icon(icon_name, theme.TEXT_2, active=theme.ACCENT))
        self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.badge = QLabel(self, objectName="Badge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.hide()

    def set_badge(self, n: int):
        self.badge.setText(str(n))
        self.badge.setVisible(n > 0)
        self.badge.adjustSize()
        self._place()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place()

    def _place(self):
        b = self.badge
        b.move(self.width() - b.width() - 10, (self.height() - b.height()) // 2)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1400, 880)
        self.setMinimumSize(1000, 640)

        self.settings = Settings()
        self.client = ProkoClient(session_file())
        self.library = Library(self.settings.library_dir)
        self.images = ImageLoader()
        self.downloads = DownloadManager(self.client, self.library, self.settings)
        self.user: User | None = None
        self.online = False
        self.courses: list[Course] = []

        self.root = QStackedWidget()
        self.setCentralWidget(self.root)

        # ---- login
        self.login = LoginView(self.client)
        self.login.logged_in.connect(self._on_login)
        self.login.go_offline.connect(self._enter_offline)
        self.root.addWidget(self.login)

        # ---- shell
        shell = QWidget(objectName="Shell")
        sl = QHBoxLayout(shell)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        sl.addWidget(self._sidebar())
        self.pages = QStackedWidget()
        sl.addWidget(self.pages, 1)

        self.library_view = LibraryView(self.images, self.library)
        self.library_view.open_course.connect(self._open_course)
        self.library_view.refresh_requested.connect(self._refresh)
        self.course_view = CourseView(self.client, self.library, self.downloads, self.settings)
        self.course_view.back.connect(lambda: self._nav(0))
        self.course_view.course_updated.connect(self._course_updated)
        self.downloads_view = DownloadsView(self.downloads)
        self.settings_view = SettingsView(self.settings)
        self.settings_view.sign_out.connect(self._sign_out)
        self.settings_view.library_moved.connect(self._library_moved)
        for p in (self.library_view, self.downloads_view, self.settings_view, self.course_view):
            self.pages.addWidget(p)
        self.root.addWidget(shell)

        self.downloads.counts_changed.connect(self.nav_downloads.set_badge)
        self.downloads.finished.connect(self._download_finished)

        QShortcut(QKeySequence("Ctrl+1"), self, lambda: self._nav(0))
        QShortcut(QKeySequence("Ctrl+2"), self, lambda: self._nav(1))
        QShortcut(QKeySequence("Ctrl+,"), self, lambda: self._nav(2))
        QShortcut(QKeySequence("Ctrl+R"), self, self._refresh)

        g = self.settings.geometry()
        if g is not None:
            self.restoreGeometry(g)
        self._startup()

    # ---- sidebar

    def _sidebar(self) -> QWidget:
        bar = QFrame(objectName="Sidebar")
        bar.setFixedWidth(240)
        lay = QVBoxLayout(bar)
        lay.setContentsMargins(16, 22, 16, 16)
        lay.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.pixmap("brush", theme.ACCENT, 26))
        brand.addWidget(logo)
        bcol = QVBoxLayout()
        bcol.setSpacing(0)
        bcol.addWidget(label("Proko Offline", "Brand"))
        bcol.addWidget(label("your courses, anywhere", "BrandSub"))
        brand.addLayout(bcol, 1)
        lay.addLayout(brand)
        lay.addSpacing(24)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_library = NavButton("  My courses", "library")
        self.nav_downloads = NavButton("  Downloads", "downloads")
        self.nav_settings = NavButton("  Settings", "settings")
        for i, b in enumerate((self.nav_library, self.nav_downloads, self.nav_settings)):
            self.nav_group.addButton(b, i)
            lay.addWidget(b)
        self.nav_group.idClicked.connect(self._nav)
        self.nav_library.setChecked(True)
        lay.addStretch(1)

        self.conn = QLabel()
        self.conn.setObjectName("Muted")
        lay.addWidget(self.conn)
        lay.addSpacing(8)

        card = QFrame(objectName="UserCard")
        cl = QHBoxLayout(card)
        cl.setContentsMargins(10, 10, 6, 10)
        cl.setSpacing(10)
        self.avatar = QLabel(objectName="Avatar")
        self.avatar.setFixedSize(34, 34)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(self.avatar)
        ucol = QVBoxLayout()
        ucol.setSpacing(0)
        self.user_name = label("", "UserName")
        self.user_sub = label("", "Muted")
        ucol.addWidget(self.user_name)
        ucol.addWidget(self.user_sub)
        cl.addLayout(ucol, 1)
        self.signout_btn = tool("logout", "Sign out", theme.MUTED, 17)
        self.signout_btn.clicked.connect(self._sign_out)
        cl.addWidget(self.signout_btn)
        lay.addWidget(card)
        return bar

    def _nav(self, idx: int):
        if idx < 3:
            self.nav_group.button(idx).setChecked(True)
        if idx == 0:
            self.library_view.refresh_states()
        self.pages.setCurrentIndex(idx)

    def _set_conn(self, online: bool):
        self.online = online
        col = theme.SUCCESS if online else theme.WARNING
        self.conn.setText(f'<span style="color:{col}">●</span>&nbsp; '
                          + ("Connected to proko.com" if online else "Offline mode"))
        self.course_view.set_online(online)

    def _set_user(self, user: User | None):
        self.user = user
        if user:
            self.user_name.setText(user.name or user.username)
            self.user_sub.setText(f"@{user.username}" if user.username else "")
            self.avatar.setText((user.name or user.username or "?")[:1].upper())
            self.settings_view.set_account(f"Signed in as {user.name} (@{user.username})")
            if user.avatar:
                self.images.load(user.avatar, self._set_avatar)
        else:
            self.user_name.setText("Offline")
            self.user_sub.setText("not signed in")
            self.avatar.setText("•")
            self.avatar.setPixmap(icons.pixmap("offline", "#ffffff", 16))
            self.settings_view.set_account("Not signed in")

    def _set_avatar(self, img: QImage):
        self.avatar.setPixmap(rounded(img, 34, 34, 17, self.devicePixelRatioF()))
        self.avatar.setStyleSheet("background: transparent;")

    # ---- startup / auth flow

    def _startup(self):
        offline_courses = self.library.load_courses()
        self.login.set_offline_available(bool(offline_courses))
        if not self.client.has_session():
            self.root.setCurrentIndex(0)
            return
        # optimistic: show the shell with cached content while we validate
        self.root.setCurrentIndex(1)
        self._set_user(None)
        self.user_name.setText("Connecting…")
        self.library_view.set_loading()
        run_async(lambda: self.client.current_user(force=True), self._on_login, self._startup_failed)

    def _startup_failed(self, e: Exception):
        if isinstance(e, OfflineError):
            self._enter_offline()
        else:
            self.root.setCurrentIndex(0)
            self.login.reset("Your session expired — please sign in again." if isinstance(e, AuthRequired) else str(e))

    def _on_login(self, user: User):
        self._set_user(user)
        self._set_conn(True)
        self.root.setCurrentIndex(1)
        self._nav(0)
        self._refresh()

    def _enter_offline(self):
        self._set_user(None)
        self._set_conn(False)
        self.root.setCurrentIndex(1)
        self._nav(0)
        self.courses = self.library.load_courses()
        self.library_view.set_courses(self.courses, offline=True)

    def _refresh(self):
        if not self.client.has_session():
            self.root.setCurrentIndex(0)
            return
        self.library_view.set_loading()
        run_async(self.client.my_courses, self._courses_loaded, self._courses_failed)

    def _courses_loaded(self, courses: list[Course]):
        self._set_conn(True)
        # merge any cached lesson data so offline counts show immediately
        merged = []
        for c in courses:
            cached = self.library.load_course(c)
            if cached and cached.has_content:
                c.lessons, c.attachments = cached.lessons, cached.attachments
            merged.append(c)
        self.courses = merged
        self.library_view.set_courses(merged)
        # make covers available offline for downloaded courses
        from ..api import image_url
        for c in merged:
            if self.library.course_dir(c).exists():
                self.images.save_copy(image_url("course/cover_image", c.cover, "800x450x1"),
                                      self.library.cover_path(c))
        # background-load lesson lists for accurate counts
        for c in merged:
            if not c.has_content:
                run_async(lambda c=c: self.client.load_content(c), self._course_updated, lambda e: None)

    def _courses_failed(self, e: Exception):
        if isinstance(e, AuthRequired):
            self.root.setCurrentIndex(0)
            self.login.reset("Your session expired — please sign in again.")
        elif isinstance(e, OfflineError):
            self._enter_offline()
        else:
            self.library_view.set_error("Couldn't load your courses", str(e))

    def _course_updated(self, course: Course):
        for i, c in enumerate(self.courses):
            if c.id == course.id:
                self.courses[i] = course
        self.library_view.update_course(course)

    def _open_course(self, course: Course):
        self.course_view.open(course, self.online)
        self.nav_group.setExclusive(False)
        for b in self.nav_group.buttons():
            b.setChecked(False)
        self.nav_group.setExclusive(True)
        self.pages.setCurrentWidget(self.course_view)

    def _download_finished(self, item):
        if self.pages.currentWidget() is self.library_view:
            self.library_view.update_course(item.course)

    def _library_moved(self):
        self.library.set_root(self.settings.library_dir)
        self.library_view.refresh_states()

    def _sign_out(self):
        if self.downloads.active_count():
            r = QMessageBox.question(self, "Sign out", "Downloads are in progress. Cancel them and sign out?")
            if r != QMessageBox.StandardButton.Yes:
                return
            self.downloads.cancel_all()
        self.course_view.player.stop()
        run_async(self.client.logout)
        self._set_user(None)
        self.login.set_offline_available(bool(self.library.load_courses()))
        self.login.reset()
        self.root.setCurrentIndex(0)

    def closeEvent(self, e: QCloseEvent):
        if self.downloads.active_count():
            r = QMessageBox.question(
                self, "Quit", f"{self.downloads.active_count()} download(s) are still running. Quit anyway?\n"
                              "Partial downloads resume next time you start them.")
            if r != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.downloads.cancel_all()
        self.course_view.player.stop()
        self.settings.set_geometry(self.saveGeometry())
        super().closeEvent(e)
