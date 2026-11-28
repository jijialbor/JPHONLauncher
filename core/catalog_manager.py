"""The JPHON software catalog: fetch, validate, cache and serve it.

Load order (first valid one wins):
  1. Remote catalog URLs from config/catalog_config.json (fetched fresh)
  2. The last valid catalog cached on disk (offline use)
  3. The catalog bundled with the launcher (catalog/catalog.json)

A catalog is only accepted if it passes the JSON schema *and* the launcher's own safety rules
(unique ids, Android apps never installable, HTTPS-only links). A remote catalog that fails is
rejected and logged; the previous good one stays in use.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema
import requests

from core.paths import data_dir, resource
from services.logging_service import get_logger
from services.network_service import DEFAULT_TIMEOUT, catalog_config, is_https_url, make_session, validate_url

log = get_logger(__name__)

MAX_CATALOG_BYTES = 2_000_000
MAX_ICON_BYTES = 2_000_000


class CatalogError(Exception):
    pass


@dataclass
class CatalogApp:
    raw: dict

    @property
    def id(self) -> str:
        return self.raw["id"]

    @property
    def name(self) -> str:
        return self.raw["name"]

    @property
    def platform(self) -> str:
        return self.raw["platform"]

    @property
    def is_desktop(self) -> bool:
        return self.platform == "desktop"

    @property
    def is_android(self) -> bool:
        return self.platform == "android"

    @property
    def category(self) -> str:
        return self.raw.get("category", "")

    @property
    def short_description(self) -> str:
        return self.raw.get("short_description", "")

    @property
    def description(self) -> str:
        return self.raw.get("description") or self.short_description

    @property
    def features(self) -> list[str]:
        return list(self.raw.get("features") or [])

    @property
    def status(self) -> str:
        return self.raw.get("status", "available")

    @property
    def featured(self) -> bool:
        return bool(self.raw.get("featured"))

    @property
    def github(self) -> dict | None:
        g = self.raw.get("github")
        return g if g and g.get("owner") and g.get("repo") else None

    @property
    def website(self) -> str | None:
        w = self.raw.get("website")
        return w if is_https_url(w) else None

    @property
    def icon(self) -> str | None:
        return self.raw.get("icon")

    @property
    def screenshots(self) -> list[str]:
        return list(self.raw.get("screenshots") or [])

    @property
    def system_requirements(self) -> dict:
        return dict(self.raw.get("system_requirements") or {})

    @property
    def android(self) -> dict:
        return dict(self.raw.get("android") or {})

    def platform_config(self, os_key: str) -> dict | None:
        """Desktop platform block for 'windows'/'macos', or None if not enabled. Never for Android apps."""
        if not self.is_desktop:
            return None
        cfg = (self.raw.get("platforms") or {}).get(os_key)
        return cfg if cfg and cfg.get("enabled") else None

    def declared_os(self) -> list[str]:
        return [k for k in ("windows", "macos") if self.platform_config(k)]


@dataclass
class Catalog:
    data: dict
    source: str              # remote | cache | bundled
    source_url: str = ""
    loaded_at: float = field(default_factory=time.time)
    apps: list[CatalogApp] = field(default_factory=list)

    def __post_init__(self):
        self.apps = [CatalogApp(a) for a in self.data.get("applications", [])]

    def get(self, app_id: str) -> CatalogApp | None:
        return next((a for a in self.apps if a.id == app_id), None)

    @property
    def desktop_apps(self) -> list[CatalogApp]:
        return [a for a in self.apps if a.is_desktop]

    @property
    def android_apps(self) -> list[CatalogApp]:
        return [a for a in self.apps if a.is_android]

    @property
    def launcher(self) -> dict:
        return dict(self.data.get("launcher") or {})

    @property
    def version(self) -> str:
        return str(self.data.get("catalog_version", ""))


def _schema() -> dict:
    return json.loads(resource("catalog", "schemas", "catalog.schema.json").read_text(encoding="utf-8"))


def validate_catalog(data: Any) -> None:
    """Raise CatalogError when the catalog is not safe to use."""
    try:
        jsonschema.Draft202012Validator(_schema()).validate(data)
    except jsonschema.ValidationError as exc:
        where = "/".join(str(p) for p in exc.absolute_path) or "(root)"
        raise CatalogError(f"Catalog schema error at {where}: {exc.message}") from exc
    ids = [a["id"] for a in data["applications"]]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise CatalogError(f"Duplicate application ids: {', '.join(sorted(dupes))}")
    for a in data["applications"]:
        if a["platform"] == "android":
            if a.get("installation_supported") is not False or "platforms" in a:
                raise CatalogError(f"Android application '{a['id']}' must not have desktop installers")
        for os_key, cfg in (a.get("platforms") or {}).items():
            url = cfg.get("download_url")
            if url:
                validate_url(url)  # raises UnsafeUrlError (a ValueError) for non-allow-listed hosts
            if os_key == "windows" and cfg.get("package_type") in ("dmg", "pkg"):
                raise CatalogError(f"'{a['id']}': macOS package type configured for Windows")
            if os_key == "macos" and cfg.get("package_type") in ("exe", "msi"):
                raise CatalogError(f"'{a['id']}': Windows package type configured for macOS")


class CatalogManager:
    def __init__(self, cache_dir: Path | None = None, session: requests.Session | None = None):
        self.cache_dir = cache_dir or data_dir("cache")
        self.cache_file = self.cache_dir / "catalog.json"
        self.icon_cache = self.cache_dir / "icons"
        self.icon_cache.mkdir(parents=True, exist_ok=True)
        self.session = session or make_session()
        cfg = catalog_config()
        self.urls: list[str] = [u for u in cfg.get("catalog_urls", []) if is_https_url(u)]
        self.asset_bases: list[str] = [u for u in cfg.get("asset_base_urls", []) if is_https_url(u)]
        self.last_error: str = ""

    # loading -------------------------------------------------------------------
    def load_offline(self) -> Catalog:
        """Fast start-up path: cached catalog, else bundled. Never touches the network."""
        if self.cache_file.exists():
            try:
                wrapped = json.loads(self.cache_file.read_text(encoding="utf-8"))
                validate_catalog(wrapped["data"])
                return Catalog(wrapped["data"], "cache", wrapped.get("url", ""), wrapped.get("time", 0))
            except Exception as exc:  # noqa: BLE001
                log.warning("Cached catalog rejected: %s", exc)
        return self.load_bundled()

    def load_bundled(self) -> Catalog:
        data = json.loads(resource("catalog", "catalog.json").read_text(encoding="utf-8"))
        validate_catalog(data)
        return Catalog(data, "bundled")

    def fetch_remote(self) -> Catalog | None:
        """Try each configured URL; return the first valid catalog (and cache it) or None."""
        errors = []
        for url in self.urls:
            try:
                validate_url(url)
                r = self.session.get(url, timeout=DEFAULT_TIMEOUT, stream=True)
                if r.status_code != 200:
                    errors.append(f"{url}: HTTP {r.status_code}")
                    continue
                body = r.raw.read(MAX_CATALOG_BYTES + 1, decode_content=True)
                if len(body) > MAX_CATALOG_BYTES:
                    errors.append(f"{url}: catalog too large")
                    continue
                data = json.loads(body.decode("utf-8"))
                validate_catalog(data)
                self._save_cache(data, url)
                self.last_error = ""
                log.info("Catalog %s loaded from %s", data.get("catalog_version"), url)
                return Catalog(data, "remote", url)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{url}: {exc}")
        self.last_error = "; ".join(errors)
        if errors:
            log.info("Remote catalog unavailable (%s)", self.last_error)
        return None

    def _save_cache(self, data: dict, url: str) -> None:
        tmp = self.cache_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"url": url, "time": time.time(), "data": data}), encoding="utf-8")
        os.replace(tmp, self.cache_file)

    # icons & screenshots -------------------------------------------------------
    def local_asset(self, rel: str | None) -> Path | None:
        """Path to a catalog asset (icon/screenshot): downloaded copy first, then bundled copy."""
        if not rel or ".." in rel or rel.startswith(("/", "\\")):
            return None
        cached = self.icon_cache / rel.replace("/", "_")
        if cached.exists():
            return cached
        bundled = resource("catalog", *rel.split("/"))
        return bundled if bundled.exists() else None

    def refresh_assets(self, catalog: Catalog) -> None:
        """Download icons/screenshots referenced by a remote catalog (best effort, PNG/JPEG only)."""
        if catalog.source != "remote":
            return
        rels = []
        for a in catalog.apps:
            if a.icon:
                rels.append(a.icon)
            rels.extend(s for s in a.screenshots if not s.startswith("https://"))
        for rel in rels:
            if ".." in rel:
                continue
            target = self.icon_cache / rel.replace("/", "_")
            if target.exists() and time.time() - target.stat().st_mtime < 86400:
                continue
            for base in self.asset_bases:
                try:
                    url = validate_url(base + rel)
                    r = self.session.get(url, timeout=DEFAULT_TIMEOUT)
                    if r.status_code == 200 and len(r.content) <= MAX_ICON_BYTES and (
                            r.content[:8] == b"\x89PNG\r\n\x1a\n" or r.content[:3] == b"\xff\xd8\xff"):
                        target.write_bytes(r.content)
                        break
                except Exception:  # noqa: BLE001
                    continue
