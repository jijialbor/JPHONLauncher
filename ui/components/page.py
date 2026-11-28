"""Scrollable page scaffold with a title row."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ui.components import widgets as w


class Page(QWidget):
    title = ""
    subtitle = ""

    def __init__(self, ctrl, router, parent=None):
        super().__init__(parent)
        self.ctrl, self.router = ctrl, router
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        body = QWidget()
        body.setObjectName("Page")
        self.scroll.setWidget(body)
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(32, 26, 32, 32)
        self.body.setSpacing(18)
        if self.title:
            head = QHBoxLayout()
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(w.label(self.title, "PageTitle"))
            if self.subtitle:
                self.sub_label = w.label(self.subtitle, "PageSub", wrap=True)
                col.addWidget(self.sub_label)
            head.addLayout(col, 1)
            self.head_actions = QHBoxLayout()
            self.head_actions.setSpacing(8)
            head.addLayout(self.head_actions)
            self.body.addLayout(head)

    def refresh(self) -> None:  # overridden
        pass

    def on_search(self, text: str) -> None:  # overridden by library pages
        pass


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())
