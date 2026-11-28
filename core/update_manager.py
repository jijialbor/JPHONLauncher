"""Application update checks and the launcher's own self-update.

Application updates
  installed version (database / detection)  vs  latest release for the selected channel,
  only when that release has an asset for *this* OS and architecture.

Launcher self-update (repository jijialbor/JPHONLauncher)
  1. Find the latest release and the installer for this OS (catalog.launcher.platforms).
  2. Compare with the running version.
  3. Download + verify SHA-256 through the normal download manager.
  4. Write a small updater script and start it as a separate, detached process.
  5. The launcher quits; the updater waits for it to exit, runs the update, restarts the launcher.
  A separate process is needed because files that are in use cannot be replaced.
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from core import versioning
from core.github_manager import AssetInfo, GitHubManager, ReleaseInfo, ReleaseState
from core.paths import APP_VERSION, is_frozen
from core.platform_manager import MACOS, WINDOWS, PlatformInfo
from database.models import InstalledApp
from services.github_api import GitHubError, NotFoundError
from services.logging_service import get_logger

log = get_logger(__name__)


@dataclass
class UpdateInfo:
    app_id: str
    app_name: str
    installed: str
    latest: str
    release: ReleaseInfo
    asset: AssetInfo


def find_update(installed: InstalledApp | None, state: ReleaseState) -> UpdateInfo | None:
    if not installed or not state.release or not state.asset:
        return None
    if not installed.installed_version:
        return None  # unknown version: offer Repair instead of guessing
    if versioning.is_newer(state.release.version, installed.installed_version):
        return UpdateInfo(installed.app_id, installed.app_name, installed.installed_version,
                          state.release.version, state.release, state.asset)
    return None


@dataclass
class LauncherUpdate:
    status: str          # up_to_date | available | no_release | no_asset | error
    current: str = APP_VERSION
    latest: str = ""
    release: ReleaseInfo | None = None
    asset: AssetInfo | None = None
    message: str = ""


def check_launcher_update(gh: GitHubManager, launcher_cfg: dict, info: PlatformInfo, channel: str = "stable",
                          force: bool = False) -> LauncherUpdate:
    repo = launcher_cfg.get("github") or {"owner": "jijialbor", "repo": "JPHONLauncher"}
    try:
        release, _ = gh.find_release(repo["owner"], repo["repo"], channel, force)
    except NotFoundError:
        return LauncherUpdate("error", message="The launcher repository could not be found.")
    except GitHubError as exc:
        return LauncherUpdate("error", message=str(exc))
    if release is None:
        return LauncherUpdate("no_release", message="No JPHON Launcher release has been published yet.")
    state = gh.state_for_release(launcher_cfg.get("platforms") or {}, release, info)
    if not versioning.is_newer(release.version, APP_VERSION):
        return LauncherUpdate("up_to_date", latest=release.version, release=release,
                              message=f"JPHON Launcher {APP_VERSION} is up to date.")
    if not state.asset:
        return LauncherUpdate("no_asset", latest=release.version, release=release,
                              message=f"Version {release.version} has no installer for this platform yet.")
    return LauncherUpdate("available", latest=release.version, release=release, asset=state.asset,
                          message=f"JPHON Launcher {release.version} is available.")


# ------------------------------------------------------------ self-updater ----
def _current_app_path() -> Path:
    exe = Path(sys.executable)
    if sys.platform == "darwin":
        for parent in exe.parents:
            if parent.suffix == ".app":
                return parent
    return exe


def start_self_update(installer: Path, info: PlatformInfo) -> None:
    """Start the detached updater process. The caller must quit the launcher right after."""
    pid = os.getpid()
    if info.os == WINDOWS:
        relaunch = str(_current_app_path()) if is_frozen() else ""
        # Values reach the script through environment variables, never by interpolation into code,
        # and the script is passed with -EncodedCommand (no script file, no execution-policy change).
        code = (
            "try { Wait-Process -Id ([int]$env:JL_PID) -Timeout 120 -ErrorAction SilentlyContinue } catch {}\n"
            "Start-Process -FilePath $env:JL_INSTALLER -ArgumentList "
            "'/SILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/CLOSEAPPLICATIONS' -Wait\n"
            "if ($env:JL_RELAUNCH -and (Test-Path -LiteralPath $env:JL_RELAUNCH)) "
            "{ Start-Process -FilePath $env:JL_RELAUNCH }\n")
        encoded = base64.b64encode(code.encode("utf-16-le")).decode("ascii")
        env = dict(os.environ, JL_PID=str(pid), JL_INSTALLER=str(installer), JL_RELAUNCH=relaunch)
        script = "powershell -EncodedCommand"
        subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                          "-EncodedCommand", encoded], env=env,
                         creationflags=0x00000008 | 0x00000200 | 0x08000000, close_fds=True)
    elif info.os == MACOS:
        current = _current_app_path()
        if current.suffix != ".app":
            raise RuntimeError("Self-update works only for the packaged JPHON Launcher.app.")
        from core.installers.macos_installer import add_quarantine
        add_quarantine(installer)
        work = Path(tempfile.mkdtemp(prefix="jphon-launcher-update-"))
        script = work / "update.sh"
        script.write_text(
            "#!/bin/bash\n"
            'PID="$1"; DMG="$2"; APP="$3"\n'
            'while kill -0 "$PID" 2>/dev/null; do sleep 0.5; done\n'
            'MNT=$(mktemp -d /tmp/jphon-launcher-XXXX)\n'
            '/usr/bin/hdiutil attach "$DMG" -nobrowse -readonly -noautoopen -mountpoint "$MNT" || exit 1\n'
            'SRC=$(/usr/bin/find "$MNT" -maxdepth 1 -name "*.app" | head -n 1)\n'
            'if [ -n "$SRC" ]; then\n'
            '  /usr/bin/ditto "$SRC" "$APP.new" && rm -rf "$APP.old" && mv "$APP" "$APP.old" && mv "$APP.new" "$APP" && rm -rf "$APP.old"\n'
            'fi\n'
            '/usr/bin/hdiutil detach "$MNT" -quiet\n'
            '/usr/bin/open "$APP"\n',
            encoding="utf-8")
        os.chmod(script, 0o700)
        subprocess.Popen(["/bin/bash", str(script), str(pid), str(installer), str(current)],
                         start_new_session=True, close_fds=True)
    else:
        raise RuntimeError("Self-update is supported on Windows and macOS only.")
    log.info("Self-updater started (%s)", script)
