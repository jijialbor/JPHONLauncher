"""Application library: All / Desktop / Android with search and status filters."""
from __future__ import annotations

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton

from core import app_controller as ac
from ui.components import widgets as w
from ui.components.app_card import AppCard
from ui.components.page import Page

FILTERS = [("all", "All"), ("desktop", "Desktop"), ("android", "Android"), ("installed", "Installed"),
           ("available", "Available"), ("updates", "Updates")]


class LibraryPage(Page):
    title = "All Applications"
    subtitle = "Every JPHON application in the official catalog."
    base = "all"            # all | desktop | android
    show_filters = True

    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        self.query = ""
        self.filter = "all"
        self.cards: dict[str, AppCard] = {}
        if self.show_filters:
            row = QHBoxLayout()
            row.setSpacing(8)
            self.group = QButtonGroup(self)
            self.group.setExclusive(True)
            for key, text in FILTERS:
                if self.base != "all" and key in ("desktop", "android"):
                    continue
                b = QPushButton(text)
                b.setObjectName("Chip")
                b.setCheckable(True)
                b.setChecked(key == "all")
                b.clicked.connect(lambda _=False, k=key: self.set_filter(k))
                self.group.addButton(b)
                row.addWidget(b)
            row.addStretch(1)
            self.count_label = w.label("", "Muted")
            row.addWidget(self.count_label)
            self.body.addLayout(row)
        self.extra_top()
        self.grid = w.FlowGrid(min_width=320)
        self.body.addWidget(self.grid)
        self.empty = w.EmptyState("search", "No applications match", "Try a different search or filter.")
        self.body.addWidget(self.empty)
        self.body.addStretch(1)
        self.rebuild()

    def extra_top(self) -> None:
        pass

    def set_filter(self, key: str) -> None:
        self.filter = key
        self.rebuild()

    def on_search(self, text: str) -> None:
        self.query = text.strip().lower()
        self.rebuild()

    def _apps(self):
        apps = self.ctrl.catalog.apps
        if self.base == "desktop":
            apps = [a for a in apps if a.is_desktop]
        elif self.base == "android":
            apps = [a for a in apps if a.is_android]
        f = self.filter
        if f == "desktop":
            apps = [a for a in apps if a.is_desktop]
        elif f == "android":
            apps = [a for a in apps if a.is_android]
        elif f == "installed":
            apps = [a for a in apps if a.id in self.ctrl.installed]
        elif f == "available":
            apps = [a for a in apps if self.ctrl.app_status(a) in (ac.S_AVAILABLE, ac.S_ANDROID)
                    and a.status != "coming_soon"]
        elif f == "updates":
            ups = self.ctrl.updates()
            apps = [a for a in apps if a.id in ups]
        if self.query:
            q = self.query
            apps = [a for a in apps if q in a.name.lower() or q in a.category.lower()
                    or q in a.short_description.lower() or q in a.platform]
        return apps

    def rebuild(self) -> None:
        apps = self._apps()
        self.cards = {}
        cards = []
        for a in apps:
            c = AppCard(self.ctrl, a)
            c.action.connect(self.router.do_action)
            self.cards[a.id] = c
            cards.append(c)
        self.grid.set_items(cards)
        self.empty.setVisible(not apps)
        self.grid.setVisible(bool(apps))
        if self.show_filters:
            self.count_label.setText(f"{len(apps)} application{'s' if len(apps) != 1 else ''}")

    def refresh(self) -> None:
        self.rebuild()

    def refresh_app(self, app_id: str) -> None:
        c = self.cards.get(app_id)
        if c:
            c.refresh()


class Notice(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setWordWrap(True)
        from ui import theme
        p = theme.current()
        self.setStyleSheet(f"QLabel {{ background: {p.card}; border: 1px solid {p.border}; border-left: 3px solid {p.info};"
                           f" border-radius: 10px; padding: 10px 14px; color: {p.muted}; }}")
