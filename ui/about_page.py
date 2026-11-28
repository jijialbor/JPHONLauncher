"""About JPHON: launcher version, system information, launcher updates and support links."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QFormLayout, QFrame, QHBoxLayout, QVBoxLayout

from core.paths import APP_VERSION, LAUNCHER_REPO_URL, PUBLISHER, SUPPORT_URL, WEBSITE_URL, resource
from core.platform_manager import OS_LABELS
from ui.components import widgets as w
from ui.components.page import Page


class AboutPage(Page):
    title = "About JPHON"

    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        hero = QFrame()
        hero.setObjectName("Hero")
        h = QHBoxLayout(hero)
        h.setContentsMargins(28, 24, 28, 24)
        h.setSpacing(22)
        h.addWidget(w.AppIcon(resource("assets", "icons", "jphon_launcher_256.png"), 96))
        col = QVBoxLayout()
        col.addWidget(w.label("JPHON Launcher", "HeroTitle"))
        col.addWidget(w.label(f"Version {APP_VERSION}  ·  {PUBLISHER}", "Muted"))
        col.addWidget(w.label("The official place to discover, install, update and launch JPHON software.", "Muted",
                              wrap=True))
        h.addLayout(col, 1)
        self.body.addWidget(hero)

        panel = QFrame()
        panel.setObjectName("Panel")
        v = QVBoxLayout(panel)
        v.setContentsMargins(22, 16, 22, 18)
        v.addWidget(w.label("This computer", "SectionTitle"))
        form = QFormLayout()
        form.setHorizontalSpacing(28)
        form.setVerticalSpacing(8)
        info = ctrl.info
        form.addRow(w.label("Operating system", "Muted"), w.label(f"{info.os_name} ({info.os_version})"))
        form.addRow(w.label("Architecture", "Muted"), w.label(info.arch))
        form.addRow(w.label("Supported", "Muted"), w.label("Yes" if info.supported else f"No — {info.reason}"))
        form.addRow(w.label("Installer type", "Muted"),
                    w.label({"windows": "EXE, MSI, ZIP", "macos": "DMG, PKG, ZIP"}.get(info.os, "—")))
        v.addLayout(form)
        self.body.addWidget(panel)

        panel = QFrame()
        panel.setObjectName("Panel")
        v = QVBoxLayout(panel)
        v.setContentsMargins(22, 16, 22, 18)
        v.setSpacing(10)
        v.addWidget(w.label("Launcher updates", "SectionTitle"))
        self.update_status = w.label("Not checked yet.", "Muted", wrap=True)
        v.addWidget(self.update_status)
        row = QHBoxLayout()
        self.check_btn = w.button("Check for Launcher Updates", None, "refresh", self._check)
        row.addWidget(self.check_btn)
        self.update_btn = w.button("Update Launcher", "Primary", "download", router.update_launcher)
        self.update_btn.hide()
        row.addWidget(self.update_btn)
        row.addStretch(1)
        v.addLayout(row)
        self.body.addWidget(panel)

        panel = QFrame()
        panel.setObjectName("Panel")
        v = QVBoxLayout(panel)
        v.setContentsMargins(22, 16, 22, 18)
        v.setSpacing(10)
        v.addWidget(w.label("Links & support", "SectionTitle"))
        row = QHBoxLayout()
        for text, url, ic in (("Official JPHON Website", WEBSITE_URL, "external"),
                              ("Launcher on GitHub", LAUNCHER_REPO_URL, "external"),
                              ("Get Support", SUPPORT_URL, "info")):
            row.addWidget(w.button(text, None, ic, lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u))))
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(w.label("Downloads come only from official JPHON GitHub releases and are verified with SHA-256 "
                            "before installation. No GitHub account is needed.", "Small", wrap=True))
        self.body.addWidget(panel)
        self.body.addStretch(1)
        self.on_launcher_update(ctrl.launcher_update)

    def _check(self):
        self.check_btn.setEnabled(False)
        self.update_status.setText("Checking…")
        self.ctrl.check_launcher_update(force=True, on_done=lambda _: self.check_btn.setEnabled(True))

    def on_launcher_update(self, lu) -> None:
        if lu is None:
            return
        self.update_status.setText(lu.message or lu.status)
        self.update_btn.setVisible(lu.status == "available")
