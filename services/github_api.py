"""Minimal, cache-aware GitHub REST client for public release data.

* No account and no token are needed for public repositories. A developer may set the
  ``JPHON_GITHUB_TOKEN`` environment variable on their own machine to raise the rate limit; the
  launcher never ships with, stores or asks for a token.
* Responses are cached on disk with their ETag. Conditional requests that return 304 do not count
  against GitHub's rate limit, and the cache is served when GitHub is unreachable or rate-limited.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from core.paths import data_dir
from services.logging_service import get_logger
from services.network_service import DEFAULT_TIMEOUT, make_session

log = get_logger(__name__)

API = "https://api.github.com"


class GitHubError(Exception):
    pass


class RateLimitedError(GitHubError):
    def __init__(self, reset_epoch: int):
        self.reset_epoch = reset_epoch
        mins = max(1, int((reset_epoch - time.time()) / 60) + 1)
        super().__init__(f"GitHub rate limit reached. Try again in about {mins} min.")


class NotFoundError(GitHubError):
    pass


@dataclass
class ApiResult:
    data: object
    from_cache: bool
    stale: bool = False


class GitHubApi:
    def __init__(self, cache_dir: Path | None = None, session: requests.Session | None = None,
                 fresh_seconds: int = 1800):
        self.cache_dir = cache_dir or data_dir("cache") / "github"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = session or make_session()
        self.fresh_seconds = fresh_seconds
        self._lock = threading.Lock()
        self.rate_remaining: int | None = None
        self.rate_reset: int = 0
        token = os.environ.get("JPHON_GITHUB_TOKEN", "").strip()
        self._auth = {"Authorization": f"Bearer {token}"} if token else {}

    # cache ---------------------------------------------------------------------
    def _cache_file(self, path: str) -> Path:
        return self.cache_dir / (hashlib.sha1(path.encode()).hexdigest() + ".json")

    def _read_cache(self, path: str) -> dict | None:
        f = self._cache_file(path)
        if not f.exists():
            return None
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            return None

    def _write_cache(self, path: str, etag: str | None, data: object, status: int) -> None:
        f = self._cache_file(path)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"path": path, "etag": etag, "time": time.time(), "status": status,
                                   "data": data}), encoding="utf-8")
        os.replace(tmp, f)

    # requests ------------------------------------------------------------------
    def get(self, path: str, force: bool = False) -> ApiResult:
        cached = self._read_cache(path)
        if cached and not force and time.time() - cached.get("time", 0) < self.fresh_seconds:
            return self._cached_result(cached, stale=False)

        if self.rate_remaining == 0 and time.time() < self.rate_reset:
            if cached:
                return self._cached_result(cached, stale=True)
            raise RateLimitedError(self.rate_reset)

        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", **self._auth}
        if cached and cached.get("etag"):
            headers["If-None-Match"] = cached["etag"]
        try:
            r = self.session.get(API + path, headers=headers, timeout=DEFAULT_TIMEOUT)
        except requests.RequestException as exc:
            if cached:
                log.info("GitHub unreachable, serving cache for %s (%s)", path, exc)
                return self._cached_result(cached, stale=True)
            raise GitHubError(f"Cannot reach GitHub: {exc}") from exc

        with self._lock:
            if "X-RateLimit-Remaining" in r.headers:
                try:
                    self.rate_remaining = int(r.headers["X-RateLimit-Remaining"])
                    self.rate_reset = int(r.headers.get("X-RateLimit-Reset", "0"))
                except ValueError:
                    pass

        if r.status_code == 304 and cached:
            cached["time"] = time.time()
            self._write_cache(path, cached.get("etag"), cached.get("data"), cached.get("status", 200))
            return self._cached_result(cached, stale=False)
        if r.status_code == 404:
            self._write_cache(path, r.headers.get("ETag"), None, 404)
            raise NotFoundError(f"Not found on GitHub: {path}")
        if r.status_code in (403, 429) and (self.rate_remaining == 0 or "rate limit" in r.text.lower()):
            if cached:
                return self._cached_result(cached, stale=True)
            raise RateLimitedError(self.rate_reset or int(time.time()) + 3600)
        if r.status_code >= 400:
            if cached:
                return self._cached_result(cached, stale=True)
            raise GitHubError(f"GitHub returned HTTP {r.status_code} for {path}")
        data = r.json()
        self._write_cache(path, r.headers.get("ETag"), data, r.status_code)
        return ApiResult(data, from_cache=False)

    @staticmethod
    def _cached_result(cached: dict, stale: bool) -> ApiResult:
        if cached.get("status") == 404:
            raise NotFoundError(f"Not found on GitHub: {cached.get('path')}")
        return ApiResult(cached.get("data"), from_cache=True, stale=stale)

    # endpoints -----------------------------------------------------------------
    def repo(self, owner: str, repo: str, force: bool = False) -> dict:
        return self.get(f"/repos/{owner}/{repo}", force).data  # type: ignore[return-value]

    def latest_release(self, owner: str, repo: str, force: bool = False) -> dict:
        return self.get(f"/repos/{owner}/{repo}/releases/latest", force).data  # type: ignore[return-value]

    def releases(self, owner: str, repo: str, force: bool = False, per_page: int = 20) -> list[dict]:
        data = self.get(f"/repos/{owner}/{repo}/releases?per_page={per_page}", force).data
        return data if isinstance(data, list) else []
