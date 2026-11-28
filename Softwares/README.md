# Softwares

Drop app installers here to publish them. They are **not** committed (GitHub rejects files over
100 MB; `.gitignore` skips `.exe`, `.dmg`, `.pkg`, `.msi`, `.apk`). Instead each one is uploaded to
[GitHub Releases](https://github.com/jijialbor/JPHONLauncher/releases) as a **pre-release**
(so it never becomes the launcher's own "latest" release), with a tag such as `trigger-v1.2.0`.

The release link, file size and SHA-256 are then written into `catalog/catalog.json`
(`asset_name`, `download_url`, `size`, `sha256` under the app's `windows` platform). That makes:

- the website show a **Download for Windows** button that starts the download immediately, and
- JPHON Launcher offer the app as installable and verify the file before running it.

Currently published:

| App | Release tag | File |
|---|---|---|
| Subfields 3D 1.4.0 | `subfields3d-v1.4.0` | `Subfields-3D-Setup-1.4.0.exe` |
| Trigger Controller 1.2.0 | `trigger-v1.2.0` | `JPHON-Trigger-Controller-Setup-1.2.0.exe` |
| MultiAngle Studio 1.2.1 | `multianglestudio-v1.2.1` | `MultiAngleStudio_Setup_1.2.1.exe` |
