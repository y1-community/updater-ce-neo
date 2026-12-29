"""Regression tests for Gate 2 empirical challenge findings.

Each test reproduces a defect found during offscreen geometry, teardown,
accessibility styling, and manifest/forwarder probing.
"""

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication(["--platform", "offscreen"])


def _isolated_window():
    from src import instance_marker
    from src.notice_service import NoticeService
    from src import donors

    # Prevent background HTTP threads during synchronous layout assertions.
    NoticeService.fetch_async = lambda self, *a, **kw: None
    donors.fetch_donors_async = lambda *a, **kw: None
    _ = instance_marker

    from src.ui.main_window import MainWindow

    w = MainWindow()
    w.show()
    _app().processEvents()
    return w


def test_sequential_mainwindow_close_without_delete_later_does_not_segfault():
    """MainWindow.__init__ installs app eventFilter and NoticeService slots;
    closing multiple windows in one process must clean them up without SIGSEGV.
    """
    code = textwrap.dedent(
        """
        import os, sys, tempfile, types
        from pathlib import Path
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ["INNIOASIS_NO_SLEEP_INHIBIT"] = "1"
        sys.path.insert(0, %r)
        if "pytest" not in sys.modules:
            _p = types.ModuleType("pytest")
            _p.fixture = lambda *a, **kw: (lambda f: f)
            sys.modules["pytest"] = _p
        import tests.conftest as conftest
        conftest._install_isolated_qsettings()
        from src import instance_marker
        tmp = tempfile.TemporaryDirectory()
        instance_marker.marker_path = lambda: Path(tmp.name) / "busy.json"
        from src.notice_service import NoticeService
        NoticeService.fetch_async = lambda self, *a, **kw: None
        from src import donors
        donors.fetch_donors_async = lambda *a, **kw: None
        from PySide6.QtWidgets import QApplication
        from src.ui.main_window import MainWindow
        import gc
        app = QApplication.instance() or QApplication([])
        for _ in range(12):
            w = MainWindow()
            w.show()
            app.processEvents()
            w.close()
            app.processEvents()
            del w
            gc.collect()
            app.processEvents()
        """ % str(repo_root)
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"Process crashed (rc={proc.returncode}): {proc.stderr[-500:]}"


def test_select_page_respects_compact_and_tiled_heights():
    """Resizing MainWindow to 480x600 / 512x600 / 600x600 on SelectPackagePage
    must not force the window height up to 772 px.
    """
    from PySide6.QtCore import QSize
    from src.ui.main_window import _PAGE_SELECT

    app = _app()
    win = _isolated_window()
    try:
        win._nav_to_page(_PAGE_SELECT)
        for target in (QSize(480, 600), QSize(512, 600), QSize(600, 600)):
            win.resize(target)
            app.processEvents()
            assert win.height() <= target.height(), (
                f"SelectPackagePage forced height {win.height()} > {target.height()} at width {target.width()}"
            )
    finally:
        app.removeEventFilter(win)
        win.close()
        win.deleteLater()
        app.processEvents()


def test_russian_sidebar_does_not_starve_settings_or_flash_at_600px():
    """At 600x600 with Russian copy, sidebar must leave SettingsPage viewport >= inner
    width and FlashPage prompt wide enough to fit without vertical clipping.
    """
    from PySide6.QtWidgets import QScrollArea
    from src import i18n
    from src.ui.main_window import _PAGE_FLASH, _PAGE_SETTINGS

    app = _app()
    prev_lang = i18n.translator().lang
    win = _isolated_window()
    try:
        i18n.translator().set_language("ru")
        app.processEvents()

        win._nav_to_page(_PAGE_SETTINGS)
        win.resize(600, 600)
        app.processEvents()
        for sa in win._settings_page.findChildren(QScrollArea):
            if sa.isVisible() and sa.widget() is not None:
                assert sa.widget().width() <= sa.viewport().width() + 2, (
                    f"Settings inner {sa.widget().width()} > viewport {sa.viewport().width()}"
                )

        win._nav_to_page(_PAGE_FLASH)
        win._flash_page.show_connect_search()
        win.resize(600, 600)
        app.processEvents()
        lbl = win._flash_page._wait_prompt_label
        needed = lbl.heightForWidth(max(1, lbl.width()))
        assert lbl.height() + 2 >= needed, (
            f"Flash prompt clipped: h={lbl.height()} < needed={needed} at w={lbl.width()}"
        )
    finally:
        i18n.translator().set_language(prev_lang)
        app.removeEventFilter(win)
        win.close()
        win.deleteLater()
        app.processEvents()


def test_flash_connect_prompt_not_clipped_vertically_at_480x600():
    """English FlashPage connect prompt must not clip vertically at 480x600."""
    from src.ui.main_window import _PAGE_FLASH

    app = _app()
    win = _isolated_window()
    try:
        win._nav_to_page(_PAGE_FLASH)
        win._flash_page.show_power_off_prompt(show_pin_tip=True, permission=False)
        win.resize(480, 600)
        app.processEvents()
        win._flash_page.show_connect_search()
        win.resize(480, 600)
        app.processEvents()
        lbl = win._flash_page._wait_prompt_label
        needed = lbl.heightForWidth(max(1, lbl.width()))
        assert lbl.height() + 2 >= needed, (
            f"Flash prompt clipped at 480x600: h={lbl.height()} < needed={needed} at w={lbl.width()}"
        )
    finally:
        app.removeEventFilter(win)
        win.close()
        win.deleteLater()
        app.processEvents()


def test_support_page_crypto_drawer_fits_within_512x600():
    """SupportPage with expanded crypto drawer must not overflow page bounds at 512x600."""
    from src.ui.main_window import _PAGE_SUPPORT

    app = _app()
    win = _isolated_window()
    try:
        win._nav_to_page(_PAGE_SUPPORT)
        sup = win._support_page
        if hasattr(sup, "_crypto_drawer") and not sup._crypto_drawer.isVisible():
            sup._toggle_crypto_drawer()
        win.resize(512, 600)
        app.processEvents()
        card = sup._card
        assert card.geometry().bottom() <= sup.rect().bottom() + 2, (
            f"SupportPage card {card.geometry()} overflows page {sup.rect()}"
        )
    finally:
        app.removeEventFilter(win)
        win.close()
        win.deleteLater()
        app.processEvents()


def test_select_page_rtl_scrollarea_has_no_horizontal_overflow():
    """In RTL layout at 760x520, SelectPackagePage scroll inner width fits viewport."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QScrollArea
    from src import i18n
    from src.ui.main_window import _PAGE_SELECT

    app = _app()
    prev_lang = i18n.translator().lang
    prev_dir = app.layoutDirection()
    win = _isolated_window()
    try:
        from src.catalog import FirmwarePackage

        i18n.translator().set_language("ar")
        app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        win.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        pkg = FirmwarePackage(
            slug="repriseos",
            name="RepriseOS Long Firmware Edition",
            brand="Innioasis",
            model="Y2",
            repo="y1-community/repriseos-vpod",
            package_name="rom_y2.zip",
            project_site="https://ryan-specter.github.io/y2linux-vpod/",
            author="Very Long Community Contributor Name",
            author_url="https://github.com/y1-community",
        )
        win._select_page._apply_details_credits(pkg, rel={"tag_name": "v2.5.0-long-tag-name"})
        win._nav_to_page(_PAGE_SELECT)
        win.resize(760, 520)
        app.processEvents()
        for sa in win._select_page.findChildren(QScrollArea):
            if sa.isVisible() and sa.widget() is not None:
                assert sa.widget().width() <= sa.viewport().width() + 2, (
                    f"RTL Select scroll inner {sa.widget().width()} > viewport {sa.viewport().width()}"
                )
    finally:
        app.setLayoutDirection(prev_dir)
        i18n.translator().set_language(prev_lang)
        app.removeEventFilter(win)
        win.close()
        win.deleteLater()
        app.processEvents()


def test_disabled_wait_done_link_preserves_alpha_in_color():
    """Disabled _wait_done_link HTML color must not strip PlaceholderText alpha to #000000."""
    from PySide6.QtGui import QColor, QPalette
    from src.ui.flash_page import FlashPage

    app = _app()
    orig_pal = app.palette()
    pal = QPalette(orig_pal)
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(0, 0, 0, 128))
    app.setPalette(pal)
    fp = FlashPage()
    try:
        fp.show()
        fp.show_connect_search()
        app.processEvents()
        html = fp._wait_done_link.text()
        assert "#000000;" not in html.lower(), (
            f"Disabled _wait_done_link dropped alpha and rendered opaque #000000: {html!r}"
        )
    finally:
        fp.close()
        fp.deleteLater()
        app.setPalette(orig_pal)
        app.processEvents()


def test_software_site_url_and_author_interstitial_edge_cases():
    """Full-URL repo must not be double-prefixed, and 'author' URL must route via leaving.html."""
    from src.catalog import FirmwarePackage
    from src import browser, manifest

    pkg = FirmwarePackage(
        slug="test",
        name="Test",
        brand="Innioasis",
        model="Y2",
        repo="https://github.com/owner/repo",
        package_name="rom_y2.zip",
    )
    assert manifest.software_site_url(pkg) == "https://github.com/owner/repo"
    forwarded = browser.interstitial_url("https://example.com/author/alice")
    assert forwarded.startswith("https://innioasis.app/leaving.html?"), forwarded


def test_support_page_unpacks_page_margins_as_left_top_right_bottom():
    """SupportPage must unpack page_margins() as (left, top, right, bottom)."""
    from src.ui.dark import page_margins
    from src.ui.support_page import SupportPage

    app = _app()
    left, top, right, bottom = page_margins()
    page = SupportPage()
    try:
        hint = page.content_height_hint(512)
        expected = page.card_height_for_width(512 - left - right) + top + bottom
        assert hint == expected
    finally:
        page.close()
        page.deleteLater()
        app.processEvents()


def test_release_reminder_dialog_badge_wcag_aa_contrast():
    """ReleaseReminderDialog device badge must meet >= 4.5:1 contrast across Light/Dark/PureBlack."""
    import re
    from PySide6.QtWidgets import QLabel
    from src.ui import dark as dark_mod
    from src.ui import dialogs as dialogs_mod
    from src.ui.dialogs import ReleaseReminderDialog

    def _rel_lum(hex_col: str) -> float:
        c = hex_col.lstrip("#")
        chans = []
        for i in (0, 2, 4):
            v = int(c[i : i + 2], 16) / 255.0
            chans.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * chans[0] + 0.7152 * chans[1] + 0.0722 * chans[2]

    def _contrast(c1: str, c2: str) -> float:
        l1, l2 = _rel_lum(c1), _rel_lum(c2)
        return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

    app = _app()
    upd = {"model": "Y1", "software_name": "Rockbox", "installed_label": "v1.0", "latest_label": "v2.0"}
    orig_t = dialogs_mod.T
    try:
        for is_dark, pure_black in ((False, False), (True, False), (True, True)):
            tok = dark_mod._Tokens(dark=is_dark, pure_black=pure_black)
            dialogs_mod.T = lambda _t=tok: _t
            dlg = ReleaseReminderDialog(update_info=upd)
            try:
                badges = [lbl for lbl in dlg.findChildren(QLabel) if lbl.text() == "Y1"]
                assert badges
                qss = badges[0].styleSheet()
                bg_m = re.search(r"background-color:\s*(#[0-9a-fA-F]{6})", qss)
                fg_m = re.search(r"(?:^|[;\s])color:\s*(#[0-9a-fA-F]{6})", qss)
                assert bg_m and fg_m, f"Badge colors missing from stylesheet: {qss!r}"
                ratio = _contrast(fg_m.group(1), bg_m.group(1))
                assert ratio >= 4.5, f"Contrast {ratio:.2f} < 4.5 for dark={is_dark}, pure_black={pure_black}"
            finally:
                dlg.close()
                dlg.deleteLater()
                app.processEvents()
    finally:
        dialogs_mod.T = orig_t


def test_inline_qlabel_links_are_keyboard_accessible():
    """Inline interactive QLabel links across Select, Flash, and Settings must allow keyboard focus."""
    from PySide6.QtCore import Qt
    from src.ui.flash_page import FlashPage
    from src.ui.select_page import SelectPackagePage
    from src.ui.settings_page import SettingsPage

    _app()
    select = SelectPackagePage()
    flash = FlashPage()
    settings = SettingsPage()
    try:
        inline_links = [
            select._make_link("sel_local_title", lambda: None),
            select._translate_label,
            select._see_more_label,
            flash._wait_question_label,
            flash._keep_data_warning,
            flash._keep_data_help_link,
            flash._keep_data_microsd_note,
            flash._paperclip_hint,
            flash._post_install_hint,
            flash._theme_recover_link,
            settings._dismiss_donations_link,
            settings._get_240p_themes_link,
            settings._save_360p_themes_link,
        ]
        for lbl in inline_links:
            flags = lbl.textInteractionFlags()
            assert bool(flags & Qt.TextInteractionFlag.LinksAccessibleByKeyboard), (
                f"{lbl.objectName() or lbl.text()!r} lacks LinksAccessibleByKeyboard"
            )
            assert lbl.focusPolicy() != Qt.FocusPolicy.NoFocus, (
                f"{lbl.objectName() or lbl.text()!r} has NoFocus"
            )
    finally:
        for page in (select, flash, settings):
            page.close()
            page.deleteLater()


def test_toast_widgets_use_non_emoji_icon_pixmaps():
    """BatteryToast and BackgroundNotificationsToast must render themed symbol pixmaps, not emoji."""
    from src.ui import dark as dark_mod
    from src.ui.widgets import BackgroundNotificationsToast, BatteryToast

    app = _app()
    battery = BatteryToast()
    notif = BackgroundNotificationsToast()
    try:
        for toast in (battery, notif):
            assert toast._icon.text() == ""
            pm = toast._icon.pixmap()
            assert pm is not None and not pm.isNull()
        dark_mod.apply_theme(app, force_dark=True)
        battery.refresh_theme()
        notif.refresh_theme()
        assert not battery._icon.pixmap().isNull()
        assert not notif._icon.pixmap().isNull()
    finally:
        battery.close()
        battery.deleteLater()
        notif.close()
        notif.deleteLater()


def test_native_overlay_focus_sync_forwards_to_key_window_first_responder():
    """NativeRoundChip and NativeGlassPushButton sync Qt focus to AppKit firstResponder safely."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QPushButton
    from src.ui.native_controls import NativeGlassPushButton, NativeRoundChip

    _app()

    class _FakeNSWindow:
        def __init__(self, key=True):
            self._key = key
            self._first = None
            self.calls = []

        def isKeyWindow(self):
            return self._key

        def firstResponder(self):
            return self._first

        def makeFirstResponder_(self, view):
            self._first = view
            self.calls.append(view)

    class _FakeNSView:
        def __init__(self, win, sv):
            self._win = win
            self._sv = sv

        def window(self):
            return self._win

        def superview(self):
            return self._sv

    class _FocusableHost(QPushButton):
        def __init__(self):
            super().__init__("Install")
            self._focused = False

        def hasFocus(self):
            return self._focused

    superview = object()
    win = _FakeNSWindow(key=True)
    host = _FocusableHost()
    ns_btn = _FakeNSView(win, superview)
    glass_btn = NativeGlassPushButton(host)
    glass_btn._button = ns_btn
    glass_btn._install_filter()
    try:
        host._focused = True
        glass_btn._filter.eventFilter(host, QEvent(QEvent.Type.FocusIn))
        assert win.firstResponder() is ns_btn

        host._focused = False
        glass_btn._filter.eventFilter(host, QEvent(QEvent.Type.FocusOut))
        assert win.firstResponder() is superview

        # Non-key window must not steal firstResponder
        win._key = False
        host._focused = True
        glass_btn._filter.eventFilter(host, QEvent(QEvent.Type.FocusIn))
        assert win.firstResponder() is superview
    finally:
        glass_btn._button = None
        glass_btn.detach()

    win2 = _FakeNSWindow(key=True)
    host2 = _FocusableHost()
    ns_chip = _FakeNSView(win2, superview)
    chip = NativeRoundChip(host2)
    chip._button = ns_chip
    chip._install_filter()
    try:
        host2._focused = True
        chip._filter.eventFilter(host2, QEvent(QEvent.Type.FocusIn))
        assert win2.firstResponder() is ns_chip
    finally:
        chip._button = None
        chip.detach()
