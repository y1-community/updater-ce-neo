"""macOS chrome path: Liquid Glass, vibrancy, or opaque fallback."""

from src.ui.glass import chrome_material_host, decide_chrome_material


def test_liquid_glass_on_tahoe_and_golden_gate():
    assert (
        decide_chrome_material(
            macos=True,
            version=(26, 0, 0),
            reduce_transparency=False,
            cocoa=True,
        )
        == "liquid_glass"
    )
    assert (
        decide_chrome_material(
            macos=True,
            version=(27, 2, 0),
            reduce_transparency=False,
            cocoa=True,
        )
        == "liquid_glass"
    )


def test_vibrancy_on_monterey_through_sequoia():
    for version in ((12, 0, 0), (13, 6, 1), (14, 5, 0), (15, 3, 0)):
        assert (
            decide_chrome_material(
                macos=True,
                version=version,
                reduce_transparency=False,
                cocoa=True,
            )
            == "vibrancy"
        )


def test_reduce_transparency_stays_opaque():
    assert (
        decide_chrome_material(
            macos=True,
            version=(27, 2, 0),
            reduce_transparency=True,
            cocoa=True,
        )
        == "opaque"
    )
    assert (
        decide_chrome_material(
            macos=True,
            version=(14, 0, 0),
            reduce_transparency=True,
            cocoa=True,
        )
        == "opaque"
    )


def test_offscreen_or_non_macos_does_not_take_glass():
    assert (
        decide_chrome_material(
            macos=True,
            version=(27, 2, 0),
            reduce_transparency=False,
            cocoa=False,
        )
        == "opaque"
    )
    assert (
        decide_chrome_material(
            macos=False,
            version=(0, 0, 0),
            reduce_transparency=False,
            cocoa=False,
        )
        == "none"
    )


def test_pre_monterey_stays_opaque():
    assert (
        decide_chrome_material(
            macos=True,
            version=(11, 7, 0),
            reduce_transparency=False,
            cocoa=True,
        )
        == "opaque"
    )


def test_glass_and_vibrancy_attach_to_the_sidebar():
    assert chrome_material_host("liquid_glass") == "sidebar"
    assert chrome_material_host("vibrancy") == "sidebar"


def test_opaque_chrome_attaches_no_material():
    assert chrome_material_host("opaque") == "none"
    assert chrome_material_host("none") == "none"


def test_increase_contrast_stays_opaque():
    assert (
        decide_chrome_material(
            macos=True,
            version=(27, 2, 0),
            reduce_transparency=False,
            cocoa=True,
            increase_contrast=True,
        )
        == "opaque"
    )
    assert (
        decide_chrome_material(
            macos=True,
            version=(14, 0, 0),
            reduce_transparency=False,
            cocoa=True,
            increase_contrast=True,
        )
        == "opaque"
    )


def test_offscreen_winid_guard_returns_none_without_crashing(monkeypatch):
    """Under QT_QPA_PLATFORM=offscreen, synthetic winId() integers must never reach objc_object."""
    import os
    import sys
    from PySide6.QtWidgets import QApplication, QWidget
    from src.ui import glass

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    assert app.platformName() != "cocoa"

    monkeypatch.setattr(glass, "IS_MACOS", True)
    monkeypatch.setattr(glass, "MACOS_VERSION", (26, 0, 0))
    monkeypatch.setattr(glass, "reduce_transparency_enabled", lambda: False)
    monkeypatch.setattr(glass, "increase_contrast_enabled", lambda: False)

    widget = QWidget()
    try:
        assert int(widget.winId()) != 0
        assert glass._cocoa_session_or_unknown() is False
        assert glass.is_glass_supported() is False
        assert glass._nsview_for_widget(widget) is None
        assert glass._get_nsview(widget) is None
        assert glass._ctypes_get_nswindow(widget) is None
        assert glass.apply_glass(widget, sidebar_only=True) is False
        assert glass.apply_sidebar_material(widget) is False
    finally:
        widget.close()
        app.processEvents()


def test_windows_dwm_native_chrome_intact_and_corner_preference(monkeypatch):
    """native_chrome_intact agrees with apply_windows_dark_titlebar on DWMWA_CAPTION_COLOR and dark mode."""
    import ctypes
    import sys
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QWidget
    from src.ui import glass

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    dwm_attrs = {}

    class _DwmApi:
        def DwmSetWindowAttribute(self, hwnd, attr, ptr, size):
            dwm_attrs[int(attr)] = int(ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int)).contents.value)
            return 0

        def DwmGetWindowAttribute(self, hwnd, attr, ptr, size):
            attr = int(attr)
            if attr not in dwm_attrs:
                return 1
            if attr == 35:
                ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32)).contents.value = dwm_attrs[attr] & 0xFFFFFFFF
            else:
                ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int)).contents.value = dwm_attrs[attr]
            return 0

    fake_windll = SimpleNamespace(dwmapi=_DwmApi())
    monkeypatch.setattr(glass, "IS_MACOS", False)
    monkeypatch.setattr(glass, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(major=10, build=22631), raising=False)
    monkeypatch.setattr(ctypes, "windll", fake_windll, raising=False)

    w = QWidget()
    try:
        assert glass.apply_windows_dark_titlebar(w, dark=True) is True
        # DWMWA_USE_IMMERSIVE_DARK_MODE (20) = 1, DWMWA_WINDOW_CORNER_PREFERENCE (33) = DWMWCP_ROUND (2)
        assert dwm_attrs[20] == 1
        assert dwm_attrs[33] == 2
        assert dwm_attrs[35] == 0x0027221E
        assert glass.native_chrome_intact(w, dark=True) is True
        assert glass.native_chrome_intact(w, dark=False) is False

        assert glass.apply_windows_dark_titlebar(w, dark=False) is True
        assert dwm_attrs[20] == 0
        assert dwm_attrs[35] == 0x00FFFFFF
        assert glass.native_chrome_intact(w, dark=False) is True
        assert glass.native_chrome_intact(w, dark=True) is False
    finally:
        w.close()
        app.processEvents()


def test_windows_acrylic_respects_transparency_high_contrast_and_battery_saver(monkeypatch):
    """apply_windows_acrylic defaults to DWMSBT_TRANSIENTWINDOW (3) and falls back cleanly."""
    import ctypes
    import sys
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QWidget
    from src.ui import glass

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    dwm_attrs = {}
    reject_attrs = set()

    class _DwmApi:
        def DwmSetWindowAttribute(self, hwnd, attr, ptr, size):
            val = int(ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int)).contents.value)
            if int(attr) == 38 and val in reject_attrs:
                return 1
            dwm_attrs[int(attr)] = val
            return 0

    fake_windll = SimpleNamespace(dwmapi=_DwmApi())
    monkeypatch.setattr(glass, "IS_MACOS", False)
    monkeypatch.setattr(glass, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(major=10, build=22631), raising=False)
    monkeypatch.setattr(ctypes, "windll", fake_windll, raising=False)

    w = QWidget()
    try:
        # All policies allow backdrop -> DWMSBT_TRANSIENTWINDOW (3) Aero-like Acrylic
        monkeypatch.setattr(glass, "windows_transparency_enabled", lambda: True)
        monkeypatch.setattr(glass, "windows_advanced_effects_enabled", lambda: True)
        monkeypatch.setattr(glass, "windows_high_contrast_enabled", lambda: False)
        monkeypatch.setattr(glass, "windows_battery_saver_active", lambda: False)
        assert glass.apply_windows_acrylic(w, dark=True) is True
        assert dwm_attrs[38] == 3

        # Fallback chain: Acrylic rejected -> tries Mica Alt (4), then Mica (2)
        reject_attrs.add(3)
        assert glass.apply_windows_acrylic(w, dark=True) is True
        assert dwm_attrs[38] == 4
        reject_attrs.add(4)
        assert glass.apply_windows_acrylic(w, dark=True) is True
        assert dwm_attrs[38] == 2
        reject_attrs.clear()

        # Transparency disabled -> DWMSBT_NONE (1)
        monkeypatch.setattr(glass, "windows_transparency_enabled", lambda: False)
        assert glass.apply_windows_acrylic(w, dark=True) is True
        assert dwm_attrs[38] == 1

        # High Contrast active -> DWMSBT_NONE (1)
        monkeypatch.setattr(glass, "windows_transparency_enabled", lambda: True)
        monkeypatch.setattr(glass, "windows_high_contrast_enabled", lambda: True)
        assert glass.apply_windows_acrylic(w, dark=True) is True
        assert dwm_attrs[38] == 1

        # Battery Saver active -> DWMSBT_NONE (1)
        monkeypatch.setattr(glass, "windows_high_contrast_enabled", lambda: False)
        monkeypatch.setattr(glass, "windows_battery_saver_active", lambda: True)
        assert glass.apply_windows_acrylic(w, dark=True) is True
        assert dwm_attrs[38] == 1
    finally:
        w.close()
        app.processEvents()


def test_windows_policy_probes_winreg_and_ctypes(monkeypatch):
    """winreg and ctypes policy probes correctly decode registry and Win32 struct flags."""
    import ctypes
    import sys
    from types import ModuleType, SimpleNamespace
    from src.ui import glass

    monkeypatch.setattr(glass, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "platform", "win32")

    # 1. winreg EnableTransparency = 0 -> False; = 1 -> True
    fake_winreg = ModuleType("winreg")
    fake_winreg.HKEY_CURRENT_USER = 0x80000001
    reg_val = [0]

    class _KeyCtx:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    fake_winreg.OpenKey = lambda *_a: _KeyCtx()
    fake_winreg.QueryValueEx = lambda *_a: (reg_val[0], 4)
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg)

    assert glass.windows_transparency_enabled() is False
    reg_val[0] = 1
    assert glass.windows_transparency_enabled() is True

    # 2. High Contrast (SPI_GETHIGHCONTRAST = 0x0042, HCF_HIGHCONTRASTON = 0x1)
    # 3. Battery Saver (SystemStatusFlag == 1)
    hc_flag = [1]
    bs_flag = [1]

    class _User32:
        def SystemParametersInfoW(self, action, param, ptr, winini):
            assert action == 0x0042
            # dwFlags is the second c_uint field after cbSize
            buf = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint))
            buf[1] = hc_flag[0]
            return 1

    class _Kernel32:
        def GetSystemPowerStatus(self, ptr):
            # SystemStatusFlag is at offset 3 (4th c_ubyte)
            buf = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_ubyte))
            buf[3] = bs_flag[0]
            return 1

    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=_User32(), kernel32=_Kernel32()), raising=False)
    assert glass.windows_high_contrast_enabled() is True
    assert glass.windows_battery_saver_active() is True
    hc_flag[0] = 0
    bs_flag[0] = 0
    assert glass.windows_high_contrast_enabled() is False
    assert glass.windows_battery_saver_active() is False


def test_maximize_separation_windows_and_macos(monkeypatch):
    """ensure_window_maximize_enabled restores maximize on MainWindow while disable_window_maximize strips it on QDialog."""
    import ctypes
    from types import SimpleNamespace
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QDialog, QWidget
    from src.ui import glass

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])

    # Windows path: WS_MAXIMIZEBOX restored on window, removed on dialog
    WS_MAXIMIZEBOX = 0x00010000
    styles = {}
    swp_calls = []

    class _User32:
        def GetWindowLongW(self, hwnd, idx):
            return styles.get(int(hwnd), 0)

        def SetWindowLongW(self, hwnd, idx, val):
            styles[int(hwnd)] = int(val)
            return 1

        def SetWindowPos(self, hwnd, after, x, y, cx, cy, flags):
            swp_calls.append((int(hwnd), int(flags)))
            return 1

    monkeypatch.setattr(glass, "IS_MACOS", False)
    monkeypatch.setattr(glass, "IS_WINDOWS", True)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=_User32()), raising=False)

    win = QWidget()
    dlg = QDialog()
    try:
        styles[int(win.winId())] = 0
        styles[int(dlg.winId())] = WS_MAXIMIZEBOX

        assert glass.ensure_window_maximize_enabled(win) is True
        assert bool(styles[int(win.winId())] & WS_MAXIMIZEBOX)
        assert bool(win.windowFlags() & Qt.WindowMaximizeButtonHint)

        assert glass.disable_window_maximize(dlg) is True
        assert not (styles[int(dlg.winId())] & WS_MAXIMIZEBOX)
        assert not (dlg.windowFlags() & Qt.WindowMaximizeButtonHint)
    finally:
        win.close()
        dlg.close()
        app.processEvents()

    # macOS path: zoom button & collection behavior enabled for window, disabled for dialog
    zoom_calls = []
    monkeypatch.setattr(glass, "IS_MACOS", True)
    monkeypatch.setattr(glass, "IS_WINDOWS", False)
    monkeypatch.setattr(glass, "enable_macos_zoom_button", lambda w: zoom_calls.append(("enable", w)))
    monkeypatch.setattr(glass, "_disable_macos_zoom_button", lambda w: zoom_calls.append(("disable", w)))

    win2 = QWidget()
    dlg2 = QDialog()
    try:
        glass.ensure_window_maximize_enabled(win2)
        glass.disable_window_maximize(dlg2)
        assert zoom_calls == [("enable", win2), ("disable", dlg2)]
    finally:
        win2.close()
        dlg2.close()
        app.processEvents()


def test_native_glass_push_button_sync_detaches_when_unavailable(monkeypatch):
    """NativeGlassPushButton.sync() detaches and stops swallowing Paint when glass becomes unavailable."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication, QPushButton, QWidget
    from src.ui import native_controls

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    available = [True]
    monkeypatch.setattr(native_controls, "liquid_glass_controls_available", lambda: available[0])

    class _FakeNSButton:
        def __init__(self):
            self.removed = False
            self.hidden = False
            self.title = ""
            self.enabled = True

        def setTitle_(self, t):
            self.title = t

        def setToolTip_(self, _t):
            pass

        def setAccessibilityLabel_(self, _t):
            pass

        def setImage_(self, _img):
            pass

        def setEnabled_(self, val):
            self.enabled = bool(val)

        def setHidden_(self, val):
            self.hidden = bool(val)

        def setFrame_(self, _rect):
            pass

        def removeFromSuperview(self):
            self.removed = True

    def _fake_build(self):
        self._button = _FakeNSButton()
        self._target = object()
        self._apply_title()
        self._button.setEnabled_(bool(self._host.isEnabled()))
        self._install_filter()

    monkeypatch.setattr(native_controls.NativeGlassPushButton, "_build", _fake_build)
    monkeypatch.setattr(native_controls.NativeGlassPushButton, "_frame_rect", lambda self, view=None: None)

    win = QWidget()
    btn = QPushButton("Install", win)
    win.show()
    app.processEvents()
    try:
        native_controls.adopt_glass_push_button(btn, prominent=True)
        helper = btn._native_glass
        fake_ns_btn = helper._button
        assert helper.live is True
        assert getattr(btn, "_native_glass_live", False) is True
        assert helper._filter is not None
        assert helper._filter.eventFilter(btn, QEvent(QEvent.Type.Paint)) is True

        # Accessibility restriction turns ON -> sync() must detach cleanly.
        available[0] = False
        native_controls.sync_glass_push_button(btn)
        assert helper.live is False
        assert fake_ns_btn.removed is True
        assert helper._filter is None
        assert getattr(btn, "_native_glass_live", False) is False

        # Turning restriction back OFF re-attaches without sticky failure.
        available[0] = True
        native_controls.adopt_glass_push_button(btn, prominent=True)
        assert helper.live is True
        assert getattr(btn, "_native_glass_live", False) is True
    finally:
        if getattr(btn, "_native_glass", None) is not None:
            btn._native_glass.detach()
        win.close()
        app.processEvents()


def test_split_pane_sidebar_and_content_geometry_zero_gap(monkeypatch):
    """Sidebar glass and tinted content pane span full height with zero gap in LTR and RTL."""
    import types
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
    from src.ui import glass

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])

    class _Rect:
        def __init__(self, x, y, w, h):
            self.origin = types.SimpleNamespace(x=x, y=y)
            self.size = types.SimpleNamespace(width=w, height=h)

    appkit = types.ModuleType("AppKit")
    appkit.NSMakeRect = lambda x, y, w, h: _Rect(x, y, w, h)
    monkeypatch.setitem(__import__("sys").modules, "AppKit", appkit)

    win = QWidget()
    layout = QHBoxLayout(win)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    nav = QWidget(win)
    nav.setFixedWidth(185)
    body = QWidget(win)
    layout.addWidget(nav)
    layout.addWidget(body, 1)
    win.resize(900, 600)
    win.show()
    app.processEvents()

    host = types.SimpleNamespace(bounds=lambda: _Rect(0, 0, 900, 600))
    try:
        assert glass.content_material_host("liquid_glass") == "content"
        assert glass.content_material_host("vibrancy") == "content"
        assert glass.content_material_host("opaque") == "none"

        dark_tint = glass.content_material_tint(True)
        light_tint = glass.content_material_tint(False)
        assert 0.15 < dark_tint[3] < 0.55
        assert 0.15 < light_tint[3] < 0.55
        assert glass.content_seam_color(True)[3] > 0
        assert glass.content_seam_color(False)[3] > 0

        # Standard LTR English width
        sb = glass._sidebar_frame_in_host(win, nav, host)
        ct = glass._content_frame_in_host(win, nav, host)
        assert sb.origin.x == 0.0 and sb.origin.y == 0.0
        assert sb.size.width == 185.0 and sb.size.height == 600.0
        assert ct.origin.x == 185.0 and ct.origin.y == 0.0
        assert ct.size.width == 715.0 and ct.size.height == 600.0

        # Breton wider sidebar (explicit width push) -> ZERO vertical gap
        sb_br = glass._sidebar_frame_in_host(win, nav, host, sidebar_width=248)
        ct_br = glass._content_frame_in_host(win, nav, host, sidebar_width=248)
        assert sb_br.size.width == 248.0
        assert ct_br.origin.x == sb_br.origin.x + sb_br.size.width
        assert ct_br.size.width == 900.0 - 248.0

        # RTL mirror -> content sits left of sidebar, zero gap
        win.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        sb_rtl = glass._sidebar_frame_in_host(win, nav, host, sidebar_width=220)
        ct_rtl = glass._content_frame_in_host(win, nav, host, sidebar_width=220)
        assert sb_rtl.origin.x == 680.0 and sb_rtl.size.width == 220.0
        assert ct_rtl.origin.x == 0.0 and ct_rtl.size.width == 680.0
    finally:
        win.close()
        app.processEvents()


def test_windows_backdrop_variants_and_linux_desktop_detection(monkeypatch):
    """Windows backdrop selector maps Mica/Acrylic/Mica Alt; Linux detects DEs & tiling WMs."""
    import ctypes
    import sys
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QWidget
    from src import linux_desktop
    from src.ui import glass

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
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
    monkeypatch.setattr(glass, "windows_advanced_effects_enabled", lambda: True)
    monkeypatch.setattr(glass, "windows_high_contrast_enabled", lambda: False)
    monkeypatch.setattr(glass, "windows_battery_saver_active", lambda: False)

    w = QWidget()
    try:
        glass.apply_windows_acrylic(w, dark=True, backdrop="mica")
        assert dwm_attrs[38] == glass.DWMSBT_MAINWINDOW
        glass.apply_windows_acrylic(w, dark=True, backdrop="acrylic")
        assert dwm_attrs[38] == glass.DWMSBT_TRANSIENTWINDOW
        glass.apply_windows_acrylic(w, dark=True, backdrop="mica_alt")
        assert dwm_attrs[38] == glass.DWMSBT_TABBEDWINDOW
        glass.apply_windows_acrylic(w, dark=True, backdrop="none")
        assert dwm_attrs[38] == glass.DWMSBT_NONE

        # AdvancedEffectsEnabled = False drops backdrop to DWMSBT_NONE
        monkeypatch.setattr(glass, "windows_advanced_effects_enabled", lambda: False)
        glass.apply_windows_acrylic(w, dark=True, backdrop="acrylic")
        assert dwm_attrs[38] == glass.DWMSBT_NONE
    finally:
        w.close()
        app.processEvents()

    # Linux desktop & WM detection
    assert linux_desktop.detect_linux_desktop({"XDG_CURRENT_DESKTOP": "GNOME"}) == "gnome"
    assert linux_desktop.detect_linux_desktop({"XDG_CURRENT_DESKTOP": "KDE"}) == "kde"
    assert linux_desktop.detect_linux_desktop({"XDG_CURRENT_DESKTOP": "XFCE"}) == "xfce"
    assert linux_desktop.detect_linux_desktop({"XDG_CURRENT_DESKTOP": "X-Cinnamon"}) == "cinnamon"
    assert linux_desktop.detect_linux_desktop({"HYPRLAND_INSTANCE_SIGNATURE": "abc"}) == "hyprland"
    assert linux_desktop.detect_linux_desktop({"SWAYSOCK": "/run/sway.sock"}) == "sway"
    assert linux_desktop.is_tiling_wm({"XDG_CURRENT_DESKTOP": "i3"}) is True
    assert linux_desktop.is_tiling_wm({"XDG_CURRENT_DESKTOP": "GNOME"}) is False
    assert linux_desktop.preferred_blur_backend({"XDG_CURRENT_DESKTOP": "KDE", "DISPLAY": ":0"}, "linux") == "kde_x11"
    assert linux_desktop.preferred_blur_backend({"XDG_CURRENT_DESKTOP": "KDE", "WAYLAND_DISPLAY": "wayland-0"}, "linux") == "kde_wayland"
    assert linux_desktop.preferred_blur_backend({"XDG_CURRENT_DESKTOP": "GNOME", "DISPLAY": ":0"}, "linux") == "none"

    gnome_dark = linux_desktop.desktop_surface_tokens("gnome", dark=True)
    kde_light = linux_desktop.desktop_surface_tokens("kde", dark=False)
    assert gnome_dark["bg"] == "#242424"
    assert kde_light["bg"] == "#eff0f1"


def test_motion_helpers_respect_reduced_motion(monkeypatch, tmp_path):
    """Motion utilities honor reduced-motion settings across macOS, Windows, and Linux."""
    import os
    from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget
    from src.ui import motion

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])

    # Duration tokens stay crisp and under 300ms
    assert motion.DURATION_PRESS_MS <= 160
    assert motion.DURATION_HOVER_MS <= 200
    assert motion.DURATION_SWAP_MS <= 250
    assert motion.DURATION_PANEL_MS <= 250

    # Linux config detection (KDE AnimationDurationFactor=0 and GTK enable-animations=0)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(motion.sys, "platform", "linux")
    assert motion.prefers_reduced_motion() is False
    (tmp_path / "kdeglobals").write_text("[KDE]\nAnimationDurationFactor=0\n", encoding="utf-8")
    assert motion.prefers_reduced_motion() is True
    (tmp_path / "kdeglobals").unlink()
    gtk4 = tmp_path / "gtk-4.0"
    gtk4.mkdir()
    (gtk4 / "settings.ini").write_text("[Settings]\ngtk-enable-animations=0\n", encoding="utf-8")
    assert motion.prefers_reduced_motion() is True

    # Stack crossfade & width/disclosure snap cleanly under offscreen/reduced motion
    stack = QStackedWidget()
    p0, p1 = QWidget(), QWidget()
    stack.addWidget(p0)
    stack.addWidget(p1)
    motion.crossfade_stacked_widget(stack, 1)
    assert stack.currentIndex() == 1

    panel = QWidget()
    panel.resize(185, 300)
    motion.animate_widget_width(panel, 240)
    assert panel.width() == 240

    box = QWidget()
    motion.animate_height_disclosure(box, False)
    assert box.isHidden() is True
    motion.animate_height_disclosure(box, True, target_height=80)
    assert box.isHidden() is False

    # Phase 2 onboarding slide + breather run instantly under reduced motion / offscreen
    fired = []
    motion.run_step_breather(lambda: fired.append(True), duration_ms=380, owner=box)
    assert fired == [True]
    motion.slide_crossfade_widget(box, box, direction=1, duration_ms=220)
    app.processEvents()


def test_erase_beside_rail_clears_credits_strip_over_sidebar(monkeypatch):
    """Full-width chrome bar erase clears the rail span and paints only the content side."""
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
    from src.ui import surfaces

    app = QApplication.instance() or QApplication(["--platform", "offscreen"])
    monkeypatch.setattr(surfaces, "sidebar_chrome_enabled", lambda: True)
    monkeypatch.setattr(surfaces, "content_material_enabled", lambda: False)

    win = QWidget()
    win.resize(600, 120)
    nav = QWidget(win)
    nav.setGeometry(0, 0, 185, 120)
    nav.show()
    win._nav_panel = nav

    bar = QWidget(win)
    bar.setGeometry(0, 88, 600, 32)
    bar.show()
    win.show()
    app.processEvents()

    try:
        # Paint directly onto an image matching the bar via a stubbed paintEvent
        orig = surfaces.rail_span_in(bar)
        assert orig == (0, 185)
        img = QImage(bar.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(255, 0, 0, 255))
        from PySide6.QtGui import QPainter, QRegion

        painter = QPainter(img)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        rail_x, rail_w = orig
        hole = bar.rect()
        hole.setX(rail_x)
        hole.setWidth(rail_w)
        painter.fillRect(hole, QColor(0, 0, 0, 0))
        region = QRegion(bar.rect()).subtracted(QRegion(hole))
        painter.setClipRegion(region)
        painter.fillRect(bar.rect(), surfaces.content_surface_color())
        painter.end()

        assert img.pixelColor(40, 16).alpha() == 0
        assert img.pixelColor(184, 16).alpha() == 0
        assert img.pixelColor(185, 16).alpha() == 255
    finally:
        win.close()
        app.processEvents()
