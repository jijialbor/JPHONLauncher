"""Operating-system and architecture detection.

The launcher supports Windows 10/11 (64-bit) and macOS. Everything else is reported as unsupported:
the catalog still opens, but no installer is offered.

Architecture is the *hardware* architecture, not the Python build's. On Apple Silicon a Python
running under Rosetta reports x86_64, so ``sysctl.proc_translated`` is checked; on Windows on ARM an
emulated x64 Python reports AMD64, so ``PROCESSOR_ARCHITEW6432`` / ``IsWow64Process2`` are checked.
"""
from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

WINDOWS = "windows"
MACOS = "macos"
UNSUPPORTED = "unsupported"

OS_LABELS = {WINDOWS: "Windows", MACOS: "macOS", UNSUPPORTED: "Unsupported OS"}


@dataclass(frozen=True)
class PlatformInfo:
    os: str                    # windows | macos | unsupported
    os_name: str               # "Windows 11", "macOS 15.1", ...
    os_version: str            # "10.0.26200", "15.1"
    arch: str                  # x64 | arm64 | x86 | unknown
    is_64bit_os: bool
    supported: bool
    reason: str = ""
    compatible_archs: tuple[str, ...] = field(default_factory=tuple)

    @property
    def label(self) -> str:
        return f"{self.os_name} · {self.arch}"


def _norm_arch(machine: str) -> str:
    m = (machine or "").lower()
    if m in ("amd64", "x86_64", "x64", "em64t"):
        return "x64"
    if m in ("arm64", "aarch64", "armv8", "arm64e"):
        return "arm64"
    if m in ("x86", "i386", "i686"):
        return "x86"
    return "unknown"


def _windows_arch() -> str:
    # Native machine even when this process is emulated (Python x64 on Windows ARM64).
    try:
        k32 = ctypes.windll.kernel32
        process_machine = ctypes.c_ushort()
        native_machine = ctypes.c_ushort()
        if k32.IsWow64Process2(k32.GetCurrentProcess(), ctypes.byref(process_machine), ctypes.byref(native_machine)):
            return {0x8664: "x64", 0xAA64: "arm64", 0x014C: "x86"}.get(native_machine.value, "unknown")
    except Exception:
        pass
    return _norm_arch(os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE")
                      or platform.machine())


def _mac_arch() -> str:
    try:
        out = subprocess.run(["/usr/sbin/sysctl", "-n", "sysctl.proc_translated"],
                             capture_output=True, text=True, timeout=5)
        if out.stdout.strip() == "1":
            return "arm64"  # Intel Python under Rosetta on Apple Silicon
    except Exception:
        pass
    return _norm_arch(platform.machine())


@lru_cache(maxsize=1)
def detect() -> PlatformInfo:
    if sys.platform == "win32":
        ver = sys.getwindowsversion()
        build = ver.build
        version = f"{ver.major}.{ver.minor}.{build}"
        name = "Windows 11" if (ver.major == 10 and build >= 22000) else (
            "Windows 10" if ver.major == 10 else f"Windows {platform.release()}")
        arch = _windows_arch()
        is64 = arch in ("x64", "arm64")
        supported = ver.major >= 10 and is64
        reason = "" if supported else "JPHON Launcher requires Windows 10 or Windows 11, 64-bit."
        # Windows 11 on ARM runs x64 apps through emulation.
        compat = ("arm64", "x64") if arch == "arm64" else ("x64",)
        return PlatformInfo(WINDOWS, name, version, arch, is64, supported, reason, compat)

    if sys.platform == "darwin":
        version = platform.mac_ver()[0] or "unknown"
        arch = _mac_arch()
        compat = ("arm64", "universal", "x64") if arch == "arm64" else ("x64", "universal")
        return PlatformInfo(MACOS, f"macOS {version}", version, arch, True, True, "", compat)

    arch = _norm_arch(platform.machine())
    return PlatformInfo(UNSUPPORTED, f"{platform.system()} {platform.release()}", platform.release(), arch,
                        arch in ("x64", "arm64"), False,
                        "JPHON Launcher supports Windows 10/11 (64-bit) and macOS.", ())


def version_tuple(v: str) -> tuple[int, ...]:
    out = []
    for part in (v or "").split("."):
        try:
            out.append(int(part))
        except ValueError:
            break
    return tuple(out)


def meets_min_version(info: PlatformInfo, min_version: str | None) -> bool:
    if not min_version:
        return True
    return version_tuple(info.os_version) >= version_tuple(min_version)


def free_disk_bytes(path: Path) -> int:
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return -1


def is_admin() -> bool:
    if sys.platform == "win32":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0
