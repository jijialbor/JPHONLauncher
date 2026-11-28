# JPHON Launcher: website

The website for **JPHON Launcher**, served with GitHub Pages at
<https://jijialbor.github.io/JPHONLauncher/>.

This repository contains only the website and the files the launcher downloads at runtime.
The launcher's source code is kept separately.

## Layout

```
index.html, styles.css, app.js   the website (static, no build step)
assets/                          launcher logo and icons
catalog/                         the JPHON software catalog
  catalog.json                   read by the website AND by installed copies of JPHON Launcher
  icons/                         app icons (also downloaded by the launcher)
  schemas/catalog.schema.json    schema every catalog must pass
Softwares/                       small downloadable files for the JPHON apps
```

> **Do not move or rename `catalog/`.** Installed launchers fetch
> `https://raw.githubusercontent.com/jijialbor/JPHONLauncher/main/catalog/catalog.json` and its icons.

## Downloads

Installers (`.exe`, `.dmg`, `.pkg`, `.apk`) are **not** committed. They are attached to
[GitHub Releases](https://github.com/jijialbor/JPHONLauncher/releases):

- Launcher: `JPHON-Launcher-Setup-<version>.exe` (Windows), `JPHON-Launcher-<version>.dmg` (macOS)

The site's download buttons pick these files from the latest release automatically.
Until a release exists, the buttons open the releases page.

## Publishing

Settings → Pages → *Deploy from a branch* → `main` / `/ (root)`.

To preview locally: `python -m http.server` in this folder, then open <http://localhost:8000>.
