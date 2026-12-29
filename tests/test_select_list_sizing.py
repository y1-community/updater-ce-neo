"""The release list hugs its rows and the window follows its height."""

import os
import sys
import time
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.ui.select_page import (
    EMPTY_RELEASE_LIST_ROWS,
    MAX_VISIBLE_RELEASE_ROWS,
    SelectPackagePage,
)


def _fake_releases(n):
    return [
        {
            "tag_name": f"v{i}", "name": f"v{i}", "body": "",
            "published_at": "", "download_url": "https://x/rom.zip",
            "asset_name": "rom.zip", "rom_variants": [],
            "prerelease": False,
        }
        for i in range(n)
    ]


def _expected_list_height(lst, rows):
    rows = min(rows, MAX_VISIBLE_RELEASE_ROWS)
    return (
        sum(max(1, lst.sizeHintForRow(i)) for i in range(rows))
        + 2 * lst.frameWidth()
        + 2
    )


def test_release_list_hugs_contents_and_caps():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    page = SelectPackagePage()
    app.processEvents()
    lst = page._release_list
    emitted = []
    page.content_size_changed.connect(lambda: emitted.append(1))

    # Empty list keeps a small placeholder instead of collapsing.
    page._on_releases_loaded([], "")
    assert lst.count() == 0
    assert lst.minimumHeight() == lst.maximumHeight() > 0

    for n in (1, 2, 5, MAX_VISIBLE_RELEASE_ROWS):
        page._on_releases_loaded(_fake_releases(n), "")
        assert lst.count() == n
        assert lst.minimumHeight() == lst.maximumHeight()
        assert lst.minimumHeight() == _expected_list_height(lst, n), n

    # Past the cap the list stops growing and scrolls internally.
    page._on_releases_loaded(_fake_releases(MAX_VISIBLE_RELEASE_ROWS + 12), "")
    assert lst.count() == MAX_VISIBLE_RELEASE_ROWS + 12
    assert lst.minimumHeight() == lst.maximumHeight()
    assert lst.minimumHeight() == _expected_list_height(lst, MAX_VISIBLE_RELEASE_ROWS)

    assert emitted, "refills must notify the window"


def _freeze_background_listing(w, sp):
    """Stop background refresh workers so test fills are stable.

    Finished worker callbacks are identity-guarded (``worker is
    self._releases_worker`` / ``worker is self._manifest_worker``), so the
    slots are parked on a sentinel: nulling them is not enough, because an
    already-queued completion reads the slot at fire time and ``None``
    would pass the guard. Returns a ``restore`` callable that puts the
    real (now idle) workers back so window teardown behaves normally.
    """
    sentinel = object()
    originals = []
    for owner, attr in (
        (sp, "_releases_worker"),
        (sp, "_manifest_worker"),
        (w, "_manifest_worker"),
    ):
        worker = getattr(owner, attr, None)
        originals.append((owner, attr, worker))
        if worker is None:
            continue
        try:
            worker.finished.disconnect()
        except Exception:
            pass
        for meth in ("requestInterruption", "quit"):
            try:
                getattr(worker, meth)()
            except Exception:
                pass
        try:
            setattr(owner, attr, sentinel)
        except Exception:
            pass

    def _restore():
        for owner, attr, worker in originals:
            try:
                if getattr(owner, attr, None) is sentinel:
                    setattr(owner, attr, worker)
            except Exception:
                pass

    return _restore


def _fill_big_rows(sp, n, point_size=28):
    """Fill the list and enlarge rows to desktop scale.

    Real row heights come from each item's font, so the big font must go
    on the items (plus the list, for the empty placeholder path). Re-fits
    and notifies after enlarging.
    """
    from PySide6.QtGui import QFont

    big = QFont()
    big.setPointSize(point_size)
    sp._release_list.setFont(big)
    sp._on_releases_loaded(_fake_releases(n), "")
    for row in range(sp._release_list.count()):
        item = sp._release_list.item(row)
        if item is not None:
            item.setFont(big)
    sp._fit_release_list_height()
    sp.content_size_changed.emit()


def _pump_until(app, pred, timeout_s=4.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
        if pred():
            return True
    app.processEvents()
    return bool(pred())


def _quiesce(app, window, timeout_s=10.0):
    """Wait for startup background refreshes (manifest, releases)."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
        mw = getattr(window, "_manifest_worker", None)
        rw = getattr(window._select_page, "_releases_worker", None)
        if (mw is None or not mw.isRunning()) and (rw is None or not rw.isRunning()):
            app.processEvents()
            time.sleep(0.05)
            app.processEvents()
            return True
    return False


def test_window_follows_the_list_both_ways():
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow, MINIMUM_WINDOW_HEIGHT

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.show()
    assert _quiesce(app, w)
    sp = w._select_page
    restore_workers = _freeze_background_listing(w, sp)
    try:
        # Offscreen fonts are tiny, so rows would never outgrow the
        # default window: use desktop-scale rows for the growth path.
        _fill_big_rows(sp, 2)
        assert _pump_until(app, lambda: True)
        base_h = w.height()
        assert base_h >= MINIMUM_WINDOW_HEIGHT

        _fill_big_rows(sp, MAX_VISIBLE_RELEASE_ROWS + 10)
        assert _pump_until(app, lambda: w.height() > base_h), (base_h, w.height())
        grown_h = w.height()

        # A shorter list gives the room back: the window shrinks to the fit
        # instead of keeping a band of empty space under the button.
        _fill_big_rows(sp, 1)
        assert _pump_until(app, lambda: w.height() < grown_h), (grown_h, w.height())
        assert w.height() >= MINIMUM_WINDOW_HEIGHT
    finally:
        restore_workers()
    w.close()
    app.processEvents()


def test_default_size_is_wide_but_clamped_to_the_screen():
    """The catalogue opens wide; a small screen gets a smaller window, not an oversize one."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import (
        DEFAULT_WINDOW_HEIGHT,
        DEFAULT_WINDOW_WIDTH,
        MINIMUM_WINDOW_HEIGHT,
        MINIMUM_WINDOW_WIDTH,
        MainWindow,
        default_window_size,
    )

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    screen = QGuiApplication.primaryScreen()
    assert screen is not None

    # The intended starting window is the compact one, and the ceiling is the
    # widest catalogue layout.
    from src.ui.main_window import MAXIMUM_WINDOW_WIDTH

    # The installer opens at a comfortable pane size; the floor is what the
    # rail plus one readable column need, not the size the app starts at.
    assert DEFAULT_WINDOW_WIDTH >= MINIMUM_WINDOW_WIDTH
    assert DEFAULT_WINDOW_HEIGHT >= MINIMUM_WINDOW_HEIGHT
    assert MAXIMUM_WINDOW_WIDTH > DEFAULT_WINDOW_WIDTH

    # On a screen that can hold it, the caller gets it unclamped.
    class _Big:
        def availableGeometry(self):
            return QRect(0, 0, 3008, 1572)

    assert default_window_size(_Big()) == (DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)

    # On a small screen it shrinks to fit, never past the floor.
    class _Small:
        def availableGeometry(self):
            return QRect(0, 0, 700, 400)

    # A 700px display gets 700px of window: the default is a preference, the
    # display is the limit. 400px is above the height floor, so it is used.
    assert default_window_size(_Small()) == (700, 400)
    class _Tiny:
        def availableGeometry(self):
            return QRect(0, 0, 500, 320)

    assert MINIMUM_WINDOW_WIDTH == 480
    assert default_window_size(_Tiny()) == (500, MINIMUM_WINDOW_HEIGHT)

    class _SubFloor:
        def availableGeometry(self):
            return QRect(0, 0, 400, 300)

    assert default_window_size(_SubFloor()) == (MINIMUM_WINDOW_WIDTH, MINIMUM_WINDOW_HEIGHT)
    assert default_window_size(None) == (
        min(DEFAULT_WINDOW_WIDTH, screen.availableGeometry().width()),
        min(DEFAULT_WINDOW_HEIGHT, screen.availableGeometry().height()),
    )

    # The window itself opens inside the screen it lands on.
    w = MainWindow()
    w.show()
    app.processEvents()
    avail = w.screen().availableGeometry()
    assert w.width() <= avail.width()
    assert w.height() <= avail.height()
    assert w.width() >= MINIMUM_WINDOW_WIDTH
    assert w.height() >= MINIMUM_WINDOW_HEIGHT
    # Only the height hugs the install card: the width does not jump sideways.
    wide = w.width()
    w._power_off_prompt = True
    try:
        w._adjust_window_geometry()
        app.processEvents()
        assert w.width() == wide
    finally:
        w._power_off_prompt = False
    w.close()
    app.processEvents()


def test_resizing_is_capped_at_the_content_and_the_design_width():
    """A pinned catalogue, and caps wherever the user may still resize."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow, MAXIMUM_WINDOW_WIDTH

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.show()
    assert _quiesce(app, w)
    sp = w._select_page
    restore_workers = _freeze_background_listing(w, sp)
    try:
        _fill_big_rows(sp, 2)
        assert _pump_until(app, lambda: getattr(w, "_select_size_hold", None) is not None)
        screen_h = w.screen().availableGeometry().height()
        screen_w = w.screen().availableGeometry().width()
        # The catalogue stays resizable. A min equal to max floats the window
        # out of an i3, sway, Hyprland or river tile.
        assert w.minimumWidth() < w.maximumWidth()
        assert w.minimumHeight() < w.maximumHeight()
        assert w.maximumWidth() == screen_w
        assert w.maximumHeight() == screen_h

        # A tile wider than the old 920 px catalogue cap is accepted.
        wide = min(screen_w, MAXIMUM_WINDOW_WIDTH + 400)
        w.resize(wide, min(screen_h, w.height() + 40))
        app.processEvents()
        assert w.width() == wide
        assert w.height() <= w.maximumHeight()

        # The log is the one page that keeps every pixel.
        w._unlock_diagnostics()
        w._show_diagnostics()
        assert _pump_until(app, lambda: w.maximumHeight() >= screen_h - 2)
        assert w.maximumWidth() == screen_w
    finally:
        restore_workers()
    w.close()
    app.processEvents()


def test_catalogue_links_hug_the_install_button():
    """Install-from-file stays under the button, not floating in the card."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    page = SelectPackagePage()
    page.resize(900, 700)
    page.show()
    app.processEvents()
    button = page._install_btn
    link = page._install_from_file_link
    gap = link.mapTo(page, link.rect().topLeft()).y() - button.mapTo(
        page, button.rect().bottomLeft()
    ).y()
    assert 0 <= gap <= 40, gap
    # The card's slack sits below the link, so the label keeps its own height.
    assert link.height() <= link.sizeHint().height() + 4
    page.close()
    app.processEvents()


def test_fit_skipped_while_install_owns_window():
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.show()
    assert _quiesce(app, w)
    sp = w._select_page
    restore_workers = _freeze_background_listing(w, sp)
    try:
        _fill_big_rows(sp, MAX_VISIBLE_RELEASE_ROWS + 10)
        assert _pump_until(app, lambda: True)
        settled_h = w.height()

        w._power_off_prompt = True
        try:
            _fill_big_rows(sp, 1)
            app.processEvents()
            time.sleep(0.3)
            app.processEvents()
            assert w.height() == settled_h
        finally:
            w._power_off_prompt = False
    finally:
        restore_workers()
    w.close()
    app.processEvents()


def test_a_finished_install_does_not_freeze_the_catalogue_size():
    """A past run's flags must not stop the catalogue refitting the window."""
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.show()
    assert _quiesce(app, w)
    restore_workers = _freeze_background_listing(w, w._select_page)
    try:
        fitted = []
        w._fit_window_to_select_content = lambda: fitted.append(1)
        # The install finished and its card is gone, but the flags stay set.
        w._install_complete = True
        w._install_failed = False
        w._power_off_prompt = False
        w._select_fit_queued = False

        w._select_page.content_size_changed.emit()
        app.processEvents()
        assert fitted, "the catalogue must still measure itself after an install"
    finally:
        w._install_complete = False
        restore_workers()
    w.close()
    app.processEvents()


def test_catalogue_window_is_pinned_until_another_page_owns_it():
    """Select Software keeps a floor and a screen ceiling, and stays resizable."""
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow, _PAGE_SELECT, _PAGE_SETTINGS

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.show()
    assert _quiesce(app, w)
    restore_workers = _freeze_background_listing(w, w._select_page)
    try:
        assert _pump_until(app, lambda: getattr(w, "_select_size_hold", None) is not None)
        pinned = w.size()
        assert w.minimumWidth() < w.maximumWidth()
        assert w.minimumHeight() < w.maximumHeight()
        assert w.minimumWidth() <= pinned.width() <= w.maximumWidth()
        assert w.minimumHeight() <= pinned.height() <= w.maximumHeight()

        # A border drag can widen the catalogue. Shrinking stops at the floor.
        w.resize(min(w.maximumWidth(), pinned.width() + 80), pinned.height())
        app.processEvents()
        assert w.width() > pinned.width() or w.width() == w.maximumWidth()
        w.resize(max(320, w.minimumWidth() - 40), max(240, w.minimumHeight() - 40))
        app.processEvents()
        assert w.width() >= w.minimumWidth()
        assert w.height() >= w.minimumHeight()

        # Another page hands the border back...
        w._nav_to_page(_PAGE_SETTINGS)
        assert _pump_until(
            app,
            lambda: getattr(w, "_select_size_hold", None) is None
            and not getattr(w, "_size_animating", False),
        )
        grown = w.size()
        screen = w.screen()
        available_w = int(screen.availableGeometry().width()) if screen is not None else grown.width()
        if grown.width() >= available_w:
            # A display narrower than the catalogue's own width leaves no room
            # to grow: the border is handed back (asserted above), but every
            # page is already capped at the screen.
            w.resize(grown.width(), grown.height())
            app.processEvents()
            assert w.width() == grown.width()
        else:
            w.resize(min(w.maximumWidth(), grown.width() + 40), grown.height())
            app.processEvents()
            assert w.width() > grown.width(), (grown.width(), w.width())

        # ... and coming back keeps the catalogue resizable.
        w._nav_to_page(_PAGE_SELECT)
        assert _pump_until(app, lambda: getattr(w, "_select_size_hold", None) is not None)
        assert w.minimumWidth() < w.maximumWidth()
        assert w.minimumHeight() < w.maximumHeight()
    finally:
        restore_workers()
    w.close()
    app.processEvents()


def test_release_notes_hug_contents_and_shrink_gap():
    """Release notes shrink to fit short notes and translation link stays directly underneath."""
    from PySide6.QtWidgets import QApplication
    from src.i18n import translator

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    page = SelectPackagePage()
    page.resize(900, 700)
    page.show()
    app.processEvents()

    # Short 1-line note
    rel_short = {
        "tag_name": "v1",
        "name": "v1",
        "body": "Ubwekeshapo BELENI INE.md",
        "download_url": "https://example.com/rom.zip",
        "rom_variants": [],
    }
    page._on_releases_loaded([rel_short], "")
    app.processEvents()
    page._release_list.setCurrentRow(0)
    app.processEvents()

    assert page._notes.sizeHint().height() <= 60
    assert page._notes.height() <= 70

    # Ensure translate link is visible and adjacent
    page._translate_label.setVisible(True)
    page._notes_group.layout().activate()
    app.processEvents()
    gap = page._translate_label.geometry().top() - page._notes.geometry().bottom()
    assert 0 <= gap <= 10, f"Translation link should hug release notes, got gap={gap}"

    # Long release notes
    rel_long = {
        "tag_name": "v2",
        "name": "v2",
        "body": "\n\n".join(f"Paragraph {i}: detailed notes about change" for i in range(20)),
        "download_url": "https://example.com/rom.zip",
        "rom_variants": [],
    }
    from PySide6.QtCore import Qt
    page._on_releases_loaded([rel_short, rel_long], "")
    app.processEvents()
    for r in range(page._release_list.count()):
        if page._release_list.item(r).data(Qt.UserRole).get("tag_name") == "v2":
            page._release_list.setCurrentRow(r)
            break
    app.processEvents()

    # Long copy is clamped to five lines: the notes scroll inside their card
    # instead of making the window taller than the screen.
    from src.ui.select_page import RELEASE_NOTES_MAX_LINES, _RELEASE_NOTES_MAX_PX

    assert page._notes.sizeHint().height() <= _RELEASE_NOTES_MAX_PX
    assert page._notes.sizeHint().height() >= RELEASE_NOTES_MAX_LINES * 19
    page.close()
    app.processEvents()


def test_responsive_compact_rail_and_tile_sizes():
    """MainWindow tiles cleanly across 480x600, 512x600, 760x520, and maximized sizes."""
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import (
        MainWindow,
        MINIMUM_WINDOW_WIDTH,
        _PAGE_FLASH,
        _PAGE_SELECT,
        _PAGE_SETTINGS,
        _PAGE_SUPPORT,
    )
    from src.ui.sidebar import SIDEBAR_COMPACT_BREAKPOINT, SIDEBAR_COMPACT_WIDTH

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.show()
    assert _quiesce(app, w)
    restore_workers = _freeze_background_listing(w, w._select_page)
    try:
        # 480x600 compact tile
        w.resize(480, 600)
        for _ in range(8):
            app.processEvents()
        assert w.minimumWidth() == MINIMUM_WINDOW_WIDTH == 480
        assert w.width() == 480
        assert w._rail_width.compact is True
        assert w._nav_panel.width() == SIDEBAR_COMPACT_WIDTH == 56
        assert w._lang_combo.isVisible() is True

        # Header items never overlap at 480px
        if getattr(w, "_title_bar", None) is not None and getattr(w, "_brand_container", None) is not None:
            if w._brand_container.isVisible() and w._title_container.isVisible():
                assert not w._brand_container.geometry().intersects(w._title_container.geometry())

        # SelectPage stacks filters & split at 480px with no horizontal overflow
        w._nav_to_page(_PAGE_SELECT)
        for _ in range(8):
            app.processEvents()
        sp = w._select_page
        assert sp._filter_wide_mode is False
        assert sp._split_stacked_mode is True
        assert sp._scroll.horizontalScrollBar().maximum() == 0
        assert sp._install_from_file_link.wordWrap() is True
        assert sp._install_btn.minimumWidth() == 0

        # SettingsPage fits at 480px with no horizontal overflow or rigid 640/240 floors
        w._nav_to_page(_PAGE_SETTINGS)
        for _ in range(8):
            app.processEvents()
        setp = w._settings_page
        assert setp._method_combo.minimumWidth() == 0
        assert setp._sp_auth_value.minimumWidth() == 0
        assert setp._settings_scroll.horizontalScrollBar().maximum() == 0

        # SupportPage (including crypto drawer) fits inside page width at 480px
        w._nav_to_page(_PAGE_SUPPORT)
        for _ in range(8):
            app.processEvents()
        sup = w._support_page
        sup._toggle_crypto_drawer()
        for _ in range(6):
            app.processEvents()
        assert sup._card.width() <= sup.width()
        sup._toggle_crypto_drawer()

        # FlashPage stays within 480px bounds (including stop question and keep-data combo)
        w._nav_to_page(_PAGE_FLASH)
        fp = w._flash_page
        assert fp._keep_data_choice.minimumWidth() == 0
        fp.show_flashing()
        fp.prompt_stop("Are you sure you want to stop installing Rockbox?", on_continue=lambda: None)
        for _ in range(8):
            app.processEvents()
        assert fp._progress_card.width() <= fp.width()
        assert fp._stop_question.width() <= 380
        fp._stop_back.click()
        for _ in range(4):
            app.processEvents()
        w._reset_after_run()

        # 512x600 stays in compact icon-rail mode
        w.resize(512, 600)
        for _ in range(8):
            app.processEvents()
        assert w.width() == 512
        assert w._rail_width.compact is True
        assert w._nav_panel.width() == SIDEBAR_COMPACT_WIDTH

        # 760x520 restores full sidebar and wide SelectPage layout
        w.resize(760, 520)
        for _ in range(8):
            app.processEvents()
        assert w.width() >= SIDEBAR_COMPACT_BREAKPOINT
        assert w._rail_width.compact is False
        assert w._nav_panel.width() > SIDEBAR_COMPACT_WIDTH
        assert sp._filter_wide_mode is True
        assert sp._split_stacked_mode is False

        # Maximized window preserves wide rail and clean layout
        w.showMaximized()
        for _ in range(8):
            app.processEvents()
        assert w._rail_width.compact is False
        assert w.width() >= 760
        w.showNormal()
        for _ in range(4):
            app.processEvents()
    finally:
        w._settings_page._cb_hide_donations.setChecked(True)
        restore_workers()
        w._force_quit = True
        w.close()
        app.processEvents()


def test_sidebar_seam_and_credits_alignment_across_locales():
    """Sidebar, brand header, Credits / Thanks, and status bar align with zero gap."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from src.i18n import translator
    from src.ui.main_window import MainWindow, apply_interface_direction

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.resize(920, 620)
    w.show()
    assert _quiesce(app, w)
    restore_workers = _freeze_background_listing(w, w._select_page)
    try:
        for lang in ("en", "br", "de", "fr", "ja", "ar"):
            translator().set_language(lang)
            apply_interface_direction(app)
            w._retranslate_all()
            for _ in range(6):
                app.processEvents()
            nav = w._nav_panel
            cc = w._content_col
            if app.layoutDirection() == Qt.LayoutDirection.RightToLeft:
                assert nav.x() == cc.x() + cc.width(), (lang, nav.geometry(), cc.geometry())
            else:
                assert cc.x() == nav.x() + nav.width(), (lang, nav.geometry(), cc.geometry())
            assert nav.isAncestorOf(w._credits_btn)
            assert cc.isAncestorOf(w.statusBar())
            assert w._credits_btn.y() == w.statusBar().y()
            assert w._credits_btn.height() == w.statusBar().height()
            if hasattr(w, "_brand_container") and w._brand_container.isVisible():
                assert nav.isAncestorOf(w._brand_container) or (
                    getattr(w, "_brand_slot", None) is not None
                    and w._brand_slot.width() == nav.width()
                )
    finally:
        translator().set_language("en")
        apply_interface_direction(app)
        restore_workers()
        w._force_quit = True
        w.close()
        app.processEvents()


def test_firmware_details_header_action_buttons(monkeypatch):
    """Bug, conditional Chat ('Get help'), Website, and Author buttons wire to open_browser."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from src.catalog import FirmwarePackage

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    page = SelectPackagePage()
    pkg_with_chat = FirmwarePackage(
        "rondo-y1",
        "Rondo",
        "Y1",
        "jarvissax/rondo",
        "rom.zip",
        www_url="https://jarvissax.github.io/rondo/",
        chat_url="https://discord.gg/example",
        author="jarvissax",
        author_url="https://github.com/jarvissax",
    )
    page._set_details_header({"tag_name": "v1.0"}, pkg_with_chat)
    assert not page._details_bug_btn.isHidden()
    assert not page._details_chat_btn.isHidden()
    assert not page._details_site_btn.isHidden()
    assert not page._details_author_btn.isHidden()
    assert page._details_chat_btn.toolTip() == "Get help"
    assert page._details_chat_btn.accessibleName() == "Get help"
    for btn in (
        page._details_bug_btn,
        page._details_chat_btn,
        page._details_site_btn,
        page._details_author_btn,
    ):
        assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor
        assert btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert btn.accessibleName()

    opened = []
    monkeypatch.setattr("src.ui.select_page.open_browser", lambda u: opened.append(u))
    page._details_bug_btn.click()
    page._details_chat_btn.click()
    page._details_site_btn.click()
    page._details_author_btn.click()
    assert opened == [
        "https://github.com/jarvissax/rondo/issues",
        "https://discord.gg/example",
        "https://jarvissax.github.io/rondo/",
        "https://github.com/jarvissax",
    ]

    pkg_no_chat = FirmwarePackage(
        "rockbox-y1",
        "Rockbox",
        "Y1",
        "y1-community/rockbox",
        "rom.zip",
        post_install="https://github.com/y1-community/rockbox/blob/main/README.md",
        author="y1-community",
    )
    page._set_details_header({"tag_name": "v2.0"}, pkg_no_chat)
    assert page._details_chat_btn.isHidden()
    assert page._details_site_btn._url == "https://github.com/y1-community/rockbox"

    # Bare firmware with no repo and no URLs hides all 4 action icons.
    pkg_empty = FirmwarePackage("local-empty", "Local FW", "Y1", "", "rom.zip")
    page._set_details_header({"tag_name": "v0.1"}, pkg_empty)
    for btn in (
        page._details_bug_btn,
        page._details_chat_btn,
        page._details_site_btn,
        page._details_author_btn,
    ):
        assert btn.isHidden()
        assert btn._url == ""
        assert btn.toolTip() == ""
        assert btn.accessibleName() == ""

    # Website-only firmware shows only website; non-HTTP chat URL stays hidden.
    pkg_site_only = FirmwarePackage(
        "site-only",
        "Site Only",
        "Y1",
        "",
        "rom.zip",
        www_url="https://example.org/fw/",
        chat_url="javascript:alert(1)",
    )
    page._set_details_header({"tag_name": "v0.2"}, pkg_site_only)
    assert page._details_bug_btn.isHidden()
    assert page._details_chat_btn.isHidden()
    assert not page._details_site_btn.isHidden()
    assert page._details_site_btn._url == "https://example.org/fw/"
    assert page._details_author_btn.isHidden()

    # None package (e.g. cleared/local selection) hides all 4 action icons.
    page._set_details_header({"tag_name": "local"}, None)
    for btn in (
        page._details_bug_btn,
        page._details_chat_btn,
        page._details_site_btn,
        page._details_author_btn,
    ):
        assert btn.isHidden()
    page.close()
    app.processEvents()


def test_macos_settings_chrome_about_override_and_nav_pill():
    """macOS hides sidebar brand, wires AboutRole override, and syncs `< | >` pill."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow, _PAGE_FLASH, _PAGE_SELECT, _PAGE_SUPPORT

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    w = MainWindow()
    w.resize(920, 620)
    w.show()
    assert _quiesce(app, w)
    restore_workers = _freeze_background_listing(w, w._select_page)
    try:
        if sys.platform == "darwin":
            assert w._brand_container.isHidden()
            assert not w._nav_panel.isAncestorOf(w._brand_container)
            assert w._about_action.menuRole() == QAction.MenuRole.AboutRole
            assert w._about_action.text() == "About Innioasis Updater"

            # About action opens Support Us even when donations are disabled.
            w._settings_page._cb_hide_donations.setChecked(False)
            app.processEvents()
            w._about_action.trigger()
            app.processEvents()
            assert w._stack.currentIndex() == _PAGE_SUPPORT

            # Segmented `< | >` pill hidden on non-install pages.
            w._nav_to_page(_PAGE_SELECT)
            app.processEvents()
            assert w._nav_pill.isHidden()

            # Shown and synced on FlashPage when Back/Next are visible.
            called = []
            w._flash_page.nav_controls_state = lambda: {
                "back_visible": True,
                "back_enabled": True,
                "next_visible": True,
                "next_enabled": False,
                "back_tooltip": "Go back to the previous step",
                "next_tooltip": "Continue to the next step",
            }
            w._flash_page.trigger_back = lambda: called.append("back")
            w._flash_page.trigger_next = lambda: called.append("next")
            w._nav_to_page(_PAGE_FLASH)
            w._sync_nav_segment_pill()
            app.processEvents()
            assert not w._nav_pill.isHidden()
            assert w._nav_pill._back_btn.isEnabled() is True
            assert w._nav_pill._next_btn.isEnabled() is False
            assert w._select_page._title.alignment() & Qt.AlignmentFlag.AlignLeft
            w._nav_pill._back_btn.click()
            w._nav_pill._next_btn.click()
            assert called == ["back"]
    finally:
        w._settings_page._cb_hide_donations.setChecked(True)
        restore_workers()
        w._force_quit = True
        w.close()
        app.processEvents()

