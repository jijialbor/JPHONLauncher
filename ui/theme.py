"""JPHON visual theme (dark by default, optional light). Same accent family as JPHON Manager."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    panel: str
    card: str
    card_hover: str
    border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_text: str
    ok: str
    warn: str
    bad: str
    info: str
    chip_bg: str


DARK = Palette("dark", bg="#0d0e12", panel="#121419", card="#181b22", card_hover="#1f232c", border="#262a35",
               text="#eceef4", muted="#8b90a1", accent="#c084fc", accent_hover="#d8b4fe", accent_text="#16091f",
               ok="#4ade80", warn="#fbbf24", bad="#f87171", info="#60a5fa", chip_bg="#232733")
LIGHT = Palette("light", bg="#f5f6fa", panel="#ffffff", card="#ffffff", card_hover="#f7f5fc", border="#e2e4ec",
                text="#151821", muted="#646b7d", accent="#8b3fd9", accent_hover="#7a2fc8", accent_text="#ffffff",
                ok="#16a34a", warn="#b45309", bad="#dc2626", info="#2563eb", chip_bg="#f0eef6")

_current: Palette = DARK


def current() -> Palette:
    return _current


def set_theme(name: str) -> Palette:
    global _current
    _current = LIGHT if name == "light" else DARK
    return _current


def qss(p: Palette) -> str:
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue", sans-serif;
     font-size: 10pt; color: {p.text}; }}
QMainWindow, QWidget#Root, QWidget#Page, QStackedWidget {{ background: {p.bg}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QWidget#Sidebar {{ background: {p.panel}; border-right: 1px solid {p.border}; }}
QWidget#Header {{ background: {p.bg}; border-bottom: 1px solid {p.border}; }}
QPushButton#Nav {{ text-align: left; padding: 9px 14px; border: none; border-radius: 9px; margin: 1px 10px;
                   color: {p.muted}; background: transparent; font-weight: 500; }}
QPushButton#Nav:hover {{ background: {p.card_hover}; color: {p.text}; }}
QPushButton#Nav:checked {{ background: {p.chip_bg}; color: {p.accent}; font-weight: 600; }}
QLabel#NavSection {{ color: {p.muted}; font-size: 8pt; font-weight: 600; letter-spacing: 1px; padding: 14px 24px 4px 24px; }}
QLabel#PageTitle {{ font-size: 20pt; font-weight: 700; }}
QLabel#HeroTitle {{ font-size: 24pt; font-weight: 700; }}
QLabel#PageSub, QLabel#Muted {{ color: {p.muted}; }}
QLabel#Small {{ color: {p.muted}; font-size: 8.5pt; }}
QLabel#SectionTitle {{ font-size: 12.5pt; font-weight: 650; }}
QLabel#CardTitle {{ font-size: 12pt; font-weight: 650; }}
QLabel#StatValue {{ font-size: 20pt; font-weight: 700; }}
QLabel#Badge {{ background: {p.bad}; color: white; border-radius: 8px; font-size: 7.5pt; font-weight: 700; padding: 0 5px; }}
QFrame#Card {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 14px; }}
QFrame#Card:hover {{ border-color: {p.accent}; }}
QFrame#Panel {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 14px; }}
QFrame#Hero {{ border-radius: 18px; border: 1px solid {p.border};
               background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {"#2a1840" if p.name == "dark" else "#efe3ff"},
                                           stop:0.55 {p.card}, stop:1 {p.card}); }}
QFrame#Divider {{ background: {p.border}; max-height: 1px; min-height: 1px; border: none; }}
QPushButton {{ background: {p.chip_bg}; border: 1px solid {p.border}; border-radius: 9px; padding: 7px 14px;
               font-weight: 600; }}
QPushButton:hover {{ border-color: {p.accent}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.muted}; background: {p.panel}; border-color: {p.border}; }}
QPushButton#Primary {{ background: {p.accent}; color: {p.accent_text}; border: none; }}
QPushButton#Primary:hover {{ background: {p.accent_hover}; }}
QPushButton#Primary:disabled {{ background: {p.chip_bg}; color: {p.muted}; }}
QPushButton#Danger {{ background: transparent; color: {p.bad}; border: 1px solid {p.bad}; }}
QPushButton#Ghost {{ background: transparent; border: none; color: {p.muted}; padding: 6px 8px; }}
QPushButton#Ghost:hover {{ color: {p.text}; background: {p.card_hover}; }}
QPushButton#Chip {{ background: transparent; border: 1px solid {p.border}; border-radius: 13px; padding: 5px 14px;
                    color: {p.muted}; font-weight: 600; }}
QPushButton#Chip:checked {{ background: {p.accent}; color: {p.accent_text}; border-color: {p.accent}; }}
QPushButton#Chip:hover {{ border-color: {p.accent}; }}
QToolButton {{ background: transparent; border: none; border-radius: 9px; padding: 6px; }}
QToolButton:hover {{ background: {p.card_hover}; }}
QToolButton::menu-indicator {{ image: none; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {p.panel}; border: 1px solid {p.border}; border-radius: 9px; padding: 7px 10px;
    selection-background-color: {p.accent}; selection-color: {p.accent_text}; }}
QLineEdit#Search {{ border-radius: 18px; padding: 8px 14px 8px 34px; background: {p.card}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {p.accent}; }}
QComboBox QAbstractItemView {{ background: {p.panel}; border: 1px solid {p.border}; selection-background-color: {p.chip_bg};
                               selection-color: {p.text}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {p.border}; background: {p.panel}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; }}
QProgressBar {{ background: {p.chip_bg}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.muted}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenu {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 16px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p.chip_bg}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 4px 8px; }}
QToolTip {{ background: {p.panel}; color: {p.text}; border: 1px solid {p.border}; padding: 4px 8px; }}
QDialog, QMessageBox {{ background: {p.panel}; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {p.muted}; padding: 8px 14px; border: none; border-bottom: 2px solid transparent;
                font-weight: 600; }}
QTabBar::tab:selected {{ color: {p.text}; border-bottom: 2px solid {p.accent}; }}
QStatusBar {{ background: {p.panel}; color: {p.muted}; border-top: 1px solid {p.border}; }}
"""


def status_color(kind: str) -> str:
    p = _current
    return {"ok": p.ok, "warn": p.warn, "bad": p.bad, "info": p.info, "accent": p.accent, "muted": p.muted}.get(kind, p.muted)
