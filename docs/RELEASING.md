# Publishing releases so JPHON Launcher can install them

The launcher installs only what is really published in GitHub Releases. This page explains how to
publish an application (or the launcher itself) so the Install / Update buttons appear.

## 1. Publish a desktop application

Example: Flow Presenter (`jijialbor/Flow-Presenter`).

1. Build the installer as usual (e.g. `BUILD_INSTALLER.bat` in the Flow Presenter project).
2. On GitHub: **Releases → Draft a new release**.
   - Tag: `v1.2.1` (the launcher reads the version from the tag: `v1.2.1`, `1.2.1` and `2.0.0-beta.1` all work).
   - Title and description: the description is shown as **release notes** in the launcher (Markdown).
   - Attach the installer file(s). Names must match the catalog's `asset_globs`, for example:
     | App | Windows asset matches | macOS asset matches |
     |---|---|---|
     | Flow Presenter | `*Flow*Presenter*Setup*.exe` | `*Flow*Presenter*.dmg` / `.pkg` |
     | Dimension | `*3D*Stage*Simulator*Setup*.exe`, `*Dimension*Setup*.exe` | `*Dimension*.dmg` |
     | Trigger | `*Trigger*Controller*Setup*.exe` | `*Trigger*.dmg` |
     | MediaSwift | `MediaSwift*Setup*.exe` | `MediaSwift*.dmg` |
     | MultiAngle Studio | `MultiAngle*Studio*Setup*.exe` | `MultiAngle*Studio*.dmg` |
     The existing Inno Setup output names (e.g. `JPHON 3D Stage Simulator Setup 1.3.1.exe`,
     `MultiAngleStudio_Setup_1.2.1.exe`, `MediaSwift_Setup.exe`) already match.
   - Put the architecture in macOS file names when you publish more than one: `-arm64`, `-x64` or `-universal`.
3. Publish (do **not** tick *pre-release* for the stable channel; pre-releases are offered only on the beta channel).

GitHub records a SHA-256 digest for every uploaded asset; the launcher verifies downloads against it.
You can also pin a checksum in the catalog (`"sha256": "<64 hex chars>"`), which takes priority.

Within ~30 minutes (the release cache), or immediately after **Check for Updates**, launchers show the release.

## 2. Create the repositories that do not exist yet

The catalog already points to these proposed names; create them (public) and publish releases there,
or change the `github` entry in `catalog/catalog.json` to the real name:

- `jijialbor/Dimension`, `jijialbor/Trigger`, `jijialbor/MediaSwift`, `jijialbor/MultiAngleStudio`
- WaveIQ has no repository configured (`"github": null`); add one when it is ready and set `"status": "available"`
  and `android.download_page`.

When a repository is confirmed, set `"repository_confirmed": true` (documentation only; the launcher always
checks GitHub).

## 3. Publish the catalog

Option A — **JPHONSoftwareCatalog** repository (recommended, independent from launcher releases):
copy the `catalog/` folder's contents to the root of `jijialbor/JPHONSoftwareCatalog`.

Option B — keep it in this repository: push this project; the launcher reads
`catalog/catalog.json` from the `main` branch of `jijialbor/JPHONLauncher`.

Validate before pushing:

```bat
.venv\Scripts\python -c "import json,sys; from core.catalog_manager import validate_catalog; validate_catalog(json.load(open('catalog/catalog.json'))); print('catalog OK')"
```

An invalid remote catalog is rejected by every launcher (they keep the last valid one), so a mistake
cannot break installed launchers — but fix it quickly.

## 4. Publish a JPHON Launcher release

1. Raise `APP_VERSION` in `core/paths.py`.
2. Windows: `build_windows.bat` → `dist\installer\JPHON-Launcher-Setup-<version>.exe`.
3. macOS (on a Mac): `./build_macos.sh` → `dist/installer/JPHON-Launcher-<version>-macOS-<arch>.dmg`.
4. Create a release in `jijialbor/JPHONLauncher` with tag `v<version>` and attach both files.
5. Installed launchers find it (About → Check for Launcher Updates, or at start-up), download and verify it,
   then a separate updater process replaces the launcher after it closes and restarts it.
6. Point the website's **Download for Windows / Download for macOS** buttons at these release assets
   (e.g. `https://github.com/jijialbor/JPHONLauncher/releases/latest`).
