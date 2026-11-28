"""Start installed applications."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from database.database import Database
from services.logging_service import get_logger

log = get_logger(__name__)


class LaunchError(Exception):
    pass


def launch(db: Database, app_id: str, path: str) -> None:
    p = Path(path)
    if sys.platform == "win32":
        if p.suffix.lower() != ".exe" or not p.is_file():
            raise LaunchError("The application's program file was not found. Try Repair or Locate.")
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([str(p)], cwd=str(p.parent), creationflags=flags, close_fds=True)
    elif sys.platform == "darwin":
        if p.suffix != ".app" or not p.is_dir():
            raise LaunchError("The application bundle was not found. Try Repair or Locate.")
        r = subprocess.run(["/usr/bin/open", "-a", str(p)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise LaunchError(r.stderr.strip() or "macOS could not open the application.")
    else:
        raise LaunchError("Launching applications is supported on Windows and macOS.")
    db.mark_launched(app_id)
    log.info("Launched %s (%s)", app_id, p)


def open_folder(path: str) -> None:
    p = Path(path)
    if not p.exists():
        raise LaunchError("Folder not found.")
    if sys.platform == "win32":
        if p.is_file():
            subprocess.Popen(["explorer.exe", f"/select,{p}"])  # open the folder with the file selected
        else:
            os.startfile(str(p))  # noqa: S606 - opens Explorer on a folder
    elif sys.platform == "darwin":
        reveal = ["-R"] if (p.is_file() or p.suffix == ".app") else []
        subprocess.run(["/usr/bin/open", *reveal, str(p)], timeout=30)
