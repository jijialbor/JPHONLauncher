"""Download queue with resume, retries, pause/cancel, speed/ETA and verification.

* Data is written to ``<name>.part``; the final name appears only after the SHA-256 check passes.
* Interrupted downloads resume with an HTTP Range request (also after a launcher restart).
* Network errors are retried with back-off, resuming from the bytes already on disk.
* At most ``max_concurrent`` downloads run at once; the rest wait in the queue.
* The URL is re-validated after redirects (HTTPS + allow-listed host) before writing.

This module has no Qt dependency. Listeners are plain callables ``fn(task)`` and are called from
worker threads; the UI layer forwards them to the Qt main thread.
"""
from __future__ import annotations

import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import requests

from core import integrity_manager
from core.github_manager import AssetInfo
from core.platform_manager import free_disk_bytes
from database.database import Database, now_iso
from database.models import DownloadRecord
from services.logging_service import get_logger
from services.network_service import UnsafeUrlError, make_session, validate_url

log = get_logger(__name__)

QUEUED = "queued"
DOWNLOADING = "downloading"
PAUSED = "paused"
VERIFYING = "verifying"
COMPLETED = "completed"
FAILED = "failed"
CANCELLED = "cancelled"

ACTIVE_STATES = (QUEUED, DOWNLOADING, VERIFYING)
CHUNK = 256 * 1024
MAX_ATTEMPTS = 5


class _Stop(Exception):
    pass


def safe_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:150] or "download.bin"


@dataclass
class DownloadTask:
    app_id: str
    app_name: str
    version: str
    os: str
    asset: AssetInfo
    dest: Path
    purpose: str = "install"                   # install | update | launcher
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = QUEUED
    downloaded: int = 0
    total: int = 0
    speed: float = 0.0                         # bytes / second
    error: str = ""
    sha256: str = ""                           # actual hash after verification
    verified: bool = False
    signature: str = ""
    signature_detail: str = ""
    created_at: str = field(default_factory=now_iso)
    finished_at: str = ""
    attempts: int = 0
    _pause: threading.Event = field(default_factory=threading.Event, repr=False)
    _cancel: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def part(self) -> Path:
        return self.dest.with_name(self.dest.name + ".part")

    @property
    def progress(self) -> float:
        return (self.downloaded / self.total) if self.total else 0.0

    @property
    def eta_seconds(self) -> float | None:
        if self.speed <= 0 or not self.total:
            return None
        return max(0.0, (self.total - self.downloaded) / self.speed)

    def to_record(self) -> DownloadRecord:
        return DownloadRecord(self.id, self.app_id, self.app_name, self.version, self.os, self.asset.name,
                              self.asset.url, str(self.dest), self.total or self.asset.size, self.status,
                              self.sha256 or (self.asset.sha256 or ""), self.error, self.created_at,
                              self.finished_at, self.purpose)


class DownloadManager:
    def __init__(self, db: Database, download_dir: Callable[[], Path], max_concurrent: Callable[[], int],
                 allow_unverified: Callable[[], bool] = lambda: False,
                 session_factory: Callable[[], requests.Session] = make_session,
                 url_validator: Callable[[str], str] = validate_url):
        self.db = db
        self._download_dir = download_dir
        self._max_concurrent = max_concurrent
        self._allow_unverified = allow_unverified
        self._session_factory = session_factory
        self._validate = url_validator
        self.tasks: dict[str, DownloadTask] = {}
        self._lock = threading.RLock()
        self._running: set[str] = set()
        self.listeners: list[Callable[[DownloadTask], None]] = []
        self._restore_interrupted()

    # public API ----------------------------------------------------------------
    def enqueue(self, app_id: str, app_name: str, version: str, os_key: str, asset: AssetInfo,
                purpose: str = "install") -> DownloadTask:
        self._validate(asset.url)
        with self._lock:
            for t in self.tasks.values():
                if t.app_id == app_id and t.asset.url == asset.url and t.status in ACTIVE_STATES:
                    return t  # already queued / running
        folder = self._download_dir() / safe_filename(app_id) / safe_filename(version or "latest")
        folder.mkdir(parents=True, exist_ok=True)
        task = DownloadTask(app_id, app_name, version, os_key, asset, folder / safe_filename(asset.name),
                            purpose=purpose, total=asset.size)
        # Already downloaded and still matching its checksum? Reuse it.
        if task.dest.exists() and asset.sha256:
            ok, actual = integrity_manager.verify_sha256(task.dest, asset.sha256)
            if ok:
                task.status, task.downloaded, task.sha256, task.verified = COMPLETED, task.dest.stat().st_size, actual, True
                task.total = task.downloaded
                task.finished_at = now_iso()
        with self._lock:
            self.tasks[task.id] = task
        self.db.save_download(task.to_record())
        self._notify(task)
        if task.status == QUEUED:
            self._schedule()
        return task

    def pause(self, task_id: str) -> None:
        t = self.tasks.get(task_id)
        if t and t.status in (QUEUED, DOWNLOADING):
            t._pause.set()
            if t.status == QUEUED:
                t.status = PAUSED
                self._persist(t)

    def resume(self, task_id: str) -> None:
        t = self.tasks.get(task_id)
        if t and t.status in (PAUSED, FAILED):
            t._pause.clear()
            t._cancel.clear()
            t.status, t.error, t.attempts = QUEUED, "", 0
            self._persist(t)
            self._schedule()

    retry = resume

    def cancel(self, task_id: str) -> None:
        t = self.tasks.get(task_id)
        if not t:
            return
        t._cancel.set()
        if t.status in (QUEUED, PAUSED, FAILED):
            t.status = CANCELLED
            self._cleanup_part(t)
            self._persist(t)

    def remove(self, task_id: str) -> None:
        t = self.tasks.pop(task_id, None)
        if t and t.status in ACTIVE_STATES:
            t._cancel.set()
        self.db.delete_download(task_id)

    def clear_finished(self) -> None:
        for tid, t in list(self.tasks.items()):
            if t.status in (COMPLETED, CANCELLED):
                self.remove(tid)

    def by_status(self, *states: str) -> list[DownloadTask]:
        return sorted((t for t in self.tasks.values() if t.status in states), key=lambda t: t.created_at)

    def latest_for_app(self, app_id: str) -> DownloadTask | None:
        items = [t for t in self.tasks.values() if t.app_id == app_id and t.status != CANCELLED]
        return max(items, key=lambda t: t.created_at) if items else None

    def shutdown(self) -> None:
        for t in self.tasks.values():
            if t.status in (DOWNLOADING, QUEUED):
                t._pause.set()

    # internals -------------------------------------------------------------------
    def _notify(self, task: DownloadTask) -> None:
        for fn in list(self.listeners):
            try:
                fn(task)
            except Exception:  # noqa: BLE001
                log.exception("Download listener failed")

    def _persist(self, task: DownloadTask) -> None:
        self.db.save_download(task.to_record())
        self._notify(task)

    def _schedule(self) -> None:
        with self._lock:
            limit = max(1, self._max_concurrent())
            for t in sorted(self.tasks.values(), key=lambda x: x.created_at):
                if len(self._running) >= limit:
                    break
                if t.status == QUEUED and t.id not in self._running:
                    self._running.add(t.id)
                    threading.Thread(target=self._run, args=(t,), name=f"dl-{t.id}", daemon=True).start()

    def _run(self, task: DownloadTask) -> None:
        try:
            self._download_with_retries(task)
            if task.status == DOWNLOADING:
                self._verify(task)
        except _Stop:
            pass
        except Exception as exc:  # noqa: BLE001
            log.exception("Download %s failed", task.id)
            task.status, task.error = FAILED, str(exc)
        finally:
            if task.status in (COMPLETED, FAILED):
                task.finished_at = now_iso()
            task.speed = 0
            self._persist(task)
            with self._lock:
                self._running.discard(task.id)
            self._schedule()

    def _check_stop(self, task: DownloadTask) -> None:
        if task._cancel.is_set():
            task.status = CANCELLED
            self._cleanup_part(task)
            raise _Stop
        if task._pause.is_set():
            task.status = PAUSED
            raise _Stop

    def _download_with_retries(self, task: DownloadTask) -> None:
        need = max(task.asset.size - (task.part.stat().st_size if task.part.exists() else 0), 0)
        free = free_disk_bytes(task.dest.parent)
        if free >= 0 and need and free < need * 1.1 + 50_000_000:
            raise RuntimeError(f"Not enough disk space: {need / 1e6:.0f} MB needed, {free / 1e6:.0f} MB free")
        task.status = DOWNLOADING
        self._persist(task)
        session = self._session_factory()
        last_exc: Exception | None = None
        while task.attempts < MAX_ATTEMPTS:
            task.attempts += 1
            try:
                self._download_once(task, session)
                return
            except _Stop:
                raise
            except UnsafeUrlError:
                raise
            except (requests.RequestException, OSError) as exc:
                last_exc = exc
                log.warning("Download %s attempt %d failed: %s", task.id, task.attempts, exc)
                task.error = f"Retrying ({task.attempts}/{MAX_ATTEMPTS}): {exc}"
                self._notify(task)
                for _ in range(int(min(30, 2 ** task.attempts) * 10)):
                    self._check_stop(task)
                    time.sleep(0.1)
        raise RuntimeError(f"Download failed after {MAX_ATTEMPTS} attempts: {last_exc}")

    def _download_once(self, task: DownloadTask, session: requests.Session) -> None:
        start = task.part.stat().st_size if task.part.exists() else 0
        headers = {"Accept": "application/octet-stream"}
        if start:
            headers["Range"] = f"bytes={start}-"
        with session.get(task.asset.url, headers=headers, stream=True, timeout=(15, 60), allow_redirects=True) as r:
            self._validate(r.url)  # final URL after redirects must still be safe
            if r.status_code == 416 and start and task.asset.size and start >= task.asset.size:
                task.downloaded = task.total = start
                return
            if r.status_code == 200 and start:
                start = 0  # server ignored the Range header: start over
            elif r.status_code not in (200, 206):
                raise requests.HTTPError(f"HTTP {r.status_code}")
            length = int(r.headers.get("Content-Length") or 0)
            task.total = (start + length) if length else (task.asset.size or 0)
            if task.asset.size and task.total and task.total != task.asset.size:
                raise RuntimeError(f"Server size {task.total} differs from the release size {task.asset.size}")
            task.downloaded = start
            mode = "ab" if start else "wb"
            window_t, window_b, last_emit = time.monotonic(), task.downloaded, 0.0
            with open(task.part, mode) as f:
                for chunk in r.iter_content(CHUNK):
                    self._check_stop(task)
                    if not chunk:
                        continue
                    f.write(chunk)
                    task.downloaded += len(chunk)
                    now = time.monotonic()
                    if now - window_t >= 0.5:
                        inst = (task.downloaded - window_b) / (now - window_t)
                        task.speed = inst if task.speed == 0 else task.speed * 0.6 + inst * 0.4
                        window_t, window_b = now, task.downloaded
                    if now - last_emit >= 0.2:
                        last_emit = now
                        task.error = ""
                        self._notify(task)
            if task.total and task.downloaded < task.total:
                raise requests.ConnectionError("Connection closed before the download finished")

    def _verify(self, task: DownloadTask) -> None:
        task.status = VERIFYING
        self._notify(task)
        size = task.part.stat().st_size
        if task.asset.size and size != task.asset.size:
            self._cleanup_part(task)
            raise RuntimeError(f"Size mismatch: expected {task.asset.size} bytes, got {size}")
        expected = task.asset.sha256
        ok, actual = integrity_manager.verify_sha256(task.part, expected)
        task.sha256 = actual
        if expected and not ok:
            self._cleanup_part(task)
            raise RuntimeError("SHA-256 verification failed: the file does not match the published checksum. "
                               "It was deleted and will not be installed.")
        if not expected and not self._allow_unverified():
            task.part.replace(task.dest)  # keep it for inspection, but it cannot be installed
            raise RuntimeError("No SHA-256 checksum is published for this file, so it cannot be verified. "
                               "Installation is blocked (Settings → allow unverified packages).")
        if task.dest.exists():
            task.dest.unlink()
        task.part.replace(task.dest)
        task.verified = bool(expected)
        sig = integrity_manager.check_signature(task.dest)
        task.signature, task.signature_detail = sig.status, sig.signer or sig.detail
        task.status = COMPLETED
        log.info("Downloaded and verified %s (%s)", task.dest.name, actual)

    @staticmethod
    def _cleanup_part(task: DownloadTask) -> None:
        try:
            if task.part.exists():
                task.part.unlink()
        except OSError:
            pass

    def _restore_interrupted(self) -> None:
        """Bring back downloads from the previous session: unfinished ones become 'paused'."""
        for rec in self.db.list_downloads():
            if rec.status in (CANCELLED,):
                continue
            asset = AssetInfo(rec.asset_name, rec.url, int(rec.total_bytes or 0), rec.sha256 or None,
                              Path(rec.asset_name).suffix.lstrip(".").lower(), rec.os, "unspecified")
            t = DownloadTask(rec.app_id, rec.app_name, rec.version, rec.os, asset, Path(rec.file_path),
                             purpose=rec.purpose or "install", id=rec.id, status=rec.status,
                             total=int(rec.total_bytes or 0), error=rec.error, created_at=rec.created_at,
                             finished_at=rec.finished_at)
            if t.status in (DOWNLOADING, QUEUED, VERIFYING):
                t.status = PAUSED
                t.downloaded = t.part.stat().st_size if t.part.exists() else 0
            elif t.status == PAUSED:
                t.downloaded = t.part.stat().st_size if t.part.exists() else 0
            elif t.status == COMPLETED:
                if not t.dest.exists():
                    continue  # file was removed; drop it from the list
                t.downloaded = t.dest.stat().st_size
                t.sha256 = rec.sha256
                t.verified = bool(rec.sha256)
            self.tasks[t.id] = t

    def delete_file(self, task_id: str) -> None:
        t = self.tasks.get(task_id)
        if not t:
            return
        for p in (t.dest, t.part):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        try:
            if t.dest.parent.exists() and not any(t.dest.parent.iterdir()):
                shutil.rmtree(t.dest.parent, ignore_errors=True)
        except OSError:
            pass
