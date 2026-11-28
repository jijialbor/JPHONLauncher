# Softwares

Drop app installers here to publish them. They are **not** committed (GitHub rejects files over
100 MB; `.gitignore` skips `.exe`, `.dmg`, `.pkg`, `.msi`, `.apk`). Instead each one is uploaded to
[GitHub Releases](https://github.com/jijialbor/JPHONLauncher/releases) as a **pre-release**
(so it never becomes the launcher's own "latest" release), with a tag such as `trigger-v1.2.0`.

The release link, file size and SHA-256 are then written into `catalog/catalog.json`
(`asset_name`, `download_url`, `size`, `sha256` under the app's `windows` platform). That makes:

- the website list the app (with its version) under **Get in Launcher**; the site itself never links to installers, and
- JPHON Launcher offer the app as installable and verify the file before running it.

Currently published:

| App | Release tag | File(s) |
|---|---|---|
| Flow Presenter 1.2.1 | `flowpresenter-v1.2.1` | `JPHON-Flow-Presenter-Setup-1.2.1.exe`, `JPHON-Flow-Presenter-1.2.1-arm64.dmg` (Apple silicon) |
| Subfields 3D 1.4.0 | `subfields3d-v1.4.0` | `Subfields-3D-Setup-1.4.0.exe` |
| Trigger Controller 1.2.0 | `trigger-v1.2.0` | `JPHON-Trigger-Controller-Setup-1.2.0.exe` |
| MediaSwift 1.0.0 | `mediaswift-v1.0.0` | `MediaSwift_Setup_1.0.0.exe` |
| MultiAngle Studio 1.2.1 | `multianglestudio-v1.2.1` | `MultiAngleStudio_Setup_1.2.1.exe` |
| WaveIQ 1.4.0 (Android) | `waveiq-v1.4.0` | `WaveIQ-1.4.0.apk` |
| Stage Receiver 1.0.0 (Android TV) | `stagereceiver-v1.0.0` | `JPHON-Stage-Receiver-1.0.0.apk` |

Harmonia is not re-uploaded: its APK is already published on
[jijialbor/Harmonia](https://github.com/jijialbor/Harmonia/releases) and the catalog links to
`releases/latest/download/Harmonia.apk`, which always serves the newest version.
