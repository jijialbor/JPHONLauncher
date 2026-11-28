"""Updates: installed applications with newer releases, plus the launcher itself."""
from __future__ import annotations

import time

from PySide6.QtWidgets import QFrame, QHBoxLayout, QTextBrowser, QVBoxLayout

from core.paths import APP_VERSION, resource
from ui.components import widgets as w
from ui.components.page import Page, clear_layout


class NotesBrowser(QTextBrowser):
    """Markdown release notes that grow with their content up to max_h, then scroll."""

    def __init__(self, markdown: str, max_h: int):
        super().__init__()
        self.max_h = max_h
        self.setOpenExternalLinks(True)
        self.setMarkdown(markdown or "_No release notes were published for this version._")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.document().setTextWidth(self.viewport().width())
        h = int(self.document().size().height()) + 18
        self.setFixedHeight(max(44, min(self.max_h, h)))


def notes_view(markdown: str, max_h: int = 220) -> QTextBrowser:
    return NotesBrowser(markdown, max_h)


class UpdatesPage(Page):
    title = "Updates"
    subtitle = "Updates use the installer for your operating system and keep your settings, media, playlists and data."

    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        self.checked = w.label("", "Muted")
        self.head_actions.addWidget(self.checked)
        self.head_actions.addWidget(w.button("Check Now", None, "refresh", self.router.check_updates))
        self.all_btn = w.button("Update All", "Primary", "download", lambda: self.router.do_action("", "update_all"))
        self.head_actions.addWidget(self.all_btn)
        self.launcher_box = QVBoxLayout()
        self.body.addLayout(self.launcher_box)
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.body.addLayout(self.list)
        self.body.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        ctrl = self.ctrl
        if ctrl.last_checked:
            self.checked.setText(f"Last checked {time.strftime('%H:%M', time.localtime(ctrl.last_checked))}")
        else:
            self.checked.setText("Checking…")
        clear_layout(self.launcher_box)
        lu = ctrl.launcher_update
        if lu and lu.status == "available":
            self.launcher_box.addWidget(self._launcher_card(lu))
        clear_layout(self.list)
        ups = ctrl.updates()
        self.all_btn.setEnabled(bool(ups))
        if not ups:
            self.list.addWidget(w.EmptyState("check", "All applications are up to date",
                                             "Updates are checked automatically. You can change this in Settings."))
            return
        for app_id, u in ups.items():
            app = ctrl.catalog.get(app_id)
            if app:
                self.list.addWidget(self._row(app, u))

    def _row(self, app, u) -> QFrame:
        f = QFrame()
        f.setObjectName("Panel")
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(14)
        h.addWidget(w.AppIcon(self.ctrl.catalogs.local_asset(app.icon), 48))
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(w.label(app.name, "CardTitle"))
        col.addWidget(w.label(f"{u.installed}  →  {u.latest}   ·   {u.release.published_date}   ·   "
                              f"{w.human_size(u.asset.size)}   ·   {u.asset.name}", "Small"))
        h.addLayout(col, 1)
        busy = app.id in self.ctrl.busy or self.ctrl.app_status(app) in ("downloading", "ready_to_install")
        b = w.button("Update", "Primary", "download", lambda: self.router.do_action(app.id, "update"))
        b.setEnabled(not busy)
        h.addWidget(b)
        v.addLayout(h)
        v.addWidget(w.label("Release notes", "Small"))
        v.addWidget(notes_view(u.release.notes))
        return f

    def _launcher_card(self, lu) -> QFrame:
        f = QFrame()
        f.setObjectName("Panel")
        h = QHBoxLayout(f)
        h.setContentsMargins(18, 14, 18, 14)
        h.addWidget(w.AppIcon(resource("assets", "icons", "jphon_launcher_256.png"), 48))
        col = QVBoxLayout()
        col.addWidget(w.label("JPHON Launcher", "CardTitle"))
        col.addWidget(w.label(f"{APP_VERSION}  →  {lu.latest}", "Small"))
        h.addLayout(col, 1)
        h.addWidget(w.button("Update Launcher", "Primary", "download", self.router.update_launcher))
        return f

    def refresh_app(self, app_id: str) -> None:
        self.refresh()
