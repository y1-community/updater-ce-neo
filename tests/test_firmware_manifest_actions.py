"""Firmware header action URLs: Original Software credits, opt-outs, and Parities.

Covers the manifest attributes added for the firmware header (issues_url,
chat_url/help_url, www_url/project_site, author, author_url), the explicit
``none`` opt-out that hides a button without falling back to GitHub, cache
round-tripping, GUI <-> CLI resolver parity, and HiDPI fallback glyph density.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from src import catalog, manifest
from src.console import catalog as console_catalog
from src.ui import icons

BUNDLED_MANIFEST = ROOT / "assets" / "online" / "slidia_manifest.xml"


def _app():
    return QApplication.instance() or QApplication(["--platform", "offscreen"])


def test_original_software_manifest_entries_have_requested_actions():
    xml = BUNDLED_MANIFEST.read_text(encoding="utf-8")
    gui_entries = manifest.parse_manifest_xml(xml)
    cli_entries = console_catalog.parse_manifest(xml.encode("utf-8"))

    gui_by_model = {
        (entry.name, entry.model): entry
        for entry in gui_entries
        if entry.name == "Original Software"
    }
    cli_by_model = {
        (entry.name, entry.model): entry
        for entry in cli_entries
        if entry.name == "Original Software"
    }

    expected = {
        "Y1": "https://www.innioasis.com/pages/innioasis-y1",
        "Y2": "https://www.innioasis.com/pages/innioasis-y2",
    }
    for model, site in expected.items():
        gui = gui_by_model[("Original Software", model)]
        cli = cli_by_model[("Original Software", model)]

        assert gui.issues_url == "https://www.innioasis.com/pages/contact"
        assert gui.chat_url == "https://www.innioasis.com/a/docs/"
        assert gui.www_url == site
        assert gui.author == "Innioasis"
        assert gui.author_url == "none"

        assert manifest.firmware_issues_url(gui) == "https://www.innioasis.com/pages/contact"
        assert manifest.firmware_chat_url(gui) == "https://www.innioasis.com/a/docs/"
        assert manifest.firmware_website_url(gui) == site
        assert manifest.author_profile_url(gui) == ""

        assert console_catalog.firmware_issues_url(cli) == "https://www.innioasis.com/pages/contact"
        assert console_catalog.firmware_chat_url(cli) == "https://www.innioasis.com/a/docs/"
        assert console_catalog.firmware_website_url(cli) == site
        assert console_catalog.author_profile_url(cli) == ""
        actions = console_catalog.firmware_action_links(cli, translate=lambda key: key)
        assert [action["id"] for action in actions] == ["bug", "chat", "website"]


def test_opt_out_hides_buttons_without_falling_back():
    xml = (
        '<slidia><package name="Hidden" repo="acme/hidden" device="Y1" '
        'type="img" handler="Custom Firmware" '
        'post_install="https://acme.github.io/hidden/guide" '
        'issues_url="none" chat_url="NO" www_url="Off" '
        'author="none" author_url="false" /></slidia>'
    )
    gui = manifest.parse_manifest_xml(xml)[0]
    cli = console_catalog.parse_manifest(xml.encode("utf-8"))[0]

    for pkg, mod in ((gui, manifest), (cli, console_catalog)):
        assert mod.firmware_issues_url(pkg) == ""
        assert mod.firmware_chat_url(pkg) == ""
        assert mod.firmware_website_url(pkg) == ""
        assert mod.software_site_url(pkg) == ""
        assert mod.author_profile_url(pkg) == ""
    assert console_catalog.firmware_action_links(cli) == []


def test_opt_out_is_distinct_from_unset_legacy_fallback():
    unset_xml = (
        '<slidia><package name="Legacy" repo="acme/legacy" device="Y1" '
        'type="img" handler="Custom Firmware" author="Ada" /></slidia>'
    )
    gui = manifest.parse_manifest_xml(unset_xml)[0]
    cli = console_catalog.parse_manifest(unset_xml.encode("utf-8"))[0]
    for pkg, mod in ((gui, manifest), (cli, console_catalog)):
        assert mod.firmware_issues_url(pkg) == "https://github.com/acme/legacy/issues"
        assert mod.firmware_chat_url(pkg) == ""
        assert mod.firmware_website_url(pkg) == "https://github.com/acme/legacy"
        assert mod.author_profile_url(pkg) == "https://github.com/acme"

    # Only the opted-out field is hidden; the others keep their explicit URLs.
    mixed_xml = (
        '<slidia><package name="Mixed" repo="acme/mixed" device="Y1" '
        'type="img" handler="Custom Firmware" '
        'www_url="https://mixed.example" issues_url="none" '
        'chat_url="https://chat.example/mixed" author="Ada" author_url="none" /></slidia>'
    )
    gui_mixed = manifest.parse_manifest_xml(mixed_xml)[0]
    cli_mixed = console_catalog.parse_manifest(mixed_xml.encode("utf-8"))[0]
    for pkg, mod in ((gui_mixed, manifest), (cli_mixed, console_catalog)):
        assert mod.firmware_issues_url(pkg) == ""
        assert mod.firmware_chat_url(pkg) == "https://chat.example/mixed"
        assert mod.firmware_website_url(pkg) == "https://mixed.example"
        assert mod.author_profile_url(pkg) == ""


def test_help_url_alias_resolves_as_get_help():
    xml = (
        '<slidia><package name="Help Alias" repo="acme/help" device="Y1" '
        'type="img" handler="Custom Firmware" '
        'help_url="https://www.innioasis.com/a/docs/" /></slidia>'
    )
    gui = manifest.parse_manifest_xml(xml)[0]
    cli = console_catalog.parse_manifest(xml.encode("utf-8"))[0]
    assert manifest.firmware_chat_url(gui) == "https://www.innioasis.com/a/docs/"
    assert console_catalog.firmware_chat_url(cli) == "https://www.innioasis.com/a/docs/"


def test_cache_round_trips_opt_out_markers(tmp_path, monkeypatch):
    xml = (
        '<slidia><package name="Original Software" repo="y1-community/y1-stock-rom" '
        'device="Y1" type="img" handler="Custom Firmware" '
        'issues_url="https://www.innioasis.com/pages/contact" '
        'chat_url="https://www.innioasis.com/a/docs/" '
        'www_url="https://www.innioasis.com/pages/innioasis-y1" '
        'author="Innioasis" author_url="none" /></slidia>'
    )
    entries = manifest.parse_manifest_xml(xml)
    monkeypatch.setattr(manifest, "_cache_root", lambda: tmp_path)
    manifest.cache_manifest(entries)
    restored = manifest.load_cached_manifest()
    assert restored and restored[0].author_url == "none"
    assert manifest.author_profile_url(restored[0]) == ""
    assert manifest.firmware_website_url(restored[0]) == (
        "https://www.innioasis.com/pages/innioasis-y1"
    )


def test_gui_and_cli_resolvers_agree_on_bundled_manifest():
    xml = BUNDLED_MANIFEST.read_text(encoding="utf-8")
    gui_entries = manifest.parse_manifest_xml(xml)
    cli_entries = console_catalog.parse_manifest(xml.encode("utf-8"))
    gui_by_key = {(entry.name, entry.model): entry for entry in gui_entries}
    cli_by_key = {(entry.name, entry.model): entry for entry in cli_entries}
    shared = sorted(set(gui_by_key) & set(cli_by_key))
    assert shared
    for key in shared:
        gui = gui_by_key[key]
        cli = cli_by_key[key]
        assert manifest.firmware_issues_url(gui) == console_catalog.firmware_issues_url(cli), key
        assert manifest.firmware_chat_url(gui) == console_catalog.firmware_chat_url(cli), key
        assert manifest.firmware_website_url(gui) == console_catalog.firmware_website_url(cli), key
        assert manifest.author_profile_url(gui) == console_catalog.author_profile_url(cli), key


def test_offline_catalog_original_software_credits_match_manifest():
    originals = [pkg for pkg in catalog.CATALOG if pkg.name == "Original Software"]
    assert originals
    for pkg in originals:
        assert manifest.firmware_issues_url(pkg) == "https://www.innioasis.com/pages/contact"
        assert manifest.firmware_chat_url(pkg) == "https://www.innioasis.com/a/docs/"
        assert manifest.author_profile_url(pkg) == ""
        if pkg.model == "Y1":
            assert manifest.firmware_website_url(pkg) == "https://www.innioasis.com/pages/innioasis-y1"
        elif pkg.model == "Y2":
            assert manifest.firmware_website_url(pkg) == "https://www.innioasis.com/pages/innioasis-y2"
        else:
            assert manifest.firmware_website_url(pkg) == "https://www.innioasis.com"


def test_fallback_glyphs_follow_4x_and_6x_screen_density(monkeypatch):
    app = _app()
    assert app is not None
    for dpr in (2.0, 4.0, 6.0):
        monkeypatch.setattr(icons, "_active_dpr", lambda _dpr=dpr: _dpr)
        assert icons._symbol_dpr() == dpr
        svg = icons._get_svg_pixmap("install", 16, "#ffffff")
        assert not svg.isNull()
        assert svg.devicePixelRatio() == dpr
        assert svg.width() == int(round(16 * dpr))
        assert svg.height() == int(round(16 * dpr))

    monkeypatch.setattr(icons, "_active_dpr", lambda: 6.0)
    app_icon = icons.app_icon_pixmap(28)
    assert not app_icon.isNull()
    assert app_icon.devicePixelRatio() >= 2.0
