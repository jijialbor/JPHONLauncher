"""User settings: bundled defaults (config/settings.json) overlaid with the user's saved values."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from core.paths import APP_NAME, data_root, default_download_dir, is_frozen, resource
from services.logging_service import get_logger

log = get_logger(__name__)

_FALLBACK_DEFAULTS: dict[str, Any] = {
    "theme": "dark",
    "language": "en",
    "start_with_windows": False,
    "minimize_to_tray": True,
    "download_directory": "",
    "install_directory": "",
    "max_simultaneous_downloads": 2,
    "download_notifications": True,
    "auto_check_updates": True,
    "update_check_hours": 6,
    "ask_before_updating": True,
    "auto_install_updates": False,
    "release_channel": "stable",
    "create_desktop_shortcuts": True,
    "register_macos_applications": True,
    "silent_install": False,
    "allow_unverified_packages": False,
    "check_launcher_updates": True,
}

LANGUAGES = {"en": "English"}  # translation files can be added later; English is the only UI language today


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_root() / "settings.json")
        self._lock = threading.Lock()
        self.defaults = dict(_FALLBACK_DEFAULTS)
        try:
            bundled = json.loads(resource("config", "settings.json").read_text(encoding="utf-8"))
            self.defaults.update({k: v for k, v in bundled.items() if not k.startswith("_")})
        except Exception as exc:  # noqa: BLE001
            log.warning("Bundled settings unreadable, using built-in defaults: %s", exc)
        self.values: dict[str, Any] = {}
        if self.path.exists():
            try:
                self.values = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                log.warning("Settings file is damaged, starting from defaults: %s", exc)

    def get(self, key: str, default: Any = None) -> Any:
        if key in self.values:
            return self.values[key]
        return self.defaults.get(key, default)

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self.values[key] = value
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.values, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    # Convenience accessors -------------------------------------------------
    @property
    def download_dir(self) -> Path:
        d = self.get("download_directory")
        p = Path(d) if d else default_download_dir()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def max_downloads(self) -> int:
        try:
            return max(1, min(6, int(self.get("max_simultaneous_downloads", 2))))
        except (TypeError, ValueError):
            return 2


def set_start_with_windows(enabled: bool) -> bool:
    """Add/remove the launcher from HKCU\\...\\Run. Windows only; returns True on success."""
    if sys.platform != "win32":
        return False
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                if is_frozen():
                    cmd = f'"{sys.executable}" --minimized'
                else:
                    pyw = Path(sys.executable).with_name("pythonw.exe")
                    exe = pyw if pyw.exists() else Path(sys.executable)
                    main = Path(__file__).resolve().parent.parent / "main.py"
                    cmd = f'"{exe}" "{main}" --minimized'
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        log.error("Could not change start-with-Windows: %s", exc)
        return False
