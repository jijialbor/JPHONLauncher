# PyInstaller spec for JPHON Launcher (Windows and macOS).
# Build with build_windows.bat on Windows or build_macos.sh on macOS — each OS must build its own app.
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
sys.path.insert(0, str(ROOT))
from core.paths import APP_VERSION  # noqa: E402

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "config"), "config"),
    (str(ROOT / "catalog" / "catalog.json"), "catalog"),
    (str(ROOT / "catalog" / "schemas"), "catalog/schemas"),
    (str(ROOT / "catalog" / "icons"), "catalog/icons"),
]
if (ROOT / "catalog" / "screenshots").exists():
    datas.append((str(ROOT / "catalog" / "screenshots"), "catalog/screenshots"))

excludes = ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
            "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization",
            "PySide6.QtPdf", "PySide6.QtBluetooth", "PySide6.QtSql", "PySide6.QtTest"]

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["PySide6.QtSvg", "PySide6.QtNetwork"],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = str(ROOT / "assets" / "icons" / ("jphon_launcher.icns" if sys.platform == "darwin" else "jphon_launcher.ico"))

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JPHON Launcher",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon,
    target_arch=None,          # build on the target machine's own architecture
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="JPHON Launcher")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="JPHON Launcher.app",
        icon=icon,
        bundle_identifier="com.jphon.launcher",
        version=APP_VERSION,
        info_plist={
            "CFBundleName": "JPHON Launcher",
            "CFBundleDisplayName": "JPHON Launcher",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "NSHumanReadableCopyright": "© JPHON Software",
        },
    )
