"""Sign-in screen: email/password (+2FA), browser sign-in, or cookies.txt import."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .. import icons, theme
from ..api import AuthRequired, MfaRequired, ProkoClient, ProkoError, User
from ..workers import run_async
from .widgets import Spinner, button, label


class LoginView(QWidget):
    logged_in = Signal(object)  # User
    go_offline = Signal()

    def __init__(self, client: ProkoClient, parent=None):
        super().__init__(parent)
        self.client = client
        self._mfa: dict | None = None
        self.setObjectName("Page")

        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame(objectName="LoginCard")
        card.setFixedWidth(420)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(36, 36, 36, 30)
        lay.setSpacing(14)

        logo = QLabel()
        logo.setPixmap(icons.pixmap("brush", theme.ACCENT, 34))
        lay.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
        t = label("Welcome back", "H2")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        sub = label("Sign in with your proko.com account to watch\nand download your courses.", "Muted")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(sub)
        lay.addSpacing(8)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack)

        # -- credentials
        creds = QWidget()
        cl = QVBoxLayout(creds)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(10)
        self.email = QLineEdit(placeholderText="Email")
        self.email.setClearButtonEnabled(True)
        self.password = QLineEdit(placeholderText="Password")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.email.returnPressed.connect(self.password.setFocus)
        self.password.returnPressed.connect(self._submit)
        cl.addWidget(self.email)
        cl.addWidget(self.password)
        self.stack.addWidget(creds)

        # -- 2FA
        mfa = QWidget()
        ml = QVBoxLayout(mfa)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(10)
        ml.addWidget(label("Enter the 6-digit code from your authenticator app.", "Secondary", wrap=True))
        self.otp = QLineEdit(placeholderText="123456", maxLength=8)
        self.otp.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.otp.setStyleSheet("font-size: 16pt; letter-spacing: 6px;")
        self.otp.returnPressed.connect(self._submit)
        ml.addWidget(self.otp)
        self.stack.addWidget(mfa)

        self.error = label("", "Error", wrap=True)
        self.error.hide()
        lay.addWidget(self.error)

        row = QHBoxLayout()
        self.submit = button("Sign in", "Primary")
        self.submit.setMinimumHeight(42)
        self.submit.clicked.connect(self._submit)
        self.spinner = Spinner(22)
        self.spinner.hide()
        row.addWidget(self.submit, 1)
        row.addWidget(self.spinner)
        lay.addLayout(row)

        div = QHBoxLayout()
        for _ in range(2):
            f = QFrame()
            f.setFixedHeight(1)
            f.setStyleSheet(f"background:{theme.BORDER};")
            div.addWidget(f, 1)
            if _ == 0:
                div.addWidget(label("or", "Muted"))
        lay.addLayout(div)

        self.browser_btn = button("Sign in with browser", None, "globe")
        self.browser_btn.setToolTip("Use the real proko.com sign-in page (Google, Apple, …)")
        self.browser_btn.clicked.connect(self._browser_login)
        lay.addWidget(self.browser_btn)
        self.cookies_btn = button("Import cookies.txt", "Ghost", "key", theme.TEXT_2)
        self.cookies_btn.clicked.connect(self._import_cookies)
        lay.addWidget(self.cookies_btn)

        self.offline_btn = button("Continue offline with downloaded courses", "Link")
        self.offline_btn.clicked.connect(self.go_offline)
        self.offline_btn.hide()
        lay.addWidget(self.offline_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        from PySide6.QtWidgets import QSizePolicy
        card.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        self.stack.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        creds.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        mfa.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        outer.addStretch(1)
        outer.addWidget(card, 0, Qt.AlignmentFlag.AlignHCenter)
        foot = label("Your password is sent only to proko.com. The session is stored locally.", "Muted")
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(14)
        outer.addWidget(foot)
        outer.addStretch(1)

    def set_offline_available(self, v: bool):
        self.offline_btn.setVisible(v)

    def reset(self, message: str = ""):
        self._mfa = None
        self.stack.setCurrentIndex(0)
        self.password.clear()
        self.otp.clear()
        self._busy(False)
        self._show_error(message)

    # ---- actions

    def _busy(self, v: bool):
        for w in (self.submit, self.browser_btn, self.cookies_btn, self.email, self.password, self.otp):
            w.setEnabled(not v)
        self.spinner.setVisible(v)
        self.submit.setText("Signing in…" if v else ("Verify" if self._mfa else "Sign in"))

    def _show_error(self, msg: str):
        self.error.setText(msg)
        self.error.setVisible(bool(msg))

    def _submit(self):
        self._show_error("")
        if self._mfa is not None:
            code = self.otp.text().strip()
            if not code:
                return
            self._busy(True)
            mfa = self._mfa
            run_async(lambda: self.client.verify_mfa(mfa, code), self._ok, self._fail)
            return
        email, pw = self.email.text().strip(), self.password.text()
        if not email or not pw:
            self._show_error("Enter your email and password.")
            return
        self._busy(True)
        run_async(lambda: self.client.login(email, pw), self._ok, self._fail)

    def _ok(self, user: User):
        self._busy(False)
        self.password.clear()
        self.logged_in.emit(user)

    def _fail(self, e: Exception):
        if isinstance(e, MfaRequired):
            self._mfa = e.data
            self.stack.setCurrentIndex(1)
            self._busy(False)
            self.otp.setFocus()
            return
        self._busy(False)
        self._show_error(str(e) if isinstance(e, ProkoError) else f"Sign-in failed: {e}")

    def _import_cookies(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import cookies.txt", "", "Cookies (*.txt);;All files (*)")
        if not path:
            return
        self._busy(True)

        def work():
            self.client.import_cookies_file(path)
            return self.client.current_user(force=True)

        run_async(work, self._ok, self._fail)

    def _browser_login(self):
        try:
            dlg = WebLoginDialog(self.client, self)
        except ImportError:
            self._show_error("Qt WebEngine is not installed (python-pyside6 WebEngine module).")
            return
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.user:
            self._ok(dlg.user)


class WebLoginDialog(QDialog):
    """Embedded proko.com in an off-the-record profile; harvests the jwt cookies."""

    def __init__(self, client: ProkoClient, parent=None):
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PySide6.QtWebEngineWidgets import QWebEngineView

        super().__init__(parent)
        self.client = client
        self.user: User | None = None
        self._checking = False
        self.setWindowTitle("Sign in to Proko")
        self.resize(1000, 760)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QFrame()
        bar.setStyleSheet(f"background:{theme.SURFACE}; border-bottom:1px solid {theme.BORDER};")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 10, 16, 10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("globe", theme.ACCENT, 18))
        bl.addWidget(ic)
        self.status = label("Sign in on proko.com (click “Log in”). This window closes automatically.", "Secondary")
        bl.addWidget(self.status, 1)
        lay.addWidget(bar)

        self.profile = QWebEngineProfile(self)  # no storage name => off the record
        self.page = QWebEnginePage(self.profile, self)
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        lay.addWidget(self.view, 1)

        store = self.profile.cookieStore()
        store.cookieAdded.connect(self._cookie)
        self.view.load("https://www.proko.com/")

    def _cookie(self, c):
        domain = c.domain()
        if not domain.lstrip(".").endswith("proko.com"):
            return
        name = bytes(c.name().data()).decode(errors="replace")
        value = bytes(c.value().data()).decode(errors="replace")
        exp = c.expirationDate()
        expires = int(exp.toSecsSinceEpoch()) if exp.isValid() else None
        self.client.set_cookie(name, value, domain or ".proko.com", c.path() or "/", expires, c.isSecure())
        if name == "jwt" and not self._checking:
            self._checking = True
            self.status.setText("Signed in — verifying…")
            run_async(lambda: self.client.current_user(force=True), self._verified, self._not_yet)

    def _verified(self, user: User):
        self.client.save()
        self.user = user
        self.accept()

    def _not_yet(self, e):
        # jwt for a guest session; keep waiting for the real login
        self._checking = False
        self.status.setText("Sign in on proko.com (click “Log in”). This window closes automatically.")

    def done(self, r):
        # make sure the page is torn down before its profile
        self.view.setPage(None)
        self.page.deleteLater()
        super().done(r)
