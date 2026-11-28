"""Reusable widgets: application icons, cards, status pills, responsive grid, toasts."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
                               QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from ui import theme
from ui.components import icons


# ------------------------------------------------------------------ format ----
def human_size(n: int | float | None) -> str:
    if not n:
        return "—"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def human_speed(bps: float) -> str:
    return f"{human_size(bps)}/s" if bps > 0 else "—"


def human_eta(sec: float | None) -> str:
    if sec is None:
        return "—"
    sec = int(sec)
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m {sec % 60:02d}s"
    return f"{sec // 3600}h {(sec % 3600) // 60:02d}m"


def relative_time(iso: str) -> str:
    if not iso:
        return ""
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    d = (datetime.now(timezone.utc) - t).total_seconds()
    if d < 60:
        return "just now"
    if d < 3600:
        return f"{int(d // 60)} min ago"
    if d < 86400:
        return f"{int(d // 3600)} h ago"
    if d < 86400 * 30:
        return f"{int(d // 86400)} d ago"
    return t.astimezone().strftime("%b %d, %Y")


# ------------------------------------------------------------------- icons ----
@lru_cache(maxsize=128)
def rounded_pixmap(path: str, size: int, radius_ratio: float = 0.22, dpr: float = 2.0) -> QPixmap:
    px = int(size * dpr)
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    src = QPixmap(path) if path else QPixmap()
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, px, px), px * radius_ratio, px * radius_ratio)
    p.setClipPath(clip)
    if src.isNull():
        pal = theme.current()
        p.fillPath(clip, QColor(pal.chip_bg))
    else:
        s = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((px - s.width()) // 2, (px - s.height()) // 2, s)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class AppIcon(QLabel):
    def __init__(self, path: Path | None, size: int = 56, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setPixmap(rounded_pixmap(str(path) if path else "", size))


class Pill(QLabel):
    """Small rounded status label."""

    def __init__(self, text: str = "", kind: str = "muted", parent=None):
        super().__init__(parent)
        self.set(text, kind)

    def set(self, text: str, kind: str = "muted") -> None:
        c = theme.status_color(kind)
        col = QColor(c)
        bg = f"rgba({col.red()},{col.green()},{col.blue()},0.14)"
        self.setText(text)
        self.setStyleSheet(f"QLabel {{ color: {c}; background: {bg}; border-radius: 10px; padding: 3px 9px;"
                           f" font-size: 8.5pt; font-weight: 600; }}")
        self.setVisible(bool(text))


class OsChip(QWidget):
    def __init__(self, os_key: str, state: str, parent=None):
        super().__init__(parent)
        pal = theme.current()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        name = {"windows": "Windows", "macos": "macOS", "android": "Android"}.get(os_key, os_key)
        ic = {"windows": "windows", "macos": "apple", "android": "android"}.get(os_key, "box")
        color = pal.text if state == "available" else pal.muted
        icon_lbl = QLabel()
        icon_lbl.setPixmap(icons.pixmap(ic, color, 13))
        txt = QLabel(name)
        txt.setStyleSheet(f"color: {color}; font-size: 8.5pt;" + ("" if state == "available" else ""))
        lay.addWidget(icon_lbl)
        lay.addWidget(txt)
        tips = {"available": f"Installer published for {name}",
                "not_published": f"No {name} installer has been published yet",
                "unknown": "Checking releases…", "android": "Android application"}
        self.setToolTip(tips.get(state, ""))


def h_line() -> QFrame:
    f = QFrame()
    f.setObjectName("Divider")
    return f


def label(text: str, obj: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if obj:
        lbl.setObjectName(obj)
    lbl.setWordWrap(wrap)
    if wrap:
        lbl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return lbl


def button(text: str, obj: str | None = None, icon_name: str | None = None, on_click=None) -> QPushButton:
    b = QPushButton(text)
    if obj:
        b.setObjectName(obj)
    b.setCursor(Qt.PointingHandCursor)
    if icon_name:
        pal = theme.current()
        color = pal.accent_text if obj == "Primary" else (pal.bad if obj == "Danger" else pal.text)
        b.setIcon(icons.icon(icon_name, color, 16))
        b.setIconSize(QSize(16, 16))
    if on_click:
        b.clicked.connect(on_click)
    return b


def shadow(w: QWidget, blur: int = 28, alpha: int = 70) -> None:
    eff = QGraphicsDropShadowEffect(w)
    eff.setBlurRadius(blur)
    eff.setOffset(0, 6)
    eff.setColor(QColor(0, 0, 0, alpha if theme.current().name == "dark" else alpha // 3))
    w.setGraphicsEffect(eff)


# --------------------------------------------------------------- layouts ----
class FlowGrid(QWidget):
    """Responsive grid: as many columns of at least `min_width` as fit."""

    def __init__(self, min_width: int = 300, spacing: int = 16, parent=None):
        super().__init__(parent)
        self.min_width = min_width
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(spacing)
        self.items: list[QWidget] = []
        self._cols = 0

    def set_items(self, widgets: list[QWidget]) -> None:
        for w in self.items:
            self.grid.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self.items = list(widgets)
        self._cols = 0
        self._relayout()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()

    def _relayout(self) -> None:
        width = max(self.width(), self.min_width)
        cols = max(1, (width + self.grid.spacing()) // (self.min_width + self.grid.spacing()))
        if cols == self._cols and all(self.grid.indexOf(w) >= 0 for w in self.items):
            return
        self._cols = cols
        for w in self.items:
            self.grid.removeWidget(w)
        for i, w in enumerate(self.items):
            self.grid.addWidget(w, i // cols, i % cols)
        for c in range(self.grid.columnCount()):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)


class EmptyState(QFrame):
    def __init__(self, icon_name: str, title: str, text: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        pal = theme.current()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 32, 24, 32)
        lay.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, pal.muted, 34))
        ic.setAlignment(Qt.AlignCenter)
        t = label(title, "SectionTitle")
        t.setAlignment(Qt.AlignCenter)
        s = label(text, "Muted", wrap=True)
        s.setAlignment(Qt.AlignCenter)
        lay.addWidget(ic)
        lay.addWidget(t)
        lay.addWidget(s)


class StatCard(QFrame):
    def __init__(self, icon_name: str, value: str, caption: str, kind: str = "accent", parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(14)
        c = QColor(theme.status_color(kind))
        holder = QLabel()
        holder.setFixedSize(42, 42)
        holder.setAlignment(Qt.AlignCenter)
        holder.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},0.15); border-radius: 12px;")
        holder.setPixmap(icons.pixmap(icon_name, c.name(), 20))
        col = QVBoxLayout()
        col.setSpacing(0)
        self.value = label(value, "StatValue")
        col.addWidget(self.value)
        col.addWidget(label(caption, "Muted"))
        lay.addWidget(holder)
        lay.addLayout(col)
        lay.addStretch(1)


class Toast(QLabel):
    """Transient message in the bottom-right corner of the main window."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setMaximumWidth(420)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade)
        self._fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._fx)
        self._anim = QPropertyAnimation(self._fx, b"opacity", self)
        self._anim.setDuration(250)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def show_message(self, text: str, level: str = "info") -> None:
        pal = theme.current()
        c = {"success": pal.ok, "error": pal.bad, "warning": pal.warn}.get(level, pal.accent)
        self.setStyleSheet(f"QLabel {{ background: {pal.panel}; color: {pal.text}; border: 1px solid {pal.border};"
                           f" border-left: 4px solid {c}; border-radius: 10px; padding: 12px 16px; }}")
        self.setText(text)
        self.adjustSize()
        par = self.parentWidget()
        self.move(par.width() - self.width() - 24, par.height() - self.height() - 24)
        self.show()
        self.raise_()
        self._anim.stop()
        self._fx.setOpacity(1.0)
        self._timer.start(4500 if level != "error" else 8000)

    def _fade(self):
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self.hide)
        self._anim.start()


class ClickableFrame(QFrame):
    clicked = Signal()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)
