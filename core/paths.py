"""Where JPHON Launcher reads its bundled resources and writes its user data.

Bundled resources (assets, config defaults, the bundled catalog) live next to the code in a source
run, or inside the PyInstaller bundle (``sys._MEIPASS``) in a frozen build.

User data (settings, SQLite database, caches, logs, downloads) lives in the per-user application
data folder of the operating system, never inside the install folder, so updates and uninstalls of
the launcher never touch it:

* Windows: ``%LOCALAPPDATA%\\JPHON\\Launcher``
* macOS:   ``~/Library/Application Support/JPHON Launcher``
* Other:   ``~/.local/share/jphon-launcher`` (development only; not a supported platform)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "JPHON Launcher"
APP_VERSION = "1.0.0"
PUBLISHER = "JPHON Software"
LAUNCHER_REPO_URL = "https://github.com/jijialbor/JPHONLauncher"
WEBSITE_URL = "https://jijialbor.github.io/jphon/"
SUPPORT_URL = "https://github.com/jijialbor/JPHONLauncher/issues"

def resource_root() -> Path:
    """Folder that holds assets/, config/ and catalog/ (read-only at runtime)."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def resource(*parts: str) -> Path:
    return resource_root().joinpath(*parts)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def data_root() -> Path:
    override = os.environ.get("JPHON_LAUNCHER_HOME")  # tests / portable runs isolate user data
    if override:
        root = Path(override)
    elif sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "JPHON" / "Launcher"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "jphon-launcher"
    root.mkdir(parents=True, exist_ok=True)
    return root


def data_dir(name: str) -> Path:
    p = data_root() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_download_dir() -> Path:
    return data_dir("downloads")


def default_install_dir() -> Path:
    """Folder for portable (ZIP) applications. Installer-based apps choose their own folder."""
    if sys.platform == "darwin":
        return Path("/Applications")
    return data_dir("apps")
