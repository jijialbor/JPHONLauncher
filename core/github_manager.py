"""Release discovery and installer selection from GitHub Releases.

For each application the catalog names a GitHub repository and, per operating system, file-name
globs (e.g. ``*Flow*Presenter*Setup*.exe``). This module finds the right release for the selected
channel and picks the one asset that fits the user's OS, architecture and package type.

Rules that are never relaxed:
* Only real release *assets* are considered; GitHub's automatic "Source code" ZIP/TAR.GZ archives
  are not assets and are never used.
* An asset's extension must be a package type valid for that OS (.exe/.msi/.zip on Windows,
  .dmg/.pkg/.zip on macOS).
* An architecture named in the file name must be compatible with this machine.
* If nothing matches, the result is "not available for this platform" — no fallback guessing.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from datetime import datetime

from core import versioning
from core.catalog_manager import CatalogApp
from core.platform_manager import MACOS, WINDOWS, PlatformInfo
from services.github_api import GitHubApi, GitHubError, NotFoundError, RateLimitedError
from services.logging_service import get_logger
from services.network_service import UnsafeUrlError, validate_url

log = get_logger(__name__)

OS_EXTENSIONS = {
    WINDOWS: {".exe": "exe", ".msi": "msi", ".zip": "zip"},
    MACOS: {".dmg": "dmg", ".pkg": "pkg", ".zip": "zip"},
}
_ARCH_TOKENS = [
    ("universal", re.compile(r"(?:^|[^a-z0-9])(universal|universal2)(?:[^a-z0-9]|$)", re.I)),
    ("arm64", re.compile(r"(?:^|[^a-z0-9])(arm64|aarch64|apple[-_ ]?silicon|m1)(?:[^a-z0-9]|$)", re.I)),
    ("x64", re.compile(r"(?:^|[^a-z0-9])(x64|x86[-_]64|amd64|win64|intel)(?:[^a-z0-9]|$)", re.I)),
    ("x86", re.compile(r"(?:^|[^a-z0-9])(x86|win32|i386|i686|32[-_ ]?bit)(?:[^a-z0-9]|$)", re.I)),
]

# Release status values
OK = "ok"
NO_REPO = "no_repo"
REPO_NOT_FOUND = "repo_not_found"
NO_RELEASE = "no_release"
NO_ASSET = "no_compatible_asset"
RATE_LIMITED = "rate_limited"
ERROR = "error"
PENDING = "pending"

STATUS_TEXT = {
    OK: "Available",
    NO_REPO: "Coming soon",
    REPO_NOT_FOUND: "No release published yet",
    NO_RELEASE: "No release published yet",
    NO_ASSET: "Not available for this platform",
    RATE_LIMITED: "GitHub rate limit reached",
    ERROR: "Release information unavailable",
    PENDING: "Checking for releases…",
}


@dataclass
class AssetInfo:
    name: str
    url: str
    size: int
    sha256: str | None
    package_type: str
    os: str
    arch: str               # x64 | arm64 | universal | unspecified
    content_type: str = ""


@dataclass
class ReleaseInfo:
    tag: str
    version: str
    name: str
    published_at: str
    notes: str
    html_url: str
    prerelease: bool
    assets: list[dict] = field(default_factory=list)

    @property
    def published_date(self) -> str:
        try:
            return datetime.fromisoformat(self.published_at.replace("Z", "+00:00")).strftime("%b %d, %Y")
        except (ValueError, AttributeError):
            return ""


@dataclass
class ReleaseState:
    status: str
    release: ReleaseInfo | None = None
    asset: AssetInfo | None = None                       # installer for THIS machine
    os_assets: dict[str, AssetInfo] = field(default_factory=dict)   # what exists per OS
    message: str = ""
    stale: bool = False

    @property
    def text(self) -> str:
        return self.message or STATUS_TEXT.get(self.status, self.status)

    @property
    def version(self) -> str:
        return self.release.version if self.release else ""


def detect_arch(name: str) -> str | None:
    for arch, rx in _ARCH_TOKENS:
        if rx.search(name):
            return arch
    return None


def _digest_sha256(asset: dict) -> str | None:
    d = asset.get("digest") or ""
    if isinstance(d, str) and d.lower().startswith("sha256:") and len(d) == 71:
        return d[7:].lower()
    return None


def select_asset(assets: list[dict], os_key: str, cfg: dict, compat_archs: tuple[str, ...] | None) -> AssetInfo | None:
    """Pick the best asset for os_key. compat_archs=None means 'any arch' (used to list what exists)."""
    exts = OS_EXTENSIONS.get(os_key, {})
    globs = [g.lower() for g in (cfg.get("asset_globs") or [])]
    exact = (cfg.get("asset_name") or "").lower()
    declared = cfg.get("architectures") or []
    profile = (cfg.get("install") or {}).get("profile", "")
    candidates: list[tuple[int, AssetInfo]] = []
    for a in assets:
        name = str(a.get("name", ""))
        lname = name.lower()
        if exact:
            if lname != exact:
                continue
        elif not any(fnmatch.fnmatchcase(lname, g) for g in globs):
            continue
        ext = next((e for e in exts if lname.endswith(e)), None)
        if not ext:
            continue
        ptype = exts[ext]
        if ptype == "zip" and os_key == MACOS and profile not in ("zip_app",):
            continue
        if ptype == "zip" and os_key == WINDOWS and profile not in ("zip_portable",):
            continue
        url = a.get("browser_download_url", "")
        try:
            validate_url(url)
        except UnsafeUrlError:
            continue
        arch = detect_arch(name)
        if arch == "x86":
            continue  # 32-bit packages are not supported
        if arch is None:
            possible = declared or ["x64"]
        else:
            possible = [arch]
        if compat_archs is not None:
            matches = [p for p in possible if p in compat_archs]
            if not matches:
                continue
            rank = min(compat_archs.index(m) for m in matches)
            chosen = arch or matches[0]
        else:
            rank, chosen = 0, arch or "unspecified"
        candidates.append((rank, AssetInfo(name=name, url=url, size=int(a.get("size") or 0),
                                           sha256=_digest_sha256(a), package_type=ptype, os=os_key,
                                           arch=chosen, content_type=a.get("content_type", ""))))
    if not candidates:
        return None
    candidates.sort(key=lambda c: c[0])
    best = candidates[0][1]
    if cfg.get("sha256"):
        best.sha256 = cfg["sha256"].lower()  # catalog checksum overrides GitHub's digest
    return best


def _to_release(r: dict) -> ReleaseInfo:
    tag = r.get("tag_name", "")
    return ReleaseInfo(tag=tag, version=versioning.clean(tag) or tag, name=r.get("name") or tag,
                       published_at=r.get("published_at") or "", notes=r.get("body") or "",
                       html_url=r.get("html_url", ""), prerelease=bool(r.get("prerelease")),
                       assets=list(r.get("assets") or []))


class GitHubManager:
    def __init__(self, api: GitHubApi):
        self.api = api

    def find_release(self, owner: str, repo: str, channel: str = "stable", force: bool = False) -> tuple[ReleaseInfo | None, bool]:
        """Return (release, stale). Stable uses /releases/latest; beta takes the newest of any release."""
        if channel == "beta":
            res = self.api.get(f"/repos/{owner}/{repo}/releases?per_page=20", force)
            items = [r for r in (res.data or []) if not r.get("draft")]
            if not items:
                return None, res.stale
            items.sort(key=lambda r: (versioning.parse(r.get("tag_name")) is not None,
                                      versioning.parse(r.get("tag_name")) or versioning.parse("0"),
                                      r.get("published_at") or ""), reverse=True)
            return _to_release(items[0]), res.stale
        try:
            res = self.api.get(f"/repos/{owner}/{repo}/releases/latest", force)
            return _to_release(res.data), res.stale  # type: ignore[arg-type]
        except NotFoundError:
            # Either the repo has no stable release, or the repo does not exist; tell them apart.
            self.api.get(f"/repos/{owner}/{repo}", force)  # raises NotFoundError if the repo is missing
            return None, False

    def resolve(self, app: CatalogApp, info: PlatformInfo, channel: str = "stable", force: bool = False) -> ReleaseState:
        gh = app.github
        if not gh:
            return ReleaseState(NO_REPO)
        if app.status == "beta":
            channel = "beta"
        try:
            release, stale = self.find_release(gh["owner"], gh["repo"], channel, force)
        except RateLimitedError as exc:
            return ReleaseState(RATE_LIMITED, message=str(exc))
        except NotFoundError:
            return ReleaseState(REPO_NOT_FOUND)
        except GitHubError as exc:
            log.info("Release lookup failed for %s: %s", app.id, exc)
            return ReleaseState(ERROR, message=str(exc))
        if release is None:
            return ReleaseState(NO_RELEASE, stale=stale)
        return self.state_for_release(app.raw.get("platforms") or {}, release, info, stale, app.is_android,
                                      app.android)

    def state_for_release(self, platforms: dict, release: ReleaseInfo, info: PlatformInfo, stale: bool = False,
                          android: bool = False, android_cfg: dict | None = None) -> ReleaseState:
        state = ReleaseState(OK, release=release, stale=stale)
        if android:
            apk = select_android_asset(release.assets, android_cfg or {})
            if apk:
                state.os_assets["android"] = apk
            return state
        for os_key in (WINDOWS, MACOS):
            cfg = platforms.get(os_key)
            if not cfg or not cfg.get("enabled"):
                continue
            found = select_asset(release.assets, os_key, cfg, None)
            if found is None and cfg.get("download_url"):
                found = AssetInfo(cfg.get("asset_name") or cfg["download_url"].rsplit("/", 1)[-1],
                                  cfg["download_url"], int(cfg.get("size") or 0), cfg.get("sha256"),
                                  cfg.get("package_type", ""), os_key, "unspecified")
            if found:
                state.os_assets[os_key] = found
        cfg = platforms.get(info.os)
        if info.supported and cfg and cfg.get("enabled"):
            state.asset = select_asset(release.assets, info.os, cfg, info.compatible_archs)
            if state.asset is None and cfg.get("download_url") and cfg.get("sha256"):
                state.asset = state.os_assets.get(info.os)
        if state.asset is None:
            state.status = NO_ASSET
        return state


def select_android_asset(assets: list[dict], cfg: dict) -> AssetInfo | None:
    globs = [g.lower() for g in (cfg.get("asset_globs") or ["*.apk"])]
    for a in assets:
        name = str(a.get("name", ""))
        if name.lower().endswith(".apk") and any(fnmatch.fnmatchcase(name.lower(), g) for g in globs):
            return AssetInfo(name, a.get("browser_download_url", ""), int(a.get("size") or 0),
                             _digest_sha256(a), "apk", "android", "unspecified")
    return None
