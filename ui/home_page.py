"""Home dashboard."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout

from core.download_manager import DOWNLOADING, PAUSED, QUEUED, VERIFYING
from core.paths import resource
from ui import theme
from ui.components import icons
from ui.components import widgets as w
from ui.components.app_card import AppCard
from ui.components.page import Page, clear_layout


class HomePage(Page):
    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        self.cards: dict[str, AppCard] = {}
        self._build_hero()
        self.stats = QHBoxLayout()
        self.stats.setSpacing(16)
        self.body.addLayout(self.stats)

        self.body.addLayout(self._section("Featured applications", "View all", lambda: router.navigate("all")))
        self.featured = w.FlowGrid(min_width=320)
        self.body.addWidget(self.featured)

        cols = QGridLayout()
        cols.setSpacing(16)
        self.recent_installed = self._panel(cols, 0, 0, "Recently installed")
        self.updates_panel = self._panel(cols, 0, 1, "Available updates")
        self.released_panel = self._panel(cols, 1, 0, "Recently released software")
        self.activity_panel = self._panel(cols, 1, 1, "Download activity")
        cols.setColumnStretch(0, 1)
        cols.setColumnStretch(1, 1)
        self.body.addLayout(cols)
        self.body.addStretch(1)
        self.refresh()

    # layout helpers ---------------------------------------------------------------
    def _build_hero(self) -> None:
        hero = QFrame()
        hero.setObjectName("Hero")
        lay = QHBoxLayout(hero)
        lay.setContentsMargins(30, 26, 30, 26)
        lay.setSpacing(24)
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addWidget(w.label("Welcome to JPHON", "HeroTitle"))
        col.addWidget(w.label("Discover, install, update and launch JPHON software — all in one place.", "Muted", wrap=True))
        info = self.ctrl.info
        col.addSpacing(6)
        col.addWidget(w.label(f"Your computer: {info.os_name} · {info.arch}"
                              + ("" if info.supported else f" — {info.reason}"), "Small"))
        col.addSpacing(10)
        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addWidget(w.button("Browse Applications", "Primary", "grid", lambda: self.router.navigate("all")))
        btns.addWidget(w.button("Check for Updates", None, "refresh", self.router.check_updates))
        btns.addStretch(1)
        col.addLayout(btns)
        lay.addLayout(col, 1)
        logo = w.AppIcon(resource("assets", "icons", "jphon_launcher_256.png"), 108)
        lay.addWidget(logo, 0, Qt.AlignVCenter)
        self.body.addWidget(hero)

    def _section(self, title: str, link: str | None = None, cb=None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(w.label(title, "SectionTitle"))
        row.addStretch(1)
        if link:
            row.addWidget(w.button(link, "Ghost", on_click=cb))
        return row

    def _panel(self, grid: QGridLayout, r: int, c: int, title: str) -> QVBoxLayout:
        f = QFrame()
        f.setObjectName("Panel")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(w.label(title, "SectionTitle"))
        content = QVBoxLayout()
        content.setSpacing(10)
        lay.addLayout(content)
        lay.addStretch(1)
        grid.addWidget(f, r, c)
        return content

    def _app_row(self, layout, app, right_text: str, sub: str = "", on_click=None):
        row = w.ClickableFrame()
        row.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(w.AppIcon(self.ctrl.catalogs.local_asset(app.icon) if app else None, 34))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(w.label(app.name if app else "", None))
        if sub:
            col.addWidget(w.label(sub, "Small"))
        h.addLayout(col, 1)
        h.addWidget(w.label(right_text, "Small"))
        row.clicked.connect(on_click or (lambda a=app: self.router.do_action(a.id, "details")))
        layout.addWidget(row)

    def _empty(self, layout, text: str):
        layout.addWidget(w.label(text, "Muted", wrap=True))

    # refresh ------------------------------------------------------------------------
    def refresh(self) -> None:
        ctrl = self.ctrl
        clear_layout(self.stats)
        ups = ctrl.updates()
        self.stats.addWidget(w.StatCard("check", str(len(ctrl.installed)), "Installed applications", "info"))
        self.stats.addWidget(w.StatCard("refresh", str(len(ups)), "Updates available", "warn" if ups else "ok"))
        self.stats.addWidget(w.StatCard("monitor", str(len(ctrl.catalog.desktop_apps)), "Desktop applications", "accent"))
        self.stats.addWidget(w.StatCard("phone", str(len(ctrl.catalog.android_apps)), "Android applications", "accent"))

        featured = [a for a in ctrl.catalog.apps if a.featured] or ctrl.catalog.apps[:3]
        self.cards = {}
        cards = []
        for a in featured:
            c = AppCard(ctrl, a)
            c.action.connect(self.router.do_action)
            self.cards[a.id] = c
            cards.append(c)
        self.featured.set_items(cards)

        clear_layout(self.recent_installed)
        inst = sorted(ctrl.installed.values(), key=lambda r: r.installed_at or "", reverse=True)[:5]
        for r in inst:
            self._app_row(self.recent_installed, ctrl.catalog.get(r.app_id), w.relative_time(r.installed_at),
                          f"Version {r.installed_version or 'unknown'}")
        if not inst:
            self._empty(self.recent_installed, "No JPHON applications are installed yet.")

        clear_layout(self.updates_panel)
        for app_id, u in list(ups.items())[:5]:
            self._app_row(self.updates_panel, ctrl.catalog.get(app_id), f"{u.installed} → {u.latest}", "Update available",
                          on_click=lambda a=app_id: self.router.navigate("updates"))
        if not ups:
            self._empty(self.updates_panel, "Everything is up to date." if ctrl.last_checked else "Checking for updates…")

        clear_layout(self.released_panel)
        released = [(a, ctrl.state(a.id).release) for a in ctrl.catalog.apps if ctrl.state(a.id).release]
        released.sort(key=lambda x: x[1].published_at, reverse=True)
        for a, rel in released[:5]:
            self._app_row(self.released_panel, a, rel.published_date, f"Version {rel.version}"
                          + (" · Android" if a.is_android else ""))
        if not released:
            self._empty(self.released_panel, "No releases found yet." if ctrl.last_checked else "Checking releases…")

        self.refresh_activity()

    def refresh_activity(self) -> None:
        ctrl = self.ctrl
        clear_layout(self.activity_panel)
        active = ctrl.downloads.by_status(DOWNLOADING, QUEUED, VERIFYING, PAUSED)
        pal = theme.current()
        for t in active[:4]:
            box = QVBoxLayout()
            box.setSpacing(4)
            top = QHBoxLayout()
            top.addWidget(w.label(f"{t.app_name} {t.version}"))
            top.addStretch(1)
            top.addWidget(w.label(f"{int(t.progress * 100)}% · {w.human_speed(t.speed)}" if t.status == DOWNLOADING
                                  else t.status.capitalize(), "Small"))
            box.addLayout(top)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(t.progress * 1000))
            bar.setTextVisible(False)
            box.addWidget(bar)
            self.activity_panel.addLayout(box)
        events = ctrl.db.recent_activity(6)
        for e in events:
            row = QHBoxLayout()
            ic = QLabel()
            name = {"install": "check", "update": "refresh", "uninstall": "trash", "launch": "play",
                    "detected": "search", "register": "locate", "repair": "wrench"}.get(e.kind, "info")
            ic.setPixmap(icons.pixmap(name, pal.muted, 16))
            row.addWidget(ic)
            row.addWidget(w.label(e.message), 1)
            row.addWidget(w.label(w.relative_time(e.created_at), "Small"))
            self.activity_panel.addLayout(row)
        if not active and not events:
            self._empty(self.activity_panel, "No download activity yet.")

    def refresh_app(self, app_id: str) -> None:
        c = self.cards.get(app_id)
        if c:
            c.refresh()
