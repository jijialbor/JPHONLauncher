"""SQLite storage for installed applications, download history and activity.

One connection per thread (sqlite3 connections are not shared across threads); WAL mode lets the UI
read while a download thread writes.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from core.paths import data_root
from database.models import ActivityEvent, DownloadRecord, InstalledApp

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS installed_apps (
    app_id TEXT PRIMARY KEY,
    app_name TEXT NOT NULL,
    installed_version TEXT,
    operating_system TEXT,
    architecture TEXT,
    install_dir TEXT,
    executable_path TEXT,
    installed_at TEXT,
    last_launched_at TEXT,
    install_type TEXT,
    status TEXT,
    package_sha256 TEXT,
    source TEXT,
    extra TEXT
);
CREATE TABLE IF NOT EXISTS downloads (
    id TEXT PRIMARY KEY,
    app_id TEXT, app_name TEXT, version TEXT, os TEXT, asset_name TEXT, url TEXT,
    file_path TEXT, total_bytes INTEGER, status TEXT, sha256 TEXT, error TEXT,
    created_at TEXT, finished_at TEXT, purpose TEXT
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT, app_id TEXT, message TEXT, created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_activity_created ON activity(created_at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Database:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or (data_root() / "launcher.db"))
        self._local = threading.local()
        self._write_lock = threading.Lock()
        with self._conn() as c:
            c.executescript(_SCHEMA)
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))

    def _conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=10)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            self._local.conn = c
        return c

    def close(self) -> None:
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    # Installed applications ------------------------------------------------
    def upsert_installed(self, app: InstalledApp) -> None:
        with self._write_lock, self._conn() as c:
            c.execute(
                """INSERT INTO installed_apps VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(app_id) DO UPDATE SET
                     app_name=excluded.app_name, installed_version=excluded.installed_version,
                     operating_system=excluded.operating_system, architecture=excluded.architecture,
                     install_dir=excluded.install_dir, executable_path=excluded.executable_path,
                     installed_at=COALESCE(NULLIF(installed_apps.installed_at,''), excluded.installed_at),
                     last_launched_at=COALESCE(NULLIF(excluded.last_launched_at,''), installed_apps.last_launched_at),
                     install_type=excluded.install_type, status=excluded.status,
                     package_sha256=excluded.package_sha256, source=excluded.source, extra=excluded.extra""",
                (app.app_id, app.app_name, app.installed_version, app.operating_system, app.architecture,
                 app.install_dir, app.executable_path, app.installed_at or now_iso(), app.last_launched_at,
                 app.install_type, app.status, app.package_sha256, app.source, json.dumps(app.extra)),
            )

    def set_installed_version(self, app_id: str, version: str, installed_at: str | None = None) -> None:
        with self._write_lock, self._conn() as c:
            c.execute("UPDATE installed_apps SET installed_version=?, installed_at=? WHERE app_id=?",
                      (version, installed_at or now_iso(), app_id))

    def get_installed(self, app_id: str) -> InstalledApp | None:
        row = self._conn().execute("SELECT * FROM installed_apps WHERE app_id=?", (app_id,)).fetchone()
        return self._row_to_app(row) if row else None

    def list_installed(self) -> list[InstalledApp]:
        rows = self._conn().execute(
            "SELECT * FROM installed_apps WHERE status != 'uninstalled' ORDER BY installed_at DESC").fetchall()
        return [self._row_to_app(r) for r in rows]

    def remove_installed(self, app_id: str) -> None:
        with self._write_lock, self._conn() as c:
            c.execute("DELETE FROM installed_apps WHERE app_id=?", (app_id,))

    def mark_launched(self, app_id: str) -> None:
        with self._write_lock, self._conn() as c:
            c.execute("UPDATE installed_apps SET last_launched_at=? WHERE app_id=?", (now_iso(), app_id))

    @staticmethod
    def _row_to_app(row: sqlite3.Row) -> InstalledApp:
        d = dict(row)
        try:
            d["extra"] = json.loads(d.get("extra") or "{}")
        except ValueError:
            d["extra"] = {}
        return InstalledApp(**{k: (v if v is not None else ("" if k != "extra" else {})) for k, v in d.items()})

    # Downloads ---------------------------------------------------------------
    def save_download(self, r: DownloadRecord) -> None:
        with self._write_lock, self._conn() as c:
            c.execute("INSERT OR REPLACE INTO downloads VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (r.id, r.app_id, r.app_name, r.version, r.os, r.asset_name, r.url, r.file_path,
                       r.total_bytes, r.status, r.sha256, r.error, r.created_at or now_iso(), r.finished_at,
                       r.purpose))

    def list_downloads(self, limit: int = 200) -> list[DownloadRecord]:
        rows = self._conn().execute("SELECT * FROM downloads ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [DownloadRecord(**{k: (v if v is not None else "") for k, v in dict(r).items()}) for r in rows]

    def delete_download(self, download_id: str) -> None:
        with self._write_lock, self._conn() as c:
            c.execute("DELETE FROM downloads WHERE id=?", (download_id,))

    # Activity ------------------------------------------------------------------
    def add_activity(self, kind: str, app_id: str, message: str) -> None:
        with self._write_lock, self._conn() as c:
            c.execute("INSERT INTO activity(kind, app_id, message, created_at) VALUES (?,?,?,?)",
                      (kind, app_id, message, now_iso()))
            c.execute("DELETE FROM activity WHERE id NOT IN (SELECT id FROM activity ORDER BY id DESC LIMIT 500)")

    def recent_activity(self, limit: int = 20, kinds: tuple[str, ...] | None = None) -> list[ActivityEvent]:
        if kinds:
            q = f"SELECT * FROM activity WHERE kind IN ({','.join('?' * len(kinds))}) ORDER BY id DESC LIMIT ?"
            rows = self._conn().execute(q, (*kinds, limit)).fetchall()
        else:
            rows = self._conn().execute("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [ActivityEvent(**dict(r)) for r in rows]
