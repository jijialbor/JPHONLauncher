"""Download integrity: SHA-256 and operating-system code-signature checks.

SHA-256 is mandatory: a package is installable only if its hash matches the checksum from the
catalog or GitHub's published asset digest. (The setting "allow unverified packages" lets a user
explicitly accept a package that has *no* published checksum; a *mismatch* is never accepted.)

Signatures are checked with the operating system's own tools and reported to the user:
* Windows: Authenticode via PowerShell ``Get-AuthenticodeSignature``
* macOS:   ``pkgutil --check-signature`` for .pkg, ``codesign --verify`` + ``spctl`` for .app,
           ``codesign`` for .dmg
An unsigned package is allowed (most JPHON installers are not code-signed yet) unless the catalog
sets ``require_signature: true``; an *invalid* (tampered) signature always blocks installation.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from services.logging_service import get_logger

log = get_logger(__name__)

SIG_VALID = "valid"
SIG_UNSIGNED = "unsigned"
SIG_INVALID = "invalid"
SIG_UNKNOWN = "unknown"


@dataclass
class SignatureResult:
    status: str
    signer: str = ""
    detail: str = ""

    @property
    def blocks_install(self) -> bool:
        return self.status == SIG_INVALID


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def verify_sha256(path: Path, expected: str | None) -> tuple[bool, str]:
    """(ok, actual_hash). ok is False when expected is missing or different."""
    actual = sha256_file(path)
    if not expected:
        return False, actual
    return actual.lower() == expected.lower(), actual


def _no_window() -> int:
    return 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def check_signature(path: Path) -> SignatureResult:
    try:
        if sys.platform == "win32":
            return _windows_signature(path)
        if sys.platform == "darwin":
            return _macos_signature(path)
    except Exception as exc:  # noqa: BLE001
        log.warning("Signature check failed for %s: %s", path, exc)
        return SignatureResult(SIG_UNKNOWN, detail=str(exc))
    return SignatureResult(SIG_UNKNOWN, detail="No signature check on this platform")


def _windows_signature(path: Path) -> SignatureResult:
    if path.suffix.lower() not in (".exe", ".msi"):
        return SignatureResult(SIG_UNKNOWN, detail="Archive files are not code-signed")
    # The path is passed through an environment variable, never interpolated into the script.
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:JPHON_SIG_PATH; "
              "[pscustomobject]@{Status=[string]$s.Status; Signer=[string]$s.SignerCertificate.Subject; "
              "Message=[string]$s.StatusMessage} | ConvertTo-Json -Compress")
    env = dict(__import__("os").environ, JPHON_SIG_PATH=str(path))
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=60, env=env, creationflags=_no_window())
    data = json.loads(out.stdout or "{}")
    status = (data.get("Status") or "").lower()
    signer = data.get("Signer") or ""
    if status == "valid":
        return SignatureResult(SIG_VALID, signer, data.get("Message", ""))
    if status == "notsigned":
        return SignatureResult(SIG_UNSIGNED, detail="The installer is not code-signed")
    if status in ("hashmismatch", "notsupportedfileformat"):
        if status == "notsupportedfileformat":
            return SignatureResult(SIG_UNKNOWN, detail=data.get("Message", ""))
        return SignatureResult(SIG_INVALID, signer, data.get("Message", "Signature does not match the file"))
    # UnknownError / NotTrusted: signed but not trusted (e.g. self-signed) — report, do not treat as tampered
    return SignatureResult(SIG_UNKNOWN, signer, data.get("Message", status))


def _macos_signature(path: Path) -> SignatureResult:
    suffix = path.suffix.lower()
    if suffix == ".pkg":
        out = subprocess.run(["/usr/sbin/pkgutil", "--check-signature", str(path)],
                             capture_output=True, text=True, timeout=60)
        text = out.stdout + out.stderr
        if "no signature" in text.lower():
            return SignatureResult(SIG_UNSIGNED, detail="The package is not signed")
        if out.returncode == 0:
            signer = next((ln.strip() for ln in text.splitlines() if ln.strip().startswith("1.")), "")
            return SignatureResult(SIG_VALID, signer, text.strip()[:400])
        return SignatureResult(SIG_INVALID, detail=text.strip()[:400])
    if suffix in (".app", ".dmg"):
        out = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(path)],
                             capture_output=True, text=True, timeout=120)
        text = (out.stdout + out.stderr).strip()
        if out.returncode == 0:
            info = subprocess.run(["/usr/bin/codesign", "-dvv", str(path)], capture_output=True, text=True, timeout=60)
            signer = next((ln.split("=", 1)[1] for ln in info.stderr.splitlines() if ln.startswith("Authority=")), "")
            return SignatureResult(SIG_VALID, signer, text[:400])
        if "not signed" in text.lower():
            return SignatureResult(SIG_UNSIGNED, detail="Not code-signed")
        return SignatureResult(SIG_INVALID, detail=text[:400])
    return SignatureResult(SIG_UNKNOWN, detail="Archive files are not code-signed")


def gatekeeper_assess(app_path: Path) -> SignatureResult:
    """macOS only: ask Gatekeeper whether it would allow the app. Informational; never bypassed."""
    if sys.platform != "darwin":
        return SignatureResult(SIG_UNKNOWN)
    out = subprocess.run(["/usr/sbin/spctl", "--assess", "--type", "execute", str(app_path)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode == 0:
        return SignatureResult(SIG_VALID, detail="Accepted by Gatekeeper")
    return SignatureResult(SIG_UNKNOWN, detail=(out.stderr or out.stdout).strip()[:400] or
                           "Gatekeeper will ask for confirmation the first time the app opens")
