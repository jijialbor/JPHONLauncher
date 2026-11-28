"""Application card used in the library grids, plus the shared status → label/action mapping."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

from core import app_controller as ac
from core.catalog_manager import CatalogApp
from core.download_manager import PAUSED
from ui.components import widgets as w

# action ids understood by MainWindow.do_action
A_INSTALL, A_OPEN, A_UPDATE, A_DETAILS, A_DOWNLOADS, A_INSTALL_NOW, A_NONE = (
    "install", "open", "update", "details", "downloads", "install_now", "none")


def presentation(ctrl: ac.AppController, app: CatalogApp) -> tuple[str, str, str, str]:
    """(pill text, pill kind, action label, action id) for an application."""
    s = ctrl.app_status(app)
    st = ctrl.state(app.id)
    if s == ac.S_ANDROID:
        if app.status == "coming_soon" or not (app.android.get("download_page") or app.android.get("store_url")):
            return "Coming soon", "muted", "View Details", A_DETAILS
        return "Android app", "info", "View Details", A_DETAILS
    if s == ac.S_CHECKING:
        return "Checking…", "muted", "Checking…", A_NONE
    if s == ac.S_AVAILABLE:
        return "Available", "ok", "Install", A_INSTALL
    if s == ac.S_INSTALLED:
        return "Installed", "info", "Open", A_OPEN
    if s == ac.S_UPDATE:
        return "Update available", "warn", "Update", A_UPDATE
    if s == ac.S_DOWNLOADING:
        t = ctrl.downloads.latest_for_app(app.id)
        pct = f" {int(t.progress * 100)}%" if t and t.total else ""
        label = "Paused" if t and t.status == PAUSED else f"Downloading{pct}"
        return label, "accent", "View Download", A_DOWNLOADS
    if s == ac.S_READY:
        return "Ready to install", "accent", "Install Now", A_INSTALL_NOW
    if s == ac.S_INSTALLING:
        return ctrl.busy.get(app.id, "Working…"), "accent", ctrl.busy.get(app.id, "Working…"), A_NONE
    if s == ac.S_NOT_PLATFORM:
        return "Not Available for This Platform", "muted", "View Details", A_DETAILS
    if s == ac.S_NO_RELEASE:
        return "No release published yet", "muted", "View Details", A_DETAILS
    if s == ac.S_COMING_SOON:
        return "Coming soon", "muted", "View Details", A_DETAILS
    if s == ac.S_UNSUPPORTED_OS:
        return "Unsupported OS", "bad", "View Details", A_DETAILS
    return (st.text or "Unavailable"), "warn", "View Details", A_DETAILS


class AppCard(w.ClickableFrame):
    action = Signal(str, str)   # app_id, action id

    def __init__(self, ctrl: ac.AppController, app: CatalogApp, compact: bool = False, parent=None):
        super().__init__(parent)
        self.ctrl, self.app = ctrl, app
        self.setObjectName("Card")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.clicked.connect(lambda: self.action.emit(app.id, A_DETAILS))

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 16)
        root.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(w.AppIcon(ctrl.catalogs.local_asset(app.icon), 56), 0, Qt.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(w.label(app.name, "CardTitle"))
        names.addWidget(w.label(app.category, "Small"))
        self.pill = w.Pill()
        names.addWidget(self.pill, 0, Qt.AlignLeft)
        top.addLayout(names, 1)
        root.addLayout(top)

        desc = w.label(app.short_description, "Muted", wrap=True)
        desc.setMinimumHeight(38 if not compact else 0)
        desc.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        if not compact:
            root.addWidget(desc)

        self.os_row = QHBoxLayout()
        self.os_row.setSpacing(12)
        root.addLayout(self.os_row)

        root.addWidget(w.h_line())
        bottom = QHBoxLayout()
        self.version = w.label("", "Small")
        bottom.addWidget(self.version, 1)
        self.btn = w.button("", "Primary")
        self.btn.setMinimumWidth(110)
        self.btn.clicked.connect(self._on_button)
        bottom.addWidget(self.btn)
        root.addLayout(bottom)
        self._action = A_NONE
        self.refresh()

    def _on_button(self):
        self.action.emit(self.app.id, self._action)

    def refresh(self) -> None:
        text, kind, act_label, act = presentation(self.ctrl, self.app)
        self.pill.set(text, kind)
        self._action = act
        self.btn.setText(act_label)
        self.btn.setEnabled(act != A_NONE)
        self.btn.setObjectName("Primary" if act in (A_INSTALL, A_OPEN, A_UPDATE, A_INSTALL_NOW) else "")
        self.btn.style().unpolish(self.btn)
        self.btn.style().polish(self.btn)
        # OS availability chips
        while self.os_row.count():
            item = self.os_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if self.app.is_android:
            self.os_row.addWidget(w.OsChip("android", "available"))
        else:
            for os_key, state in self.ctrl.os_availability(self.app).items():
                self.os_row.addWidget(w.OsChip(os_key, state))
        self.os_row.addStretch(1)
        inst = self.ctrl.installed.get(self.app.id)
        st = self.ctrl.state(self.app.id)
        parts = []
        if inst and inst.installed_version:
            parts.append(f"Installed {inst.installed_version}")
        if st.release:
            parts.append(f"Latest {st.release.version}")
        self.version.setText("  ·  ".join(parts) or ("Desktop" if self.app.is_desktop else "Android"))
