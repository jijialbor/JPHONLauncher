"""Settings: General, Downloads, Updates, Applications, Security, Advanced."""
from __future__ import annotations

import shutil
import sys

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLineEdit,
                               QSpinBox, QVBoxLayout)

from core.paths import data_dir, default_install_dir
from core.settings_manager import LANGUAGES, set_start_with_windows
from services.logging_service import log_file_path
from ui.components import widgets as w
from ui.components.page import Page


class SettingsPage(Page):
    title = "Settings"
    subtitle = "Changes are saved automatically."

    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        s = ctrl.settings
        win = sys.platform == "win32"
        mac = sys.platform == "darwin"

        f = self._group("General")
        if win:
            f.addRow(self._check("Start JPHON Launcher with Windows", "start_with_windows", self._on_autostart))
            f.addRow(self._check("Minimize to the system tray when closed", "minimize_to_tray"))
        theme_box = QComboBox()
        theme_box.addItem("Dark", "dark")
        theme_box.addItem("Light", "light")
        theme_box.setCurrentIndex(0 if s.get("theme") != "light" else 1)
        theme_box.currentIndexChanged.connect(lambda _: self._set_theme(theme_box.currentData()))
        f.addRow("Appearance", theme_box)
        lang = QComboBox()
        for code, name in LANGUAGES.items():
            lang.addItem(name, code)
        lang.setCurrentIndex(max(0, lang.findData(s.get("language", "en"))))
        lang.currentIndexChanged.connect(lambda _: s.set("language", lang.currentData()))
        lang.setToolTip("English is the only interface language available in this version.")
        f.addRow("Language", lang)

        f = self._group("Downloads")
        f.addRow("Download folder", self._folder("download_directory", str(s.download_dir)))
        f.addRow("Portable apps folder", self._folder("install_directory", str(default_install_dir())))
        f.addRow(w.label("Installer-based applications choose their own folder in their setup wizard. "
                         "This folder is used for portable (ZIP) applications.", "Small", wrap=True))
        spin = QSpinBox()
        spin.setRange(1, 6)
        spin.setValue(s.max_downloads)
        spin.valueChanged.connect(lambda v: (s.set("max_simultaneous_downloads", v), ctrl.downloads._schedule()))
        f.addRow("Simultaneous downloads", spin)
        f.addRow(self._check("Notify me when a download finishes", "download_notifications"))

        f = self._group("Updates")
        f.addRow(self._check("Check for application updates automatically", "auto_check_updates",
                             lambda _: ctrl._apply_update_timer()))
        f.addRow(self._check("Ask before installing updates", "ask_before_updating"))
        f.addRow(self._check("Install updates automatically when I don't need to be asked", "auto_install_updates"))
        chan = QComboBox()
        chan.addItem("Stable", "stable")
        chan.addItem("Beta (pre-releases)", "beta")
        chan.setCurrentIndex(1 if s.get("release_channel") == "beta" else 0)
        chan.currentIndexChanged.connect(lambda _: (s.set("release_channel", chan.currentData()),
                                                    router.check_updates()))
        f.addRow("Release channel", chan)
        f.addRow(self._check("Check for JPHON Launcher updates at start-up", "check_launcher_updates"))

        f = self._group("Applications")
        row = QHBoxLayout()
        row.addWidget(w.button("Manage Installed Applications", None, "check", lambda: router.navigate("installed")))
        row.addWidget(w.button("Rescan This Computer", None, "refresh", lambda: ctrl.detect_installed()))
        row.addStretch(1)
        f.addRow(row)
        if win:
            f.addRow(self._check("Create Start Menu and desktop shortcuts for portable applications",
                                 "create_desktop_shortcuts"))
        if mac:
            f.addRow(self._check("Install applications into /Applications (or ~/Applications)",
                                 "register_macos_applications"))
        f.addRow(self._check("Run installers silently when the installer supports it", "silent_install"))

        f = self._group("Security")
        f.addRow(w.label("Every download is checked against its published SHA-256 checksum. A file that does not "
                         "match is deleted and never installed.", "Small", wrap=True))
        f.addRow(self._check("Allow installing packages that have no published checksum (not recommended)",
                             "allow_unverified_packages"))

        f = self._group("Advanced")
        row = QHBoxLayout()
        row.addWidget(w.button("Open Log File", None, "info", lambda: router.open_folder(str(log_file_path()))))
        row.addWidget(w.button("Open Data Folder", None, "folder", lambda: router.open_folder(str(data_dir("")))))
        row.addWidget(w.button("Clear Cache", None, "trash", self._clear_cache))
        row.addStretch(1)
        f.addRow(row)
        cat = ctrl.catalog
        self.catalog_info = w.label("", "Small", wrap=True)
        f.addRow(self.catalog_info)
        self.body.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        cat = self.ctrl.catalog
        src = {"remote": f"online ({cat.source_url})", "cache": "cached copy (offline)",
               "bundled": "built-in copy (the online catalog could not be reached)"}.get(cat.source, cat.source)
        self.catalog_info.setText(f"Software catalog {cat.version} — {src}")

    # helpers --------------------------------------------------------------------
    def _group(self, title: str) -> QFormLayout:
        frame = QFrame()
        frame.setObjectName("Panel")
        v = QVBoxLayout(frame)
        v.setContentsMargins(22, 16, 22, 18)
        v.setSpacing(12)
        v.addWidget(w.label(title, "SectionTitle"))
        form = QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(12)
        v.addLayout(form)
        self.body.addWidget(frame)
        return form

    def _check(self, text: str, key: str, extra=None) -> QCheckBox:
        cb = QCheckBox(text)
        cb.setChecked(bool(self.ctrl.settings.get(key)))

        def changed(state):
            self.ctrl.settings.set(key, cb.isChecked())
            if extra:
                extra(cb.isChecked())
        cb.toggled.connect(changed)
        return cb

    def _folder(self, key: str, current: str) -> QHBoxLayout:
        row = QHBoxLayout()
        edit = QLineEdit(self.ctrl.settings.get(key) or current)
        edit.setReadOnly(True)
        row.addWidget(edit, 1)

        def pick():
            d = QFileDialog.getExistingDirectory(self, "Choose folder", edit.text())
            if d:
                self.ctrl.settings.set(key, d)
                edit.setText(d)
        row.addWidget(w.button("Change…", None, "folder", pick))
        return row

    def _on_autostart(self, enabled: bool) -> None:
        if not set_start_with_windows(enabled):
            self.router.toast("Could not change the Windows start-up setting.", "error")

    def _set_theme(self, name: str) -> None:
        self.ctrl.settings.set("theme", name)
        self.router.apply_theme(name)

    def _clear_cache(self) -> None:
        cache = data_dir("cache")
        for sub in ("github", "icons"):
            shutil.rmtree(cache / sub, ignore_errors=True)
        self.router.toast("Cache cleared. Release information will be downloaded again.", "info")
        self.router.check_updates()
