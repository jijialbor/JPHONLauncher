"""OS-aware installation, repair and uninstallation.

Install flow (each step must pass before the next):
  1. The package's OS matches this computer, and its type is valid for this OS.
  2. The architecture is compatible (checked when the asset was selected).
  3. Enough free disk space.
  4. SHA-256 re-checked right before running (the file could have changed since download).
  5. Code signature checked: an invalid signature always blocks; unsigned blocks only if the
     catalog sets require_signature.
  6. The platform back-end runs the installer (the user already consented in the UI).
  7. The app is detected/verified on disk and registered in the database.

Nothing here runs without ``consent=True``; the UI asks the user first.
"""
from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from core import detection_manager, integrity_manager
from core.catalog_manager import CatalogApp
from core.github_manager import OS_EXTENSIONS, AssetInfo
from core.paths import default_install_dir
from core.platform_manager import MACOS, WINDOWS, PlatformInfo, free_disk_bytes
from database.database import Database, now_iso
from database.models import InstalledApp
from services.logging_service import get_logger

log = get_logger(__name__)

PROFILE_FOR_TYPE = {
    WINDOWS: {"exe": {"inno", "nsis", "interactive"}, "msi": {"msi"}, "zip": {"zip_portable"}},
    MACOS: {"dmg": {"dmg_app"}, "pkg": {"pkg"}, "zip": {"zip_app"}},
}
DEFAULT_PROFILE = {(WINDOWS, "exe"): "interactive", (WINDOWS, "msi"): "msi", (WINDOWS, "zip"): "zip_portable",
                   (MACOS, "dmg"): "dmg_app", (MACOS, "pkg"): "pkg", (MACOS, "zip"): "zip_app"}


class InstallError(Exception):
    pass


@dataclass
class InstallResult:
    ok: bool
    message: str
    record: InstalledApp | None = None
    signature: str = ""


class InstallerManager:
    def __init__(self, db: Database, info: PlatformInfo, settings):
        self.db = db
        self.info = info
        self.settings = settings

    # ---------------------------------------------------------------- checks ----
    def preflight(self, app: CatalogApp, asset: AssetInfo, file: Path, expected_sha256: str | None) -> tuple[dict, str]:
        """Return (platform cfg, profile) or raise InstallError."""
        if not app.is_desktop:
            raise InstallError(f"{app.name} is an Android application and cannot be installed on this computer.")
        if not self.info.supported:
            raise InstallError(self.info.reason or "This operating system is not supported.")
        if asset.os != self.info.os:
            raise InstallError(f"This package is for {asset.os}, not {self.info.os}.")
        cfg = app.platform_config(self.info.os)
        if not cfg:
            raise InstallError(f"{app.name} is not available for this platform.")
        ext_types = OS_EXTENSIONS[self.info.os]
        ptype = next((t for e, t in ext_types.items() if file.name.lower().endswith(e)), None)
        if not ptype or ptype != asset.package_type:
            raise InstallError(f"“{file.name}” is not a valid {self.info.os} package.")
        profile = (cfg.get("install") or {}).get("profile") or DEFAULT_PROFILE[(self.info.os, ptype)]
        if profile not in PROFILE_FOR_TYPE[self.info.os].get(ptype, set()):
            profile = DEFAULT_PROFILE[(self.info.os, ptype)]
        if not file.is_file():
            raise InstallError("The downloaded file is missing. Download it again.")
        free = free_disk_bytes(default_install_dir())
        need = file.stat().st_size * 3
        if 0 <= free < need:
            raise InstallError(f"Not enough disk space to install ({need / 1e6:.0f} MB needed).")
        if expected_sha256:
            ok, actual = integrity_manager.verify_sha256(file, expected_sha256)
            if not ok:
                raise InstallError("SHA-256 check failed: the file does not match its published checksum. "
                                   "It will not be installed.")
        elif not self.settings.get("allow_unverified_packages", False):
            raise InstallError("This package has no published SHA-256 checksum and cannot be verified.")
        return cfg, profile

    # --------------------------------------------------------------- install ----
    def install(self, app: CatalogApp, asset: AssetInfo, file: Path, version: str, expected_sha256: str | None,
                consent: bool, mode: str = "install") -> InstallResult:
        if not consent:
            raise InstallError("The installer was not started because you did not confirm it.")
        cfg, profile = self.preflight(app, asset, file, expected_sha256)
        sig = integrity_manager.check_signature(file)
        if sig.blocks_install:
            raise InstallError(f"The installer's digital signature is invalid: {sig.detail}")
        if cfg.get("require_signature") and sig.status != integrity_manager.SIG_VALID:
            raise InstallError("This application requires a valid digital signature, and the installer has none.")
        silent = bool(self.settings.get("silent_install", False) or (cfg.get("install") or {}).get("silent"))
        install_dir, executable, itype = "", "", asset.package_type

        if self.info.os == WINDOWS:
            from core.installers import windows_installer as w
            if profile in ("inno", "nsis", "interactive"):
                w.install_exe(file, profile, silent, bool((cfg.get("install") or {}).get("requires_admin")))
            elif profile == "msi":
                w.install_msi(file, silent)
            elif profile == "zip_portable":
                root = Path(self.settings.get("install_directory") or default_install_dir())
                exe = w.install_zip(file, root / app.id, cfg.get("executable") or f"{app.name}.exe")
                install_dir, executable = str(exe.parent), str(exe)
                if self.settings.get("create_desktop_shortcuts", True):
                    start, desk = w.shortcut_paths(app.name)
                    w.create_shortcut(start, exe, exe.parent, app.short_description)
                    w.create_shortcut(desk, exe, exe.parent, app.short_description)
        elif self.info.os == MACOS:
            from core.installers import macos_installer as m
            m.add_quarantine(file)
            bundle = (cfg.get("install") or {}).get("app_bundle")
            if profile == "dmg_app":
                app_path = m.install_dmg(file, bundle)
                install_dir, executable = str(app_path.parent), str(app_path)
            elif profile == "zip_app":
                app_path = m.install_zip_app(file, bundle)
                install_dir, executable = str(app_path.parent), str(app_path)
            elif profile == "pkg":
                m.install_pkg(file)

        # Verify: the app must now be found on disk.
        det = detection_manager.detect(app, self.info)
        if det and detection_manager.executable_exists(det.executable):
            install_dir = install_dir or det.install_dir
            executable = executable or det.executable
            found_version = det.version
        else:
            found_version = ""
        if not executable or not detection_manager.executable_exists(executable):
            raise InstallError("The installer finished, but the application could not be found afterwards. "
                               "If you cancelled the installer, nothing was changed.")
        if self.info.os == MACOS and sys.platform == "darwin":
            from core.installers import macos_installer as m
            found_version = found_version or m.bundle_version(Path(executable))
        rec = InstalledApp(
            app_id=app.id, app_name=app.name, installed_version=found_version or version,
            operating_system=self.info.os, architecture=asset.arch if asset.arch != "unspecified" else self.info.arch,
            install_dir=install_dir, executable_path=executable, installed_at=now_iso(), install_type=itype,
            status="installed", package_sha256=expected_sha256 or "", source="launcher",
            extra={"profile": profile, "asset": asset.name, "signature": sig.status,
                   "registry_key": det.registry_key if det else "",
                   "uninstall_string": det.uninstall_string if det else "",
                   "quiet_uninstall_string": det.quiet_uninstall_string if det else ""},
        )
        self.db.upsert_installed(rec)
        if mode in ("update", "repair"):
            self.db.set_installed_version(app.id, rec.installed_version)
        verb = {"update": "Updated", "repair": "Repaired"}.get(mode, "Installed")
        self.db.add_activity(mode if mode in ("update", "repair") else "install", app.id,
                             f"{verb} {app.name} {rec.installed_version}")
        return InstallResult(True, f"{verb} {app.name} {rec.installed_version}", rec, sig.status)

    # ------------------------------------------------------------- uninstall ----
    def uninstall(self, app: CatalogApp, consent: bool) -> InstallResult:
        if not consent:
            raise InstallError("Uninstall was not started because you did not confirm it.")
        rec = self.db.get_installed(app.id)
        det = detection_manager.detect(app, self.info)
        silent = bool(self.settings.get("silent_install", False))
        if self.info.os == WINDOWS:
            from core.installers import windows_installer as w
            if rec and rec.install_type == "zip":
                managed = Path(self.settings.get("install_directory") or default_install_dir()).resolve()
                target = Path(rec.install_dir).resolve()
                if managed in target.parents:
                    shutil.rmtree(target, ignore_errors=False)
                for lnk in w.shortcut_paths(app.name):
                    if lnk.exists():
                        lnk.unlink()
            else:
                us = (det.uninstall_string if det else "") or (rec.extra.get("uninstall_string") if rec else "")
                qs = (det.quiet_uninstall_string if det else "") or (rec.extra.get("quiet_uninstall_string") if rec else "")
                w.uninstall_registered(us, qs, silent)
        elif self.info.os == MACOS:
            from core.installers import macos_installer as m
            path = (det.executable if det else "") or (rec.executable_path if rec else "")
            if not path or not path.endswith(".app"):
                raise InstallError("The application bundle could not be found.")
            m.move_to_trash(Path(path))
        still = detection_manager.detect(app, self.info)
        if still and detection_manager.executable_exists(still.executable):
            raise InstallError(f"{app.name} is still installed. The uninstaller may have been cancelled.")
        self.db.remove_installed(app.id)
        self.db.add_activity("uninstall", app.id, f"Uninstalled {app.name}")
        return InstallResult(True, f"Uninstalled {app.name}")

    # ------------------------------------------------------------ registration ----
    def register_detected(self, app: CatalogApp, det: detection_manager.Detected) -> InstalledApp:
        existing = self.db.get_installed(app.id)
        rec = InstalledApp(
            app_id=app.id, app_name=app.name, installed_version=det.version or (existing.installed_version if existing else ""),
            operating_system=self.info.os, architecture=self.info.arch, install_dir=det.install_dir,
            executable_path=det.executable, installed_at=existing.installed_at if existing else now_iso(),
            install_type=existing.install_type if existing else "detected", status="installed",
            package_sha256=existing.package_sha256 if existing else "",
            source=existing.source if existing else "detected",
            extra={**(existing.extra if existing else {}), "registry_key": det.registry_key,
                   "uninstall_string": det.uninstall_string, "quiet_uninstall_string": det.quiet_uninstall_string,
                   "detection": det.method},
        )
        self.db.upsert_installed(rec)
        return rec

    def register_manual(self, app: CatalogApp, path: str) -> InstalledApp:
        ok, version, msg = detection_manager.validate_manual_location(app, self.info, path)
        if not ok:
            raise InstallError(msg)
        p = Path(path)
        rec = InstalledApp(app_id=app.id, app_name=app.name, installed_version=version,
                           operating_system=self.info.os, architecture=self.info.arch,
                           install_dir=str(p.parent), executable_path=str(p), installed_at=now_iso(),
                           install_type="manual", status="installed", source="manual")
        self.db.upsert_installed(rec)
        self.db.add_activity("register", app.id, f"Registered existing {app.name} installation")
        return rec
