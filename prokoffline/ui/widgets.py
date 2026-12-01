"""Reusable widgets."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from .. import icons, theme


def label(text: str = "", name: str | None = None, wrap: bool = False, parent=None) -> QLabel:
    l = QLabel(text, parent)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def button(text: str, name: str | None = None, icon_name: str | None = None,
           icon_color: str = theme.TEXT, parent=None) -> QPushButton:
    b = QPushButton(text, parent)
    if name:
        b.setObjectName(name)
    if icon_name:
        b.setIcon(icons.icon(icon_name, icon_color))
        b.setIconSize(QSize(17, 17))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def tool(icon_name: str, tip: str = "", color: str = theme.TEXT_2, size: int = 20,
         parent=None) -> QToolButton:
    b = QToolButton(parent)
    b.setIcon(icons.icon(icon_name, color, active=theme.TEXT))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoRaise(True)
    return b


def set_prop(w: QWidget, name: str, value) -> None:
    if w.property(name) == value:
        return
    w.setProperty(name, value)
    w.style().unpolish(w)
    w.style().polish(w)
    for child in w.findChildren(QWidget):
        child.style().unpolish(child)
        child.style().polish(child)


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {theme.BORDER};")
    return f


class HoverFrame(QFrame):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def enterEvent(self, e):
        set_prop(self, "hover", True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        set_prop(self, "hover", False)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class Spinner(QWidget):
    """Lightweight indeterminate spinner."""

    def __init__(self, size: int = 28, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QTimer

        self._angle = 0
        self.setFixedSize(size, size)
        self._t = QTimer(self, interval=16, timeout=self._tick)

    def showEvent(self, e):
        self._t.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._t.stop()
        super().hideEvent(e)

    def _tick(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(3, 3, -3, -3)
        pen = QPen(QColor(theme.SURFACE_3), 3)
        p.setPen(pen)
        p.drawEllipse(r)
        pen.setColor(QColor(theme.ACCENT))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, -self._angle * 16, 100 * 16)


class Ring(QWidget):
    """Small circular progress indicator."""

    def __init__(self, size: int = 20, parent=None):
        super().__init__(parent)
        self.value = 0.0
        self.setFixedSize(size, size)

    def set_value(self, v: float):
        self.value = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(2, 2, -2, -2)
        pen = QPen(QColor(theme.SURFACE_3), 2.4)
        p.setPen(pen)
        p.drawEllipse(r)
        pen.setColor(QColor(theme.ACCENT))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 90 * 16, int(-self.value * 360 * 16) or -8 * 16)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, theme.MUTED, 44))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title = label(title, "H3")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text = label(text, "Muted", wrap=True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setMaximumWidth(420)
        lay.addWidget(ic)
        lay.addWidget(self.title)
        lay.addWidget(self.text, 0, Qt.AlignmentFlag.AlignHCenter)
        self.actions = QHBoxLayout()
        self.actions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(6)
        lay.addLayout(self.actions)


class FlowLayout(QLayout):
    """Responsive grid: equal-width items, as many columns as fit."""

    def __init__(self, parent=None, min_item_width: int = 280, spacing: int = 20):
        super().__init__(parent)
        self._items = []
        self.min_w = min_item_width
        self.setSpacing(spacing)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        return QSize(self.min_w, 100)

    def _do(self, rect: QRect, test: bool) -> int:
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        sp = self.spacing()
        cols = max(1, (r.width() + sp) // (self.min_w + sp))
        w = (r.width() - sp * (cols - 1)) // cols
        x, y, row_h, col = r.x(), r.y(), 0, 0
        for it in self._items:
            wid = it.widget()
            if wid is not None and wid.isHidden():
                continue
            h = wid.heightForWidth(w) if wid and wid.hasHeightForWidth() else it.sizeHint().height()
            if not test:
                it.setGeometry(QRect(QPoint(x, y), QSize(w, h)))
            row_h = max(row_h, h)
            col += 1
            if col >= cols:
                col, x, y = 0, r.x(), y + row_h + sp
                row_h = 0
            else:
                x += w + sp
        total = y + row_h - rect.y() + m.bottom()
        return total


class Chip(QLabel):
    def __init__(self, text: str, kind: str = "Chip", parent=None):
        super().__init__(text, parent)
        self.setObjectName(kind)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
