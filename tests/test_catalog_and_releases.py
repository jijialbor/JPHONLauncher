import copy

import pytest

from core import versioning
from core.catalog_manager import CatalogError, CatalogManager, validate_catalog
from core.github_manager import (NO_ASSET, OK, GitHubManager, ReleaseInfo, detect_arch, select_android_asset,
                                 select_asset)
from core.platform_manager import PlatformInfo
from services.network_service import UnsafeUrlError, validate_url

WIN = PlatformInfo("windows", "Windows 11", "10.0.26200", "x64", True, True, "", ("x64",))
WIN_ARM = PlatformInfo("windows", "Windows 11", "10.0.26200", "arm64", True, True, "", ("arm64", "x64"))
MAC_ARM = PlatformInfo("macos", "macOS 15.1", "15.1", "arm64", True, True, "", ("arm64", "universal", "x64"))
MAC_INTEL = PlatformInfo("macos", "macOS 14.0", "14.0", "x64", True, True, "", ("x64", "universal"))


def asset(name, size=1000, digest="sha256:" + "a" * 64):
    return {"name": name, "size": size, "digest": digest,
            "browser_download_url": f"https://github.com/jijialbor/X/releases/download/v1/{name}"}


@pytest.fixture(scope="module")
def catalog():
    return CatalogManager().load_bundled()


# ---------------------------------------------------------------- catalog ----
def test_bundled_catalog_has_exactly_the_seven_confirmed_apps(catalog):
    assert [a.id for a in catalog.apps] == ["flow_presenter", "dimension", "trigger", "mediaswift",
                                           "multiangle_studio", "harmonia", "waveiq"]
    assert [a.name for a in catalog.desktop_apps] == ["Flow Presenter", "Dimension", "Trigger", "MediaSwift",
                                                      "MultiAngle Studio"]
    assert [a.name for a in catalog.android_apps] == ["Harmonia", "WaveIQ"]


def test_android_apps_have_no_desktop_installers(catalog):
    for a in catalog.android_apps:
        assert a.platform_config("windows") is None and a.platform_config("macos") is None
        assert a.raw["installation_supported"] is False


def test_catalog_contains_no_invented_release_data(catalog):
    for a in catalog.desktop_apps:
        for os_key in ("windows", "macos"):
            cfg = a.platform_config(os_key)
            assert cfg.get("asset_name") is None and cfg.get("sha256") is None and not cfg.get("download_url")


def test_android_app_with_desktop_platforms_is_rejected(catalog):
    data = copy.deepcopy(catalog.data)
    data["applications"][5]["platforms"] = {"windows": {"enabled": True}}
    with pytest.raises(CatalogError):
        validate_catalog(data)


def test_non_https_and_foreign_download_urls_are_rejected(catalog):
    data = copy.deepcopy(catalog.data)
    data["applications"][0]["platforms"]["windows"]["download_url"] = "http://github.com/x.exe"
    with pytest.raises(CatalogError):
        validate_catalog(data)
    data["applications"][0]["platforms"]["windows"]["download_url"] = "https://evil.example.com/x.exe"
    with pytest.raises((CatalogError, UnsafeUrlError)):
        validate_catalog(data)


def test_wrong_package_type_for_os_is_rejected(catalog):
    data = copy.deepcopy(catalog.data)
    data["applications"][0]["platforms"]["windows"]["package_type"] = "dmg"
    with pytest.raises(CatalogError):
        validate_catalog(data)


def test_duplicate_ids_rejected(catalog):
    data = copy.deepcopy(catalog.data)
    data["applications"][1]["id"] = "flow_presenter"
    with pytest.raises(CatalogError):
        validate_catalog(data)


def test_unknown_install_profile_rejected(catalog):
    data = copy.deepcopy(catalog.data)
    data["applications"][0]["platforms"]["windows"]["install"] = {"profile": "custom", "command": "cmd /c del"}
    with pytest.raises(CatalogError):
        validate_catalog(data)


# ---------------------------------------------------------------- URLs ----
def test_url_validation():
    assert validate_url("https://github.com/jijialbor/Harmonia/releases/download/v1/Harmonia.apk")
    for bad in ("http://github.com/a", "https://example.com/a", "file:///C:/x.exe", "https://user:pw@github.com/a",
                "ftp://github.com/a"):
        with pytest.raises(UnsafeUrlError):
            validate_url(bad)


# --------------------------------------------------------------- assets ----
def test_selects_windows_installer_and_ignores_other_os(catalog):
    cfg = catalog.get("flow_presenter").platform_config("windows")
    assets = [asset("FlowPresenter-Setup-1.3.0.exe"), asset("FlowPresenter-1.3.0.dmg"), asset("notes.txt")]
    a = select_asset(assets, "windows", cfg, WIN.compatible_archs)
    assert a.name == "FlowPresenter-Setup-1.3.0.exe" and a.package_type == "exe" and a.sha256 == "a" * 64
    assert select_asset([asset("FlowPresenter-1.3.0.dmg")], "windows", cfg, WIN.compatible_archs) is None


def test_source_archives_and_32bit_are_never_selected(catalog):
    cfg = catalog.get("flow_presenter").platform_config("windows")
    assets = [asset("Source code.zip"), asset("FlowPresenter-Setup-x86.exe"), asset("v1.0.tar.gz")]
    assert select_asset(assets, "windows", cfg, WIN.compatible_archs) is None


def test_macos_architecture_preference(catalog):
    cfg = catalog.get("flow_presenter").platform_config("macos")
    assets = [asset("Flow-Presenter-1.3.0-x64.dmg"), asset("Flow-Presenter-1.3.0-arm64.dmg")]
    assert select_asset(assets, "macos", cfg, MAC_ARM.compatible_archs).name.endswith("arm64.dmg")
    assert select_asset(assets, "macos", cfg, MAC_INTEL.compatible_archs).name.endswith("x64.dmg")
    # Intel Mac never gets an arm64-only build
    assert select_asset([asset("Flow-Presenter-arm64.dmg")], "macos", cfg, MAC_INTEL.compatible_archs) is None


def test_windows_arm_can_use_x64_build(catalog):
    cfg = catalog.get("flow_presenter").platform_config("windows")
    a = select_asset([asset("FlowPresenter-Setup.exe")], "windows", cfg, WIN_ARM.compatible_archs)
    assert a is not None and a.arch == "x64"


def test_catalog_checksum_overrides_digest(catalog):
    cfg = dict(catalog.get("flow_presenter").platform_config("windows"), sha256="B" * 64)
    a = select_asset([asset("FlowPresenter-Setup.exe")], "windows", cfg, WIN.compatible_archs)
    assert a.sha256 == "b" * 64


def test_detect_arch_tokens():
    assert detect_arch("App-arm64.dmg") == "arm64"
    assert detect_arch("App-universal.dmg") == "universal"
    assert detect_arch("App_x86_64.zip") == "x64"
    assert detect_arch("App-Setup.exe") is None


def test_state_for_release_no_platform_installer(catalog):
    gh = GitHubManager(api=None)
    rel = ReleaseInfo("v2.0.0", "2.0.0", "2.0.0", "2026-01-01T00:00:00Z", "", "", False,
                      [asset("FlowPresenter-2.0.0.dmg")])
    app = catalog.get("flow_presenter")
    st = gh.state_for_release(app.raw["platforms"], rel, WIN)
    assert st.status == NO_ASSET and st.asset is None and "macos" in st.os_assets and "windows" not in st.os_assets
    st_mac = gh.state_for_release(app.raw["platforms"], rel, MAC_ARM)
    assert st_mac.status == OK and st_mac.asset.package_type == "dmg"


def test_android_release_never_yields_installer(catalog):
    gh = GitHubManager(api=None)
    app = catalog.get("harmonia")
    rel = ReleaseInfo("v1.0.18", "1.0.18", "", "", "", "", False, [asset("Harmonia.apk")])
    st = gh.state_for_release({}, rel, WIN, android=True, android_cfg=app.android)
    assert st.asset is None and st.os_assets["android"].name == "Harmonia.apk"
    assert select_android_asset([asset("Harmonia.exe")], app.android) is None


# ------------------------------------------------------------- versions ----
@pytest.mark.parametrize("a,b,expected", [
    ("v1.1.0", "1.0.0", 1), ("1.0.18", "v1.0.16", 1), ("1.2.1", "1.2.1", 0), ("1.0.0", "1.0.1", -1),
    ("2.0.0-beta.1", "1.9.9", 1), ("2.0.0", "2.0.0-beta.1", 1), ("Flow Presenter 1.2.1", "1.2.0", 1),
])
def test_version_compare(a, b, expected):
    assert versioning.compare(a, b) == expected


def test_unknown_installed_version_is_not_an_update():
    assert versioning.is_newer("2.0.0", "") is False
