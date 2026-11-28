# JPHON Launcher

The official JPHON Software distribution platform: discover, download, verify, install, update, launch
and uninstall JPHON desktop applications from one place, on **Windows 10/11 (64-bit)** and **macOS**.

- Official repository: <https://github.com/jijialbor/JPHONLauncher>
- Python 3.10+ · PySide6 · SQLite · GitHub Releases API · JSON catalog

---

## Contents

1. [Run it (Windows)](#1-run-it-windows)
2. [Run it (macOS)](#2-run-it-macos)
3. [What it does](#3-what-it-does)
4. [Application catalog](#4-application-catalog)
5. [How installers are found and verified](#5-how-installers-are-found-and-verified)
6. [Project structure](#6-project-structure)
7. [Build installers](#7-build-installers)
8. [Tests](#8-tests)
9. [Current release status (honest)](#9-current-release-status)
10. [Security model](#10-security-model)

---

## 1. Run it (Windows)

1. Install **Python 3.10 or newer** from <https://www.python.org/downloads/> (tick *Add python.exe to PATH*).
2. Double-click **`run.bat`**.
   The first run creates `.venv` and installs the packages (`install_dependencies.bat` does the same on its own).

`run.bat --console` keeps a console window open with the log output.
`python main.py --selftest` prints the detected platform, catalog source and every app's release status.

## 2. Run it (macOS)

```bash
cd JPHONLauncher
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

(Use the python.org installer or Homebrew `python@3.12`. The system Python on older macOS versions is too old.)

## 3. What it does

| Area | Features |
|---|---|
| **Library** | Home dashboard, All / Desktop / Android pages, search, filters (All, Desktop, Android, Installed, Available, Updates), application details with features, screenshots, release notes, requirements, size and availability |
| **Platform awareness** | Detects Windows 10 vs 11, macOS version, and the *hardware* architecture (x64 / arm64, also under Rosetta or x64 emulation). Shows install buttons only when a real installer for this OS + architecture is published |
| **Downloads** | Queue with configurable concurrency, live progress / speed / ETA, pause, resume, cancel, retry, automatic retries with back-off, resume after interruption or restart (HTTP Range), `.part` temporary files |
| **Verification** | SHA-256 against the catalog checksum or GitHub's published asset digest; Authenticode (Windows) / `codesign`·`pkgutil` (macOS) signature check |
| **Installation** | Windows: EXE (Inno Setup / NSIS / interactive), MSI, portable ZIP (+ Start Menu and desktop shortcuts). macOS: DMG (copy `.app`), PKG (Apple Installer), ZIP (`.app`) |
| **Detection** | Windows: Inno Setup / MSI uninstall keys, display names, known paths. macOS: `/Applications`, `~/Applications`, bundle names and identifiers. Manual *Locate Existing Installation* |
| **Updates** | Automatic checks, update one / update all, release notes, stable or beta channel, notifications; never forced unless you enable automatic updates |
| **Launcher self-update** | From `jijialbor/JPHONLauncher` releases, through a separate updater process |
| **Settings** | Start with Windows, tray, dark/light theme, language, folders, simultaneous downloads, notifications, update behaviour, shortcuts, security options |

Android applications (Harmonia, WaveIQ) are shown separately, with information and their official
download link. They are **never** passed to the desktop installer engine.

## 4. Application catalog

The launcher reads a JSON catalog instead of hard-coded cards, so applications can be changed
without rebuilding the launcher. It initially contains exactly the seven confirmed products:

| Desktop (Windows / macOS) | Android |
|---|---|
| Flow Presenter · Dimension · Trigger · MediaSwift · MultiAngle Studio | Harmonia · WaveIQ |

**Where it comes from** (`config/catalog_config.json`, first valid wins):

1. `https://raw.githubusercontent.com/jijialbor/JPHONSoftwareCatalog/main/catalog.json` *(proposed repo — does not exist yet)*
2. `https://raw.githubusercontent.com/jijialbor/JPHONLauncher/main/catalog/catalog.json` *(available once this project is pushed)*
3. The last valid catalog cached on disk (offline use)
4. The catalog bundled with the launcher (`catalog/catalog.json`)

Every catalog is validated against `catalog/schemas/catalog.schema.json` plus safety rules (unique ids,
Android apps never installable, HTTPS-only links, package types valid for the OS, only allow-listed
install profiles). The `catalog/` folder is laid out exactly like the proposed
`JPHONSoftwareCatalog` repository so it can be copied there as-is — see [catalog/README.md](catalog/README.md).

## 5. How installers are found and verified

For each application the catalog names a GitHub repository and per-OS file-name patterns, e.g.

```json
"windows": { "package_type": "exe", "asset_globs": ["*Flow*Presenter*Setup*.exe"],
             "install": { "profile": "inno" }, "executable": "Flow Presenter.exe",
             "detection": { "inno_app_id": "{6B0F2C4E-7A31-4E8B-9C2D-4F1A5E3B9D70}" } }
```

At runtime the launcher asks the GitHub Releases API for the latest release (or the newest
pre-release on the beta channel), picks the asset that matches the OS, architecture and package type,
and reads its size and SHA-256 digest. GitHub's automatic "Source code" archives are never used.
No version, file name, URL or checksum is invented: if nothing matches, the app shows
*Not Available for This Platform* or *No release published yet*.

To publish an application so the launcher can install it, see **[docs/RELEASING.md](docs/RELEASING.md)**.

## 6. Project structure

```
JPHONLauncher/
  main.py                    entry point (single instance, --minimized, --selftest)
  requirements.txt           runtime packages        requirements-dev.txt  + pytest, PyInstaller
  run.bat                    run on Windows          install_dependencies.bat
  build_windows.bat          tests → PyInstaller → Inno Setup → SHA-256
  build_macos.sh             tests → PyInstaller .app → DMG (optional signing/notarization) → SHA-256
  JPHONLauncher.spec         PyInstaller spec (both OSes)
  installer/JPHONLauncher.iss  Windows setup script (per-user install, no admin needed)
  core/
    app_controller.py        glue between UI and managers (Qt signals, thread pool)
    catalog_manager.py       fetch / validate / cache the catalog
    github_manager.py        release discovery + installer asset selection
    download_manager.py      queue, resume, retries, pause/cancel, verification
    installer_manager.py     OS-aware install / repair / uninstall / registration
    installers/windows_installer.py  EXE / MSI / ZIP, UAC-aware ShellExecuteEx, shortcuts
    installers/macos_installer.py    DMG / PKG / ZIP, quarantine, move to Trash
    update_manager.py        app updates + launcher self-update
    detection_manager.py     registry / bundle detection, manual locate
    integrity_manager.py     SHA-256, Authenticode, codesign / pkgutil / spctl
    launcher_manager.py      open installed apps
    platform_manager.py      OS / version / architecture / disk space
    safe_zip.py              path-traversal and zip-bomb safe extraction
    settings_manager.py      user settings, start with Windows
    versioning.py            tag parsing and comparison
  database/                  SQLite (installed apps, downloads, activity)
  services/                  GitHub API client (ETag cache, rate limits), network, logging, notifications
  ui/                        main window, pages, components (cards, icons, theme)
  config/                    settings.json (defaults), catalog_config.json (catalog URLs, allowed hosts)
  catalog/                   catalog.json, schemas/, icons/, screenshots/ (bundled copy of the catalog repo)
  assets/                    launcher icon (.ico/.icns/.png) and logo
  tests/                     pytest suite
  tools/make_assets.py       regenerates icons from the JPHON artwork
  docs/RELEASING.md          how to publish apps and launcher releases
```

User data is kept outside the program folder: `%LOCALAPPDATA%\JPHON\Launcher` on Windows and
`~/Library/Application Support/JPHON Launcher` on macOS (settings, `launcher.db`, cache, logs, downloads).

## 7. Build installers

**Windows** — on Windows, with [Inno Setup 6](https://jrsoftware.org/isinfo.php) installed:

```bat
build_windows.bat
```

Produces `dist\JPHON Launcher\JPHON Launcher.exe` and `dist\installer\JPHON-Launcher-Setup-<version>.exe` (+ `.sha256`).

**macOS** — must be built on a Mac (a Windows build cannot produce a macOS app). Build on Apple
Silicon for an arm64 app and on an Intel Mac (or an x86_64 Python) for an x64 app:

```bash
chmod +x build_macos.sh && ./build_macos.sh
```

Produces `dist/JPHON Launcher.app` and `dist/installer/JPHON-Launcher-<version>-macOS-<arch>.dmg`.
Set `JPHON_CODESIGN_IDENTITY` (and optionally `JPHON_NOTARY_PROFILE`) to sign and notarize; without
an Apple Developer ID, macOS Gatekeeper will ask users to confirm the first time they open it.

## 8. Tests

```bat
.venv\Scripts\python -m pytest -q tests
```

Covers the catalog (exactly seven apps, schema and safety rules), asset selection per OS/architecture,
version comparison, URL validation, safe ZIP extraction, installer pre-flight checks (Android blocked,
wrong OS blocked, tampered file blocked, consent required), the database, and the download manager
against a local HTTP server (SHA-256 pass/fail, missing checksum, dropped connection + resume,
pause/resume, size mismatch).

## 9. Current release status

Checked against GitHub on 2026-11-28:

| Application | Repository in catalog | Status |
|---|---|---|
| Flow Presenter | `jijialbor/Flow-Presenter` (exists) | no release published yet |
| Dimension | `jijialbor/Dimension` (proposed, not created) | no release |
| Trigger | `jijialbor/Trigger` (proposed, not created) | no release |
| MediaSwift | `jijialbor/MediaSwift` (proposed, not created) | no release |
| MultiAngle Studio | `jijialbor/MultiAngleStudio` (proposed, not created) | no release |
| Harmonia | `jijialbor/Harmonia` (exists) | v1.0.18, `Harmonia.apk` |
| WaveIQ | none configured | coming soon |
| JPHON Launcher | `jijialbor/JPHONLauncher` (exists, empty) | no release yet |

So today the launcher correctly shows **no Install buttons** for desktop apps; it detects apps that
are already installed (for example Flow Presenter 1.2.1 and Trigger 1.2.0 installed by their own
setup programs) and offers Open / Uninstall for them. As soon as a release with a matching installer
is published, the Install / Update buttons appear without rebuilding the launcher.

## 10. Security model

- HTTPS only, and only from allow-listed GitHub hosts (`config/catalog_config.json`); redirects are re-checked.
- SHA-256 must match before a file can be installed; a mismatching file is deleted. Files without any
  published checksum are blocked unless the user explicitly allows unverified packages in Settings.
- Invalid code signatures always block installation; `require_signature` in the catalog can require one.
- Installer switches come from a fixed table of profiles (`inno`, `nsis`, `msi`, `zip_portable`, `dmg_app`,
  `pkg`, `zip_app`, `interactive`); the catalog cannot supply commands or arguments.
- Every install, update, repair and uninstall asks the user first. The launcher never runs elevated;
  Windows shows UAC only when an installer itself needs administrator rights.
- macOS: downloaded files get the standard quarantine attribute so Gatekeeper checks them; the launcher
  never removes quarantine or bypasses Gatekeeper.
- ZIP extraction rejects absolute paths, `..`, escaping symlinks and zip bombs.
- No GitHub token is embedded or required. (Developers may set `JPHON_GITHUB_TOKEN` on their own machine
  for a higher API rate limit; it is never stored.)
