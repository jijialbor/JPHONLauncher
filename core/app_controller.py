"""Application controller: the single object the UI talks to.

It owns the catalog, release states, installed-app records and the download/installer/update
managers, runs network and installer work on a thread pool, and reports back through Qt signals
(always delivered on the UI thread).
"""
from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from core import detection_manager, launcher_manager, update_manager
from core.catalog_manager import Catalog, CatalogApp, CatalogManager
from core.download_manager import COMPLETED, DOWNLOADING, FAILED, PAUSED, QUEUED, VERIFYING, DownloadManager, DownloadTask
from core.github_manager import PENDING, GitHubManager, ReleaseState
from core.installer_manager import InstallError, InstallerManager
from core.platform_manager import PlatformInfo, detect
from core.settings_manager import Settings
from database.database import Database
from database.models import InstalledApp
from services import network_service
from services.github_api import GitHubApi
from services.logging_service import get_logger
from services.notification_service import ERROR, SUCCESS, WARNING, NotificationCenter

log = get_logger(__name__)

# Per-app display status (desktop)
S_CHECKING = "checking"
S_AVAILABLE = "available"
S_INSTALLED = "installed"
S_UPDATE = "update_available"
S_DOWNLOADING = "downloading"
S_READY = "ready_to_install"
S_INSTALLING = "installing"
S_NOT_PLATFORM = "not_available_platform"
S_NO_RELEASE = "no_release"
S_COMING_SOON = "coming_soon"
S_UNSUPPORTED_OS = "unsupported_os"
S_ERROR = "error"
S_ANDROID = "android"


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Job(QRunnable):
    def __init__(self, fn: Callable, on_done: Callable | None, on_fail: Callable | None):
        super().__init__()
        self.fn, self.sig = fn, _Signals()
        if on_done:
            self.sig.done.connect(on_done)
        if on_fail:
            self.sig.failed.connect(on_fail)

    def run(self):
        try:
            self.sig.done.emit(self.fn())
        except Exception as exc:  # noqa: BLE001
            log.error("Background job failed: %s\n%s", exc, traceback.format_exc())
            self.sig.failed.emit(str(exc))


class AppController(QObject):
    catalog_changed = Signal()
    app_changed = Signal(str)                 # app_id
    states_changed = Signal()
    download_changed = Signal(object)         # DownloadTask
    install_ready = Signal(str, str)          # app_id, task_id  -> UI asks for consent
    online_changed = Signal(bool)
    launcher_update_changed = Signal(object)  # LauncherUpdate
    busy_changed = Signal(str, str)           # app_id, text ('' = idle)
    toast = Signal(str, str)                  # message, level

    def __init__(self):
        super().__init__()
        self.settings = Settings()
        self.db = Database()
        self.info: PlatformInfo = detect()
        self.notifications = NotificationCenter()
        self._jobs: set = set()
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(8, self.pool.maxThreadCount()))
        self.catalogs = CatalogManager()
        self.api = GitHubApi(fresh_seconds=int(network_service.catalog_config().get("release_cache_minutes", 30)) * 60)
        self.gh = GitHubManager(self.api)
        self.installer = InstallerManager(self.db, self.info, self.settings)
        self.downloads = DownloadManager(self.db, lambda: self.settings.download_dir, lambda: self.settings.max_downloads,
                                         lambda: bool(self.settings.get("allow_unverified_packages", False)))
        self.downloads.listeners.append(self._on_download_thread)
        self._dl_bridge = _Signals()
        self._dl_bridge.done.connect(self._on_download_ui)

        self.catalog: Catalog = self.catalogs.load_offline()
        self.states: dict[str, ReleaseState] = {a.id: ReleaseState(PENDING) for a in self.catalog.apps}
        self.installed: dict[str, InstalledApp] = {r.app_id: r for r in self.db.list_installed()}
        self.busy: dict[str, str] = {}
        self.pending_install: dict[str, str] = {}     # task_id -> mode (install/update/repair)
        self.online = True
        self.last_checked: float = 0
        self.launcher_update: update_manager.LauncherUpdate | None = None

        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(lambda: self.refresh(force=False, notify_updates=True))
        self._apply_update_timer()
        self._net_timer = QTimer(self)
        self._net_timer.timeout.connect(self.check_online)
        self._net_timer.start(30_000)

    # ------------------------------------------------------------------ jobs ----
    def run(self, fn: Callable, on_done: Callable | None = None, on_fail: Callable | None = None) -> None:
        """Run fn on the thread pool; callbacks run on the UI thread.

        The job (and its signal object) is kept alive here until its result has been delivered —
        otherwise Python may collect it first and the queued signal is silently dropped.
        """
        holder: dict = {}

        def finish(cb, value):
            self._jobs.discard(holder.get("job"))
            if cb:
                cb(value)
        job = _Job(fn, lambda v: finish(on_done, v), lambda e: finish(on_fail, e))
        job.setAutoDelete(False)
        holder["job"] = job
        self._jobs.add(job)
        self.pool.start(job)

    def _apply_update_timer(self) -> None:
        hours = max(1, int(self.settings.get("update_check_hours", 6) or 6))
        if self.settings.get("auto_check_updates", True):
            self._update_timer.start(hours * 3600 * 1000)
        else:
            self._update_timer.stop()

    # --------------------------------------------------------------- refresh ----
    def start(self) -> None:
        self.detect_installed()
        self.check_online()
        self.refresh(force=False, notify_updates=True)
        if self.settings.get("check_launcher_updates", True):
            self.check_launcher_update()

    def check_online(self) -> None:
        def done(ok):
            if ok != self.online:
                self.online = ok
                self.online_changed.emit(ok)
        self.run(network_service.is_online, done)

    def refresh(self, force: bool = False, notify_updates: bool = False) -> None:
        """Fetch the remote catalog, then resolve every application's release (in parallel)."""
        channel = self.settings.get("release_channel", "stable")

        def work():
            remote = self.catalogs.fetch_remote()
            if remote:
                self.catalogs.refresh_assets(remote)
            cat = remote or self.catalog
            with ThreadPoolExecutor(max_workers=4) as ex:
                states = dict(zip([a.id for a in cat.apps],
                                  ex.map(lambda a: self.gh.resolve(a, self.info, channel, force), cat.apps)))
            return cat, states

        def done(result):
            cat, states = result
            changed = cat is not self.catalog
            self.catalog = cat
            before = {k: v for k, v in self.updates().items()}
            self.states = states
            self.last_checked = time.time()
            self.detect_installed(emit=False)
            if changed:
                self.catalog_changed.emit()
            self.states_changed.emit()
            if notify_updates:
                for app_id, upd in self.updates().items():
                    if app_id not in before:
                        self.notifications.post("Update available", f"{upd.app_name} {upd.latest} is available "
                                                f"(installed: {upd.installed}).", WARNING, app_id)
                if self.settings.get("auto_install_updates") and not self.settings.get("ask_before_updating", True):
                    self.update_all()

        self.run(work, done, lambda e: self.toast.emit(f"Could not check for updates: {e}", ERROR))

    def detect_installed(self, emit: bool = True) -> None:
        """Merge database records with what is actually on disk."""
        for app in self.catalog.desktop_apps:
            rec = self.db.get_installed(app.id)
            det = detection_manager.detect(app, self.info)
            if det and detection_manager.executable_exists(det.executable):
                if not rec or rec.installed_version != det.version or rec.executable_path != det.executable:
                    rec = self.installer.register_detected(app, det)
                    if rec.source == "detected":
                        self.db.add_activity("detected", app.id, f"Found {app.name} {det.version} on this computer")
            elif rec and rec.source in ("launcher", "detected") and not detection_manager.executable_exists(rec.executable_path):
                self.db.remove_installed(app.id)  # removed outside the launcher
                rec = None
            elif rec and rec.source == "manual" and not detection_manager.executable_exists(rec.executable_path):
                rec.status = "broken"
            if rec:
                self.installed[app.id] = rec
            else:
                self.installed.pop(app.id, None)
        if emit:
            self.states_changed.emit()

    # ---------------------------------------------------------------- status ----
    def state(self, app_id: str) -> ReleaseState:
        return self.states.get(app_id) or ReleaseState(PENDING)

    def updates(self) -> dict[str, update_manager.UpdateInfo]:
        out = {}
        for app in self.catalog.desktop_apps:
            u = update_manager.find_update(self.installed.get(app.id), self.state(app.id))
            if u:
                out[app.id] = u
        return out

    def app_status(self, app: CatalogApp) -> str:
        if app.is_android:
            return S_ANDROID
        if app.id in self.busy:
            return S_INSTALLING
        task = self.downloads.latest_for_app(app.id)
        if task and task.status in (QUEUED, DOWNLOADING, VERIFYING, PAUSED):
            return S_DOWNLOADING
        if task and task.id in self.pending_install and task.status == COMPLETED:
            return S_READY
        inst = self.installed.get(app.id)
        st = self.state(app.id)
        if inst:
            return S_UPDATE if update_manager.find_update(inst, st) else S_INSTALLED
        if not self.info.supported:
            return S_UNSUPPORTED_OS
        if app.status == "coming_soon" or st.status == "no_repo":
            return S_COMING_SOON
        if st.status == PENDING:
            return S_CHECKING
        if st.status in ("no_release", "repo_not_found"):
            return S_NO_RELEASE
        if st.status == "no_compatible_asset" or not app.platform_config(self.info.os):
            return S_NOT_PLATFORM
        if st.status in ("error", "rate_limited"):
            return S_ERROR
        return S_AVAILABLE if st.asset else S_NOT_PLATFORM

    def os_availability(self, app: CatalogApp) -> dict[str, str]:
        """Per desktop OS: 'available' (real installer published), 'not_published' or 'unknown'."""
        st = self.state(app.id)
        out = {}
        for os_key in app.declared_os():
            if os_key in st.os_assets:
                out[os_key] = "available"
            elif st.status == PENDING:
                out[os_key] = "unknown"
            else:
                out[os_key] = "not_published"
        return out

    # --------------------------------------------------------------- actions ----
    def install(self, app_id: str, mode: str = "install") -> None:
        app = self.catalog.get(app_id)
        if not app or not app.is_desktop:
            self.toast.emit("Android applications are installed on the phone, not on this computer.", WARNING)
            return
        st = self.state(app_id)
        if not st.asset or not st.release:
            self.toast.emit(f"{app.name}: {st.text}", WARNING)
            return
        if mode == "install" and app_id in self.installed and mode != "repair":
            inst = self.installed[app_id]
            if detection_manager.executable_exists(inst.executable_path):
                self.toast.emit(f"{app.name} is already installed.", WARNING)
                return
        try:
            task = self.downloads.enqueue(app.id, app.name, st.release.version, self.info.os, st.asset,
                                          purpose="update" if mode == "update" else "install")
        except Exception as exc:  # noqa: BLE001
            self.toast.emit(str(exc), ERROR)
            return
        self.pending_install[task.id] = mode
        self.app_changed.emit(app_id)
        if task.status == COMPLETED:
            self.install_ready.emit(app.id, task.id)
        else:
            self.toast.emit(f"Downloading {app.name} {st.release.version}…", "info")

    def repair(self, app_id: str) -> None:
        self.install(app_id, mode="repair")

    def update(self, app_id: str) -> None:
        self.install(app_id, mode="update")

    def update_all(self) -> None:
        ups = self.updates()
        if not ups:
            self.toast.emit("All applications are up to date.", SUCCESS)
        for app_id in ups:
            self.update(app_id)

    def run_installer(self, app_id: str, task_id: str, consent: bool) -> None:
        """Called by the UI after the user confirmed (or declined) running the installer."""
        mode = self.pending_install.pop(task_id, "install")
        if not consent:
            self.toast.emit("Installation postponed. You can install it later from the Downloads page.", "info")
            self.app_changed.emit(app_id)
            return
        app = self.catalog.get(app_id)
        task = self.downloads.tasks.get(task_id)
        st = self.state(app_id)
        if not app or not task:
            return
        # The checksum used is the one from the *current* release information, not the download record.
        expected = (st.asset.sha256 if st.asset and st.asset.name == task.asset.name else None) or task.asset.sha256
        self.busy[app_id] = "Installing…" if mode != "update" else "Updating…"
        self.busy_changed.emit(app_id, self.busy[app_id])
        self.app_changed.emit(app_id)

        def work():
            return self.installer.install(app, task.asset, task.dest, task.version, expected, consent=True, mode=mode)

        def done(result):
            self.busy.pop(app_id, None)
            self.busy_changed.emit(app_id, "")
            if result.record:
                self.installed[app_id] = result.record
            self.notifications.post(result.message, f"{app.name} is ready to open.", SUCCESS, app_id)
            self.toast.emit(result.message, SUCCESS)
            self.states_changed.emit()

        def fail(msg):
            self.busy.pop(app_id, None)
            self.busy_changed.emit(app_id, "")
            self.notifications.post(f"{app.name} was not installed", msg, ERROR, app_id)
            self.toast.emit(msg, ERROR)
            self.detect_installed()
        self.run(work, done, fail)

    def install_downloaded(self, task_id: str) -> None:
        """Install a completed download from the Downloads page."""
        task = self.downloads.tasks.get(task_id)
        if not task or task.status != COMPLETED or task.purpose == "launcher":
            return
        self.pending_install[task_id] = "update" if task.app_id in self.installed else "install"
        self.install_ready.emit(task.app_id, task_id)

    def uninstall(self, app_id: str, consent: bool) -> None:
        app = self.catalog.get(app_id)
        if not app or not consent:
            return
        self.busy[app_id] = "Uninstalling…"
        self.busy_changed.emit(app_id, self.busy[app_id])

        def done(result):
            self.busy.pop(app_id, None)
            self.installed.pop(app_id, None)
            self.busy_changed.emit(app_id, "")
            self.toast.emit(result.message, SUCCESS)
            self.states_changed.emit()

        def fail(msg):
            self.busy.pop(app_id, None)
            self.busy_changed.emit(app_id, "")
            self.toast.emit(msg, ERROR)
            self.detect_installed()
        self.run(lambda: self.installer.uninstall(app, consent=True), done, fail)

    def open_app(self, app_id: str) -> None:
        inst = self.installed.get(app_id)
        if not inst:
            self.toast.emit("This application is not installed.", WARNING)
            return
        try:
            launcher_manager.launch(self.db, app_id, inst.executable_path)
            self.db.add_activity("launch", app_id, f"Opened {inst.app_name}")
        except launcher_manager.LaunchError as exc:
            self.toast.emit(str(exc), ERROR)

    def locate(self, app_id: str, path: str) -> bool:
        app = self.catalog.get(app_id)
        if not app:
            return False
        try:
            rec = self.installer.register_manual(app, path)
        except InstallError as exc:
            self.toast.emit(str(exc), ERROR)
            return False
        self.installed[app_id] = rec
        self.toast.emit(f"{app.name} registered.", SUCCESS)
        self.states_changed.emit()
        return True

    def forget(self, app_id: str) -> None:
        self.db.remove_installed(app_id)
        self.installed.pop(app_id, None)
        self.states_changed.emit()

    # ----------------------------------------------------------- downloads ----
    def _on_download_thread(self, task: DownloadTask) -> None:
        self._dl_bridge.done.emit(task)  # cross-thread: delivered on the UI thread

    @Slot(object)
    def _on_download_ui(self, task: DownloadTask) -> None:
        self.download_changed.emit(task)
        if task.status == COMPLETED and task.purpose == "launcher":
            return
        if task.status == COMPLETED and task.id in self.pending_install and task.app_id not in self.busy:
            if getattr(task, "_announced", False):
                return
            task._announced = True  # type: ignore[attr-defined]
            if self.settings.get("download_notifications", True):
                self.notifications.post("Download complete", f"{task.app_name} {task.version} verified.", SUCCESS,
                                        task.app_id)
            self.install_ready.emit(task.app_id, task.id)
        elif task.status == FAILED and not getattr(task, "_failed_announced", False):
            task._failed_announced = True  # type: ignore[attr-defined]
            self.pending_install.pop(task.id, None)
            self.notifications.post(f"{task.app_name} download failed", task.error, ERROR, task.app_id)
        self.app_changed.emit(task.app_id)

    # ------------------------------------------------------- launcher update ----
    def check_launcher_update(self, force: bool = False, on_done: Callable | None = None) -> None:
        channel = self.settings.get("release_channel", "stable")

        def done(res):
            self.launcher_update = res
            self.launcher_update_changed.emit(res)
            if res.status == "available":
                self.notifications.post("JPHON Launcher update", res.message, WARNING)
            if on_done:
                on_done(res)
        self.run(lambda: update_manager.check_launcher_update(self.gh, self.catalog.launcher, self.info, channel, force),
                 done, lambda e: on_done and on_done(update_manager.LauncherUpdate("error", message=e)))

    def download_launcher_update(self) -> DownloadTask | None:
        lu = self.launcher_update
        if not lu or lu.status != "available" or not lu.asset:
            return None
        return self.downloads.enqueue("jphon_launcher", "JPHON Launcher", lu.latest, self.info.os, lu.asset,
                                      purpose="launcher")

    def apply_launcher_update(self, task: DownloadTask) -> None:
        if task.status != COMPLETED or not task.verified:
            raise RuntimeError("The launcher update has not been downloaded and verified yet.")
        update_manager.start_self_update(Path(task.dest), self.info)

    def shutdown(self) -> None:
        self.downloads.shutdown()
