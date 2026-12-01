import os
import sys


def main() -> int:
    # Prefer the FFmpeg multimedia backend (HLS streaming support).
    os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")
    os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.ffmpeg*=false;qt.multimedia.*.debug=false")
    os.environ.setdefault("QT_FFMPEG_DEBUG", "0")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from . import APP_ID, APP_NAME, theme

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    # WebEngine (browser sign-in) must be initialised before QApplication.
    try:
        from PySide6 import QtWebEngineWidgets  # noqa: F401
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    except ImportError:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ID)
    app.setDesktopFileName(APP_ID)
    theme.apply(app)

    from PySide6.QtGui import QIcon

    from . import icons
    app.setWindowIcon(QIcon.fromTheme(APP_ID, icons.icon("brush", theme.ACCENT, size=64)))

    from .ui.main_window import MainWindow

    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
