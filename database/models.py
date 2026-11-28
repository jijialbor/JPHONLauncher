"""Plain data records stored in the launcher database."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class InstalledApp:
    app_id: str
    app_name: str
    installed_version: str = ""
    operating_system: str = ""
    architecture: str = ""
    install_dir: str = ""
    executable_path: str = ""      # .exe on Windows, .app bundle on macOS
    installed_at: str = ""
    last_launched_at: str = ""
    install_type: str = ""          # exe | msi | zip | dmg | pkg | detected | manual
    status: str = "installed"       # installed | broken | uninstalled
    package_sha256: str = ""
    source: str = ""                # launcher | detected | manual
    extra: dict = field(default_factory=dict)


@dataclass
class DownloadRecord:
    id: str
    app_id: str
    app_name: str
    version: str
    os: str
    asset_name: str
    url: str
    file_path: str
    total_bytes: int
    status: str
    sha256: str = ""
    error: str = ""
    created_at: str = ""
    finished_at: str = ""
    purpose: str = "install"


@dataclass
class ActivityEvent:
    id: int
    kind: str
    app_id: str
    message: str
    created_at: str
