"""Main window: sidebar, header, page stack, consent dialogs, tray icon. Also the action router."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QPushButton, QStackedWidget, QSystemTrayIcon, QToolButton,
                               QVBoxLayout, QWidget)

from core import app_controller as ac
from core import launcher_manager
from core.download_manager import ACTIVE_STATES, DownloadTask
from core.paths import APP_NAME, APP_VERSION, resource
from core.platform_manager import MACOS, OS_LABELS, WINDOWS
from ui import theme
from ui.about_page import AboutPage
from ui.android_apps_page import AndroidAppsPage
from ui.application_details import ApplicationDetailsPage
from ui.applications_page import LibraryPage
from ui.components import icons
from ui.components import widgets as w
from ui.desktop_apps_page import DesktopAppsPage
from ui.downloads_page import DownloadsPage
from ui.home_page import HomePage
from ui.installed_page import InstalledPage
from ui.settings_page import SettingsPage
from ui.updates_page import UpdatesPage

NAV = [
    ("home", "Home", "home"),
    ("all", "All Applications", "grid"),
    ("desktop", "Desktop Applications", "monitor"),
    ("android", "Android Applications", "phone"),
    ("installed", "Installed", "check"),
    ("updates", "Updates", "refresh"),
    ("downloads", "Downloads", "download"),
    ("settings", "Settings", "settings"),
    ("about", "About JPHON", "info"),
]
SECTION_BEFORE = {"home": "DISCOVER", "installed": "LIBRARY", "settings": "LAUNCHER"}


def app_icon() -> QIcon:
    ic = QIcon(str(resource("assets", "icons", "jphon_launcher.ico")))
    for s in (256, 512, 1024):
        ic.addFile(str(resource("assets", "icons", f"jphon_launcher_{s}.png")))
    return ic


class MainWindow(QMainWindow):
    def __init__(self, ctrl: ac.AppController):
        super().__init__()
        self.ctrl = ctrl
        self.history: list[str] = []
        self.current = "home"
        self._really_quit = False
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1360, 860)
        self.setMinimumSize(1020, 660)
        self._build()
        self._wire()
        self._build_tray()
        self.navigate("home")

    # ----------------------------------------------------------------- build ----
    def _build(self) -> None:
        pal = theme.current()
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # sidebar
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(238)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 18, 0, 14)
        sv.setSpacing(2)
        logo = QLabel()
        pm = QPixmap(str(resource("assets", "logos", "jphon_launcher_logo.png")))
        logo.setPixmap(pm.scaledToHeight(44, Qt.SmoothTransformation))
        logo.setContentsMargins(20, 0, 0, 10)
        if pal.name == "light":  # wordmark is white: show icon + dark text instead
            logo = QLabel()
            logo.setText("<b style='font-size:15pt'>JPHON</b> <span style='color:%s;font-weight:600'>LAUNCHER</span>"
                         % pal.accent)
            logo.setContentsMargins(24, 4, 0, 14)
        sv.addWidget(logo)
        self.nav_group = QButtonGroup(self)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, text, ic in NAV:
            if key in SECTION_BEFORE:
                sv.addWidget(w.label(SECTION_BEFORE[key], "NavSection"))
            b = QPushButton(f"  {text}")
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(icons.icon(ic, pal.muted, 18, active_color=pal.accent))
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            sv.addWidget(b)
        sv.addStretch(1)
        self.side_foot = w.label(f"v{APP_VERSION}", "Small")
        self.side_foot.setContentsMargins(24, 0, 0, 0)
        sv.addWidget(self.side_foot)
        h.addWidget(side)

        # main column: header + stack
        main = QWidget()
        mv = QVBoxLayout(main)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        header = QWidget()
        header.setObjectName("Header")
        header.setFixedHeight(64)
        hh = QHBoxLayout(header)
        hh.setContentsMargins(28, 0, 20, 0)
        hh.setSpacing(12)
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("Search JPHON applications")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(460)
        self.search.addAction(icons.icon("search", pal.muted, 16), QLineEdit.LeadingPosition)
        hh.addWidget(self.search, 1)
        hh.addStretch(0)
        info = self.ctrl.info
        os_ic = {"windows": "windows", "macos": "apple"}.get(info.os, "monitor")
        self.os_label = QLabel()
        self.os_label.setText(f"<span>{info.os_name} · {info.arch}</span>")
        os_icon = QLabel()
        os_icon.setPixmap(icons.pixmap(os_ic, pal.text if info.supported else pal.bad, 15))
        self.os_label.setToolTip(info.reason or f"{info.os_name} ({info.os_version}), {info.arch}")
        hh.addWidget(os_icon)
        hh.addWidget(self.os_label)
        hh.addSpacing(8)
        self.net_icon = QLabel()
        self.net_label = w.label("Online", "Small")
        hh.addWidget(self.net_icon)
        hh.addWidget(self.net_label)
        hh.addSpacing(6)
        self.bell = QToolButton()
        self.bell.setIcon(icons.icon("bell", pal.text, 20))
        self.bell.setIconSize(QSize(20, 20))
        self.bell.setToolTip("Notifications")
        self.bell.setPopupMode(QToolButton.InstantPopup)
        self.bell_menu = QMenu(self.bell)
        self.bell_menu.aboutToShow.connect(self._fill_notifications)
        self.bell.setMenu(self.bell_menu)
        self.badge = w.label("", "Badge")
        self.badge.setParent(self.bell)
        self.badge.move(20, 2)
        self.badge.hide()
        hh.addWidget(self.bell)
        gear = QToolButton()
        gear.setIcon(icons.icon("settings", pal.text, 20))
        gear.setIconSize(QSize(20, 20))
        gear.setToolTip("Settings")
        gear.clicked.connect(lambda: self.navigate("settings"))
        hh.addWidget(gear)
        mv.addWidget(header)

        self.stack = QStackedWidget()
        mv.addWidget(self.stack, 1)
        h.addWidget(main, 1)

        self.pages = {
            "home": HomePage(self.ctrl, self),
            "all": LibraryPage(self.ctrl, self),
            "desktop": DesktopAppsPage(self.ctrl, self),
            "android": AndroidAppsPage(self.ctrl, self),
            "installed": InstalledPage(self.ctrl, self),
            "updates": UpdatesPage(self.ctrl, self),
            "downloads": DownloadsPage(self.ctrl, self),
            "settings": SettingsPage(self.ctrl, self),
            "about": AboutPage(self.ctrl, self),
            "details": ApplicationDetailsPage(self.ctrl, self),
        }
        for p in self.pages.values():
            self.stack.addWidget(p)
        self.toast_widget = w.Toast(self)
        self._set_online(self.ctrl.online)

    def _wire(self) -> None:
        c = self.ctrl
        self.search.textChanged.connect(self._on_search)
        c.states_changed.connect(self._refresh_all)
        c.catalog_changed.connect(self._refresh_all)
        c.app_changed.connect(self._refresh_app)
        c.busy_changed.connect(lambda app_id, _t: self._refresh_app(app_id))
        c.download_changed.connect(self._on_download)
        c.install_ready.connect(self._confirm_install)
        c.online_changed.connect(self._set_online)
        c.toast.connect(self.toast)
        c.launcher_update_changed.connect(self._on_launcher_update)
        c.notifications.changed.connect(self._update_badge)
        c.notifications.posted.connect(self._tray_message)

    def _build_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        m = QMenu()
        m.addAction("Open JPHON Launcher", self.show_normal)
        m.addAction("Check for Updates", self.check_updates)
        m.addAction("Downloads", lambda: (self.show_normal(), self.navigate("downloads")))
        m.addSeparator()
        m.addAction("Quit", self.quit)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: self.show_normal() if r in (QSystemTrayIcon.Trigger,
                                                                          QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()

    # -------------------------------------------------------------- routing ----
    def navigate(self, key: str) -> None:
        if key not in self.pages:
            return
        if key != self.current:
            self.history.append(self.current)
            self.history = self.history[-30:]
        self.current = key
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        if key in self.nav_buttons:
            self.nav_buttons[key].setChecked(True)
        if key not in ("details",):
            page.refresh()
        if self.search.text() and isinstance(page, LibraryPage):
            page.on_search(self.search.text())

    def back(self) -> None:
        while self.history and self.history[-1] == "details":
            self.history.pop()
        target = self.history.pop() if self.history else "home"
        self.navigate(target)
        if self.history and self.history[-1] == "details":
            self.history.pop()  # don't let "Back" bounce between the list and the details page

    def show_details(self, app_id: str) -> None:
        self.pages["details"].show_app(app_id)
        self.navigate("details")

    def do_action(self, app_id: str, action: str) -> None:
        c = self.ctrl
        if action == "details":
            self.show_details(app_id)
        elif action == "install":
            c.install(app_id)
        elif action == "update":
            c.update(app_id)
        elif action == "update_all":
            c.update_all()
        elif action == "repair":
            app = c.catalog.get(app_id)
            if app and self._ask("Repair " + app.name,
                                 f"Download and run the {app.name} {c.state(app_id).version} installer again? "
                                 "Your settings and data are kept."):
                c.repair(app_id)
        elif action == "open":
            c.open_app(app_id)
        elif action == "downloads":
            self.navigate("downloads")
        elif action == "install_now":
            t = c.downloads.latest_for_app(app_id)
            if t:
                c.install_downloaded(t.id)
        elif action == "uninstall":
            app = c.catalog.get(app_id)
            if not app:
                return
            where = "moved to the Trash" if c.info.os == MACOS else "removed using its own uninstaller"
            if self._ask(f"Uninstall {app.name}?",
                         f"{app.name} will be {where}. Windows may ask for administrator permission.", danger=True):
                c.uninstall(app_id, consent=True)

    def _ask(self, title: str, text: str, ok: str = "Continue", danger: bool = False) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(f"<b>{title}</b>")
        box.setInformativeText(text)
        yes = box.addButton(ok, QMessageBox.AcceptRole)
        yes.setObjectName("Danger" if danger else "Primary")
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    def _confirm_install(self, app_id: str, task_id: str) -> None:
        c = self.ctrl
        app = c.catalog.get(app_id)
        task = c.downloads.tasks.get(task_id)
        if not app or not task:
            return
        mode = c.pending_install.get(task_id, "install")
        verb = {"update": "Update", "repair": "Repair"}.get(mode, "Install")
        sig = {"valid": f"Digitally signed ({task.signature_detail})", "unsigned": "Not code-signed",
               "unknown": "Signature could not be checked"}.get(task.signature, task.signature or "Not checked")
        os_note = ("The installer will open. Windows may ask for administrator permission."
                   if c.info.os == WINDOWS else
                   "The application will be copied to your Applications folder. macOS Gatekeeper will check it "
                   "the first time it opens.")
        text = (f"<table cellspacing=4>"
                f"<tr><td>Version</td><td><b>{task.version}</b></td></tr>"
                f"<tr><td>Package</td><td>{task.asset.name} ({w.human_size(task.total)})</td></tr>"
                f"<tr><td>Platform</td><td>{OS_LABELS.get(task.os, task.os)} · {task.asset.arch}</td></tr>"
                f"<tr><td>Integrity</td><td>{'SHA-256 verified ✓' if task.verified else 'Not verified (no checksum)'}</td></tr>"
                f"<tr><td>Signature</td><td>{sig}</td></tr></table><br>{os_note}")
        if self.isHidden():
            self.show_normal()
        ok = self._ask(f"{verb} {app.name}?", text, ok=verb)
        c.run_installer(app_id, task_id, consent=ok)

    def locate(self, app_id: str) -> None:
        app = self.ctrl.catalog.get(app_id)
        if not app:
            return
        if self.ctrl.info.os == MACOS:
            path = QFileDialog.getExistingDirectory(self, f"Locate {app.name}.app", "/Applications")
        else:
            cfg = app.platform_config(WINDOWS) or {}
            exe = Path(cfg.get("executable") or "*.exe").name
            path, _ = QFileDialog.getOpenFileName(self, f"Locate {app.name}", "C:\\Program Files",
                                                  f"{app.name} ({exe});;Programs (*.exe)")
        if path:
            self.ctrl.locate(app_id, path)

    def open_folder(self, path: str) -> None:
        try:
            launcher_manager.open_folder(path)
        except launcher_manager.LaunchError as exc:
            self.toast(str(exc), "error")

    def check_updates(self) -> None:
        self.toast("Checking for updates…", "info")
        self.ctrl.detect_installed()
        self.ctrl.refresh(force=True, notify_updates=True)

    def update_launcher(self) -> None:
        lu = self.ctrl.launcher_update
        if not lu or lu.status != "available":
            return
        if self._ask("Update JPHON Launcher?", f"JPHON Launcher {lu.latest} will be downloaded and verified. "
                     "You can restart to apply it when the download completes."):
            t = self.ctrl.download_launcher_update()
            if t:
                self.navigate("downloads")

    def apply_launcher_update(self, task: DownloadTask) -> None:
        if not self._ask("Restart and update?", "JPHON Launcher will close, update itself and start again."):
            return
        try:
            self.ctrl.apply_launcher_update(task)
        except Exception as exc:  # noqa: BLE001
            self.toast(str(exc), "error")
            return
        self.quit(force=True)

    def toast(self, message: str, level: str = "info") -> None:
        self.toast_widget.show_message(message, level)

    def apply_theme(self, name: str) -> None:
        """Rebuild the UI with the new palette (simplest way to restyle custom-painted widgets)."""
        theme.set_theme(name)
        QApplication.instance().setStyleSheet(theme.qss(theme.current()))
        current = self.current
        old = self.centralWidget()
        self._build()
        old.deleteLater()
        self._set_online(self.ctrl.online)
        self._update_badge()
        self.search.textChanged.connect(self._on_search)
        self.navigate(current if current != "details" else "home")

    # ------------------------------------------------------------- signals ----
    def _on_search(self, text: str) -> None:
        page = self.pages[self.current]
        if text and not isinstance(page, LibraryPage):
            self.navigate("all")
            page = self.pages["all"]
        if isinstance(page, LibraryPage):
            page.on_search(text)

    def _refresh_all(self) -> None:
        page = self.pages.get(self.current)
        if page:
            page.refresh()
        upd = len(self.ctrl.updates())
        self.nav_buttons["updates"].setText(f"  Updates  ({upd})" if upd else "  Updates")

    def _refresh_app(self, app_id: str) -> None:
        page = self.pages.get(self.current)
        if page and hasattr(page, "refresh_app"):
            page.refresh_app(app_id)

    def _on_download(self, task: DownloadTask) -> None:
        active = sum(1 for t in self.ctrl.downloads.tasks.values() if t.status in ACTIVE_STATES)
        self.nav_buttons["downloads"].setText(f"  Downloads  ({active})" if active else "  Downloads")
        page = self.pages.get(self.current)
        if self.current == "downloads":
            page.on_task(task)
        elif self.current == "home":
            page.refresh_activity()
            page.refresh_app(task.app_id)
        elif hasattr(page, "refresh_app"):
            page.refresh_app(task.app_id)

    def _set_online(self, online: bool) -> None:
        pal = theme.current()
        self.net_icon.setPixmap(icons.pixmap("wifi" if online else "wifi-off", pal.ok if online else pal.warn, 15))
        self.net_label.setText("Online" if online else "Offline")
        self.net_label.setToolTip("Connected to GitHub" if online else
                                  "No connection: showing the last saved catalog and release information.")

    def _update_badge(self) -> None:
        n = self.ctrl.notifications.unread
        self.badge.setText(str(min(n, 99)))
        self.badge.adjustSize()
        self.badge.setVisible(n > 0)

    def _fill_notifications(self) -> None:
        m = self.bell_menu
        m.clear()
        items = self.ctrl.notifications.items[:12]
        if not items:
            a = m.addAction("No notifications")
            a.setEnabled(False)
        for n in items:
            a = m.addAction(f"{n.title} — {n.message}"[:110])
            if n.app_id and self.ctrl.catalog.get(n.app_id):
                a.triggered.connect(lambda _=False, i=n.app_id: self.show_details(i))
        if items:
            m.addSeparator()
            m.addAction("Clear all", self.ctrl.notifications.clear)
        QTimer.singleShot(0, self.ctrl.notifications.mark_all_read)

    def _tray_message(self, n) -> None:
        if self.tray and (self.isHidden() or not self.isActiveWindow()) and self.ctrl.settings.get(
                "download_notifications", True):
            icon = {"error": QSystemTrayIcon.Critical, "warning": QSystemTrayIcon.Warning}.get(n.level,
                                                                                               QSystemTrayIcon.Information)
            self.tray.showMessage(n.title, n.message, icon, 6000)

    def _on_launcher_update(self, lu) -> None:
        self.pages["about"].on_launcher_update(lu)
        if self.current == "updates":
            self.pages["updates"].refresh()

    # ------------------------------------------------------------ lifecycle ----
    def show_normal(self) -> None:
        self.show()
        self.setWindowState((self.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e) -> None:
        if (not self._really_quit and self.tray and sys.platform == "win32"
                and self.ctrl.settings.get("minimize_to_tray", True)):
            e.ignore()
            self.hide()
            if not getattr(self, "_tray_hint_shown", False):
                self._tray_hint_shown = True
                self.tray.showMessage(APP_NAME, "JPHON Launcher is still running in the system tray.",
                                      QSystemTrayIcon.Information, 4000)
            return
        if not self._confirm_quit():
            e.ignore()
            return
        self.ctrl.shutdown()
        if self.tray:
            self.tray.hide()
        e.accept()
        QApplication.instance().quit()

    def _confirm_quit(self) -> bool:
        if self._really_quit and getattr(self, "_force", False):
            return True
        active = [t for t in self.ctrl.downloads.tasks.values() if t.status in ACTIVE_STATES]
        if active and not self._ask("Quit JPHON Launcher?", f"{len(active)} download(s) in progress will be paused "
                                    "and can be resumed next time."):
            self._really_quit = False
            return False
        return True

    def quit(self, force: bool = False) -> None:
        self._really_quit = True
        self._force = force
        self.close()
