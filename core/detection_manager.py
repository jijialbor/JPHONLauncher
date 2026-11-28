"""Find JPHON applications that are already installed on this computer.

Windows (in this order):
  1. The Inno Setup uninstall key ``{AppId}_is1`` (HKLM 64-bit, HKLM 32-bit, HKCU)
  2. The MSI product code uninstall key, when configured
  3. Any uninstall entry whose DisplayName matches the catalog's ``display_names``
  4. ``known_paths`` from the catalog (environment variables expanded)
macOS:
  ``/Applications`` and ``~/Applications`` for the configured bundle names / bundle identifiers;
  the version comes from the bundle's Info.plist.

Records created by the launcher itself (local database) are re-checked so a manually deleted app
is shown as missing instead of "installed".
"""
from __future__ import annotations

import os
import plistlib
import sys
from dataclasses import dataclass
from pathlib import Path

from core.catalog_manager import CatalogApp
from core.platform_manager import MACOS, WINDOWS, PlatformInfo
from services.logging_service import get_logger

log = get_logger(__name__)

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


@dataclass
class Detected:
    app_id: str
    version: str
    install_dir: str
    executable: str
    method: str
    uninstall_string: str = ""
    quiet_uninstall_string: str = ""
    registry_key: str = ""
    bundle_id: str = ""


# ---------------------------------------------------------------- Windows ----
def _reg_views():
    import winreg
    return [
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "HKLM64"),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "HKLM32"),
        (winreg.HKEY_CURRENT_USER, 0, "HKCU"),
    ]


def _read_values(key) -> dict:
    import winreg
    out = {}
    i = 0
    while True:
        try:
            name, value, _ = winreg.EnumValue(key, i)
        except OSError:
            break
        out[name] = value
        i += 1
    return out


def read_uninstall_entry(subkey: str) -> tuple[dict, str] | None:
    import winreg
    for hive, view, label in _reg_views():
        try:
            with winreg.OpenKey(hive, f"{UNINSTALL_KEY}\\{subkey}", 0, winreg.KEY_READ | view) as k:
                return _read_values(k), f"{label}\\{subkey}"
        except OSError:
            continue
    return None


def iter_uninstall_entries():
    import winreg
    seen = set()
    for hive, view, label in _reg_views():
        try:
            root = winreg.OpenKey(hive, UNINSTALL_KEY, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                if (label, sub) in seen:
                    continue
                seen.add((label, sub))
                try:
                    with winreg.OpenKey(root, sub) as k:
                        yield _read_values(k), f"{label}\\{sub}"
                except OSError:
                    continue


def _exe_from_entry(values: dict, exe_name: str) -> tuple[str, str]:
    loc = (values.get("InstallLocation") or "").strip().strip('"')
    if not loc:
        icon = (values.get("DisplayIcon") or "").split(",")[0].strip().strip('"')
        if icon:
            loc = str(Path(icon).parent)
    exe = str(Path(loc) / exe_name) if (loc and exe_name) else ""
    return loc.rstrip("\\/"), exe


def _detect_windows(app: CatalogApp, cfg: dict) -> Detected | None:
    det = cfg.get("detection") or {}
    exe_name = cfg.get("executable") or ""
    keys = []
    if det.get("inno_app_id"):
        keys.append((f"{det['inno_app_id']}_is1", "registry (Inno Setup)"))
    if det.get("msi_product_code"):
        keys.append((det["msi_product_code"], "registry (MSI)"))
    for sub, method in keys:
        found = read_uninstall_entry(sub)
        if found:
            values, where = found
            loc, exe = _exe_from_entry(values, exe_name)
            return Detected(app.id, str(values.get("DisplayVersion") or ""), loc, exe, method,
                            str(values.get("UninstallString") or ""),
                            str(values.get("QuietUninstallString") or ""), where)
    names = {n.lower() for n in det.get("display_names") or []}
    if names:
        for values, where in iter_uninstall_entries():
            dn = str(values.get("DisplayName") or "").lower()
            if dn and any(dn == n or dn.startswith(n + " ") for n in names):
                loc, exe = _exe_from_entry(values, exe_name)
                return Detected(app.id, str(values.get("DisplayVersion") or ""), loc, exe, "registry (name)",
                                str(values.get("UninstallString") or ""),
                                str(values.get("QuietUninstallString") or ""), where)
    for raw in det.get("known_paths") or []:
        folder = Path(os.path.expandvars(raw))
        exe = folder / exe_name if exe_name else None
        if exe and exe.is_file():
            return Detected(app.id, "", str(folder), str(exe), "known path")
    return None


# ------------------------------------------------------------------ macOS ----
def app_dirs() -> list[Path]:
    return [Path("/Applications"), Path.home() / "Applications"]


def read_bundle(app_path: Path) -> dict:
    plist = app_path / "Contents" / "Info.plist"
    try:
        with open(plist, "rb") as f:
            return plistlib.load(f)
    except Exception:  # noqa: BLE001
        return {}


def _detect_macos(app: CatalogApp, cfg: dict) -> Detected | None:
    det = cfg.get("detection") or {}
    names = list(det.get("bundle_names") or [])
    bundle = (cfg.get("install") or {}).get("app_bundle")
    if bundle and bundle not in names:
        names.insert(0, bundle)
    ids = {i.lower() for i in det.get("bundle_ids") or []}
    for d in app_dirs():
        for n in names:
            p = d / n
            if p.is_dir():
                info = read_bundle(p)
                return Detected(app.id, str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or ""),
                                str(d), str(p), "application bundle", bundle_id=str(info.get("CFBundleIdentifier") or ""))
    if ids:
        for d in app_dirs():
            if not d.is_dir():
                continue
            for p in d.glob("*.app"):
                info = read_bundle(p)
                if str(info.get("CFBundleIdentifier") or "").lower() in ids:
                    return Detected(app.id, str(info.get("CFBundleShortVersionString") or ""), str(d), str(p),
                                    "bundle identifier", bundle_id=str(info.get("CFBundleIdentifier")))
    return None


# ----------------------------------------------------------------- public ----
def detect(app: CatalogApp, info: PlatformInfo) -> Detected | None:
    if not app.is_desktop:
        return None
    cfg = app.platform_config(info.os)
    if not cfg:
        return None
    try:
        if info.os == WINDOWS and sys.platform == "win32":
            return _detect_windows(app, cfg)
        if info.os == MACOS and sys.platform == "darwin":
            return _detect_macos(app, cfg)
    except Exception:  # noqa: BLE001
        log.exception("Detection failed for %s", app.id)
    return None


def executable_exists(path: str) -> bool:
    if not path:
        return False
    p = Path(path)
    return p.is_dir() if p.suffix.lower() == ".app" else p.is_file()


def validate_manual_location(app: CatalogApp, info: PlatformInfo, chosen: str) -> tuple[bool, str, str]:
    """Check a user-picked executable/.app. Returns (ok, version, message)."""
    cfg = app.platform_config(info.os) or {}
    p = Path(chosen)
    if info.os == WINDOWS:
        if p.suffix.lower() != ".exe" or not p.is_file():
            return False, "", "Choose the application's .exe file."
        expected = (cfg.get("executable") or "").lower()
        if expected and p.name.lower() != Path(expected).name.lower():
            return False, "", f"This does not look like {app.name}: expected “{Path(expected).name}”."
        return True, "", ""
    if info.os == MACOS:
        if p.suffix.lower() != ".app" or not p.is_dir():
            return False, "", "Choose the application's .app bundle."
        det = cfg.get("detection") or {}
        names = {n.lower() for n in (det.get("bundle_names") or [])}
        bundle = ((cfg.get("install") or {}).get("app_bundle") or "").lower()
        ids = {i.lower() for i in det.get("bundle_ids") or []}
        plist = read_bundle(p)
        if (names or bundle) and p.name.lower() not in names | {bundle} and \
                str(plist.get("CFBundleIdentifier", "")).lower() not in ids:
            return False, "", f"This does not look like {app.name}."
        return True, str(plist.get("CFBundleShortVersionString") or ""), ""
    return False, "", "This operating system is not supported."
