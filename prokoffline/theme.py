"""Dark, modern look: palette + stylesheet."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

BG = "#0d0f13"
SIDEBAR = "#111318"
SURFACE = "#161920"
SURFACE_2 = "#1c2029"
SURFACE_3 = "#242936"
BORDER = "#252a35"
BORDER_STRONG = "#323846"
TEXT = "#e9ebf1"
TEXT_2 = "#a4abbb"
MUTED = "#6c7385"
ACCENT = "#ff6a45"
ACCENT_HOVER = "#ff8463"
ACCENT_PRESS = "#e85a37"
ACCENT_SOFT = "rgba(255,106,69,0.14)"
SUCCESS = "#3ecf8e"
DANGER = "#ff5b6e"
WARNING = "#f5b84a"

QSS = f"""
* {{
    outline: none;
}}
QWidget {{
    color: {TEXT};
    font-size: 10pt;
}}
QMainWindow, #Shell, #Page {{
    background: {BG};
}}
QToolTip {{
    background: {SURFACE_3}; color: {TEXT}; border: 1px solid {BORDER_STRONG};
    border-radius: 6px; padding: 5px 8px;
}}

/* ---------- sidebar ---------- */
#Sidebar {{
    background: {SIDEBAR};
    border-right: 1px solid {BORDER};
}}
#Brand {{ font-size: 13pt; font-weight: 700; letter-spacing: 0.2px; }}
#BrandSub {{ color: {MUTED}; font-size: 8.5pt; }}
#NavButton {{
    text-align: left; padding: 9px 12px; border: none; border-radius: 9px;
    color: {TEXT_2}; font-weight: 500; background: transparent;
}}
#NavButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
#NavButton:checked {{ background: {ACCENT_SOFT}; color: {ACCENT}; }}
#Badge {{
    background: {ACCENT}; color: white; border-radius: 9px; padding: 0 6px;
    font-size: 8pt; font-weight: 700; min-height: 18px;
}}
#UserCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}
#UserName {{ font-weight: 600; }}
#Avatar {{
    background: {ACCENT}; color: white; border-radius: 17px; font-weight: 700;
}}

/* ---------- typography ---------- */
#H1 {{ font-size: 21pt; font-weight: 700; }}
#H2 {{ font-size: 15pt; font-weight: 700; }}
#H3 {{ font-size: 11.5pt; font-weight: 650; }}
#Muted {{ color: {MUTED}; }}
#Secondary {{ color: {TEXT_2}; }}
#Eyebrow {{ color: {ACCENT}; font-size: 8.5pt; font-weight: 700; letter-spacing: 1px; }}
#Error {{ color: {DANGER}; }}
#Chip {{
    background: {SURFACE_2}; color: {TEXT_2}; border: 1px solid {BORDER};
    border-radius: 10px; padding: 2px 9px; font-size: 8.5pt; font-weight: 600;
}}
#ChipAccent {{
    background: {ACCENT_SOFT}; color: {ACCENT}; border-radius: 10px;
    padding: 2px 9px; font-size: 8.5pt; font-weight: 700;
}}
#ChipSuccess {{
    background: rgba(62,207,142,0.13); color: {SUCCESS}; border-radius: 10px;
    padding: 2px 9px; font-size: 8.5pt; font-weight: 700;
}}

/* ---------- buttons ---------- */
QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 9px;
    padding: 8px 14px; font-weight: 600; color: {TEXT};
}}
QPushButton:hover {{ background: {SURFACE_3}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {MUTED}; background: {SURFACE}; border-color: {BORDER}; }}
QPushButton#Primary {{
    background: {ACCENT}; border: 1px solid {ACCENT}; color: white;
}}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#Primary:pressed {{ background: {ACCENT_PRESS}; }}
QPushButton#Primary:disabled {{ background: #6b3a2e; border-color: #6b3a2e; color: #d9c2bb; }}
QPushButton#Ghost {{ background: transparent; border: 1px solid transparent; color: {TEXT_2}; }}
QPushButton#Ghost:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#Link {{
    background: transparent; border: none; color: {ACCENT}; padding: 2px; font-weight: 600;
}}
QPushButton#Link:hover {{ color: {ACCENT_HOVER}; text-decoration: underline; }}
QToolButton {{
    background: transparent; border: none; border-radius: 8px; padding: 5px;
}}
QToolButton:hover {{ background: {SURFACE_3}; }}
QToolButton:pressed {{ background: {BORDER_STRONG}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QComboBox {{
    background: {SURFACE}; border: 1px solid {BORDER_STRONG}; border-radius: 9px;
    padding: 9px 12px; selection-background-color: {ACCENT};
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit#Search {{ padding-left: 34px; border-radius: 18px; background: {SURFACE}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 8px;
    selection-background-color: {ACCENT_SOFT}; selection-color: {ACCENT}; padding: 4px;
}}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 5px; border: 1px solid {BORDER_STRONG};
    background: {SURFACE};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url(%CHECK%); }}

/* ---------- menus ---------- */
QMenu {{
    background: {SURFACE_2}; border: 1px solid {BORDER_STRONG}; border-radius: 10px; padding: 6px;
}}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT}; }}
QMenu::item:checked {{ color: {ACCENT}; font-weight: 700; }}
QMenu::indicator {{ width: 0; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}

/* ---------- scrollbars ---------- */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {SURFACE_3}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {BORDER_STRONG}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {SURFACE_3}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---------- progress ---------- */
QProgressBar {{
    background: {SURFACE_3}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px;
    text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QProgressBar#Success::chunk {{ background: {SUCCESS}; }}

/* ---------- sliders ---------- */
QSlider::groove:horizontal {{ height: 4px; background: rgba(255,255,255,0.18); border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: white; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: {ACCENT_HOVER}; }}

/* ---------- cards ---------- */
#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
#CourseCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
#CourseCard[hover="true"] {{ border: 1px solid {BORDER_STRONG}; background: {SURFACE_2}; }}
#LoginCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 20px; }}

/* ---------- course page ---------- */
#LessonPanel {{ background: {SIDEBAR}; border-left: 1px solid {BORDER}; }}
#SectionHeader {{ color: {MUTED}; font-size: 8.5pt; font-weight: 700; letter-spacing: 0.8px; }}
#LessonRow {{ border-radius: 10px; background: transparent; }}
#LessonRow[hover="true"] {{ background: {SURFACE_2}; }}
#LessonRow[selected="true"] {{ background: {ACCENT_SOFT}; }}
#LessonNum {{ color: {MUTED}; font-weight: 700; font-size: 9pt; }}
#LessonTitle {{ font-weight: 550; }}
#LessonRow[selected="true"] #LessonTitle {{ color: {ACCENT}; }}
#LessonMeta {{ color: {MUTED}; font-size: 8.5pt; }}
#AttachmentRow {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 11px; }}
QTextBrowser {{
    background: transparent; border: none; color: {TEXT_2}; font-size: 10.5pt;
    selection-background-color: {ACCENT};
}}

/* ---------- player ---------- */
#Player {{ background: #000; border-radius: 0; }}
#PlayerControls {{ background: #07080b; }}
#PlayerControls QToolButton {{ padding: 6px; }}
#TimeLabel {{ color: #c9ceda; font-size: 9pt; font-feature-settings: "tnum"; }}
#PlayerOverlay {{ color: #c9ceda; font-size: 11pt; background: transparent; }}

/* ---------- downloads ---------- */
#DownloadRow {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}

QSplitter::handle {{ background: {BORDER}; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    c = QColor
    pal.setColor(QPalette.ColorRole.Window, c(BG))
    pal.setColor(QPalette.ColorRole.WindowText, c(TEXT))
    pal.setColor(QPalette.ColorRole.Base, c(SURFACE))
    pal.setColor(QPalette.ColorRole.AlternateBase, c(SURFACE_2))
    pal.setColor(QPalette.ColorRole.Text, c(TEXT))
    pal.setColor(QPalette.ColorRole.Button, c(SURFACE_2))
    pal.setColor(QPalette.ColorRole.ButtonText, c(TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, c(ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, c("#ffffff"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, c(SURFACE_3))
    pal.setColor(QPalette.ColorRole.ToolTipText, c(TEXT))
    pal.setColor(QPalette.ColorRole.PlaceholderText, c(MUTED))
    pal.setColor(QPalette.ColorRole.Link, c(ACCENT))
    app.setPalette(pal)

    families = set(QFontDatabase.families())
    for fam in ("Inter", "Inter Variable", "Geist", "SF Pro Text", "Segoe UI Variable", "Cantarell", "Noto Sans"):
        if fam in families:
            f = QFont(fam, 10)
            f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
            app.setFont(f)
            break
    from . import icons
    from .paths import cache_dir

    check = cache_dir() / "check.svg"
    check.write_bytes(icons.svg("check", "#ffffff"))
    app.setStyleSheet(QSS.replace("%CHECK%", check.as_posix()))
