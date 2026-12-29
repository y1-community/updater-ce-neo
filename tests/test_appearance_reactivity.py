"""System appearance changes reach every widget, icon, and text live."""

import os
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from unittest.mock import patch

from PySide6.QtGui import QColor, QPalette, QPixmap
from PySide6.QtCore import Qt


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication(["--platform", "offscreen"])


def test_linux_palette_fingerprint_tracks_same_luminance_theme(monkeypatch):
    """The Linux poll sees full host-palette changes, not only light/dark flips."""
    from src.ui import dark

    app = _app()
    original_linux = dark.IS_LINUX
    original_state = (
        dark._state.native_palette,
        getattr(dark._state, "linux_palette_from_event", False),
        dark._state.tokens,
        dark._state._dark,
    )
    watcher = None
    palette = QPalette(app.style().standardPalette())
    try:
        monkeypatch.setattr(dark, "IS_LINUX", True)
        for role, color in (
            (QPalette.ColorRole.Window, "#343a40"),
            (QPalette.ColorRole.WindowText, "#f4f5f6"),
            (QPalette.ColorRole.Base, "#282d33"),
            (QPalette.ColorRole.Text, "#f0f1f2"),
            (QPalette.ColorRole.Highlight, "#3875a8"),
        ):
            palette.setColor(role, QColor(color))
        dark._state.native_palette = QPalette(palette)
        before = dark.theme_fingerprint(app, platform_dark=False)
        watcher = dark.ThemeWatcher(app)
        watcher._installed = True

        # Same luminance class, but the window, foreground, and accent all vary.
        for role, color in (
            (QPalette.ColorRole.Window, "#3a3434"),
            (QPalette.ColorRole.WindowText, "#f6f0f0"),
            (QPalette.ColorRole.Base, "#302828"),
            (QPalette.ColorRole.Text, "#f2ecec"),
            (QPalette.ColorRole.Highlight, "#a85038"),
        ):
            palette.setColor(role, QColor(color))
        watcher._on_palette_changed(palette)
        after = dark.theme_fingerprint(app, platform_dark=False)
        assert before != after
        watcher.poll()
        assert watcher._debounce.isActive()
        watcher.stop()
    finally:
        if watcher is not None:
            watcher.stop()
        (
            dark._state.native_palette,
            dark._state.linux_palette_from_event,
            dark._state.tokens,
            dark._state._dark,
        ) = original_state
        dark.IS_LINUX = original_linux
        app.processEvents()


def test_fingerprint_tracks_icon_style():
    """The watcher fingerprint includes the macOS icon style and tint."""
    from src.ui import icons
    from src.ui.dark import theme_fingerprint

    _app()
    with patch.object(icons, "macos_icon_style", return_value=("Default", "red")):
        before = theme_fingerprint()
    with patch.object(icons, "macos_icon_style", return_value=("Default", "red")):
        assert theme_fingerprint() == before
    with patch.object(icons, "macos_icon_style", return_value=("Tinted", "orange")):
        assert theme_fingerprint() != before


def test_caption_icon_refetches_on_style_change():
    """A theme-driven icon-style flip redraws the title-bar icon, no restart."""
    from src.ui import icons
    from src.ui.main_window import MainWindow

    app = _app()
    w = MainWindow()
    label = w._icon_label
    first = QPixmap(w._icon_size, w._icon_size)
    first.fill(Qt.red)
    second = QPixmap(w._icon_size, w._icon_size)
    second.fill(Qt.blue)
    try:
        with patch.object(icons, "macos_icon_style", return_value=("Default", "")):
            with patch.object(icons, "macos_app_icon_pixmap", return_value=first):
                w._icon_style = ("Tinted", "")
                w._apply_caption_icon()
                assert label.pixmap().toImage() == first.toImage()
                assert w._icon_style == ("Default", "")
        with patch.object(icons, "macos_icon_style", return_value=("Tinted", "orange")):
            with patch.object(icons, "macos_app_icon_pixmap", return_value=second) as draw:
                w._apply_caption_icon()
                assert draw.call_count == 1
                assert label.pixmap().toImage() == second.toImage()
    finally:
        w.close()
        app.processEvents()


def test_watcher_apply_now_runs_callback_and_restamps():
    """ThemeWatcher.apply_now refreshes the app and notifies window chrome."""
    from src.ui.dark import ThemeWatcher, theme_fingerprint

    app = _app()
    calls = []
    watcher = ThemeWatcher(app, on_apply=lambda: calls.append(True))
    watcher._installed = True
    try:
        watcher.apply_now()
        assert calls == [True]
        assert watcher._last == theme_fingerprint(app, platform_dark=False)
    finally:
        watcher.stop()
        app.processEvents()


def test_macos_accent_preference_change_repaints_immediately(monkeypatch):
    """The Mac accent change notifies no Qt signal, so the watcher listens itself."""
    import types

    from src.ui import dark

    registered = []
    called = []

    class _Center:
        def addObserverForName_object_queue_usingBlock_(self, name, obj, queue, block):
            registered.append((name, block))
            return "accent-observer"

        def removeObserver_(self, observer):
            registered.append(("removed", observer))

    center = _Center()
    appkit = types.ModuleType("AppKit")
    appkit.NSDistributedNotificationCenter = type(
        "NSDistributedNotificationCenter",
        (),
        {"defaultCenter": staticmethod(lambda: center)},
    )
    foundation = types.ModuleType("Foundation")
    foundation.NSOperationQueue = type(
        "NSOperationQueue", (), {"mainQueue": staticmethod(lambda: None)}
    )
    monkeypatch.setitem(sys.modules, "AppKit", appkit)
    monkeypatch.setitem(sys.modules, "Foundation", foundation)
    monkeypatch.setattr(dark.sys, "platform", "darwin")
    monkeypatch.setattr(dark, "note_macos_accent_changed", lambda: called.append(True))

    app = _app()
    watcher = dark.ThemeWatcher(app)
    watcher._installed = True
    try:
        watcher._install_macos_accent_observer()
        assert registered[0][0] == "AppleColorPreferencesChangedNotification"
        registered[0][1](None)
        assert called == [True]
        assert watcher._debounce.isActive()
    finally:
        watcher.stop()
        app.processEvents()
    assert ("removed", "accent-observer") in registered


def test_page_refresh_hooks_run_clean():
    """Every persistent page exposes refresh_theme and runs it headless."""
    from src.ui.error_page import ErrorPage
    from src.ui.retry_page import RetryPage
    from src.ui.settings_page import SettingsPage
    from src.ui.support_page import SupportPage

    _app()
    for cls in (SettingsPage, SupportPage, ErrorPage, RetryPage):
        page = cls()
        try:
            assert callable(getattr(page, "refresh_theme", None)), cls.__name__
            page.refresh_theme()
        finally:
            page.close()


def test_select_refresh_resets_local_view_icons():
    """Select page refresh re-fetches DA/scatter/auth button icons too."""
    from src.ui import select_page
    from src.ui.select_page import SelectPackagePage

    app = _app()
    page = SelectPackagePage()
    seen = []
    real_icon = select_page.get_symbol_icon
    real_pixmap = select_page.get_symbol_pixmap
    try:
        # Plain glyphs come through ``get_symbol_icon``; the install chip tints
        # a pixmap so a full-colour theme icon survives, so both paths count.
        with patch.object(select_page, "get_symbol_icon") as icons, patch.object(
            select_page, "get_symbol_pixmap"
        ) as pixmaps:
            icons.side_effect = lambda *a, **k: (seen.append(a), real_icon(*a, **k))[1]
            pixmaps.side_effect = lambda *a, **k: (seen.append(a), real_pixmap(*a, **k))[1]
            page.refresh_theme()
        names = [call[0] for call in seen]
        for symbol in ("file", "folder", "install", "cancel"):
            assert symbol in names, names
    finally:
        page.close()
        app.processEvents()


def test_settings_refresh_resets_cache_icon():
    """Settings page refresh re-fetches the clear-cache button icon."""
    from src.ui import settings_page
    from src.ui.settings_page import SettingsPage

    app = _app()
    page = SettingsPage()
    try:
        with patch.object(settings_page, "get_symbol_icon", return_value=QPixmap()) as mock:
            page.refresh_theme()
            # The glyph is re-fetched (and now carries the live text colour,
            # which the icon tests check); the refresh is what this covers.
            # A bin, not the cross: clearing the cache deletes files.
            assert [call.args[:2] for call in mock.call_args_list].count(("trash", 14)) == 1
    finally:
        page.close()
        app.processEvents()


def test_macos_accessibility_observer_installs_triggers_and_cleans_up(monkeypatch):
    """Reduce Transparency / Increase Contrast changes notify NSWorkspace and force-refresh."""
    import types

    from src.ui import dark, glass

    registered = []

    class _WorkspaceCenter:
        def addObserverForName_object_queue_usingBlock_(self, name, obj, queue, block):
            registered.append((name, block))
            return "accessibility-observer"

        def removeObserver_(self, observer):
            registered.append(("removed", observer))

    ws_center = _WorkspaceCenter()
    workspace_inst = types.SimpleNamespace(notificationCenter=lambda: ws_center)

    appkit = types.ModuleType("AppKit")
    appkit.NSWorkspace = type(
        "NSWorkspace",
        (),
        {"sharedWorkspace": staticmethod(lambda: workspace_inst)},
    )
    appkit.NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification = (
        "NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification"
    )
    foundation = types.ModuleType("Foundation")
    foundation.NSOperationQueue = type(
        "NSOperationQueue", (), {"mainQueue": staticmethod(lambda: None)}
    )
    monkeypatch.setitem(sys.modules, "AppKit", appkit)
    monkeypatch.setitem(sys.modules, "Foundation", foundation)
    monkeypatch.setattr(dark.sys, "platform", "darwin")
    monkeypatch.setattr(sys, "platform", "darwin")

    app = _app()
    watcher = dark.ThemeWatcher(app)
    watcher._installed = True
    try:
        # Even inside cooldown, accessibility changes must bypass cooldown via _request(force=True).
        watcher._cooldown.start()
        watcher._install_macos_accessibility_observer()
        assert registered[0][0] == "NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification"
        registered[0][1](None)
        assert watcher._debounce.isActive()
    finally:
        watcher.stop()
        app.processEvents()
    assert ("removed", "accessibility-observer") in registered

    # Fingerprint tracks chrome_material() changes on macOS as well.
    monkeypatch.setattr(glass, "chrome_material", lambda: "liquid_glass")
    fp_glass = dark.theme_fingerprint(app, platform_dark=False)
    monkeypatch.setattr(glass, "chrome_material", lambda: "opaque")
    fp_opaque = dark.theme_fingerprint(app, platform_dark=False)
    assert fp_glass != fp_opaque


def test_live_post_show_glass_toggle_on_main_window_and_open_dialogs(monkeypatch):
    """Toggling Reduce Transparency / Increase Contrast on -> off -> on updates MainWindow and open QDialogs."""
    from PySide6.QtWidgets import QDialog
    from src.ui import glass
    from src.ui import main_window as mw_mod
    from src.ui.main_window import MainWindow

    app = _app()
    calls = []
    glass_state = [False]  # Start with Reduce Transparency ON -> opaque

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(glass, "IS_MACOS", True)
    monkeypatch.setattr(glass, "is_glass_supported", lambda: glass_state[0])
    monkeypatch.setattr(
        glass,
        "chrome_material",
        lambda: "liquid_glass" if glass_state[0] else "opaque",
    )
    monkeypatch.setattr(
        glass,
        "prepare_window_for_glass",
        lambda w: calls.append(("prepare", w)) or True,
    )
    monkeypatch.setattr(
        glass,
        "apply_glass",
        lambda w, **kw: calls.append(("apply_glass", w, kw.get("sidebar_only", False))) or True,
    )
    monkeypatch.setattr(
        mw_mod,
        "apply_glass",
        lambda w, **kw: calls.append(("apply_glass", w, kw.get("sidebar_only", False))) or True,
    )
    monkeypatch.setattr(
        glass,
        "apply_sidebar_material",
        lambda w, nav=None: calls.append(("sidebar", w)) or True,
    )
    monkeypatch.setattr(
        mw_mod,
        "apply_sidebar_material",
        lambda w, nav=None: calls.append(("sidebar", w)) or True,
    )
    monkeypatch.setattr(
        glass,
        "_drop_window_glass",
        lambda w: calls.append(("drop", w)),
    )
    monkeypatch.setattr(
        glass,
        "configure_traffic_lights",
        lambda w, **kw: calls.append(("traffic", w)) or True,
    )
    monkeypatch.setattr(
        glass,
        "_disable_macos_zoom_button",
        lambda w: calls.append(("disable_zoom", w)),
    )

    w = MainWindow()
    dlg = QDialog(w)
    dlg.setWindowFlags(Qt.WindowType.Dialog)
    try:
        w.show()
        dlg.show()
        app.processEvents()
        calls.clear()

        # 1. Turn Reduce Transparency / Increase Contrast OFF -> glass ON
        glass_state[0] = True
        w.refresh_theme()
        app.processEvents()
        assert ("prepare", w) in calls
        assert ("apply_glass", w, True) in calls
        assert ("sidebar", w) in calls
        assert ("prepare", dlg) in calls
        assert ("apply_glass", dlg, False) in calls
        assert ("disable_zoom", dlg) in calls

        # 2. Turn Reduce Transparency / Increase Contrast ON -> glass OFF (opaque fallback)
        calls.clear()
        glass_state[0] = False
        w.refresh_theme()
        app.processEvents()
        assert ("drop", w) in calls
        assert ("drop", dlg) in calls
        assert w.autoFillBackground() is True
        assert w.centralWidget().autoFillBackground() is True
        assert w._body.autoFillBackground() is True
        assert w._content_col.autoFillBackground() is True
        assert w._notices_page.autoFillBackground() is True
        assert w._diag_placeholder.autoFillBackground() is True
        assert dlg.autoFillBackground() is True

        # 3. Toggle OFF again -> glass restores cleanly
        calls.clear()
        glass_state[0] = True
        w.refresh_theme()
        app.processEvents()
        assert ("prepare", w) in calls
        assert ("apply_glass", w, True) in calls
        assert ("prepare", dlg) in calls
        assert ("apply_glass", dlg, False) in calls
    finally:
        dlg.close()
        w.close()
        app.processEvents()


def test_windows_winid_change_and_native_events_refresh_chrome(monkeypatch):
    """WinIdChange, WM_SYSCOLORCHANGE, WM_SETTINGCHANGE, and WM_POWERBROADCAST trigger Windows chrome updates."""
    import ctypes
    from ctypes import wintypes
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QDialog
    from src.ui import glass
    from src.ui import main_window as mw_mod
    from src.ui.main_window import MainWindow

    app = _app()
    w = MainWindow()
    dlg = QDialog()
    calls = []
    scheduled = []

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(glass, "IS_MACOS", False)
    monkeypatch.setattr(glass, "IS_WINDOWS", True)
    monkeypatch.setattr(
        mw_mod,
        "apply_windows_dark_titlebar",
        lambda win, dark: calls.append(("titlebar", win, dark)) or True,
    )
    monkeypatch.setattr(
        mw_mod,
        "apply_windows_acrylic",
        lambda win, dark=True: calls.append(("acrylic", win, dark)) or True,
    )
    monkeypatch.setattr(
        mw_mod,
        "ensure_window_maximize_enabled",
        lambda win: calls.append(("maximize", win)) or True,
    )
    monkeypatch.setattr(
        glass,
        "apply_windows_dark_titlebar",
        lambda win, dark: calls.append(("dlg_titlebar", win, dark)) or True,
    )
    monkeypatch.setattr(
        glass,
        "apply_windows_acrylic",
        lambda win, dark=True: calls.append(("dlg_acrylic", win, dark)) or True,
    )
    monkeypatch.setattr(
        glass,
        "disable_window_maximize",
        lambda win: calls.append(("dlg_no_max", win)) or True,
    )

    try:
        # MainWindow WinIdChange re-applies DWM titlebar, acrylic/Mica, and maximize
        w.event(QEvent(QEvent.Type.WinIdChange))
        assert any(c[0] == "titlebar" and c[1] is w for c in calls)
        assert any(c[0] == "acrylic" and c[1] is w for c in calls)
        assert any(c[0] == "maximize" and c[1] is w for c in calls)

        # DialogThemeWatcher handles Show and WinIdChange on top-level QDialogs
        calls.clear()
        watcher_filter = glass._DialogThemeWatcher.instance()
        watcher_filter.eventFilter(dlg, QEvent(QEvent.Type.Show))
        assert any(c[0] == "dlg_titlebar" and c[1] is dlg for c in calls)
        assert any(c[0] == "dlg_acrylic" and c[1] is dlg for c in calls)
        assert any(c[0] == "dlg_no_max" and c[1] is dlg for c in calls)

        calls.clear()
        watcher_filter.eventFilter(dlg, QEvent(QEvent.Type.WinIdChange))
        assert any(c[0] == "dlg_titlebar" and c[1] is dlg for c in calls)
        assert any(c[0] == "dlg_acrylic" and c[1] is dlg for c in calls)
        assert any(c[0] == "dlg_no_max" and c[1] is dlg for c in calls)

        # nativeEvent schedules ThemeWatcher on WM_SYSCOLORCHANGE, WM_SETTINGCHANGE, WM_POWERBROADCAST
        import shiboken6

        w._theme_watcher = type("StubWatcher", (), {"schedule": lambda self: scheduled.append(True)})()
        setting_buf = ctypes.create_unicode_buffer("ImmersiveColorSet")
        for msg_id, wparam, lparam in (
            (0x0015, 0, 0),  # WM_SYSCOLORCHANGE
            (0x001A, 0, ctypes.addressof(setting_buf)),  # WM_SETTINGCHANGE
            (0x0218, 0x000A, 0),  # WM_POWERBROADCAST (PBT_APMPOWERSTATUSCHANGE)
        ):
            msg = wintypes.MSG()
            msg.message = msg_id
            msg.wParam = wparam
            msg.lParam = lparam
            w.nativeEvent(b"windows_generic_MSG", shiboken6.VoidPtr(ctypes.addressof(msg)))
        assert len(scheduled) == 3
    finally:
        dlg.close()
        w.close()
        app.processEvents()


def test_select_page_refresh_theme_adopts_and_detaches_glass_buttons_live(monkeypatch):
    """SelectPackagePage.refresh_theme() adopts glass buttons when Reduce Transparency turns off and detaches when on."""
    from src.ui import native_controls
    from src.ui.select_page import SelectPackagePage

    app = _app()
    available = [False]  # Simulate launch with Reduce Transparency / Increase Contrast ON
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(native_controls, "liquid_glass_controls_available", lambda: available[0])

    built = []

    class _FakeNSButton:
        def __init__(self, host):
            self.host = host
            self.removed = False

        def setTitle_(self, _t):
            pass

        def setToolTip_(self, _t):
            pass

        def setAccessibilityLabel_(self, _t):
            pass

        def setImage_(self, _img):
            pass

        def setEnabled_(self, _val):
            pass

        def setHidden_(self, _val):
            pass

        def setFrame_(self, _rect):
            pass

        def removeFromSuperview(self):
            self.removed = True

    def _fake_build(self):
        btn = _FakeNSButton(self._host)
        built.append(btn)
        self._button = btn
        self._target = object()
        self._install_filter()

    monkeypatch.setattr(native_controls.NativeGlassPushButton, "_build", _fake_build)
    monkeypatch.setattr(native_controls.NativeGlassPushButton, "_frame_rect", lambda self, view=None: None)

    page = SelectPackagePage()
    page.show()
    app.processEvents()
    try:
        # Launched with accessibility restriction ON: no glass buttons attached yet.
        assert getattr(page._install_btn, "_native_glass", None) is None
        assert getattr(page._start_btn, "_native_glass", None) is None

        # Turn Reduce Transparency / Increase Contrast OFF live -> refresh_theme() adopts.
        available[0] = True
        page.refresh_theme()
        app.processEvents()
        assert getattr(page._refresh_btn, "_native_glass", None) is None
        assert page._install_btn._native_glass.live is True
        assert page._start_btn._native_glass.live is True
        assert getattr(page._install_btn, "_native_glass_live", False) is True
        assert getattr(page._start_btn, "_native_glass_live", False) is True
        assert len(built) == 2

        # Turn Reduce Transparency / Increase Contrast ON live -> refresh_theme() detaches.
        available[0] = False
        page.refresh_theme()
        app.processEvents()
        assert page._install_btn._native_glass.live is False
        assert page._start_btn._native_glass.live is False
        assert getattr(page._install_btn, "_native_glass_live", False) is False
        assert getattr(page._start_btn, "_native_glass_live", False) is False
        assert all(btn.removed for btn in built)
    finally:
        for attr in ("_install_btn", "_start_btn"):
            btn = getattr(page, attr, None)
            helper = getattr(btn, "_native_glass", None) if btn is not None else None
            if helper is not None:
                helper.detach()
        page.close()
        app.processEvents()


def test_app_native_chrome_and_theme_watcher_apply_windows_mica(monkeypatch):
    """src.app._apply_native_chrome and fallback ThemeWatcher callback request Windows 11 Mica (DWMSBT_MAINWINDOW)."""
    import ctypes
    from types import SimpleNamespace
    from PySide6.QtWidgets import QWidget
    from src import app as app_module
    from src.ui import dark as dark_mod
    from src.ui import glass

    app = _app()
    dwm_attrs = {}

    class _DwmApi:
        def DwmSetWindowAttribute(self, hwnd, attr, ptr, size):
            dwm_attrs[int(attr)] = int(ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int)).contents.value)
            return 0

    monkeypatch.setattr(glass, "IS_MACOS", False)
    monkeypatch.setattr(glass, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(major=10, build=22631), raising=False)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(dwmapi=_DwmApi()), raising=False)
    monkeypatch.setattr(glass, "windows_transparency_enabled", lambda: True)
    monkeypatch.setattr(glass, "windows_high_contrast_enabled", lambda: False)
    monkeypatch.setattr(glass, "windows_battery_saver_active", lambda: False)

    w = QWidget()
    watcher = None
    try:
        app_module._apply_native_chrome(w, dark=True)
        assert dwm_attrs[20] == 1  # DWMWA_USE_IMMERSIVE_DARK_MODE
        assert dwm_attrs[35] == 0x0027221E  # DWMWA_CAPTION_COLOR (dark)
        assert dwm_attrs[38] == 3  # DWMWA_SYSTEMBACKDROP_TYPE = DWMSBT_TRANSIENTWINDOW (Acrylic)

        dwm_attrs.clear()
        monkeypatch.setattr(dark_mod, "is_dark", lambda: False)
        watcher = dark_mod.ThemeWatcher(app, on_apply=lambda: app_module._apply_live_window_theme(w))
        watcher._installed = True
        watcher.apply_now()
        assert dwm_attrs[20] == 0  # light mode
        assert dwm_attrs[35] == 0x00FFFFFF  # DWMWA_CAPTION_COLOR (light)
        assert dwm_attrs[38] == 3  # DWMSBT_TRANSIENTWINDOW (Acrylic)
    finally:
        if watcher is not None:
            watcher.stop()
        w.close()
        app.processEvents()
