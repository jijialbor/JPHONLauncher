"""Download manager against a real local HTTP server (with Range support and a dropped connection)."""
import hashlib
import http.server
import threading
import time
import zipfile
from pathlib import Path

import pytest

from core.catalog_manager import CatalogManager
from core.download_manager import COMPLETED, FAILED, PAUSED, DownloadManager
from core.github_manager import AssetInfo
from core.installer_manager import InstallError, InstallerManager
from core.platform_manager import PlatformInfo
from core.safe_zip import UnsafeArchiveError, safe_extract
from database.database import Database
from database.models import InstalledApp

PAYLOAD = bytes(range(256)) * 4096 * 3          # 3 MB
SHA = hashlib.sha256(PAYLOAD).hexdigest()


class Handler(http.server.BaseHTTPRequestHandler):
    drop_once = {"armed": False}
    slow = {"on": False}

    def log_message(self, *a):
        pass

    def do_GET(self):
        start = 0
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(PAYLOAD) - 1}/{len(PAYLOAD)}")
        else:
            self.send_response(200)
        body = PAYLOAD[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.drop_once["armed"]:
            self.drop_once["armed"] = False
            self.wfile.write(body[: len(body) // 3])
            self.wfile.flush()
            self.connection.shutdown(2)
            return
        step = 64 * 1024
        for i in range(0, len(body), step):
            try:
                self.wfile.write(body[i:i + step])
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            if self.slow["on"]:
                time.sleep(0.05)


@pytest.fixture(scope="module")
def server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/app.exe"
    srv.shutdown()


@pytest.fixture
def manager(tmp_path):
    db = Database(tmp_path / "t.db")
    return DownloadManager(db, lambda: tmp_path / "dl", lambda: 2, url_validator=lambda u: u)


def wait(task, states, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if task.status in states:
            return
        time.sleep(0.05)
    raise AssertionError(f"task stuck in {task.status}: {task.error}")


def test_download_verifies_sha256(server, manager):
    t = manager.enqueue("a", "A", "1.0", "windows", AssetInfo("app.exe", server, len(PAYLOAD), SHA, "exe", "windows", "x64"))
    wait(t, (COMPLETED, FAILED))
    assert t.status == COMPLETED, t.error
    assert t.verified and t.sha256 == SHA and t.dest.read_bytes() == PAYLOAD and not t.part.exists()


def test_checksum_mismatch_deletes_file_and_fails(server, manager):
    t = manager.enqueue("b", "B", "1.0", "windows", AssetInfo("app.exe", server, len(PAYLOAD), "0" * 64, "exe", "windows", "x64"))
    wait(t, (COMPLETED, FAILED))
    assert t.status == FAILED and "SHA-256" in t.error
    assert not t.dest.exists() and not t.part.exists()


def test_missing_checksum_blocks_installation(server, manager):
    t = manager.enqueue("c", "C", "1.0", "windows", AssetInfo("app.exe", server, len(PAYLOAD), None, "exe", "windows", "x64"))
    wait(t, (COMPLETED, FAILED))
    assert t.status == FAILED and "checksum" in t.error.lower()


def test_resumes_after_dropped_connection(server, manager):
    Handler.drop_once["armed"] = True
    t = manager.enqueue("d", "D", "1.0", "windows", AssetInfo("app.exe", server, len(PAYLOAD), SHA, "exe", "windows", "x64"))
    wait(t, (COMPLETED, FAILED), timeout=60)
    assert t.status == COMPLETED and t.attempts >= 2 and t.dest.read_bytes() == PAYLOAD


def test_pause_and_resume(server, manager):
    Handler.slow["on"] = True
    try:
        t = manager.enqueue("e", "E", "1.0", "windows", AssetInfo("app.exe", server, len(PAYLOAD), SHA, "exe", "windows", "x64"))
        end = time.time() + 20
        while t.downloaded < 200_000 and time.time() < end:
            time.sleep(0.02)
        manager.pause(t.id)
        wait(t, (PAUSED,))
        partial = t.part.stat().st_size
        assert 0 < partial < len(PAYLOAD)
    finally:
        Handler.slow["on"] = False
    manager.resume(t.id)
    wait(t, (COMPLETED, FAILED))
    assert t.status == COMPLETED and t.dest.read_bytes() == PAYLOAD


def test_size_mismatch_fails(server, manager):
    t = manager.enqueue("f", "F", "1.0", "windows", AssetInfo("app.exe", server, 123, SHA, "exe", "windows", "x64"))
    wait(t, (COMPLETED, FAILED))
    assert t.status == FAILED


# ----------------------------------------------------------------- zip ----
def test_safe_zip_rejects_traversal(tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../escape.txt", "x")
    with pytest.raises(UnsafeArchiveError):
        safe_extract(z, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()


def test_safe_zip_rejects_absolute(tmp_path):
    z = tmp_path / "abs.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("C:/Windows/evil.txt", "x")
    with pytest.raises(UnsafeArchiveError):
        safe_extract(z, tmp_path / "out")


def test_safe_zip_extracts_normal_archive(tmp_path):
    z = tmp_path / "ok.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("App/App.exe", "binary")
        zf.writestr("App/data/readme.txt", "hi")
    tops = safe_extract(z, tmp_path / "out")
    assert (tmp_path / "out" / "App" / "App.exe").read_text() == "binary" and len(tops) == 1


# ------------------------------------------------------- installer checks ----
class FakeSettings(dict):
    def get(self, k, d=None):
        return super().get(k, d)


WIN = PlatformInfo("windows", "Windows 11", "10.0.26200", "x64", True, True, "", ("x64",))


@pytest.fixture
def installer(tmp_path):
    return InstallerManager(Database(tmp_path / "i.db"), WIN, FakeSettings())


@pytest.fixture(scope="module")
def cat():
    return CatalogManager().load_bundled()


def test_android_app_cannot_be_installed(installer, cat, tmp_path):
    f = tmp_path / "Harmonia.apk"
    f.write_bytes(b"x")
    with pytest.raises(InstallError, match="Android"):
        installer.preflight(cat.get("harmonia"), AssetInfo("Harmonia.apk", "https://github.com/a", 1, None, "apk",
                                                            "android", "x"), f, None)


def test_wrong_os_package_rejected(installer, cat, tmp_path):
    f = tmp_path / "Flow.dmg"
    f.write_bytes(b"x")
    with pytest.raises(InstallError):
        installer.preflight(cat.get("flow_presenter"), AssetInfo("Flow.dmg", "https://github.com/a", 1, None, "dmg",
                                                                  "macos", "arm64"), f, "a" * 64)


def test_tampered_file_rejected_before_running(installer, cat, tmp_path):
    f = tmp_path / "FlowPresenter-Setup.exe"
    f.write_bytes(b"tampered")
    with pytest.raises(InstallError, match="SHA-256"):
        installer.preflight(cat.get("flow_presenter"), AssetInfo(f.name, "https://github.com/a", 8, "0" * 64, "exe",
                                                                  "windows", "x64"), f, "0" * 64)


def test_install_requires_consent(installer, cat, tmp_path):
    f = tmp_path / "FlowPresenter-Setup.exe"
    f.write_bytes(b"x")
    with pytest.raises(InstallError, match="confirm"):
        installer.install(cat.get("flow_presenter"), AssetInfo(f.name, "https://github.com/a", 1,
                                                               hashlib.sha256(b"x").hexdigest(), "exe", "windows", "x64"),
                          f, "1.0", hashlib.sha256(b"x").hexdigest(), consent=False)


def test_preflight_passes_for_valid_package(installer, cat, tmp_path):
    f = tmp_path / "FlowPresenter-Setup.exe"
    f.write_bytes(b"x")
    cfg, profile = installer.preflight(cat.get("flow_presenter"), AssetInfo(f.name, "https://github.com/a", 1, None,
                                                                            "exe", "windows", "x64"),
                                       f, hashlib.sha256(b"x").hexdigest())
    assert profile == "inno"


# --------------------------------------------------------------- database ----
def test_database_roundtrip(tmp_path):
    db = Database(tmp_path / "d.db")
    db.upsert_installed(InstalledApp("flow_presenter", "Flow Presenter", "1.2.1", "windows", "x64", "C:/x",
                                     "C:/x/Flow Presenter.exe", install_type="exe", source="launcher"))
    r = db.get_installed("flow_presenter")
    assert r.installed_version == "1.2.1" and r.source == "launcher"
    db.set_installed_version("flow_presenter", "1.3.0")
    assert db.get_installed("flow_presenter").installed_version == "1.3.0"
    db.mark_launched("flow_presenter")
    assert db.get_installed("flow_presenter").last_launched_at
    db.add_activity("install", "flow_presenter", "Installed")
    assert db.recent_activity(5)[0].message == "Installed"
    db.remove_installed("flow_presenter")
    assert db.get_installed("flow_presenter") is None
