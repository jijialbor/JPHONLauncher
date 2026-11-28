"""Installed applications: open, update, repair, uninstall, locate existing installs."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QMenu, QToolButton, QVBoxLayout

from core import app_controller as ac
from core import detection_manager
from ui import theme
from ui.components import icons
from ui.components import widgets as w
from ui.components.page import Page, clear_layout


class InstalledPage(Page):
    title = "Installed"
    subtitle = "JPHON applications on this computer, installed by the launcher or found automatically."

    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        self.head_actions.addWidget(w.button("Rescan", None, "refresh", self._rescan))
        self.locate_btn = w.button("Locate Existing Installation", None, "locate")
        self.locate_menu = QMenu(self)
        self.locate_btn.setMenu(self.locate_menu)
        self.head_actions.addWidget(self.locate_btn)
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        self.body.addLayout(self.list)
        self.body.addStretch(1)
        self.refresh()

    def _rescan(self):
        self.ctrl.detect_installed()
        self.router.toast("Rescanned this computer for JPHON applications.", "info")

    def refresh(self) -> None:
        ctrl = self.ctrl
        clear_layout(self.list)
        self.locate_menu.clear()
        for app in ctrl.catalog.desktop_apps:
            if app.id not in ctrl.installed and app.platform_config(ctrl.info.os):
                self.locate_menu.addAction(app.name, lambda a=app: self.router.locate(a.id))
        self.locate_btn.setEnabled(not self.locate_menu.isEmpty())
        recs = sorted(ctrl.installed.values(), key=lambda r: r.app_name.lower())
        if not recs:
            self.list.addWidget(w.EmptyState("box", "No JPHON applications installed",
                                             "Install an application from the library, or use “Locate Existing "
                                             "Installation” if you installed one before."))
            return
        for r in recs:
            app = ctrl.catalog.get(r.app_id)
            if app:
                self.list.addWidget(self._row(app, r))

    def _row(self, app, rec) -> QFrame:
        ctrl = self.ctrl
        pal = theme.current()
        f = QFrame()
        f.setObjectName("Panel")
        h = QHBoxLayout(f)
        h.setContentsMargins(18, 14, 18, 14)
        h.setSpacing(16)
        h.addWidget(w.AppIcon(ctrl.catalogs.local_asset(app.icon), 52))
        col = QVBoxLayout()
        col.setSpacing(2)
        title = QHBoxLayout()
        title.setSpacing(10)
        title.addWidget(w.label(app.name, "CardTitle"))
        status = ctrl.app_status(app)
        broken = not detection_manager.executable_exists(rec.executable_path)
        if broken:
            title.addWidget(w.Pill("Program file missing", "bad"))
        elif status == ac.S_UPDATE:
            title.addWidget(w.Pill(f"Update {ctrl.state(app.id).version} available", "warn"))
        elif status == ac.S_INSTALLING:
            title.addWidget(w.Pill(ctrl.busy.get(app.id, "Working…"), "accent"))
        else:
            title.addWidget(w.Pill("Installed", "info"))
        title.addStretch(1)
        col.addLayout(title)
        col.addWidget(w.label(f"Version {rec.installed_version or 'unknown'}  ·  {rec.operating_system} {rec.architecture}"
                              f"  ·  {'found on this computer' if rec.source == 'detected' else rec.source}", "Small"))
        loc = w.label(rec.executable_path, "Small")
        loc.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(loc)
        last = w.relative_time(rec.last_launched_at)
        when = ("Found by the launcher " if rec.source == "detected" else
                "Registered " if rec.source == "manual" else "Installed ") + w.relative_time(rec.installed_at)
        col.addWidget(w.label(when + (f"  ·  Last opened {last}" if last else ""), "Small"))
        h.addLayout(col, 1)

        busy = app.id in ctrl.busy
        open_b = w.button("Open", "Primary", "play", lambda: ctrl.open_app(app.id))
        open_b.setEnabled(not broken and not busy)
        if status == ac.S_UPDATE:
            upd = w.button("Update", None, "refresh", lambda: self.router.do_action(app.id, "update"))
            upd.setEnabled(not busy)
            h.addWidget(upd)
        h.addWidget(open_b)
        more = QToolButton()
        more.setIcon(icons.icon("settings", pal.text, 18))
        more.setToolTip("More actions")
        more.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(more)
        st = ctrl.state(app.id)
        a_repair = m.addAction("Repair (reinstall this version)", lambda: self.router.do_action(app.id, "repair"))
        a_repair.setEnabled(bool(st.asset) and not busy)
        m.addAction("Show in folder", lambda: self.router.open_folder(rec.executable_path))
        m.addAction("View details", lambda: self.router.do_action(app.id, "details"))
        m.addAction("Locate installation…", lambda: self.router.locate(app.id))
        m.addSeparator()
        a_un = m.addAction("Uninstall…", lambda: self.router.do_action(app.id, "uninstall"))
        a_un.setEnabled(not busy)
        if rec.source == "manual":
            m.addAction("Remove from launcher (keep files)", lambda: ctrl.forget(app.id))
        more.setMenu(m)
        h.addWidget(more)
        return f

    def refresh_app(self, app_id: str) -> None:
        self.refresh()
