"""JPHON Launcher — official JPHON software distribution, installation and management platform.

Run:            python main.py
Start hidden:   python main.py --minimized       (used by "Start with Windows")
Self-test:      python main.py --selftest        (prints platform, catalog and release status)
"""
from __future__ import annotations

import os
import sys

# Make "core", "ui", ... importable when started from another folder.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _selftest() -> int:
    from core.catalog_manager import CatalogManager
    from core.github_manager import GitHubManager
    from core.platform_manager import detect
    from core import detection_manager
    from services.github_api import GitHubApi

    info = detect()
    print(f"Platform : {info.os_name} ({info.os_version}) {info.arch}  supported={info.supported}")
    cm = CatalogManager()
    cat = cm.fetch_remote() or cm.load_offline()
    print(f"Catalog  : {cat.version} from {cat.source} {cat.source_url}  ({len(cat.apps)} applications)")
    gh = GitHubManager(GitHubApi())
    for a in cat.apps:
        st = gh.resolve(a, info)
        det = detection_manager.detect(a, info)
        print(f"  {a.name:18} {a.platform:8} {st.text:34} latest={st.version or '-':10} "
              f"installer={st.asset.name if st.asset else '-'}  installed={det.version if det else '-'}")
    return 0


def main() -> int:
    from services.logging_service import get_logger, setup_logging
    setup_logging()
    log = get_logger("main")

    if "--selftest" in sys.argv:
        return _selftest()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication

    from core.paths import APP_NAME, APP_VERSION, PUBLISHER

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JPHON.Launcher")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(PUBLISHER)
    app.setQuitOnLastWindowClosed(False)

    # Single instance: a second launch just brings the running window to the front.
    server_name = "jphon-launcher-" + (os.environ.get("USERNAME") or os.environ.get("USER") or "user")
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.listen(server_name)

    from core.app_controller import AppController
    from ui import theme
    from ui.main_window import MainWindow

    ctrl = AppController()
    theme.set_theme(ctrl.settings.get("theme", "dark"))
    app.setStyleSheet(theme.qss(theme.current()))
    win = MainWindow(ctrl)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), win.show_normal()))
    if "--minimized" in sys.argv and win.tray:
        log.info("Started minimized to the tray")
    else:
        win.show()
    ctrl.start()
    log.info("%s %s started on %s", APP_NAME, APP_VERSION, ctrl.info.label)
    code = app.exec()
    ctrl.db.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
