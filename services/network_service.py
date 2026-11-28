"""HTTP session, URL safety checks and connectivity probing.

Every URL the launcher downloads from must be HTTPS and on an allow-listed host (GitHub's release
hosts by default, see config/catalog_config.json). Redirects are followed by ``requests`` but the
final URL is checked again before any byte is written.
"""
from __future__ import annotations

import json
import socket
from functools import lru_cache
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from core.paths import APP_NAME, APP_VERSION, resource
from services.logging_service import get_logger

log = get_logger(__name__)

USER_AGENT = f"JPHON-Launcher/{APP_VERSION} (+https://github.com/jijialbor/JPHONLauncher)"
DEFAULT_TIMEOUT = (10, 30)  # connect, read

_DEFAULT_HOSTS = (
    "github.com", "api.github.com", "objects.githubusercontent.com",
    "release-assets.githubusercontent.com", "raw.githubusercontent.com",
)


class UnsafeUrlError(ValueError):
    pass


@lru_cache(maxsize=1)
def catalog_config() -> dict:
    try:
        return json.loads(resource("config", "catalog_config.json").read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        log.error("config/catalog_config.json unreadable: %s", exc)
        return {}


def allowed_hosts() -> tuple[str, ...]:
    hosts = catalog_config().get("allowed_download_hosts") or _DEFAULT_HOSTS
    return tuple(h.lower() for h in hosts)


def validate_url(url: str, hosts: tuple[str, ...] | None = None) -> str:
    """Return the URL if it is HTTPS on an allowed host; raise UnsafeUrlError otherwise."""
    if not isinstance(url, str) or len(url) > 2000:
        raise UnsafeUrlError("Invalid URL")
    p = urlparse(url)
    if p.scheme != "https":
        raise UnsafeUrlError(f"Only HTTPS downloads are allowed: {url}")
    host = (p.hostname or "").lower()
    if p.username or p.password:
        raise UnsafeUrlError("URLs with credentials are not allowed")
    allowed = hosts if hosts is not None else allowed_hosts()
    if host not in allowed:
        raise UnsafeUrlError(f"Host not allowed: {host}")
    return url


def is_https_url(url: str | None) -> bool:
    if not url:
        return False
    p = urlparse(url)
    return p.scheme == "https" and bool(p.hostname) and not p.username


def make_session(retries: int = 3) -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    retry = Retry(total=retries, connect=retries, read=retries, backoff_factor=0.8,
                  status_forcelist=(500, 502, 503, 504), allowed_methods=("GET", "HEAD"),
                  respect_retry_after_header=True, raise_on_status=False)
    adapter = HTTPAdapter(max_retries=retry, pool_maxsize=10)
    s.mount("https://", adapter)
    return s


def is_online(timeout: float = 3.0) -> bool:
    """Cheap reachability probe: a TCP connect to api.github.com:443."""
    try:
        with socket.create_connection(("api.github.com", 443), timeout=timeout):
            return True
    except OSError:
        return False


__all__ = ["APP_NAME", "UnsafeUrlError", "validate_url", "make_session", "is_online", "catalog_config",
           "is_https_url", "DEFAULT_TIMEOUT", "USER_AGENT"]
