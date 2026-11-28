"""Windows installation back-end: EXE (Inno Setup / NSIS / interactive), MSI and portable ZIP.

Installers are started with ``ShellExecuteExW`` so Windows shows the UAC prompt only when the
installer itself asks for administrator rights; the launcher never runs elevated. Command-line
switches come from a fixed table keyed by the catalog's ``install.profile`` — catalog data can
never inject arbitrary commands.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from core.safe_zip import safe_extract
from services.logging_service import get_logger

log = get_logger(__name__)

SILENT_ARGS = {
    "inno": ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/CLOSEAPPLICATIONS"],
    "nsis": ["/S"],
    "interactive": [],
}
INNO_EXIT_CODES = {
    1: "Setup failed to initialize.",
    2: "Setup was cancelled before installation started.",
    3: "A fatal error occurred while preparing to install.",
    4: "A fatal error occurred during installation.",
    5: "Installation was cancelled.",
    6: "Setup was terminated.",
    7: "Setup could not proceed (preparing to install failed).",
    8: "Setup could not proceed and needs a restart.",
}
MSI_EXIT_CODES = {1602: "Installation was cancelled.", 1603: "A fatal error occurred during installation.",
                  1618: "Another installation is already in progress.", 3010: ""}


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


SEE_MASK_NOCLOSEPROCESS = 0x00000040
SEE_MASK_NOASYNC = 0x00000100
SW_SHOWNORMAL = 1
ERROR_CANCELLED = 1223


def quote_arg(arg: str) -> str:
    """Quote one argument for a Windows command line (CommandLineToArgvW rules)."""
    if arg and not any(c in arg for c in ' \t"'):
        return arg
    out, bs = ['"'], 0
    for ch in arg:
        if ch == "\\":
            bs += 1
        elif ch == '"':
            out.append("\\" * (bs * 2 + 1) + '"')
            bs = 0
        else:
            out.append("\\" * bs + ch)
            bs = 0
    out.append("\\" * (bs * 2) + '"')
    return "".join(out)


def split_command_line(cmd: str) -> list[str]:
    """Split a Windows command line exactly like Windows does."""
    if sys.platform != "win32":
        return cmd.split()
    argc = ctypes.c_int()
    fn = ctypes.windll.shell32.CommandLineToArgvW
    fn.restype = ctypes.POINTER(wintypes.LPWSTR)
    argv = fn(cmd, ctypes.byref(argc))
    try:
        return [argv[i] for i in range(argc.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(argv)


def run_and_wait(exe: str, args: list[str], verb: str = "open", cwd: str | None = None,
                 cancel_check=None) -> int:
    """Start exe with ShellExecuteEx (UAC-aware) and wait for it. Returns the exit code."""
    params = " ".join(quote_arg(a) for a in args)
    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(sei)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    sei.lpVerb = verb
    sei.lpFile = exe
    sei.lpParameters = params
    sei.lpDirectory = cwd
    sei.nShow = SW_SHOWNORMAL
    log.info("Running installer: %s %s", exe, params)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        err = ctypes.GetLastError()
        if err == ERROR_CANCELLED:
            raise PermissionError("Administrator permission was declined.")
        raise OSError(f"Could not start the installer (Windows error {err}).")
    if not sei.hProcess:
        return 0
    k32 = ctypes.windll.kernel32
    try:
        while True:
            r = k32.WaitForSingleObject(sei.hProcess, 500)
            if r == 0:  # WAIT_OBJECT_0
                break
            if cancel_check and cancel_check():
                break
        code = wintypes.DWORD()
        k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
        return code.value
    finally:
        k32.CloseHandle(sei.hProcess)


def system32(name: str) -> str:
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name)


def install_exe(installer: Path, profile: str, silent: bool, requires_admin: bool) -> None:
    args = SILENT_ARGS.get(profile, []) if silent else []
    if profile == "inno" and not silent:
        args = ["/NORESTART"]
    code = run_and_wait(str(installer), args, verb="runas" if requires_admin and profile == "interactive" else "open",
                        cwd=str(installer.parent))
    if code != 0:
        msg = INNO_EXIT_CODES.get(code) if profile == "inno" else None
        raise RuntimeError(msg or f"The installer exited with code {code}.")


def install_msi(installer: Path, silent: bool) -> None:
    args = ["/i", str(installer), "/norestart"] + (["/passive"] if silent else [])
    code = run_and_wait(system32("msiexec.exe"), args)
    if code not in (0, 3010):
        raise RuntimeError(MSI_EXIT_CODES.get(code) or f"Windows Installer exited with code {code}.")


def install_zip(archive: Path, target_dir: Path, executable_rel: str) -> Path:
    """Extract a portable app into target_dir, replacing the previous program files atomically."""
    target_dir = Path(target_dir)
    staging = target_dir.with_name(target_dir.name + ".installing")
    backup = target_dir.with_name(target_dir.name + ".previous")
    shutil.rmtree(staging, ignore_errors=True)
    tops = safe_extract(archive, staging)
    # A ZIP that wraps everything in one folder: use that folder as the program root.
    root = staging
    if len(tops) == 1 and tops[0].is_dir() and not (staging / executable_rel).exists():
        root = tops[0]
    exe = root / executable_rel
    if not exe.is_file():
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError(f"The archive does not contain {executable_rel}.")
    shutil.rmtree(backup, ignore_errors=True)
    if target_dir.exists():
        target_dir.rename(backup)
    try:
        if root is staging:
            staging.rename(target_dir)
        else:
            root.rename(target_dir)
            shutil.rmtree(staging, ignore_errors=True)
    except OSError:
        if backup.exists() and not target_dir.exists():
            backup.rename(target_dir)
        raise
    shutil.rmtree(backup, ignore_errors=True)
    return target_dir / executable_rel


def create_shortcut(lnk_path: Path, target: Path, workdir: Path, description: str = "") -> bool:
    """Create a .lnk via the WScript.Shell COM object. Paths are passed through env vars, not code."""
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:JL_LNK);"
              "$s.TargetPath=$env:JL_TARGET;$s.WorkingDirectory=$env:JL_WD;$s.Description=$env:JL_DESC;$s.Save()")
    env = dict(os.environ, JL_LNK=str(lnk_path), JL_TARGET=str(target), JL_WD=str(workdir), JL_DESC=description)
    try:
        lnk_path.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                           capture_output=True, timeout=30, creationflags=0x08000000)
        return r.returncode == 0
    except Exception as exc:  # noqa: BLE001
        log.warning("Shortcut creation failed: %s", exc)
        return False


def shortcut_paths(app_name: str) -> tuple[Path, Path]:
    start_menu = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "JPHON"
    desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    return start_menu / f"{app_name}.lnk", desktop / f"{app_name}.lnk"


def uninstall_registered(uninstall_string: str, quiet_string: str, silent: bool) -> None:
    """Run the uninstaller Windows has registered for the app (Inno unins*.exe or MsiExec)."""
    cmd = (quiet_string if (silent and quiet_string) else uninstall_string).strip()
    if not cmd:
        raise RuntimeError("No uninstaller is registered for this application.")
    parts = split_command_line(cmd)
    exe = parts[0]
    name = Path(exe).name.lower()
    if name == "msiexec.exe":
        code_arg = next((p for p in parts[1:] if p.upper().startswith(("/I{", "/X{"))), "")
        if not code_arg:
            raise RuntimeError("Unrecognized Windows Installer uninstall command.")
        args = ["/x", code_arg[2:], "/norestart"] + (["/passive"] if silent else [])
        code = run_and_wait(system32("msiexec.exe"), args)
        if code not in (0, 3010):
            raise RuntimeError(MSI_EXIT_CODES.get(code) or f"Uninstall exited with code {code}.")
        return
    if not (name.startswith("unins") and name.endswith(".exe")) or not Path(exe).is_file():
        raise RuntimeError(f"Unexpected uninstaller: {exe}")
    args = [a for a in parts[1:] if a.startswith("/")]
    if silent and "/SILENT" not in [a.upper() for a in args]:
        args += ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    code = run_and_wait(exe, args, cwd=str(Path(exe).parent))
    if code != 0:
        raise RuntimeError(f"The uninstaller exited with code {code}.")
    time.sleep(1.0)  # Inno's uninstaller copies itself to %TEMP% and finishes in the background
