"""macOS installation back-end: DMG (copy the .app), PKG (Apple Installer) and ZIP (.app inside).

Gatekeeper is respected, never bypassed: downloaded files are given the same quarantine attribute a
browser would set, so macOS checks the app's signature/notarization on first launch and asks the
user to confirm. The launcher never removes quarantine and never disables Gatekeeper.

User data lives in ~/Library and is not touched; updates only replace the .app bundle.
"""
from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from core.safe_zip import check_archive
from services.logging_service import get_logger

log = get_logger(__name__)


def add_quarantine(path: Path) -> None:
    """Mark a downloaded file like a browser does so Gatekeeper assesses it."""
    value = f"0081;{int(time.time()):x};JPHON Launcher;"
    try:
        subprocess.run(["/usr/bin/xattr", "-w", "com.apple.quarantine", value, str(path)],
                       capture_output=True, timeout=30)
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not set quarantine attribute: %s", exc)


def applications_dir() -> Path:
    system = Path("/Applications")
    if os.access(system, os.W_OK):
        return system
    user = Path.home() / "Applications"
    user.mkdir(exist_ok=True)
    return user


def _find_bundle(root: Path, wanted: str | None) -> Path:
    if wanted and (root / wanted).is_dir():
        return root / wanted
    apps = [p for p in root.iterdir() if p.suffix == ".app" and p.is_dir()]
    if len(apps) == 1:
        return apps[0]
    raise RuntimeError(f"Could not find {wanted or 'the application'} in the package.")


def _replace_bundle(src: Path, dest_dir: Path) -> Path:
    dest = dest_dir / src.name
    staging = dest_dir / (src.stem + ".installing.app")
    old = dest_dir / (src.stem + ".previous.app")
    shutil.rmtree(staging, ignore_errors=True)
    r = subprocess.run(["/usr/bin/ditto", str(src), str(staging)], capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError(f"Copying the application failed: {r.stderr.strip()}")
    shutil.rmtree(old, ignore_errors=True)
    if dest.exists():
        dest.rename(old)
    try:
        staging.rename(dest)
    except OSError:
        if old.exists() and not dest.exists():
            old.rename(dest)
        raise
    shutil.rmtree(old, ignore_errors=True)
    return dest


def install_dmg(dmg: Path, app_bundle: str | None) -> Path:
    mount = Path(tempfile.mkdtemp(prefix="jphon-dmg-"))
    r = subprocess.run(["/usr/bin/hdiutil", "attach", str(dmg), "-nobrowse", "-readonly", "-noautoopen",
                        "-mountpoint", str(mount)], capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        shutil.rmtree(mount, ignore_errors=True)
        raise RuntimeError(f"Could not open the disk image: {r.stderr.strip() or r.stdout.strip()}")
    try:
        bundle = _find_bundle(mount, app_bundle)
        return _replace_bundle(bundle, applications_dir())
    finally:
        subprocess.run(["/usr/bin/hdiutil", "detach", str(mount), "-quiet"], capture_output=True, timeout=120)
        shutil.rmtree(mount, ignore_errors=True)


def install_pkg(pkg: Path) -> None:
    """Open the package in Apple's Installer, which shows its own UI and asks for permission."""
    r = subprocess.run(["/usr/bin/open", "-W", "-a", "Installer", str(pkg)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Installer could not open the package: {r.stderr.strip()}")


def install_zip_app(archive: Path, app_bundle: str | None) -> Path:
    with zipfile.ZipFile(archive) as zf:
        check_archive(zf)  # path traversal / zip bomb checks before ditto touches it
    work = Path(tempfile.mkdtemp(prefix="jphon-zip-"))
    try:
        r = subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(work)],
                           capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            raise RuntimeError(f"Could not extract the archive: {r.stderr.strip()}")
        return _replace_bundle(_find_bundle(work, app_bundle), applications_dir())
    finally:
        shutil.rmtree(work, ignore_errors=True)


def bundle_version(app: Path) -> str:
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            info = plistlib.load(f)
        return str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or "")
    except Exception:  # noqa: BLE001
        return ""


def move_to_trash(path: Path) -> None:
    """Move an app to the Trash through Finder (the user can restore it). Path passed as argv."""
    r = subprocess.run(["/usr/bin/osascript", "-e", "on run argv", "-e",
                        'tell application "Finder" to delete POSIX file (item 1 of argv)', "-e", "end run",
                        str(path)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"Could not move the application to the Trash: {r.stderr.strip()}")
