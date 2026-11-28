# JPHON Software Catalog

The central list of JPHON applications read by **JPHON Launcher**. This folder has the same layout as the
proposed `jijialbor/JPHONSoftwareCatalog` repository and can be copied there unchanged:

```
catalog.json                 the catalog (exactly the seven confirmed products)
schemas/catalog.schema.json  JSON Schema (draft 2020-12) every catalog must pass
icons/<app>.png              256×256 application icons
screenshots/                 optional screenshots (PNG/JPEG), referenced as "screenshots/<file>"
```

## Entry fields

| Field | Meaning |
|---|---|
| `id` | Stable identifier (`flow_presenter`). Never change it after release: installs are registered under it. |
| `platform` | `desktop` or `android` |
| `status` | `available`, `coming_soon`, `beta`, `discontinued` |
| `github` | `{owner, repo}` whose Releases are read. `null` = no repository yet |
| `platforms.windows` / `platforms.macos` | Desktop only. `enabled`, `architectures`, `package_type`, `asset_globs` (or exact `asset_name`), optional `sha256`, `install.profile`, `executable`, `detection` |
| `install.profile` | `inno`, `nsis`, `interactive`, `msi`, `zip_portable` (Windows); `dmg_app`, `pkg`, `zip_app` (macOS). The launcher maps these to fixed, safe command lines |
| `detection` | Windows: `inno_app_id`, `msi_product_code`, `display_names`, `known_paths`. macOS: `bundle_names`, `bundle_ids` |
| `android` | Android only: `package_name`, `asset_globs`, `download_page`, `store_url` |
| `system_requirements` | Free text per OS |

Versions, file names, sizes and download URLs are **not** written here: they are read from the real
GitHub release. Only add `asset_name`, `download_url` or `sha256` when you want to pin a specific file.

## Rules enforced by the launcher

- Android entries must have `installation_supported: false` and no `platforms` block.
- Windows entries may only use `exe`/`msi`/`zip`; macOS entries only `dmg`/`pkg`/`zip`.
- Links must be HTTPS; download URLs must be on GitHub's release hosts.
- Ids must be unique. An invalid catalog is rejected and the previous valid one stays in use.
