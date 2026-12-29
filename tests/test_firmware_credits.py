"""Project site and author credits from slidia_manifest.xml."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from src import catalog, manifest
from src.catalog import FirmwarePackage
from src.ui.select_page import SelectPackagePage


def test_manifest_reads_project_site_author_and_author_url():
    entries = manifest.parse_manifest_xml(
        '<slidia><package name="Rondo" repo="jarvissax/rondo" device="Y1" '
        'url="https://github.com/jarvissax/rondo" type="img" handler="Custom Firmware" '
        'project_site="https://jarvissax.github.io/rondo/" author="jarvissax" '
        'author_url="https://github.com/jarvissax" /></slidia>'
    )
    assert len(entries) == 1
    pkg = entries[0]
    assert pkg.project_site == "https://jarvissax.github.io/rondo/"
    assert pkg.author == "jarvissax"
    assert pkg.author_url == "https://github.com/jarvissax"


def test_missing_project_site_opens_the_post_install_guide():
    entries = manifest.parse_manifest_xml(
        '<slidia><package name="Rondo" repo="jarvissax/rondo" device="Y1" '
        'url="https://github.com/jarvissax/rondo" type="img" '
        'handler="Custom Firmware" '
        'post_install="https://github.com/jarvissax/rondo/blob/main/docs/install.md" /></slidia>'
    )
    pkg = entries[0]
    assert pkg.project_site == ""
    assert manifest.software_site_url(pkg) == (
        "https://github.com/jarvissax/rondo/blob/main/docs/install.md"
    )


def test_missing_project_and_guide_opens_the_release_repository():
    entries = manifest.parse_manifest_xml(
        '<slidia><package name="Rondo" repo="jarvissax/rondo" device="Y1" '
        'type="img" handler="Custom Firmware" /></slidia>'
    )
    assert manifest.software_site_url(entries[0]) == "https://github.com/jarvissax/rondo"


def test_missing_author_url_uses_the_repository_owner():
    entries = manifest.parse_manifest_xml(
        '<slidia><package name="Rondo" repo="jarvissax/rondo" device="Y1" '
        'type="img" handler="Custom Firmware" author="jarvissax" /></slidia>'
    )
    assert manifest.author_profile_url(entries[0]) == "https://github.com/jarvissax"


def test_credit_links_go_through_the_site_forwarder():
    from src.browser import interstitial_url

    target = "https://github.com/jarvissax"
    forwarded = interstitial_url(target)
    assert forwarded.startswith("https://innioasis.app/leaving.html?")
    assert "jarvissax" in forwarded


def test_cache_keeps_credits(tmp_path, monkeypatch):
    entries = manifest.parse_manifest_xml(
        '<slidia><package name="Rondo" repo="acme/rondo" device="Y1" '
        'type="img" handler="Custom Firmware" '
        'project_site="https://example.test/rondo" author="Ada" '
        'author_url="https://example.test/ada" /></slidia>'
    )
    monkeypatch.setattr(manifest, "_cache_root", lambda: tmp_path)
    manifest.cache_manifest(entries)
    restored = manifest.load_cached_manifest()
    assert restored[0].project_site == "https://example.test/rondo"
    assert restored[0].author == "Ada"
    assert restored[0].author_url == "https://example.test/ada"


def test_bundled_snapshot_credits_every_live_package():
    from src import online_data

    entries = manifest.parse_manifest_xml(online_data.bundled_text("slidia_manifest.xml"))
    assert entries
    missing = [
        f"{pkg.name} {pkg.model}"
        for pkg in entries
        if not pkg.project_site or not pkg.author or not pkg.author_url
    ]
    assert missing == []


def test_live_rows_without_credits_take_the_bundled_ones():
    bare = FirmwarePackage(
        "rondo-y1", "Rondo", "Y1", "jarvissax/rondo", "rom.zip"
    )
    filled = manifest.with_bundled_credits([bare])
    assert filled[0].author == "jarvissax"
    assert filled[0].project_site.startswith("https://")
    assert filled[0].author_url.startswith("https://")


def test_details_header_links_the_project_and_the_author():
    app = QApplication.instance() or QApplication([])
    page = SelectPackagePage()
    pkg = FirmwarePackage(
        "rondo-y1",
        "Rondo",
        "Y1",
        "jarvissax/rondo",
        "rom.zip",
        project_site="https://jarvissax.github.io/rondo/",
        author="jarvissax",
        author_url="https://github.com/jarvissax",
    )
    page._set_details_header({"tag_name": "v1.0"}, pkg)
    assert page._details_name.text()
    assert page._details_name._url == "https://jarvissax.github.io/rondo/"
    assert page._details_author.text() == "jarvissax"
    assert page._details_author._url == "https://github.com/jarvissax"
    assert not page._details_author_globe.isHidden()
    assert page._details_by.text()
    page.close()
    app.processEvents()


def test_header_uses_the_guide_and_the_derived_author_link():
    app = QApplication.instance() or QApplication([])
    page = SelectPackagePage()
    pkg = FirmwarePackage(
        "rondo-y1",
        "Rondo",
        "Y1",
        "jarvissax/rondo",
        "rom.zip",
        post_install="https://innioasis.app/rondo_guide.html",
        author="jarvissax",
    )
    page._set_details_header({"tag_name": "v1.0"}, pkg)
    assert page._details_name._url == "https://innioasis.app/rondo_guide.html"
    assert page._details_author._url == "https://github.com/jarvissax"
    assert page._details_author_globe._url == "https://github.com/jarvissax"
    page.close()
    app.processEvents()


def test_load_snapshot_manifest_prefers_bundled_over_cached(monkeypatch):
    from src import online_data

    bundled_xml = (
        '<slidia><package name="BundledFW" repo="acme/bundled" device="Y1" '
        'type="img" handler="Custom Firmware" /></slidia>'
    )
    cached_xml = (
        '<slidia><package name="CachedFW" repo="acme/cached" device="Y1" '
        'type="img" handler="Custom Firmware" /></slidia>'
    )
    monkeypatch.setattr(online_data, "bundled_text", lambda name: bundled_xml)
    monkeypatch.setattr(online_data, "cached_text", lambda name: cached_xml)
    entries = manifest.load_snapshot_manifest()
    assert [e.name for e in entries] == ["BundledFW"]

    monkeypatch.setattr(online_data, "bundled_text", lambda name: "")
    entries = manifest.load_snapshot_manifest()
    assert [e.name for e in entries] == ["CachedFW"]


def test_author_profile_url_and_display_name_derive_from_rel():
    bare = FirmwarePackage("custom-y1", "CustomFW", "Y1", "", "rom.zip")

    rel_author_dict = {
        "author": {"login": "octocat", "html_url": "https://github.com/octocat"},
    }
    assert manifest.author_profile_url(bare, rel_author_dict) == "https://github.com/octocat"
    assert manifest.author_display_name(bare, rel_author_dict) == "octocat"

    rel_html = {
        "html_url": "https://github.com/html-owner/custom-repo/releases/tag/v1.0",
    }
    assert manifest.author_profile_url(bare, rel_html) == "https://github.com/html-owner"
    assert manifest.author_display_name(bare, rel_html) == "html-owner"

    rel_assets = {
        "assets": [
            {
                "name": "rom.zip",
                "browser_download_url": "https://github.com/asset-owner/custom-repo/releases/download/v1.0/rom.zip",
            }
        ],
    }
    assert manifest.author_profile_url(bare, rel_assets) == "https://github.com/asset-owner"
    assert manifest.author_display_name(bare, rel_assets) == "asset-owner"


def test_with_bundled_credits_keeps_dual_entries_separate(monkeypatch):
    from src import online_data

    dual_xml = (
        "<slidia>"
        '<package name="Rockbox (240p - recommended)" repo="nugget-audio/nugget-y1" device="Y1" '
        'type="img" handler="Custom Firmware" project_site="https://site-rb.test/" '
        'author="RB Author" author_url="https://github.com/rb-author" />'
        '<package name="Nugget" repo="nugget-audio/nugget-y1" device="Y1" '
        'type="img" handler="Custom Firmware" project_site="https://site-nugget.test/" '
        'author="Nugget Author" author_url="https://github.com/nugget-author" />'
        "</slidia>"
    )
    monkeypatch.setattr(online_data, "bundled_text", lambda name: dual_xml)

    rb = FirmwarePackage("rb-y1", "Rockbox (240p - recommended)", "Y1", "nugget-audio/nugget-y1", "rom.zip")
    nugget = FirmwarePackage("nugget-y1", "Nugget", "Y1", "nugget-audio/nugget-y1", "rom.zip")
    renamed = FirmwarePackage("other-y1", "Nugget Alt", "Y1", "nugget-audio/nugget-y1", "rom.zip")

    filled = manifest.with_bundled_credits([rb, nugget, renamed])
    assert filled[0].author == "RB Author"
    assert filled[0].project_site == "https://site-rb.test/"
    assert filled[1].author == "Nugget Author"
    assert filled[1].project_site == "https://site-nugget.test/"
    # Fallback by (repo, model) still fills renamed entries.
    assert filled[2].author == "RB Author"


def _cleanup_page(page, app):
    for worker in list(getattr(page, "_active_workers", ())):
        try:
            worker.requestInterruption()
            worker.wait(500)
        except Exception:
            pass
    page.close()
    page.deleteLater()
    app.processEvents()


def test_retranslate_preserves_rel_derived_author_credits(monkeypatch):
    from src.i18n import translator

    monkeypatch.setattr(SelectPackagePage, "_refresh_releases", lambda self, *a, **kw: None)
    app = QApplication.instance() or QApplication([])
    page = SelectPackagePage()
    previous = translator().lang
    try:
        pkg = FirmwarePackage("custom-y2", "CustomFW", "Y2", "", "rom_y2.zip")
        rel = {
            "tag_name": "v1.2.3",
            "html_url": "https://github.com/rel-owner/custom-fw/releases/tag/v1.2.3",
        }
        page._current_selected_rel = rel
        page._details_package = pkg
        page._set_details_header(rel, pkg)
        assert page._details_author.text() == "rel-owner"
        assert page._details_author._url == "https://github.com/rel-owner"

        translator().set_language("de")
        page.retranslate()
        assert page._details_author.text() == "rel-owner"
        assert page._details_author._url == "https://github.com/rel-owner"

        # Also verify the elif branch when _current_selected_rel is None while header is visible
        # and when _current_selected_rel is preserved with empty rel fallback.
        page._current_selected_rel = None
        page._details_header.setVisible(True)
        page._apply_details_credits(pkg, rel=rel)
        assert page._details_author.text() == "rel-owner"
    finally:
        translator().set_language(previous or "en")
        _cleanup_page(page, app)


def test_details_meta_wraps_with_flow_layout_and_stays_compact(monkeypatch):
    from src.ui.widgets import FlowLayout

    monkeypatch.setattr(SelectPackagePage, "_refresh_releases", lambda self, *a, **kw: None)
    app = QApplication.instance() or QApplication([])
    page = SelectPackagePage()
    try:
        assert isinstance(page._details_meta.layout(), FlowLayout)
        pkg = FirmwarePackage(
            "rondo-y1",
            "Rondo",
            "Y1",
            "jarvissax/rondo",
            "rom.zip",
            project_site="https://jarvissax.github.io/rondo/",
            author="LongAuthorHandleForWrappingCheck",
            author_url="https://github.com/jarvissax",
        )
        page._set_details_header({"tag_name": "v2026.12.26-release"}, pkg)
        app.processEvents()
        normal_header_h = page._details_header.sizeHint().height()
        assert normal_header_h <= 52

        meta_layout = page._details_meta.layout()
        single_line_h = meta_layout.heightForWidth(500)
        wrapped_h = meta_layout.heightForWidth(140)
        assert wrapped_h > single_line_h
    finally:
        _cleanup_page(page, app)


def test_manifest_reads_chat_www_and_issues_urls():
    entries = manifest.parse_manifest_xml(
        '<slidia><package name="Demo" repo="acme/demo" device="Y2" '
        'type="img" handler="Custom Firmware" '
        'www_url="https://demo.example.org/" '
        'chat_url="https://discord.gg/example" '
        'issues_url="https://issues.example.org/demo" /></slidia>'
    )
    assert len(entries) == 1
    pkg = entries[0]
    assert pkg.www_url == "https://demo.example.org/"
    assert pkg.chat_url == "https://discord.gg/example"
    assert pkg.issues_url == "https://issues.example.org/demo"


def test_cache_keeps_chat_www_issues_and_merges_bundled_credits(tmp_path, monkeypatch):
    entries = manifest.parse_manifest_xml(
        '<slidia><package name="Rondo" repo="jarvissax/rondo" device="Y1" '
        'type="img" handler="Custom Firmware" '
        'chat_url="https://fluxer.gg/rondo" '
        'issues_url="https://issues.example.org/rondo" /></slidia>'
    )
    monkeypatch.setattr(manifest, "_cache_root", lambda: tmp_path)
    manifest.cache_manifest(entries)
    restored = manifest.load_cached_manifest()
    assert restored[0].chat_url == "https://fluxer.gg/rondo"
    assert restored[0].issues_url == "https://issues.example.org/rondo"
    # Backfilled from bundled snapshot when cached row omitted them.
    assert restored[0].www_url == "https://jarvissax.github.io/rondo/"
    assert restored[0].author == "jarvissax"


def test_with_bundled_credits_merges_new_fields_without_overwriting_live():
    bare = FirmwarePackage("reprise-y2", "RepriseOS", "Y2", "y1-community/repriseos-vpod", "rom_y2.zip")
    filled = manifest.with_bundled_credits([bare])
    assert filled[0].www_url == "https://y1-community.github.io/repriseos-vpod/"
    assert filled[0].chat_url == "https://discord.gg/zHrT2zrcek"

    override = FirmwarePackage(
        "reprise-y2",
        "RepriseOS",
        "Y2",
        "y1-community/repriseos-vpod",
        "rom_y2.zip",
        www_url="https://custom.example.org/",
        chat_url="https://matrix.to/#custom:example.org",
        issues_url="https://tracker.example.org/",
    )
    kept = manifest.with_bundled_credits([override])
    assert kept[0].www_url == "https://custom.example.org/"
    assert kept[0].chat_url == "https://matrix.to/#custom:example.org"
    assert kept[0].issues_url == "https://tracker.example.org/"


def test_firmware_issues_url_resolution():
    explicit = FirmwarePackage(
        "a-y1", "A", "Y1", "acme/a", "rom.zip", issues_url="https://bugs.acme.test/a"
    )
    assert manifest.firmware_issues_url(explicit) == "https://bugs.acme.test/a"

    from_repo = FirmwarePackage("b-y1", "B", "Y1", "acme/b", "rom.zip")
    assert manifest.firmware_issues_url(from_repo) == "https://github.com/acme/b/issues"

    from_url_repo = FirmwarePackage("c-y1", "C", "Y1", "https://github.com/acme/c.git", "rom.zip")
    assert manifest.firmware_issues_url(from_url_repo) == "https://github.com/acme/c/issues"

    from_rel = FirmwarePackage("d-y1", "D", "Y1", "", "rom.zip")
    rel = {"html_url": "https://github.com/acme/d/releases/tag/v1.0"}
    assert manifest.firmware_issues_url(from_rel, rel=rel) == "https://github.com/acme/d/issues"
    assert manifest.firmware_issues_url(from_rel) == ""


def test_firmware_chat_url_only_returns_http_urls():
    assert manifest.firmware_chat_url(
        FirmwarePackage("a-y1", "A", "Y1", "acme/a", "rom.zip", chat_url="https://discord.gg/zHrT2zrcek")
    ) == "https://discord.gg/zHrT2zrcek"
    assert manifest.firmware_chat_url(
        FirmwarePackage("a-y1", "A", "Y1", "acme/a", "rom.zip", chat_url="javascript:alert(1)")
    ) == ""
    assert manifest.firmware_chat_url(
        FirmwarePackage("a-y1", "A", "Y1", "acme/a", "rom.zip")
    ) == ""


def test_firmware_website_url_precedence_and_github_repo_skip():
    # 1. www_url wins over everything
    p1 = FirmwarePackage(
        "a-y1", "A", "Y1", "acme/a", "rom.zip",
        www_url="https://www.acme.test/",
        project_site="https://project.acme.test/",
        post_install="https://guide.acme.test/",
    )
    assert manifest.firmware_website_url(p1) == "https://www.acme.test/"

    # 2. project_site wins when www_url is empty
    p2 = FirmwarePackage(
        "a-y1", "A", "Y1", "acme/a", "rom.zip",
        project_site="https://acme.github.io/a/",
        post_install="https://guide.acme.test/",
    )
    assert manifest.firmware_website_url(p2) == "https://acme.github.io/a/"

    # 3. Direct GitHub repo URL in post_install is skipped; non-GitHub post_install_2 is used
    p3 = FirmwarePackage(
        "a-y1", "A", "Y1", "acme/a", "rom.zip",
        post_install="https://github.com/acme/a/blob/main/docs/install.md",
        post_install_2="https://innioasis.app/guides/a.html",
    )
    assert manifest.firmware_website_url(p3) == "https://innioasis.app/guides/a.html"

    # 4. *.github.io IS a website (not a direct GitHub repo page)
    p4 = FirmwarePackage(
        "a-y1", "A", "Y1", "acme/a", "rom.zip",
        post_install="https://acme.github.io/a/install/",
    )
    assert manifest.firmware_website_url(p4) == "https://acme.github.io/a/install/"

    # 5. If post_install / post_install_2 are direct GitHub repo URLs, fall back to https://github.com/<repo>
    p5 = FirmwarePackage(
        "a-y1", "A", "Y1", "acme/a", "rom.zip",
        post_install="https://github.com/acme/a/blob/main/INSTALL.md",
        post_install_2="https://www.github.com/acme/a#readme",
    )
    assert manifest.firmware_website_url(p5) == "https://github.com/acme/a"


def test_all_four_action_urls_route_through_browser_forwarder():
    from src.browser import interstitial_url

    for url in (
        "https://github.com/y1-community/repriseos-vpod/issues",
        "https://discord.gg/zHrT2zrcek",
        "https://ryan-specter.github.io/y2linux-vpod/",
        "https://github.com/y1-community",
    ):
        out = interstitial_url(url)
        assert out.startswith("https://innioasis.app/leaving.html?from=updater-ce&to=")

    assert interstitial_url("https://innioasis.app/guides/a.html") == "https://innioasis.app/guides/a.html"


def test_native_icons_render_all_action_and_nav_symbols():
    from src.ui import icons

    app = QApplication.instance() or QApplication([])
    assert app is not None
    icons.clear_icon_cache()
    assert icons.os_symbol_backend() in ("sf-symbols", "segoe", "xdg", "svg")
    for name in ("bug", "chat", "website", "author", "globe", "sidebar", "link", "install", "settings", "support"):
        pix = icons.get_symbol_pixmap(name, size=16, color="#ffffff")
        assert not pix.isNull(), f"{name} pixmap was null"
        assert pix.devicePixelRatio() >= 1.0
        assert icons._has_visible_pixels(pix), f"{name} pixmap had no visible pixels"
        ico = icons.get_symbol_icon(name, size=16)
        assert not ico.isNull(), f"{name} icon was null"


def test_firmware_action_i18n_keys():
    from src.i18n import _STRINGS, tr, translator

    previous = translator().lang
    try:
        translator().set_language("en")
        expected = {
            "fw_action_report_issue": "Report an issue",
            "fw_action_get_help": "Get help",
            "fw_action_open_website": "Open project website",
            "fw_action_view_author": "View author on GitHub",
        }
        for key, text in expected.items():
            assert tr(key) == text
            assert "\u2014" not in tr(key)
            assert key in _STRINGS
    finally:
        translator().set_language(previous or "en")


def test_bundled_manifest_has_verified_www_and_chat_entries():
    from src import online_data

    entries = manifest.parse_manifest_xml(online_data.bundled_text("slidia_manifest.xml"))
    by_key = {(e.name, e.model): e for e in entries}
    assert by_key[("RepriseOS", "Y2")].www_url == "https://y1-community.github.io/repriseos-vpod/"
    assert by_key[("RepriseOS", "Y2")].chat_url == "https://discord.gg/zHrT2zrcek"
    assert by_key[("Lithium (Android 7)", "Q3")].www_url == "https://lithium.timmkoo.de"
    assert by_key[("Sonora Pocket", "Y2")].www_url == "https://www.sonoracontroller.com/pocket/"
    assert by_key[("Rockbox (360p)", "Y1")].www_url == "https://www.rockbox.org/"
    assert by_key[("Rondo", "Y1")].www_url == "https://jarvissax.github.io/rondo/"
    assert by_key[("Rockbox", "Y2")].www_url == "https://spycemagic.github.io/Y2-Rockbox/"
    # Bare package with no repo/urls returns empty string for all 4 resolvers.
    bare = FirmwarePackage("local-y1", "Local", "Y1", "", "rom.zip")
    assert manifest.firmware_issues_url(bare) == ""
    assert manifest.firmware_chat_url(bare) == ""
    assert manifest.firmware_website_url(bare) == ""
    assert manifest.author_profile_url(bare) == ""


def test_i18n_english_copy_has_no_raw_error_codes_or_em_dashes():
    import re
    from src.i18n import _STRINGS, tr, translator

    code_re = re.compile(
        r"(?:[A-Z]{2,}_[A-Z0-9_]{2,}|0x[0-9a-fA-F]+|\b(?:Errno|Traceback|Exception|KeyError|ValueError|RuntimeError|OSError|TypeError|AttributeError)\b)"
    )
    bad_codes = []
    bad_dashes = []
    for key, table in _STRINGS.items():
        if not isinstance(table, dict):
            continue
        en = str(table.get("en") or "")
        if code_re.search(en):
            bad_codes.append((key, en))
        if "\u2014" in en:
            bad_dashes.append((key, en))
    assert bad_codes == []
    assert bad_dashes == []

    previous = translator().lang
    try:
        translator().set_language("en")
        assert tr("btn_back") == "Back"
        assert tr("btn_next") == "Next"
        assert tr("menu_about_app") == "About Innioasis Updater"
        assert tr("about_app_version_fmt").format(version="2.5.7") == "Version 2.5.7"
        assert tr("install_step_breather") == "Getting the next step ready..."
        assert tr("nav_back_tooltip")
        assert tr("nav_next_tooltip")
    finally:
        translator().set_language(previous or "en")


def test_chevron_icons_render_crisply_for_segmented_pill():
    from src.ui import icons

    app = QApplication.instance() or QApplication([])
    assert app is not None
    for name in ("chevron.left", "chevron.right"):
        pix = icons.get_symbol_pixmap(name, size=14, color="#ffffff")
        assert not pix.isNull()
        assert pix.devicePixelRatio() >= 1.0
        assert icons._has_visible_pixels(pix)
        ico = icons.get_symbol_icon(name, size=14)
        assert not ico.isNull()
