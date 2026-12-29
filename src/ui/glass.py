"""macOS Liquid Glass & Vibrancy integration.

Targets macOS Ventura (13.0) through Golden Gate (26.0+) on both Intel (x86_64)
and Apple Silicon (arm64). Integrates ``pyqt-liquidglass`` with an in-process
PyObjC fallback and safe no-ops on Linux and Windows.
"""

from __future__ import annotations

import logging
import platform
import sys
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QDialog, QMainWindow, QWidget

logger = logging.getLogger(__name__)

IS_MACOS = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32" or platform.system() == "Windows"
ARCH = platform.machine().lower()  # 'arm64' or 'x86_64'


def get_macos_version() -> tuple[int, int, int]:
    """Return the detected macOS version as a (major, minor, patch) tuple.

    Returns (0, 0, 0) on non-macOS systems.
    """
    if not IS_MACOS:
        return (0, 0, 0)
    try:
        ver_str = platform.mac_ver()[0]
        if not ver_str:
            return (0, 0, 0)
        parts = [int(p) for p in ver_str.split(".") if p.isdigit()]
        while len(parts) < 3:
            parts.append(0)
        return (parts[0], parts[1], parts[2])
    except Exception:
        return (0, 0, 0)


MACOS_VERSION = get_macos_version()

# Compatibility checks:
# macOS 12.0 = Monterey (baseline target; Big Sur is below the bundle minimum)
# macOS 12.0 = Monterey
# macOS 13.0 = Ventura
# macOS 14.0 = Sonoma
# macOS 15.0 = Sequoia
# macOS 26.0+ = Tahoe, 27.0+ = Golden Gate (Liquid Glass introduction)
BIG_SUR_VERSION = (11, 0, 0)
MONTEREY_VERSION = (12, 0, 0)
VENTURA_VERSION = (13, 0, 0)
TAHOE_VERSION = (26, 0, 0)
GOLDEN_GATE_VERSION = (27, 0, 0)

_SIDEBAR_MATERIAL_ID = "innioasis-sidebar-material"
_CONTENT_MATERIAL_ID = "innioasis-content-material"

# Windows 11 22H2+ DWMWA_SYSTEMBACKDROP_TYPE (attribute 38) values
DWMSBT_AUTO = 0
DWMSBT_NONE = 1
DWMSBT_MAINWINDOW = 2       # Mica
DWMSBT_TRANSIENTWINDOW = 3  # Acrylic (Aero-like translucent glass)
DWMSBT_TABBEDWINDOW = 4     # Mica Alt

# Two-tier juicy translucent material behind the main content pane on macOS.
# High-glass Liquid Glass (NSGlassEffectView Regular) lives on the sidebar;
# the content pane uses NSVisualEffectMaterialSidebar with a light balanced
# scrim modeled directly on the macOS 27 System Settings sidebar so wallpaper
# colors visibly bleed through while keeping WCAG AA text legibility.
CONTENT_TINT_DARK_RGBA = (28 / 255.0, 30 / 255.0, 36 / 255.0, 0.28)
CONTENT_TINT_LIGHT_RGBA = (244 / 255.0, 246 / 255.0, 250 / 255.0, 0.34)
CONTENT_SEAM_DARK_RGBA = (1.0, 1.0, 1.0, 0.12)
CONTENT_SEAM_LIGHT_RGBA = (0.0, 0.0, 0.0, 0.10)


def content_material_tint(dark: bool) -> tuple[float, float, float, float]:
    """Normalized RGBA tint layered over the main content NSVisualEffectView."""
    return CONTENT_TINT_DARK_RGBA if dark else CONTENT_TINT_LIGHT_RGBA


def content_seam_color(dark: bool) -> tuple[float, float, float, float]:
    """Normalized RGBA 1px hairline separating sidebar glass from content."""
    return CONTENT_SEAM_DARK_RGBA if dark else CONTENT_SEAM_LIGHT_RGBA


def is_big_sur_or_newer() -> bool:
    return IS_MACOS and MACOS_VERSION >= BIG_SUR_VERSION


def is_ventura_or_newer() -> bool:
    return IS_MACOS and MACOS_VERSION >= VENTURA_VERSION


def is_tahoe_or_newer() -> bool:
    return IS_MACOS and MACOS_VERSION >= TAHOE_VERSION


def is_golden_gate_or_newer() -> bool:
    return IS_MACOS and MACOS_VERSION >= GOLDEN_GATE_VERSION


def is_liquid_glass_supported() -> bool:
    """macOS Tahoe (26.0+) and Golden Gate (27.0+) support Liquid Glass."""
    return is_tahoe_or_newer()


def is_windows_acrylic_supported() -> bool:
    """Return True if running on Windows 10 (1803+) or Windows 11 where Acrylic/Mica is supported."""
    if sys.platform != "win32" and platform.system() != "Windows":
        return False
    try:
        ver = sys.getwindowsversion()
        return ver.major >= 10 and ver.build >= 17134
    except Exception:
        return False


def reduce_transparency_enabled() -> bool:
    """True when macOS asks apps to drop translucent backgrounds."""
    if not IS_MACOS:
        return False
    try:
        from AppKit import NSWorkspace

        return bool(NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceTransparency())
    except Exception:
        return False


def increase_contrast_enabled() -> bool:
    """True when Increase Contrast would fight a custom glass chrome."""
    if not IS_MACOS:
        return False
    try:
        from AppKit import NSWorkspace

        workspace = NSWorkspace.sharedWorkspace()
        probe = getattr(workspace, "accessibilityDisplayShouldIncreaseContrast", None)
        return bool(probe()) if callable(probe) else False
    except Exception:
        return False


def is_glass_supported() -> bool:
    """Return True if running on supported macOS (macOS 12 Monterey through Golden Gate+)."""
    if not IS_MACOS:
        return False
    if reduce_transparency_enabled() or increase_contrast_enabled():
        return False
    if not is_big_sur_or_newer():
        return False
    return _cocoa_session_or_unknown()


def _is_windows() -> bool:
    """True on Windows (or when a test mocks either IS_WINDOWS or sys.platform)."""
    return bool(IS_WINDOWS or sys.platform == "win32" or platform.system() == "Windows")


def _windows_caption_color(dark: bool) -> int:
    """COLORREF (0x00BBGGRR) matching the Windows title bar fill."""
    return 0x0027221E if dark else 0x00FFFFFF


def windows_transparency_enabled() -> bool:
    """True unless Windows Personalize EnableTransparency is 0 (default True)."""
    if not _is_windows():
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "EnableTransparency")
            return bool(int(val))
    except Exception:
        return True


def windows_advanced_effects_enabled() -> bool:
    """True unless Windows Explorer AdvancedEffectsEnabled is explicitly 0."""
    if not _is_windows():
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AdvancedEffectsEnabled")
            return bool(int(val))
    except Exception:
        return True


def windows_high_contrast_enabled() -> bool:
    """True when Windows High Contrast mode (HCF_HIGHCONTRASTON) is active."""
    if not _is_windows():
        return False
    try:
        import ctypes

        class _HIGHCONTRASTW(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint),
                ("dwFlags", ctypes.c_uint),
                ("lpszDefaultScheme", ctypes.c_wchar_p),
            ]

        hc = _HIGHCONTRASTW()
        hc.cbSize = ctypes.sizeof(_HIGHCONTRASTW)
        # SPI_GETHIGHCONTRAST = 0x0042, HCF_HIGHCONTRASTON = 0x00000001
        if ctypes.windll.user32.SystemParametersInfoW(0x0042, hc.cbSize, ctypes.byref(hc), 0):
            return bool(hc.dwFlags & 0x00000001)
    except Exception:
        pass
    return False


def windows_battery_saver_active() -> bool:
    """True when Windows Energy / Battery Saver (SystemStatusFlag == 1) is active."""
    if not _is_windows():
        return False
    try:
        import ctypes

        class _SYSTEM_POWER_STATUS(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_ubyte),
                ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_uint32),
                ("BatteryFullLifeTime", ctypes.c_uint32),
            ]

        status = _SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return int(status.SystemStatusFlag) == 1
    except Exception:
        pass
    return False


def _cocoa_session_or_unknown() -> bool:
    """True when Qt is on the real Cocoa plugin, or no app exists yet."""
    try:
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is None:
            return True
        return app.platformName() == "cocoa"
    except Exception:
        return True


def decide_chrome_material(
    *,
    macos: bool,
    version: tuple[int, int, int],
    reduce_transparency: bool,
    cocoa: bool,
    increase_contrast: bool = False,
) -> str:
    """Pick the macOS chrome path from host facts.

    Returns ``none`` off macOS, ``opaque`` when Reduce Transparency or
    Increase Contrast is on or the process cannot host a material,
    ``vibrancy`` on Monterey through Sequoia, and ``liquid_glass`` on
    Tahoe / Golden Gate (macOS 26+).
    """
    if not macos:
        return "none"
    if reduce_transparency or increase_contrast or not cocoa:
        return "opaque"
    if tuple(version) < MONTEREY_VERSION:
        return "opaque"
    if tuple(version) >= TAHOE_VERSION:
        return "liquid_glass"
    return "vibrancy"


def chrome_material() -> str:
    """Live macOS chrome path: ``liquid_glass``, ``vibrancy``, ``opaque``, or ``none``."""
    return decide_chrome_material(
        macos=IS_MACOS,
        version=MACOS_VERSION,
        reduce_transparency=reduce_transparency_enabled(),
        cocoa=_cocoa_session_or_unknown() if IS_MACOS else False,
        increase_contrast=increase_contrast_enabled(),
    )


def chrome_material_host(kind: str | None = None) -> str:
    """Where the live window material is attached.

    Liquid Glass belongs on the sidebar. ``opaque`` / ``none`` attach nothing.
    """
    path = chrome_material() if kind is None else str(kind)
    if path in ("liquid_glass", "vibrancy"):
        return "sidebar"
    return "none"


def content_material_host(kind: str | None = None) -> str:
    """Where the subtle tinted translucent content material is attached."""
    path = chrome_material() if kind is None else str(kind)
    if path in ("liquid_glass", "vibrancy"):
        return "content"
    return "none"


# ---------------------------------------------------------------------------
# Liquid Glass / Vibrancy Implementation
# ---------------------------------------------------------------------------

_has_pyqt_liquidglass = False
_liquidglass_module: Any = None

if IS_MACOS:
    try:
        import pyqt_liquidglass as _lg
        _liquidglass_module = _lg
        _has_pyqt_liquidglass = True
        logger.info("Found pyqt-liquidglass library")
    except (ImportError, SyntaxError, Exception):
        logger.debug("pyqt-liquidglass not available, using native PyObjC fallback")


def prepare_window_for_glass(window: QMainWindow | QWidget) -> bool:
    """Prepare window flags and translucent attributes before window.show().

    Must be called before the window is mapped/shown on macOS.
    Safe no-op on Linux and Windows.
    """
    if not is_glass_supported():
        return False

    # Configure Qt translucent background
    window.setAttribute(Qt.WA_TranslucentBackground, True)

    # Native PyObjC preparation: configures NSWindow style mask and titlebar
    # without prematurely showing the window or replacing Qt's view.
    try:
        if _pyobjc_prepare_window(window):
            _ensure_seamless_titlebar(window)
            return True
    except Exception as e:
        logger.debug("PyObjC window preparation fallback skipped: %s", e)

    if _has_pyqt_liquidglass and hasattr(_liquidglass_module, "prepare_window_for_glass"):
        try:
            _liquidglass_module.prepare_window_for_glass(window)
            _ensure_seamless_titlebar(window)
            return True
        except Exception as e:
            logger.warning("pyqt_liquidglass.prepare_window_for_glass failed: %s", e)

    # Zero-dependency ctypes preparation fallback
    try:
        return _ctypes_prepare_window(window)
    except Exception as e:
        logger.debug("ctypes window preparation fallback skipped: %s", e)
        return False


def _cg_color(r: float, g: float, b: float, a: float):
    """Create a CoreGraphics CGColorRef without triggering PyObjCPointerWarning."""
    try:
        from Quartz import CGColorCreateGenericRGB

        return CGColorCreateGenericRGB(float(r), float(g), float(b), float(a))
    except Exception:
        import warnings
        from AppKit import NSColor

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return NSColor.colorWithSRGBRed_green_blue_alpha_(
                float(r), float(g), float(b), float(a)
            ).CGColor()


def _clear_content_layer(ns_win) -> None:
    """Stop Qt's content view and child layers from hiding the material behind it.

    ``prepare_window_for_glass`` makes the *window* transparent, but Qt's own
    ``QNSView`` stays on an opaque ``NSViewBackingLayer``. The glass effect view
    sits behind that layer, so on a fresh launch the window reads as a flat
    dark slab and every translucent card plate turns into a grey rectangle with
    square child boxes. Clearing the layers' background and opaque flag lets
    the material through without touching a single widget.
    """
    try:
        content = ns_win.contentView() if ns_win is not None else None
        if content is None:
            return

        clear_cg = _cg_color(0.0, 0.0, 0.0, 0.0)

        def _clear_view_layers(v):
            if v is None:
                return
            try:
                v.setWantsLayer_(True)
                layer = v.layer()
                if layer is not None:
                    if hasattr(layer, "setOpaque_"):
                        layer.setOpaque_(False)
                    if hasattr(layer, "setBackgroundColor_"):
                        layer.setBackgroundColor_(clear_cg)
            except Exception:
                pass
            try:
                for sub in v.subviews():
                    t_str = str(type(sub))
                    if "Glass" not in t_str and "VisualEffect" not in t_str:
                        _clear_view_layers(sub)
            except Exception:
                pass

        _clear_view_layers(content)
    except Exception:
        pass


def _ensure_seamless_titlebar(window: QMainWindow | QWidget) -> None:
    """Ensure NSWindow titlebar has no separator line and matches window glass material."""
    if not is_glass_supported():
        return
    view = _get_nsview(window)
    if view:
        try:
            ns_win = view.window()
            if ns_win:
                from AppKit import NSColor, NSWindowTitleHidden
                current_mask = ns_win.styleMask()
                # NSWindowStyleMaskFullSizeContentView = 1 << 15 (0x8000), NSWindowStyleMaskResizable = 1 << 3 (0x8)
                target_mask = current_mask | 0x8000 | 0x0008
                if (current_mask & 0x8008) != 0x8008:
                    ns_win.setStyleMask_(target_mask)
                ns_win.setTitlebarAppearsTransparent_(True)
                ns_win.setTitleVisibility_(NSWindowTitleHidden)
                ns_win.setOpaque_(False)
                ns_win.setBackgroundColor_(NSColor.clearColor())
                ns_win.setMovableByWindowBackground_(True)
                _clear_content_layer(ns_win)
                if hasattr(ns_win, "setTitlebarSeparatorStyle_"):
                    ns_win.setTitlebarSeparatorStyle_(1)  # NSTitlebarSeparatorStyleNone

                # On macOS 14+, suppress _NSTitlebarDecorationView which draws a solid opaque titlebar background
                content_view = ns_win.contentView()
                tf = content_view.superview() if content_view else None
                if tf:
                    for sub in tf.subviews():
                        if "TitlebarContainerView" in str(type(sub)):
                            for s in sub.subviews():
                                if "DecorationView" in str(type(s)) or "BackgroundView" in str(type(s)):
                                    s.setHidden_(True)
                                    if hasattr(s, "setAlphaValue_"):
                                        s.setAlphaValue_(0.0)
                enable_macos_zoom_button(window)
                apply_monochrome_window_buttons(window)
                return
        except Exception:
            pass

    # ctypes fallback if PyObjC is unavailable
    try:
        _ctypes_ensure_seamless_titlebar(window)
    except Exception:
        pass


def in_fullscreen(window: QMainWindow | QWidget) -> bool:
    """True while the window is in macOS full screen.

    A full-screen window has no titlebar, so the seamless-titlebar check cannot
    say anything about it. Worse, the watchdog's repair (style mask, fleet of
    window controls) run against a window macOS owns leaves the restored
    window mis-framed: an empty band above the app's own header.
    """
    try:
        from PySide6.QtCore import Qt

        if window.windowState() & Qt.WindowState.WindowFullScreen:
            return True
    except Exception:
        pass
    if sys.platform != "darwin":
        return False
    try:
        view = _get_nsview(window)
        ns_win = view.window() if view else None
        if ns_win is None:
            return False
        # NSWindowStyleMaskFullScreen = 1 << 14
        return bool(ns_win.styleMask() & 0x4000)
    except Exception:
        return False


def native_chrome_intact(window: QMainWindow | QWidget, dark: bool = True) -> bool:
    """True when the platform's seamless window chrome is still in place.

    Qt re-applies its own window flags whenever it reconfigures a window (a page
    switch that changes the window's size hint is enough), and that discards
    what was set natively: on macOS the full-size content view, on Windows the
    DWM attributes. Nothing in Qt signals it, so the state is read back here —
    these are native property reads, not subprocesses.

    ``True`` is also returned when the check cannot be made (unsupported
    platform or API): a false negative would only cost a redundant re-apply,
    which the caller avoids when this reports intact.
    """
    if sys.platform == "darwin":
        if not is_glass_supported():
            return True
        if in_fullscreen(window):
            return True
        try:
            view = _get_nsview(window)
            ns_win = view.window() if view else None
            if ns_win:
                # NSWindowStyleMaskFullSizeContentView = 1 << 15
                if not (ns_win.styleMask() & 0x8000):
                    return False
                if not ns_win.titlebarAppearsTransparent():
                    return False
                if ns_win.titleVisibility() != 1:  # NSWindowTitleHidden = 1
                    return False
                return True
        except Exception:
            pass
        try:
            ns_win_ptr = _ctypes_get_nswindow(window)
            if not ns_win_ptr:
                return True
            objc = _get_ctypes_objc()
            if not objc:
                return True
            import ctypes
            ns_win = ctypes.c_void_p(ns_win_ptr)
            cur_mask = _ctypes_msg(objc, ns_win, "styleMask", restype=ctypes.c_ulong)
            if not (cur_mask & 0x8000):
                return False
            transparent = _ctypes_msg(objc, ns_win, "titlebarAppearsTransparent", restype=ctypes.c_bool)
            if not transparent:
                return False
            vis = _ctypes_msg(objc, ns_win, "titleVisibility", restype=ctypes.c_long)
            if vis != 1:
                return False
            return True
        except Exception:
            return True

    if _is_windows():
        try:
            import ctypes
            from ctypes import byref, c_int, c_uint32, sizeof

            hwnd = int(window.winId())
            dwm = ctypes.windll.dwmapi
            # DWMWA_CAPTION_COLOR (35) matches the value applied by
            # apply_windows_dark_titlebar(); DWMWA_USE_IMMERSIVE_DARK_MODE
            # (20, 19 on older builds) carries the theme. Newer attributes are
            # not readable everywhere, so an unreadable one counts as intact.
            caption = c_uint32(0)
            if dwm.DwmGetWindowAttribute(hwnd, 35, byref(caption), sizeof(caption)) == 0:
                if (caption.value & 0xFFFFFFFF) != _windows_caption_color(dark):
                    return False
            dark_flag = c_int(0)
            for attr in (20, 19):
                if dwm.DwmGetWindowAttribute(hwnd, attr, byref(dark_flag), sizeof(dark_flag)) == 0:
                    if bool(dark_flag.value) != bool(dark):
                        return False
                    break
            return True
        except Exception:
            return True

    return True


def apply_native_window_buttons(window: QMainWindow | QWidget) -> bool:
    """Ensure native macOS window controls retain their original system/user colors (red, yellow, green / graphite)."""
    if not IS_MACOS:
        return False
    try:
        view = _get_nsview(window)
        if view:
            ns_window = view.window()
            if ns_window:
                for button_type in (0, 1, 2):
                    btn = ns_window.standardWindowButton_(button_type)
                    if btn:
                        if hasattr(btn, "layer") and btn.layer():
                            btn.layer().setFilters_(None)
                        btn.setEnabled_(True)
                        btn.setHidden_(False)
                enable_macos_zoom_button(window)
                return True
    except Exception as e:
        logger.debug("Could not restore native window buttons via PyObjC: %s", e)

    try:
        return _ctypes_apply_native_window_buttons(window)
    except Exception:
        return False


def apply_monochrome_window_buttons(window: QMainWindow | QWidget) -> bool:
    """Backwards compatibility alias for apply_native_window_buttons."""
    return apply_native_window_buttons(window)


def _effect_identifier(view) -> str:
    try:
        return str(view.identifier() or "")
    except Exception:
        return ""


def _keep_window_transparent_for_sidebar(window: QMainWindow | QWidget) -> None:
    """Qt can restore an opaque NSWindow after show; the rail needs it clear."""
    try:
        view = _nsview_for_widget(window)
        ns_win = view.window() if view is not None else None
        if ns_win is None:
            return
        from AppKit import NSColor

        ns_win.setOpaque_(False)
        ns_win.setBackgroundColor_(NSColor.clearColor())
        window.setAttribute(Qt.WA_TranslucentBackground, True)
    except Exception as exc:
        logger.debug("Could not keep the window transparent for the sidebar: %s", exc)


def _drop_full_window_material(window: QMainWindow | QWidget) -> None:
    """Remove a whole-window glass/vibrancy view, leaving sidebar and content panes."""
    try:
        view = _nsview_for_widget(window)
        if not view:
            return
        ns_win = view.window()
        if not ns_win:
            return
        content_view = ns_win.contentView()
        host = content_view.superview() if content_view is not None else None
        host = host if host is not None else content_view
        for sub in list(host.subviews() if host is not None else ()):
            name = str(type(sub))
            if "Glass" not in name and "VisualEffect" not in name:
                continue
            if _effect_identifier(sub) in (_SIDEBAR_MATERIAL_ID, _CONTENT_MATERIAL_ID):
                continue
            sub.removeFromSuperview()
        setattr(window, "_pyobjc_glass_view", None)
        setattr(window, "_ctypes_glass_view", None)
    except Exception as e:
        logger.debug("Could not drop the window material: %s", e)


def _drop_window_glass(window: QMainWindow | QWidget) -> None:
    """Remove window materials so Reduce Transparency shows an opaque fill."""
    try:
        _drop_full_window_material(window)
        drop_sidebar_material(window)
        drop_content_material(window)
        window.setAttribute(Qt.WA_TranslucentBackground, False)
        view = _nsview_for_widget(window)
        ns_win = view.window() if view is not None else None
        if ns_win is not None:
            from AppKit import NSColor

            ns_win.setOpaque_(True)
            ns_win.setBackgroundColor_(NSColor.windowBackgroundColor())
    except Exception as e:
        logger.debug("Could not drop the window glass: %s", e)


def apply_glass(
    window: QMainWindow | QWidget,
    corner_radius: float = 20.0,
    padding: float = 0.0,
    sidebar_only: bool = False,
    dark: bool | None = None,
) -> bool:
    """Apply the Liquid Glass Quick Look effect to the window after window.show().

    On macOS 26+ (Golden Gate), utilizes NSGlassEffectView.
    On macOS 13–15 (Ventura through Sequoia), falls back to NSVisualEffectView (UnderWindowBackground).
    Safe no-op on Linux and Windows.
    """
    if not is_glass_supported():
        if IS_MACOS:
            _drop_window_glass(window)
        return False

    # Split-pane native materials: Liquid Glass on the sidebar, heavier tinted
    # translucent material behind the main content area (Golden Gate Finder).
    if sidebar_only or getattr(window, "_nav_panel", None) is not None:
        nav = getattr(window, "_nav_panel", None)
        _drop_full_window_material(window)
        apply_sidebar_material(window, nav)
        apply_content_material(window, nav, dark=dark)
        _ensure_seamless_titlebar(window)
        _keep_window_transparent_for_sidebar(window)
        apply_monochrome_window_buttons(window)
        return True

    # Check if the window's own material is already installed. Re-applying
    # unconditionally stacks multiple NSGlassEffectViews, destroying translucency
    # and turning the window into an opaque dark slab.
    #
    # Only the host that carries the *window* material counts. An effect view
    # inside the content view is a widget material, and counting it used to
    # skip installing the whole-window liquid glass altogether: the window then
    # stayed an unblurred slab while one panel was glass.
    try:
        view = _get_nsview(window)
        if view:
            ns_win = view.window()
            if ns_win:
                content_view = ns_win.contentView()
                tf = content_view.superview() if content_view else None
                host = tf if tf is not None else content_view
                glass_views = [
                    s
                    for s in (host.subviews() if host is not None else ())
                    if ("Glass" in str(type(s)) or "VisualEffect" in str(type(s)))
                    and str(getattr(s, "identifier", lambda: "")() or "")
                    not in (_SIDEBAR_MATERIAL_ID, _CONTENT_MATERIAL_ID)
                ]
                if glass_views:
                    # Deduplicate: if multiple glass views were added, remove any extras
                    for extra in glass_views[1:]:
                        try:
                            extra.removeFromSuperview()
                        except Exception:
                            pass
                    primary_glass = glass_views[0]
                    target_rect = host.bounds()
                    try:
                        primary_glass.setFrame_(target_rect)
                    except Exception:
                        pass
                    if not is_liquid_glass_supported():
                        _sync_legacy_vibrancy(ns_win, primary_glass)
                    _ensure_seamless_titlebar(window)
                    apply_monochrome_window_buttons(window)
                    return True
    except Exception as e:
        logger.debug("Existing glass view check error: %s", e)

    # Native PyObjC application: applies NSVisualEffectView directly behind
    # Qt content without swapping the window's contentView.
    try:
        res = _pyobjc_apply_glass(window, corner_radius)
        if res:
            _ensure_seamless_titlebar(window)
            apply_monochrome_window_buttons(window)
            return True
    except Exception as e:
        logger.debug("PyObjC glass effect application failed: %s", e)

    if _has_pyqt_liquidglass and hasattr(_liquidglass_module, "apply_glass_to_window"):
        try:
            pad = (padding, padding, padding, padding) if isinstance(padding, (int, float)) else padding
            if hasattr(_liquidglass_module, "GlassOptions"):
                mat = getattr(_liquidglass_module.GlassMaterial, "UNDER_WINDOW_BACKGROUND", 21)
                bm = getattr(_liquidglass_module.BlendingMode, "BEHIND_WINDOW", 0)
                opts = _liquidglass_module.GlassOptions(
                    material=mat,
                    corner_radius=corner_radius,
                    blending_mode=bm,
                    padding=pad,
                )
                _liquidglass_module.apply_glass_to_window(window, opts)
            else:
                _liquidglass_module.apply_glass_to_window(
                    window,
                    corner_radius=corner_radius,
                    padding=padding,
                )
            _ensure_seamless_titlebar(window)
            apply_monochrome_window_buttons(window)
            return True
        except Exception as e:
            logger.warning("pyqt_liquidglass.apply_glass_to_window failed: %s", e)

    # Native ctypes application fallback
    try:
        res = _ctypes_apply_glass(window, corner_radius)
        if res:
            _ensure_seamless_titlebar(window)
            apply_monochrome_window_buttons(window)
            return True
    except Exception as e:
        logger.debug("ctypes glass effect application failed: %s", e)

    return False


# Height of the in-window header that holds the app icon and title. Traffic
# lights are centered on this band so they line up with that row.
HEADER_CONTENT_HEIGHT = 44.0


def traffic_light_center_from_top(
    header_height: float = HEADER_CONTENT_HEIGHT,
    nudge_down: float = 0.0,
) -> float:
    """Distance from the top of the content view to the control's center.

    The 28px app icon is vertically centered in the header row, so this is
    ``header_height / 2``. ``nudge_down`` moves the control further down.
    """
    return (float(header_height) / 2.0) + float(nudge_down)


def traffic_light_origin_y(
    button_height: float,
    superview_height: float,
    header_height: float = HEADER_CONTENT_HEIGHT,
    nudge_down: float = 0.0,
) -> float:
    """Cocoa bottom-left y that centers a traffic light on the header row.

    The icon and title occupy the top ``header_height`` points of the window.
    A traffic-light superview uses a bottom-left origin and its top edge is the
    top of the window, so the button is placed by measuring down from that edge
    to the header's vertical center. ``nudge_down`` moves the button further
    down, in points. A short titlebar view may need a negative origin so the
    control can sit on the header row below that view.
    """
    height = max(float(button_height), 1.0)
    super_h = max(float(superview_height), height)
    center_from_top = traffic_light_center_from_top(header_height, nudge_down)
    return super_h - center_from_top - (height / 2.0)


def configure_traffic_lights(
    window: QMainWindow | QWidget,
    x_offset: int = 18,
    y_offset: int = 0,
) -> bool:
    """Place native macOS window controls on the header row.

    ``y_offset`` is an extra downward nudge in points. The default centers the
    controls on the icon and title. Safe no-op on non-macOS.
    """
    if not is_glass_supported():
        return False

    # The liquid-glass helper pins the buttons to the titlebar view's own
    # center, which sits above the app icon. Placement is done here instead.
    success = False
    try:
        success = _pyobjc_configure_traffic_lights(window, x_offset, y_offset)
    except Exception as e:
        logger.debug("Traffic lights inset fallback skipped: %s", e)
        success = False

    if not success:
        try:
            success = _ctypes_configure_traffic_lights(window, x_offset, y_offset)
        except Exception as e:
            logger.debug("ctypes traffic lights inset fallback skipped: %s", e)
            success = False

    enable_macos_zoom_button(window)
    apply_monochrome_window_buttons(window)
    return success


def ensure_window_maximize_enabled(window: QMainWindow | QWidget) -> bool:
    """Ensure window maximize is enabled across macOS, Windows and Linux.

    Qt keeps its own maximize hint, but the live window's ``WS_MAXIMIZEBOX``
    style bit can be missing (measured on Windows 11: Qt's hint is set while
    the style bit is not), which silently disables the maximize button, Aero
    Snap and the snap-layout gestures. On Windows the bit is re-added with a
    frame change; on macOS the zoom button and fullscreen collection behavior
    are enabled.
    """
    try:
        from PySide6.QtCore import Qt

        if not window.isVisible():
            flags = (
                window.windowFlags()
                | Qt.WindowCloseButtonHint
                | Qt.WindowMinimizeButtonHint
                | Qt.WindowMaximizeButtonHint
            )
            if flags != window.windowFlags():
                window.setWindowFlags(flags)
    except Exception:
        pass

    if IS_MACOS:
        enable_macos_zoom_button(window)
    elif _is_windows():
        try:
            import ctypes

            GWL_STYLE = -16
            WS_MAXIMIZEBOX = 0x00010000
            SWP = 0x0001 | 0x0002 | 0x0004 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE
            hwnd = int(window.winId())
            user32 = ctypes.windll.user32
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            if not (style & WS_MAXIMIZEBOX):
                user32.SetWindowLongW(hwnd, GWL_STYLE, style | WS_MAXIMIZEBOX)
                user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP)
                logger.debug("Enabled WS_MAXIMIZEBOX on the window")
        except Exception as e:
            logger.debug("Could not enable WS_MAXIMIZEBOX: %s", e)
    return True


def disable_window_maximize(dialog: QMainWindow | QWidget) -> bool:
    """Disable maximize/zoom on fixed-purpose dialogs across macOS, Windows and Linux."""
    try:
        from PySide6.QtCore import Qt

        if not dialog.isVisible():
            flags = (dialog.windowFlags() | Qt.WindowCloseButtonHint) & ~Qt.WindowMaximizeButtonHint
            if flags != dialog.windowFlags():
                dialog.setWindowFlags(flags)
    except Exception:
        pass

    if IS_MACOS:
        _disable_macos_zoom_button(dialog)
    elif _is_windows():
        try:
            import ctypes

            GWL_STYLE = -16
            WS_MAXIMIZEBOX = 0x00010000
            SWP = 0x0001 | 0x0002 | 0x0004 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE
            hwnd = int(dialog.winId())
            user32 = ctypes.windll.user32
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            if style & WS_MAXIMIZEBOX:
                user32.SetWindowLongW(hwnd, GWL_STYLE, style & ~WS_MAXIMIZEBOX)
                user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP)
                logger.debug("Removed WS_MAXIMIZEBOX from the dialog")
        except Exception as e:
            logger.debug("Could not remove WS_MAXIMIZEBOX: %s", e)
    return True


def enable_macos_zoom_button(window: QMainWindow | QWidget) -> None:
    """Ensure zoom/maximize button on macOS is enabled, visible, and supports fullscreen."""
    if not IS_MACOS:
        return
    try:
        view = _nsview_for_widget(window)
        if not view:
            return
        ns_win = view.window()
        if not ns_win:
            return
        zoom_btn = ns_win.standardWindowButton_(2)
        if zoom_btn:
            zoom_btn.setEnabled_(True)
            zoom_btn.setHidden_(False)
        if hasattr(ns_win, "setCollectionBehavior_"):
            behavior = ns_win.collectionBehavior()
            # Enable NSWindowCollectionBehaviorFullScreenPrimary (1 << 7)
            # Remove NSWindowCollectionBehaviorFullScreenNone (1 << 9)
            ns_win.setCollectionBehavior_((behavior & ~(1 << 9)) | (1 << 7))
    except Exception as e:
        logger.debug("Enabling macOS zoom button skipped: %s", e)


def _disable_macos_zoom_button(window: QMainWindow | QWidget) -> None:
    """Disable zoom/maximize button and fullscreen primary on macOS dialogs."""
    if not IS_MACOS:
        return
    try:
        view = _nsview_for_widget(window)
        if not view:
            return
        ns_win = view.window()
        if not ns_win:
            return
        zoom_btn = ns_win.standardWindowButton_(2)
        if zoom_btn:
            zoom_btn.setEnabled_(False)
        if hasattr(ns_win, "setCollectionBehavior_"):
            behavior = ns_win.collectionBehavior()
            # Remove NSWindowCollectionBehaviorFullScreenPrimary (1 << 7),
            # Enable NSWindowCollectionBehaviorFullScreenNone (1 << 9)
            ns_win.setCollectionBehavior_((behavior & ~(1 << 7)) | (1 << 9))
    except Exception as e:
        logger.debug("Disabling macOS zoom button skipped: %s", e)


def set_window_close_button_enabled(window: QMainWindow | QWidget, enabled: bool) -> bool:
    """Enable or disable the native window close button (e.g. during flashing)."""
    if IS_MACOS:
        try:
            view = _get_nsview(window)
            if not view:
                return False
            ns_win = view.window()
            if not ns_win:
                return False
            close_btn = ns_win.standardWindowButton_(0)
            if close_btn:
                close_btn.setEnabled_(enabled)
            return True
        except Exception as e:
            logger.debug("Could not toggle macOS close button: %s", e)
            return False
    elif sys.platform == "win32" or platform.system() == "Windows":
        try:
            import ctypes
            hwnd = int(window.winId())
            SC_CLOSE = 0xF060
            MF_BYCOMMAND = 0x00000000
            MF_GRAYED = 0x00000001
            MF_DISABLED = 0x00000002
            MF_ENABLED = 0x00000000
            hmenu = ctypes.windll.user32.GetSystemMenu(hwnd, False)
            if hmenu:
                flags = (MF_GRAYED | MF_DISABLED) if not enabled else MF_ENABLED
                ctypes.windll.user32.EnableMenuItem(hmenu, SC_CLOSE, MF_BYCOMMAND | flags)
            return True
        except Exception as e:
            logger.debug("Could not toggle Windows close button: %s", e)
            return False
    return False


# ---------------------------------------------------------------------------
# In-process PyObjC Fallback Implementation (macOS 13 to macOS 26+)
# ---------------------------------------------------------------------------

def _get_nsview(widget: QWidget) -> Any | None:
    """Get the Cocoa NSView for a Qt widget."""
    if not IS_MACOS or widget is None or not _cocoa_session_or_unknown() or not is_glass_supported():
        return None
    try:
        import objc
        ptr = int(widget.winId())
        if ptr == 0:
            return None
        return objc.objc_object(c_void_p=ptr)
    except Exception:
        return None


def _sync_legacy_vibrancy(ns_window, glass_view=None) -> None:
    """Match pre-Liquid Glass vibrancy to the current light or dark appearance.

    Golden Gate is left alone: this returns immediately on macOS 26+.
    """
    if is_liquid_glass_supported() or ns_window is None:
        return
    try:
        from .dark import is_dark
        dark_mode = bool(is_dark())
    except Exception:
        dark_mode = True
    try:
        import AppKit
        name = "NSAppearanceNameVibrantDark" if dark_mode else "NSAppearanceNameVibrantLight"
        appr = AppKit.NSAppearance.appearanceNamed_(getattr(AppKit, name, name))
        if not appr:
            return
        ns_window.setAppearance_(appr)
        if glass_view is not None:
            glass_view.setAppearance_(appr)
    except Exception as exc:
        logger.debug("Could not sync legacy vibrancy: %s", exc)


def _pyobjc_prepare_window(window: QMainWindow | QWidget) -> bool:
    """Configure NSWindow style masks and titlebar transparency."""
    view = _get_nsview(window)
    if not view:
        return False

    try:
        ns_window = view.window()
        if not ns_window:
            return False

        from AppKit import (
            NSColor,
            NSWindowTitleHidden,
        )

        # NSWindowStyleMaskFullSizeContentView = 1 << 15 (0x8000), NSWindowStyleMaskResizable = 1 << 3 (0x8)
        style_mask = ns_window.styleMask() | (1 << 15) | (1 << 3)
        ns_window.setStyleMask_(style_mask)
        ns_window.setTitlebarAppearsTransparent_(True)
        ns_window.setTitleVisibility_(NSWindowTitleHidden)
        ns_window.setOpaque_(False)
        ns_window.setBackgroundColor_(NSColor.clearColor())
        ns_window.setMovableByWindowBackground_(True)
        import AppKit
        if is_liquid_glass_supported():
            # Liquid Glass follows the host appearance exactly as the legacy
            # vibrancy path does. Forcing VibrantDark here made a light-mode
            # window report a dark effective appearance, so Aqua drew dark
            # controls on a light desktop (and vice versa).
            try:
                from .dark import is_dark

                dark_mode = bool(is_dark())
            except Exception:
                dark_mode = True
            name = (
                "NSAppearanceNameVibrantDark"
                if dark_mode
                else "NSAppearanceNameVibrantLight"
            )
            appr = AppKit.NSAppearance.appearanceNamed_(getattr(AppKit, name, name))
            if appr:
                ns_window.setAppearance_(appr)
        else:
            _sync_legacy_vibrancy(ns_window)
        return True
    except Exception as e:
        logger.debug("PyObjC window prepare error: %s", e)
        return False


def _pyobjc_apply_glass(window: QMainWindow | QWidget, corner_radius: float) -> bool:
    """Attach an NSGlassEffectView (macOS 26+) or NSVisualEffectView (macOS 13-15)."""
    view = _get_nsview(window)
    if not view:
        return False

    try:
        import objc
        from AppKit import (
            NSVisualEffectBlendingModeBehindWindow,
            NSVisualEffectMaterialSidebar,
            NSVisualEffectStateActive,
            NSVisualEffectView,
        )

        ns_window = view.window()
        if not ns_window:
            return False

        content_view = ns_window.contentView()
        superview = content_view.superview() if content_view else None
        if not superview:
            superview = content_view
        frame = superview.bounds()
        if frame.size.width <= 0 or frame.size.height <= 0:
            frame = content_view.bounds() if content_view else ns_window.frame()

        existing_glass = getattr(window, "_pyobjc_glass_view", None)
        if existing_glass is not None:
            try:
                if existing_glass.superview() != superview:
                    existing_glass.removeFromSuperview()
                    superview.addSubview_positioned_relativeTo_(existing_glass, -1, content_view)
                existing_glass.setFrame_(frame)
                return True
            except Exception:
                pass

        glass_view = None

        # Try NSGlassEffectView on macOS 26+ (Tahoe / Golden Gate)
        if is_liquid_glass_supported():
            try:
                glass_cls = objc.lookUpClass("NSGlassEffectView")
                glass_view = glass_cls.alloc().initWithFrame_(frame)
                if corner_radius > 0 and hasattr(glass_view, "setCornerRadius_"):
                    glass_view.setCornerRadius_(corner_radius)
                logger.info("Activated NSGlassEffectView (Liquid Glass) on macOS Golden Gate")
            except (objc.nosuchclass_error, Exception) as err:
                logger.debug("NSGlassEffectView not found, falling back to NSVisualEffectView: %s", err)

        # Fallback to NSVisualEffectView for Ventura (13.x) through Sequoia (15.x)
        if glass_view is None:
            import AppKit
            glass_view = NSVisualEffectView.alloc().initWithFrame_(frame)
            # Use UnderWindowBackground material (21) for authentic translucent glass backdrop
            mat = getattr(AppKit, "NSVisualEffectMaterialUnderWindowBackground", 21)
            glass_view.setMaterial_(mat)
            glass_view.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
            glass_view.setState_(NSVisualEffectStateActive)
            try:
                from .dark import is_dark
                dark_mode = is_dark()
            except Exception:
                dark_mode = True
            appr_name = "NSAppearanceNameVibrantDark" if dark_mode else "NSAppearanceNameVibrantLight"
            appr = AppKit.NSAppearance.appearanceNamed_(appr_name)
            if appr:
                glass_view.setAppearance_(appr)
            _sync_legacy_vibrancy(ns_window, glass_view)
            logger.info("Activated NSVisualEffectView vibrancy for macOS %s", ".".join(map(str, MACOS_VERSION)))

        # NSViewWidthSizable (2) | NSViewHeightSizable (16) = 18
        glass_view.setAutoresizingMask_(18)

        # Insert behind content_view in the root theme frame so Qt controls render crisp and sharp ON TOP of the glass
        if superview is not content_view:
            superview.addSubview_positioned_relativeTo_(glass_view, -1, content_view)
        else:
            content_view.addSubview_positioned_relativeTo_(glass_view, -1, None)
        window._pyobjc_glass_view = glass_view
        return True
    except Exception as e:
        logger.warning("Failed to apply PyObjC glass view: %s", e)
        return False


def _drop_button_constraints(view, buttons: tuple) -> None:
    """Remove Auto Layout rules that mention the traffic lights.

    The chrome watchdog runs about once a second. Leaving the previous
    constraints in place would stack a new set on every pass.
    """
    if view is None:
        return
    try:
        current = list(view.constraints())
    except Exception:
        return
    for constraint in current:
        try:
            first = constraint.firstItem()
            second = constraint.secondItem()
        except Exception:
            continue
        if first in buttons or second in buttons:
            try:
                view.removeConstraint_(constraint)
            except Exception:
                pass


def _pyobjc_configure_traffic_lights(
    window: QMainWindow | QWidget,
    x_offset: int,
    y_offset: int,
) -> bool:
    """Center the traffic lights on the header icon.

    A positive Auto Layout constant moves the first item down, so
    ``button.centerY = contentView.top + header/2`` sits the control on the
    same line as the app icon. The titlebar view's own center is higher than
    that row, which is why the buttons used to look too high.
    """
    view = _get_nsview(window)
    if not view:
        return False

    try:
        from AppKit import NSLayoutConstraint

        ns_window = view.window()
        if not ns_window:
            return False
        content = ns_window.contentView()
        if content is None:
            return False
        ancestor = content.superview() or content

        buttons = []
        for button_type in (0, 1, 2):
            btn = ns_window.standardWindowButton_(button_type)
            if btn is not None:
                btn.setEnabled_(True)
                btn.setHidden_(False)
                buttons.append(btn)
        if not buttons:
            return False

        for host in {ancestor, content, *(btn.superview() for btn in buttons)}:
            _drop_button_constraints(host, tuple(buttons))

        for btn in buttons:
            btn.setTranslatesAutoresizingMaskIntoConstraints_(False)
            host = btn.superview()
            if host is not None and hasattr(host, "setClipsToBounds_"):
                host.setClipsToBounds_(False)

        # NSLayoutAttributeLeading = 5, Trailing = 6, Top = 3, CenterY = 10.
        # NSLayoutRelationEqual = 0. A positive constant moves the item down.
        center = traffic_light_center_from_top(nudge_down=y_offset)
        gap = 6.0

        def pin(item, attr, to_item, to_attr, constant):
            constraint = (
                NSLayoutConstraint
                .constraintWithItem_attribute_relatedBy_toItem_attribute_multiplier_constant_(
                    item, attr, 0, to_item, to_attr, 1.0, float(constant),
                )
            )
            ancestor.addConstraint_(constraint)

        close_btn = buttons[0]
        pin(close_btn, 5, content, 5, x_offset)
        pin(close_btn, 10, content, 3, center)
        previous = close_btn
        for btn in buttons[1:]:
            pin(btn, 5, previous, 6, gap)
            pin(btn, 10, content, 3, center)
            previous = btn

        enable_macos_zoom_button(window)
        return True
    except Exception as e:
        logger.debug("Could not reposition traffic lights via PyObjC: %s", e)
        return False


# ---------------------------------------------------------------------------
# Zero-dependency ctypes fallback (macOS Ventura through Golden Gate+)
# ---------------------------------------------------------------------------

_ctypes_objc_lib = None


def _get_ctypes_objc():
    global _ctypes_objc_lib
    if _ctypes_objc_lib is not None:
        return _ctypes_objc_lib
    if not IS_MACOS:
        return None
    try:
        import ctypes
        objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.objc_msgSend.restype = ctypes.c_void_p
        _ctypes_objc_lib = objc
        return objc
    except Exception:
        return None


def _ctypes_msg(objc, obj, sel_name: str, *args, restype=None, argtypes=None):
    import ctypes
    if not obj:
        return 0
    fn = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p)
    sel = objc.sel_registerName(sel_name.encode("ascii"))
    actual_res = restype or ctypes.c_void_p
    if argtypes is None:
        actual_args = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_void_p] * len(args)
    else:
        actual_args = [ctypes.c_void_p, ctypes.c_void_p] + argtypes
    func_type = ctypes.CFUNCTYPE(actual_res, *actual_args)
    return func_type(fn.value)(obj, sel, *args)


def _ctypes_get_nswindow(widget: QWidget) -> int | None:
    if not IS_MACOS or widget is None or not _cocoa_session_or_unknown():
        return None
    objc = _get_ctypes_objc()
    if not objc:
        return None
    try:
        import ctypes
        ptr = int(widget.winId())
        ns_win = _ctypes_msg(objc, ctypes.c_void_p(ptr), "window")
        return int(ns_win) if ns_win else None
    except Exception:
        return None


def _ctypes_prepare_window(window: QMainWindow | QWidget) -> bool:
    objc = _get_ctypes_objc()
    if not objc:
        return False
    try:
        import ctypes
        ns_win_ptr = _ctypes_get_nswindow(window)
        if not ns_win_ptr:
            return False
        ns_win = ctypes.c_void_p(ns_win_ptr)
        cur_mask = _ctypes_msg(objc, ns_win, "styleMask", restype=ctypes.c_ulong)
        target_mask = cur_mask | 0x8000 | 0x0008
        _ctypes_msg(objc, ns_win, "setStyleMask:", target_mask, argtypes=[ctypes.c_ulong])
        _ctypes_msg(objc, ns_win, "setTitlebarAppearsTransparent:", 1, argtypes=[ctypes.c_bool])
        _ctypes_msg(objc, ns_win, "setTitleVisibility:", 1, argtypes=[ctypes.c_long])
        _ctypes_msg(objc, ns_win, "setOpaque:", 0, argtypes=[ctypes.c_bool])
        nscolor = objc.objc_getClass(b"NSColor")
        clear_color = _ctypes_msg(objc, nscolor, "clearColor")
        _ctypes_msg(objc, ns_win, "setBackgroundColor:", clear_color, argtypes=[ctypes.c_void_p])
        _ctypes_msg(objc, ns_win, "setMovableByWindowBackground:", 1, argtypes=[ctypes.c_bool])
        return True
    except Exception as e:
        logger.debug("_ctypes_prepare_window skipped: %s", e)
        return False


def _ctypes_ensure_seamless_titlebar(window: QMainWindow | QWidget) -> None:
    objc = _get_ctypes_objc()
    if not objc:
        return
    try:
        import ctypes
        ns_win_ptr = _ctypes_get_nswindow(window)
        if not ns_win_ptr:
            return
        ns_win = ctypes.c_void_p(ns_win_ptr)
        cur_mask = _ctypes_msg(objc, ns_win, "styleMask", restype=ctypes.c_ulong)
        target_mask = cur_mask | 0x8000 | 0x0008
        if (cur_mask & 0x8008) != 0x8008:
            _ctypes_msg(objc, ns_win, "setStyleMask:", target_mask, argtypes=[ctypes.c_ulong])
        _ctypes_msg(objc, ns_win, "setTitlebarAppearsTransparent:", 1, argtypes=[ctypes.c_bool])
        _ctypes_msg(objc, ns_win, "setTitleVisibility:", 1, argtypes=[ctypes.c_long])
        _ctypes_msg(objc, ns_win, "setOpaque:", 0, argtypes=[ctypes.c_bool])
        nscolor = objc.objc_getClass(b"NSColor")
        clear_color = _ctypes_msg(objc, nscolor, "clearColor")
        _ctypes_msg(objc, ns_win, "setBackgroundColor:", clear_color, argtypes=[ctypes.c_void_p])
        _ctypes_msg(objc, ns_win, "setMovableByWindowBackground:", 1, argtypes=[ctypes.c_bool])
        _ctypes_enable_zoom_button(window)
        _ctypes_apply_native_window_buttons(window)
    except Exception as e:
        logger.debug("_ctypes_ensure_seamless_titlebar skipped: %s", e)


def _ctypes_enable_zoom_button(window: QMainWindow | QWidget) -> None:
    objc = _get_ctypes_objc()
    if not objc:
        return
    try:
        import ctypes
        ns_win_ptr = _ctypes_get_nswindow(window)
        if not ns_win_ptr:
            return
        ns_win = ctypes.c_void_p(ns_win_ptr)
        zoom_btn = _ctypes_msg(objc, ns_win, "standardWindowButton:", 2, argtypes=[ctypes.c_ulong])
        if zoom_btn:
            _ctypes_msg(objc, ctypes.c_void_p(zoom_btn), "setEnabled:", 1, argtypes=[ctypes.c_bool])
            _ctypes_msg(objc, ctypes.c_void_p(zoom_btn), "setHidden:", 0, argtypes=[ctypes.c_bool])
        beh = _ctypes_msg(objc, ns_win, "collectionBehavior", restype=ctypes.c_ulong)
        # Enable FullScreenPrimary (1 << 7), Remove FullScreenNone (1 << 9)
        new_beh = (beh & ~(1 << 9)) | (1 << 7)
        _ctypes_msg(objc, ns_win, "setCollectionBehavior:", new_beh, argtypes=[ctypes.c_ulong])
    except Exception:
        pass


def _ctypes_apply_native_window_buttons(window: QMainWindow | QWidget) -> bool:
    objc = _get_ctypes_objc()
    if not objc:
        return False
    try:
        import ctypes
        ns_win_ptr = _ctypes_get_nswindow(window)
        if not ns_win_ptr:
            return False
        ns_win = ctypes.c_void_p(ns_win_ptr)
        for b_type in (0, 1, 2):
            btn = _ctypes_msg(objc, ns_win, "standardWindowButton:", b_type, argtypes=[ctypes.c_ulong])
            if btn:
                layer = _ctypes_msg(objc, ctypes.c_void_p(btn), "layer")
                if layer:
                    _ctypes_msg(objc, ctypes.c_void_p(layer), "setFilters:", None, argtypes=[ctypes.c_void_p])
                _ctypes_msg(objc, ctypes.c_void_p(btn), "setEnabled:", 1, argtypes=[ctypes.c_bool])
                _ctypes_msg(objc, ctypes.c_void_p(btn), "setHidden:", 0, argtypes=[ctypes.c_bool])
        _ctypes_enable_zoom_button(window)
        return True
    except Exception:
        return False


def _ctypes_apply_glass(window: QMainWindow | QWidget, corner_radius: float) -> bool:
    objc = _get_ctypes_objc()
    if not objc:
        return False
    try:
        import ctypes

        class CGPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        class CGSize(ctypes.Structure):
            _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]

        class CGRect(ctypes.Structure):
            _fields_ = [("origin", CGPoint), ("size", CGSize)]

        ns_win_ptr = _ctypes_get_nswindow(window)
        if not ns_win_ptr:
            return False
        ns_win = ctypes.c_void_p(ns_win_ptr)
        content_view = ctypes.c_void_p(_ctypes_msg(objc, ns_win, "contentView"))
        if not content_view:
            return False

        fn = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p)
        bounds_fn = ctypes.CFUNCTYPE(CGRect, ctypes.c_void_p, ctypes.c_void_p)(fn.value)
        rect = bounds_fn(content_view, objc.sel_registerName(b"bounds"))

        # Look up NSGlassEffectView or NSVisualEffectView
        glass_cls = objc.objc_getClass(b"NSGlassEffectView") if is_liquid_glass_supported() else None
        if not glass_cls:
            glass_cls = objc.objc_getClass(b"NSVisualEffectView")
        if not glass_cls:
            return False

        alloc_v = _ctypes_msg(objc, glass_cls, "alloc")
        init_fn = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, CGRect)(fn.value)
        glass_view = ctypes.c_void_p(init_fn(alloc_v, objc.sel_registerName(b"initWithFrame:"), rect))
        if not glass_view:
            return False

        # Configure material/blending/state only when the view responds (NSGlassEffectView does not).
        if _ctypes_msg(objc, glass_view, "respondsToSelector:", objc.sel_registerName(b"setMaterial:"), restype=ctypes.c_bool):
            _ctypes_msg(objc, glass_view, "setMaterial:", 21, argtypes=[ctypes.c_long])
            _ctypes_msg(objc, glass_view, "setBlendingMode:", 0, argtypes=[ctypes.c_long])
            _ctypes_msg(objc, glass_view, "setState:", 1, argtypes=[ctypes.c_long])
        elif corner_radius > 0 and _ctypes_msg(objc, glass_view, "respondsToSelector:", objc.sel_registerName(b"setCornerRadius:"), restype=ctypes.c_bool):
            _ctypes_msg(objc, glass_view, "setCornerRadius:", ctypes.c_double(corner_radius), argtypes=[ctypes.c_double])
        _ctypes_msg(objc, glass_view, "setAutoresizingMask:", 18, argtypes=[ctypes.c_ulong])

        superview_ptr = _ctypes_msg(objc, content_view, "superview")
        superview = ctypes.c_void_p(superview_ptr) if superview_ptr else content_view
        parent_view = superview if superview.value else content_view
        rel_view = content_view if superview.value else None

        _ctypes_msg(objc, parent_view, "addSubview:positioned:relativeTo:", glass_view, -1, rel_view, argtypes=[ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p])
        window._ctypes_glass_view = glass_view
        _ctypes_ensure_seamless_titlebar(window)
        return True
    except Exception as e:
        logger.debug("_ctypes_apply_glass failed: %s", e)
        return False


def _ctypes_configure_traffic_lights(window: QMainWindow | QWidget, x_offset: int, y_offset: int) -> bool:
    objc = _get_ctypes_objc()
    if not objc:
        return False
    try:
        import ctypes

        class CGPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        class CGSize(ctypes.Structure):
            _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]

        class CGRect(ctypes.Structure):
            _fields_ = [("origin", CGPoint), ("size", CGSize)]

        ns_win_ptr = _ctypes_get_nswindow(window)
        if not ns_win_ptr:
            return False
        ns_win = ctypes.c_void_p(ns_win_ptr)
        fn = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p)
        frame_fn = ctypes.CFUNCTYPE(CGRect, ctypes.c_void_p, ctypes.c_void_p)(fn.value)
        set_origin_fn = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, CGPoint)(fn.value)
        sel_origin = objc.sel_registerName(b"setFrameOrigin:")
        sel_frame = objc.sel_registerName(b"frame")

        spacing = 20
        origin_y = None
        for i, b_type in enumerate((0, 1, 2)):
            btn = _ctypes_msg(objc, ns_win, "standardWindowButton:", b_type, argtypes=[ctypes.c_ulong])
            if btn:
                _ctypes_msg(objc, ctypes.c_void_p(btn), "setEnabled:", 1, argtypes=[ctypes.c_bool])
                _ctypes_msg(objc, ctypes.c_void_p(btn), "setHidden:", 0, argtypes=[ctypes.c_bool])
                frame = frame_fn(ctypes.c_void_p(btn), sel_frame)
                if origin_y is None:
                    superview = _ctypes_msg(objc, ctypes.c_void_p(btn), "superview")
                    super_h = HEADER_CONTENT_HEIGHT
                    if superview:
                        super_frame = frame_fn(ctypes.c_void_p(superview), sel_frame)
                        if super_frame.size.height > 0:
                            super_h = float(super_frame.size.height)
                    origin_y = traffic_light_origin_y(
                        float(frame.size.height or 14.0),
                        super_h,
                        nudge_down=y_offset,
                    )
                origin_x = float(x_offset + (i * spacing))
                set_origin_fn(ctypes.c_void_p(btn), sel_origin, CGPoint(origin_x, origin_y))
        _ctypes_enable_zoom_button(window)
        return True
    except Exception as e:
        logger.debug("_ctypes_configure_traffic_lights failed: %s", e)
        return False


def apply_windows_dark_titlebar(window: QMainWindow | QWidget, dark: bool) -> bool:
    """Enable immersive dark mode, rounded corners, and themed titlebar for Windows.

    Uses DwmSetWindowAttribute with DWMWA_USE_IMMERSIVE_DARK_MODE (attribute 20/19),
    DWMWA_WINDOW_CORNER_PREFERENCE (33) = DWMWCP_ROUND (2) on builds >= 22000,
    DWMWA_CAPTION_COLOR (35), DWMWA_BORDER_COLOR (34), and DWMWA_TEXT_COLOR (36).
    Safe no-op on macOS and Linux.
    """
    if not _is_windows():
        return False
    try:
        import ctypes
        from ctypes import byref, c_int, sizeof

        hwnd = int(window.winId())
        dwm = ctypes.windll.dwmapi
        val = c_int(1 if dark else 0)
        for attr in (20, 19):
            dwm.DwmSetWindowAttribute(hwnd, attr, byref(val), sizeof(val))

        build = 0
        try:
            build = int(sys.getwindowsversion().build)
        except Exception:
            build = 0
        if build >= 22000:
            corner_pref = c_int(2)  # DWMWCP_ROUND
            dwm.DwmSetWindowAttribute(hwnd, 33, byref(corner_pref), sizeof(corner_pref))

        # Windows 11 (Build 22000+): Make title bar seamless matching window background
        caption_color = c_int(_windows_caption_color(dark))
        dwm.DwmSetWindowAttribute(hwnd, 35, byref(caption_color), sizeof(caption_color))

        border_color = c_int(0x0051443E if dark else 0x00DBD5D1)
        dwm.DwmSetWindowAttribute(hwnd, 34, byref(border_color), sizeof(border_color))

        # Title text color (DWMWA_TEXT_COLOR = 36): white for dark mode (0x00FFFFFF), dark for light mode (0x00111827)
        text_color = c_int(0x00FFFFFF if dark else 0x00111827)
        dwm.DwmSetWindowAttribute(hwnd, 36, byref(text_color), sizeof(text_color))

        return True
    except Exception as e:
        logger.debug("Could not set Windows seamless titlebar: %s", e)
    return False


def _resolve_windows_backdrop(backdrop: str | int) -> int:
    """Map a backdrop name or integer to a DWMWA_SYSTEMBACKDROP_TYPE constant."""
    if isinstance(backdrop, int):
        return backdrop
    key = str(backdrop or "mica").strip().lower()
    return {
        "auto": DWMSBT_AUTO,
        "none": DWMSBT_NONE,
        "mica": DWMSBT_MAINWINDOW,
        "acrylic": DWMSBT_TRANSIENTWINDOW,
        "mica_alt": DWMSBT_TABBEDWINDOW,
        "tabbed": DWMSBT_TABBEDWINDOW,
    }.get(key, DWMSBT_MAINWINDOW)


def _apply_windows10_acrylic_accent(hwnd: int, dark: bool, enabled: bool) -> bool:
    """Best-effort Aero-like acrylic on Windows 10 (1803+) via SetWindowCompositionAttribute."""
    try:
        import ctypes

        class _ACCENT_POLICY(ctypes.Structure):
            _fields_ = [
                ("AccentState", ctypes.c_int),
                ("AccentFlags", ctypes.c_uint32),
                ("GradientColor", ctypes.c_uint32),
                ("AnimationId", ctypes.c_uint32),
            ]

        class _WINCOMPATTRDATA(ctypes.Structure):
            _fields_ = [
                ("Attribute", ctypes.c_int),
                ("Data", ctypes.c_void_p),
                ("SizeOfData", ctypes.c_size_t),
            ]

        user32 = ctypes.windll.user32
        fn = getattr(user32, "SetWindowCompositionAttribute", None)
        if fn is None:
            return False
        policy = _ACCENT_POLICY()
        if enabled:
            # ACCENT_ENABLE_ACRYLICBLURBEHIND = 4, ABGR tint matching app theme
            policy.AccentState = 4
            policy.AccentFlags = 0x20 | 0x40 | 0x80 | 0x100
            policy.GradientColor = 0xB827221E if dark else 0xCCF9F6F4
        else:
            policy.AccentState = 0
        data = _WINCOMPATTRDATA(19, ctypes.cast(ctypes.byref(policy), ctypes.c_void_p), ctypes.sizeof(policy))
        return bool(fn(hwnd, ctypes.byref(data)))
    except Exception:
        return False


def apply_windows_acrylic(
    window: QMainWindow | QWidget,
    dark: bool = True,
    *,
    backdrop: str | int = "acrylic",
) -> bool:
    """Apply native Windows title bar and Aero-like Acrylic/Mica backdrop.

    Defaults to ``"acrylic"`` (``DWMSBT_TRANSIENTWINDOW = 3``) for two-tier
    Apple Music / Apple TV style Windows 11 translucency, falling back cleanly
    to ``DWMSBT_TABBEDWINDOW (4)`` / ``DWMSBT_MAINWINDOW (2)`` if rejected,
    and to ``SetWindowCompositionAttribute`` on Windows 10 (1803+). Respects
    Transparency Effects, AdvancedEffectsEnabled, High Contrast, and Battery
    Saver. Safe no-op on macOS and Linux.
    """
    if not _is_windows():
        return False
    titled = apply_windows_dark_titlebar(window, dark)
    try:
        build = int(sys.getwindowsversion().build)
        import ctypes
        from ctypes import byref, c_int, sizeof

        hwnd = int(window.winId())
        allow_backdrop = (
            windows_transparency_enabled()
            and windows_advanced_effects_enabled()
            and not windows_high_contrast_enabled()
            and not windows_battery_saver_active()
        )
        if build >= 22621:
            if allow_backdrop:
                requested = _resolve_windows_backdrop(backdrop)
                candidates = [requested]
                if requested == DWMSBT_TRANSIENTWINDOW:
                    candidates.extend((DWMSBT_TABBEDWINDOW, DWMSBT_MAINWINDOW))
                elif requested == DWMSBT_TABBEDWINDOW:
                    candidates.append(DWMSBT_MAINWINDOW)
                for cand in candidates:
                    backdrop_val = c_int(cand)
                    hr = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, 38, byref(backdrop_val), sizeof(backdrop_val)
                    )
                    if hr == 0 or hr is None:
                        break
            else:
                backdrop_val = c_int(DWMSBT_NONE)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 38, byref(backdrop_val), sizeof(backdrop_val)
                )
        elif build >= 17134 and str(backdrop).strip().lower() == "acrylic":
            _apply_windows10_acrylic_accent(hwnd, dark, allow_backdrop)
    except Exception as e:
        logger.debug("Could not request the Windows Acrylic/Mica backdrop: %s", e)
    return titled


def apply_linux_blur_behind(window: QWidget, enabled: bool = True) -> bool:
    """Request KDE Plasma blur-behind on X11 when supported; safe no-op elsewhere.

    Only acts on Linux KDE Plasma under X11 (``_KDE_NET_WM_BLUR_BEHIND_REGION``).
    Wayland compositors, GNOME, XFCE, Cinnamon, and tiling WMs are left alone.
    """
    if not sys.platform.startswith("linux") or window is None:
        return False
    try:
        from ..linux_desktop import preferred_blur_backend

        if preferred_blur_backend() != "kde_x11":
            return False
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is None or app.platformName().lower() != "xcb":
            return False
        import ctypes

        x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XInternAtom.restype = ctypes.c_ulong
        x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        display = x11.XOpenDisplay(None)
        if not display:
            return False
        try:
            atom = x11.XInternAtom(display, b"_KDE_NET_WM_BLUR_BEHIND_REGION", 0)
            if not atom:
                return False
            wid = ctypes.c_ulong(int(window.winId()))
            if enabled:
                data = (ctypes.c_ulong * 4)(0, 0, max(1, int(window.width())), max(1, int(window.height())))
                x11.XChangeProperty.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_ulong,
                    ctypes.c_ulong,
                    ctypes.c_ulong,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_void_p,
                    ctypes.c_int,
                ]
                # XA_CARDINAL = 6, PropModeReplace = 0
                x11.XChangeProperty(display, wid, atom, 6, 32, 0, ctypes.byref(data), 4)
            else:
                x11.XDeleteProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
                x11.XDeleteProperty(display, wid, atom)
            x11.XFlush.argtypes = [ctypes.c_void_p]
            x11.XFlush(display)
            return True
        finally:
            x11.XCloseDisplay(display)
    except Exception as exc:
        logger.debug("KDE blur-behind hint skipped: %s", exc)
        return False


def refresh_dialog_theme(dialog: QWidget, *, dark: bool | None = None) -> None:
    """Apply or update native chrome and surface fill on a top-level dialog."""
    if dialog is None:
        return
    if dark is None:
        try:
            from .dark import is_dark

            dark = is_dark()
        except Exception:
            dark = False
    if _is_windows():
        apply_windows_dark_titlebar(dialog, dark)
        apply_windows_acrylic(dialog, dark=dark)
        if isinstance(dialog, QDialog):
            disable_window_maximize(dialog)
    elif IS_MACOS:
        if is_glass_supported():
            prepare_window_for_glass(dialog)
            apply_glass(dialog, corner_radius=16.0, dark=dark)
            dialog.setAutoFillBackground(False)
            dialog.setAttribute(Qt.WA_NoSystemBackground, False)
            try:
                view = _get_nsview(dialog)
                if view:
                    ns_win = view.window()
                    if ns_win:
                        from AppKit import NSWindowTitleVisible

                        ns_win.setTitleVisibility_(NSWindowTitleVisible)
                        ns_win.setMovableByWindowBackground_(True)
            except Exception:
                pass
        else:
            _drop_window_glass(dialog)
            try:
                from .surfaces import harmonise_window_plates, paint_window_surface

                paint_window_surface(dialog)
                harmonise_window_plates(dialog)
            except Exception:
                pass
        if isinstance(dialog, QDialog):
            _disable_macos_zoom_button(dialog)


def refresh_open_dialogs(*, dark: bool | None = None) -> None:
    """Propagate live theme/accessibility changes to every open top-level QDialog."""
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return
        for widget in app.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isWindow() and widget.isVisible():
                refresh_dialog_theme(widget, dark=dark)
                widget.update()
    except Exception:
        logger.debug("refresh_open_dialogs skipped", exc_info=True)


class _DialogThemeWatcher(QObject):
    """Event filter ensuring native chrome attributes persist across Show and WinIdChange."""

    _instance = None

    @classmethod
    def instance(cls) -> _DialogThemeWatcher:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Only a real top-level window owns its native window. A dialog shown
        # inline (reparented into the main window) must not restyle that host
        # window's titlebar, appearance or backdrop.
        if event.type() in (QEvent.Type.Show, QEvent.Type.WinIdChange) and getattr(
            watched, "isWindow", lambda: False
        )():
            try:
                if _is_windows() or (IS_MACOS and isinstance(watched, QDialog)):
                    refresh_dialog_theme(watched)
            except Exception:
                pass
        return super().eventFilter(watched, event)


# A combo list is a separate popup. On a dark host the frost lets Acrylic,
# vibrancy, or the desktop tint show through. On a light host that same frost
# is painted over a dark backing and the menu turns into a near-black plate,
# so light mode keeps an opaque light palette instead.
POPUP_FROST_ALPHA = 150


def host_palette_is_light(palette) -> bool:
    """True when the application palette is a light theme.

    The popup's own palette is not the host. Windows can hand a combo list a
    dark Base while the window is light, and a frost on that Base stays dark.
    """
    from PySide6.QtGui import QPalette

    if palette is None:
        return False
    window = palette.color(QPalette.ColorRole.Window)
    if window.isValid() and window.alpha() > 0:
        return window.lightness() >= 140
    text = palette.color(QPalette.ColorRole.WindowText)
    return bool(text.isValid() and text.lightness() < 140)


def _application_palette(fallback):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is not None:
        return app.palette()
    return fallback.palette() if fallback is not None else None


def menu_palette(host, *, frost: bool = False):
    """Combo-list palette that follows the host theme.

    Light: opaque light field, dark text, selection that still clears the
    field. Dark: the dark field, with the translucent frost only while the
    popup is open. No stylesheet is involved.
    """
    from PySide6.QtGui import QColor, QPalette

    from .dark import _readable_on, contrast_ratio

    pal = QPalette(host)
    light = host_palette_is_light(host)
    base = QColor(host.color(QPalette.ColorRole.Base))
    # Rows carry the theme's font colour. ``Text`` is the colour for text
    # inside Base surfaces, and some desktop schemes leave it at a plain
    # white/black; the window foreground is the colour every label in the app
    # (and the closed combo) is painted with, so it wins when it exists.
    text = QColor(host.color(QPalette.ColorRole.WindowText))
    if (not text.isValid()) or text.alpha() == 0:
        text = QColor(host.color(QPalette.ColorRole.Text))
    window = QColor(host.color(QPalette.ColorRole.Window))
    alternate = QColor(host.color(QPalette.ColorRole.AlternateBase))
    highlight = QColor(host.color(QPalette.ColorRole.Highlight))
    highlighted = QColor(host.color(QPalette.ColorRole.HighlightedText))

    if light:
        if (not base.isValid()) or base.lightness() < 160 or base.alpha() < 240:
            base = QColor(window) if window.isValid() and window.lightness() >= 160 else QColor("#f8fafc")
        if (not alternate.isValid()) or alternate.lightness() < 140 or alternate.alpha() < 240:
            alternate = QColor(base)
        window = QColor(base)
        base.setAlpha(255)
        text.setAlpha(255)
        window.setAlpha(255)
        alternate.setAlpha(255)
    else:
        if (not base.isValid()) or base.lightness() > 80:
            base = QColor("#181b20")
        if (not alternate.isValid()) or alternate.lightness() > 100:
            alternate = QColor(base)
        window = QColor(base)
        text.setAlpha(255)
        alpha = POPUP_FROST_ALPHA if frost else 255
        base.setAlpha(alpha)
        window.setAlpha(alpha)
        alternate.setAlpha(alpha)

    field = QColor(base.red(), base.green(), base.blue())
    text.setAlpha(255)
    # Keep the theme's own colour whenever it clears the field; only a scheme
    # that would paint the menu on its own foreground falls back.
    if (not text.isValid()) or contrast_ratio(text, field) < 4.5:
        text = _readable_on(field)
    if (not highlight.isValid()) or highlight.alpha() == 0 or contrast_ratio(highlight, field) < 1.5:
        highlight = QColor("#1e293b") if light else QColor("#334155")
    highlight.setAlpha(255)
    if (not highlighted.isValid()) or contrast_ratio(highlighted, highlight) < 4.5:
        highlighted = _readable_on(highlight)
    highlighted.setAlpha(255)
    if contrast_ratio(highlighted, highlight) < 4.5:
        highlight = QColor("#1e293b") if light else QColor("#e2e8f0")
        highlighted = _readable_on(highlight)
        highlight.setAlpha(255)
        highlighted.setAlpha(255)

    roles = {
        QPalette.ColorRole.Base: base,
        QPalette.ColorRole.Window: window,
        QPalette.ColorRole.AlternateBase: alternate,
        QPalette.ColorRole.Text: text,
        QPalette.ColorRole.WindowText: text,
        QPalette.ColorRole.ButtonText: text,
        QPalette.ColorRole.Highlight: highlight,
        QPalette.ColorRole.HighlightedText: highlighted,
    }
    for group in (
        QPalette.ColorGroup.Active,
        QPalette.ColorGroup.Inactive,
        QPalette.ColorGroup.Disabled,
    ):
        for role, color in roles.items():
            pal.setColor(group, role, color)
    return pal


def _bind_menu_palette(widget, pal, *, fill: bool, translucent: bool | None = None) -> None:
    from PySide6.QtGui import QPalette

    if widget is None:
        return
    widget.setPalette(pal)
    widget.setAutoFillBackground(fill)
    widget.setBackgroundRole(QPalette.ColorRole.Base)
    widget.setForegroundRole(QPalette.ColorRole.Text)
    if translucent is not None:
        widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, translucent)
        widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)


def _menu_views(popup, pal):
    from PySide6.QtWidgets import QAbstractItemView, QComboBox

    views = []
    for combo in popup.findChildren(QComboBox):
        # Palette only. Changing autofill here would restyle the closed control.
        combo.setPalette(pal)
        view = combo.view()
        if view is not None and view not in views:
            views.append(view)
    found = popup.findChild(QAbstractItemView)
    if found is not None and found not in views:
        views.append(found)
    return views


def apply_combo_menu_palette(combo) -> None:
    """Copy the host menu colors onto a combo and its list. Opaque, no frost."""
    if combo is None:
        return
    host = _application_palette(combo)
    if host is None:
        return
    pal = menu_palette(host, frost=False)
    combo.setPalette(pal)
    view = combo.view()
    if view is None:
        return
    _bind_menu_palette(view, pal, fill=True, translucent=False)
    _bind_menu_palette(view.viewport(), pal, fill=True, translucent=False)


def apply_popup_material(popup: QWidget) -> None:
    """Color an open combo list from the host theme.

    A light window gets a light field and dark text. The dark frost and the
    Acrylic tint are not applied there: both leave a near-black menu on a
    light desktop.

    macOS gets the opaque field too. A combo list there is its own borderless
    window, and a frost on it has no material behind it to tint: the desktop
    shows straight through the rows. Only Windows keeps the translucent
    material, where Acrylic is drawn by the window itself.
    """
    if popup is None:
        return
    host = _application_palette(popup)
    if host is None:
        return
    light = host_palette_is_light(host)
    frost = (not light) and IS_WINDOWS
    pal = menu_palette(host, frost=frost)
    _bind_menu_palette(popup, pal, fill=not frost, translucent=frost)
    for view in _menu_views(popup, pal):
        _bind_menu_palette(view, pal, fill=not frost, translucent=False)
        _bind_menu_palette(view.viewport(), pal, fill=not frost, translucent=False)
    if not frost:
        return
    try:
        from .dark import is_dark
        dark = is_dark()
    except Exception:
        dark = True
    if IS_WINDOWS:
        apply_windows_acrylic(popup, dark=dark)


class _ComboPopupMaterial(QObject):
    """Apply the desktop material when a combo list opens."""

    _instance = None

    @classmethod
    def instance(cls) -> _ComboPopupMaterial:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget):
            window = watched.window()
            flags = window.windowFlags() if window is not None else Qt.WindowType.Widget
            if window is not None and window is not watched and bool(flags & Qt.WindowType.Popup):
                apply_popup_material(window)
        elif event.type() == QEvent.Type.Hide and isinstance(watched, QWidget):
            # A popup makes Qt re-layer the window's content view, and the
            # material behind it can be left stale and dimmed. Re-assert it on
            # the window that owns the combo; ``apply_glass`` reuses an existing
            # effect view instead of adding one, so repeated cycles cannot stack.
            from PySide6.QtWidgets import QApplication

            window = watched.window()
            flags = window.windowFlags() if window is not None else Qt.WindowType.Widget
            if window is not None and window is not watched and bool(flags & Qt.WindowType.Popup):
                host = QApplication.activeWindow()
                if host is not None and host is not window:
                    apply_glass(host)
        return False


def arm_combo_popups(app) -> None:
    """Watch every combo and give its list the host theme's menu palette."""
    from PySide6.QtWidgets import QComboBox

    if app is None:
        return
    filt = _ComboPopupMaterial.instance()
    for widget in app.allWidgets():
        if not isinstance(widget, QComboBox):
            continue
        apply_combo_menu_palette(widget)
        view = widget.view()
        if view is None:
            continue
        view.removeEventFilter(filt)
        view.installEventFilter(filt)


def apply_dialog_theme(dialog: QDialog) -> None:
    """Apply host OS native window decoration, titlebar styling, and backdrop to a dialog.

    - Windows: applies immersive dark/light mode titlebar, suppresses default accent color
      on caption bar, enables Mica backdrop when policy allows, and installs event filter so styling persists on Show / WinIdChange.
    - macOS: configures Liquid Glass / translucency matching DiagnosticsDialog across all dialogs.
    """
    try:
        from .dark import is_dark
        dark = is_dark()
    except Exception:
        dark = False

    disable_window_maximize(dialog)

    if _is_windows():
        try:
            dialog.setAttribute(Qt.WA_TranslucentBackground, True)
        except Exception:
            pass
        refresh_dialog_theme(dialog, dark=dark)
        try:
            dialog.installEventFilter(_DialogThemeWatcher.instance())
        except Exception:
            pass
    elif IS_MACOS:
        try:
            refresh_dialog_theme(dialog, dark=dark)
            try:
                dialog.installEventFilter(_DialogThemeWatcher.instance())
            except Exception:
                pass
        except Exception as e:
            logger.debug("apply_dialog_theme glass skipped: %s", e)


# ---------------------------------------------------------------------------
# Sidebar material (source-list pane). Windows / Linux never enter this path.
# ---------------------------------------------------------------------------

def _nsview_for_widget(widget: QWidget) -> Any | None:
    """Cocoa view for ``widget``, including when glass is off (drop path)."""
    if not IS_MACOS or widget is None or not _cocoa_session_or_unknown():
        return None
    try:
        import objc

        ptr = int(widget.winId())
        if ptr == 0:
            return None
        return objc.objc_object(c_void_p=ptr)
    except Exception:
        return None


def _sidebar_host_views(window: QWidget):
    view = _nsview_for_widget(window)
    if view is None:
        return None, None, None
    try:
        ns_win = view.window()
        if ns_win is None:
            return None, None, None
        content = ns_win.contentView()
        host = content.superview() if content is not None else None
        if host is None:
            host = content
        return ns_win, content, host
    except Exception:
        return None, None, None


def _find_material_by_id(host, ident: str) -> Any | None:
    if host is None:
        return None
    try:
        for sub in host.subviews():
            try:
                cur = str(sub.identifier() or "")
            except Exception:
                cur = ""
            if cur == ident:
                return sub
            nested = _find_material_by_id(sub, ident)
            if nested is not None:
                return nested
    except Exception:
        return None
    return None


def _find_sidebar_material(host) -> Any | None:
    return _find_material_by_id(host, _SIDEBAR_MATERIAL_ID)


def _find_content_material(host) -> Any | None:
    return _find_material_by_id(host, _CONTENT_MATERIAL_ID)


def drop_sidebar_material(window: QWidget) -> None:
    """Remove the sidebar pane so Reduce Transparency / older hosts stay opaque."""
    watcher = getattr(window, "_sidebar_geo_watcher", None)
    if watcher is not None:
        try:
            nav = getattr(watcher, "_nav", None)
            if nav is not None:
                nav.removeEventFilter(watcher)
        except Exception:
            pass
        setattr(window, "_sidebar_geo_watcher", None)
    _ns_win, _content, host = _sidebar_host_views(window)
    view = _find_sidebar_material(host)
    if view is None:
        setattr(window, "_sidebar_material_view", None)
        return
    try:
        view.removeFromSuperview()
    except Exception:
        pass
    setattr(window, "_sidebar_material_view", None)


def drop_content_material(window: QWidget) -> None:
    """Remove the tinted translucent main content material pane."""
    _ns_win, content, host = _sidebar_host_views(window)
    view = (
        getattr(window, "_content_material_view", None)
        or _find_content_material(host)
        or _find_content_material(content)
    )
    if view is None:
        setattr(window, "_content_material_view", None)
        return
    try:
        view.removeFromSuperview()
    except Exception:
        pass
    setattr(window, "_content_material_view", None)


class _SidebarGeometryWatcher(QObject):
    """Keeps sidebar and main content materials locked edge-to-edge on resize.

    Language switches (e.g. Breton), compact collapse, and splitter drags all
    resize ``_nav_panel`` without necessarily resizing the window itself.
    """

    def __init__(self, window: QWidget, nav: QWidget):
        super().__init__(window)
        self._window = window
        self._nav = nav

    def eventFilter(self, watched, event):  # noqa: N802 (Qt naming)
        etype = event.type()
        if etype in (
            QEvent.Type.Resize,
            QEvent.Type.Move,
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.LayoutRequest,
        ):
            if etype == QEvent.Type.Resize and self._nav is not None:
                w = int(self._nav.width())
                if w >= 8:
                    setattr(self._window, "_tracked_sidebar_width", w)
            sync_sidebar_material(self._window, self._nav)
        return False


def _install_sidebar_watcher(window: QWidget, nav: QWidget) -> None:
    if window is None or nav is None:
        return
    existing = getattr(window, "_sidebar_geo_watcher", None)
    if existing is not None and getattr(existing, "_nav", None) is nav:
        return
    if existing is not None:
        try:
            old_nav = getattr(existing, "_nav", None)
            if old_nav is not None:
                old_nav.removeEventFilter(existing)
        except Exception:
            pass
    watcher = _SidebarGeometryWatcher(window, nav)
    nav.installEventFilter(watcher)
    setattr(window, "_sidebar_geo_watcher", watcher)


def _resolved_sidebar_span(
    window: QWidget,
    nav: QWidget | None,
    host,
    sidebar_width: int | None = None,
) -> tuple[float, float, float, float] | None:
    """Return ``(x, width, host_w, host_h)`` for the live sidebar rail, or None."""
    from PySide6.QtCore import QPoint

    if host is None or nav is None or not nav.isVisible():
        return None
    host_w = float(host.bounds().size.width)
    host_h = float(host.bounds().size.height)
    if host_w < 8 or host_h < 8:
        return None

    live_w = int(nav.width())
    explicit_w = (
        int(sidebar_width)
        if sidebar_width is not None and int(sidebar_width) >= 8
        else None
    )
    if explicit_w is not None:
        width = explicit_w
    else:
        tracked = getattr(window, "_tracked_sidebar_width", None)
        width = live_w if live_w >= 8 else (int(tracked) if tracked else 0)
    if width < 8:
        return None

    rtl = False
    try:
        rtl = window.layoutDirection() == Qt.LayoutDirection.RightToLeft
    except Exception:
        pass
    if rtl:
        x = max(0.0, host_w - float(width))
    else:
        top_left = nav.mapTo(window, QPoint(0, 0))
        x = max(0.0, float(top_left.x()))
        if x > 0 and x + width > host_w:
            x = 0.0
    if x + width > host_w:
        width = int(max(0.0, host_w - x))
    if width < 8:
        return None
    return x, float(width), host_w, host_h


def _sidebar_frame_in_host(
    window: QWidget,
    nav: QWidget,
    host,
    sidebar_width: int | None = None,
) -> Any | None:
    """Full-height sidebar rect in ``host``, behind traffic lights and bottom bar."""
    from AppKit import NSMakeRect

    span = _resolved_sidebar_span(window, nav, host, sidebar_width=sidebar_width)
    if span is None:
        return None
    x, width, _host_w, host_h = span
    return NSMakeRect(x, 0.0, width, float(max(host_h, 1.0)))


def _content_frame_in_host(
    window: QWidget,
    nav: QWidget | None,
    host,
    sidebar_width: int | None = None,
) -> Any | None:
    """Main content rect meeting the sidebar glass edge-to-edge with zero gap."""
    from AppKit import NSMakeRect

    if host is None:
        return None
    host_w = float(host.bounds().size.width)
    host_h = float(host.bounds().size.height)
    if host_w < 8 or host_h < 8:
        return None

    span = _resolved_sidebar_span(window, nav, host, sidebar_width=sidebar_width)
    if span is None:
        return NSMakeRect(0.0, 0.0, host_w, host_h)
    sx, sw, _, _ = span
    if sx <= 1.0:
        # LTR: content starts at the exact right edge of the sidebar glass
        cx = sx + sw
        cw = max(0.0, host_w - cx)
    else:
        # RTL: content occupies everything left of the sidebar glass
        cx = 0.0
        cw = max(0.0, sx)
    if cw < 1.0:
        return None
    return NSMakeRect(cx, 0.0, cw, host_h)


def _sync_appearance_on_view(view, dark: bool | None = None) -> None:
    if view is None:
        return
    if dark is None:
        try:
            from .dark import is_dark

            dark = bool(is_dark())
        except Exception:
            dark = True
    try:
        import AppKit

        name = "NSAppearanceNameVibrantDark" if dark else "NSAppearanceNameVibrantLight"
        appr = AppKit.NSAppearance.appearanceNamed_(getattr(AppKit, name, name))
        if appr is not None:
            view.setAppearance_(appr)
    except Exception:
        pass


def _sync_content_tint_layer(view, dark: bool | None = None, *, seam_on_right: bool = False) -> None:
    """Apply light juicy System-Settings-style scrim + 1px seam on content blur view.

    Uses dedicated child NSViews (``innioasis-content-tint`` and
    ``innioasis-content-seam``) so AppKit's ``NSVisualEffectView`` never
    overwrites or buries them behind its internal backdrop layer.
    """
    if view is None:
        return
    if dark is None:
        try:
            from .dark import is_dark

            dark = bool(is_dark())
        except Exception:
            dark = True
    try:
        from AppKit import NSMakeRect, NSView

        bounds = view.bounds()
        tint_id = "innioasis-content-tint"
        tint_view = _find_material_by_id(view, tint_id)
        if tint_view is None:
            tint_view = NSView.alloc().initWithFrame_(bounds)
            tint_view.setAutoresizingMask_(18)  # WidthSizable | HeightSizable
            try:
                tint_view.setIdentifier_(tint_id)
            except Exception:
                pass
            tint_view.setWantsLayer_(True)
            view.addSubview_(tint_view)
        else:
            tint_view.setFrame_(bounds)
        r, g, b, a = content_material_tint(bool(dark))
        layer = tint_view.layer()
        if layer is not None:
            cg_tint = _cg_color(r, g, b, a)
            if hasattr(layer, "setBackgroundColor_"):
                layer.setBackgroundColor_(cg_tint)
            if hasattr(layer, "setOpaque_"):
                layer.setOpaque_(False)

        # Subtle 1px hairline dividing the high-glass sidebar from content.
        seam_id = "innioasis-content-seam"
        seam_view = _find_material_by_id(view, seam_id)
        seam_x = max(0.0, float(bounds.size.width) - 1.0) if seam_on_right else 0.0
        seam_frame = NSMakeRect(seam_x, 0.0, 1.0, float(max(bounds.size.height, 1.0)))
        if seam_view is None:
            seam_view = NSView.alloc().initWithFrame_(seam_frame)
            # NSViewHeightSizable (16) | MinXMargin (1) when right-anchored
            seam_view.setAutoresizingMask_(17 if seam_on_right else 16)
            try:
                seam_view.setIdentifier_(seam_id)
            except Exception:
                pass
            seam_view.setWantsLayer_(True)
            view.addSubview_(seam_view)
        else:
            seam_view.setFrame_(seam_frame)
            seam_view.setAutoresizingMask_(17 if seam_on_right else 16)
        sr, sg, sb, sa = content_seam_color(bool(dark))
        seam_layer = seam_view.layer()
        if seam_layer is not None:
            cg_seam = _cg_color(sr, sg, sb, sa)
            if hasattr(seam_layer, "setBackgroundColor_"):
                seam_layer.setBackgroundColor_(cg_seam)
            if hasattr(seam_layer, "setOpaque_"):
                seam_layer.setOpaque_(False)
    except Exception:
        logger.debug("Could not apply content material tint", exc_info=True)


def _make_content_material_view(frame, dark: bool | None = None, *, seam_on_right: bool = False):
    """Wallpaper-bleeding content backdrop modeled on macOS 27 System Settings sidebar.

    Uses ``NSVisualEffectMaterialSidebar`` (7) with ``BehindWindow`` blending
    and a light balanced scrim so wallpaper colors visibly bleed through while
    keeping WCAG AA legibility. Compatible with macOS 12 through 27+.
    """
    from AppKit import (
        NSVisualEffectBlendingModeBehindWindow,
        NSVisualEffectMaterialSidebar,
        NSVisualEffectStateActive,
        NSVisualEffectView,
    )

    view = NSVisualEffectView.alloc().initWithFrame_(frame)
    view.setMaterial_(NSVisualEffectMaterialSidebar)
    view.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
    view.setState_(NSVisualEffectStateActive)
    try:
        view.setIdentifier_(_CONTENT_MATERIAL_ID)
    except Exception:
        pass
    view.setAutoresizingMask_(0)
    _sync_appearance_on_view(view, dark=dark)
    _sync_content_tint_layer(view, dark=dark, seam_on_right=seam_on_right)
    return view


def _make_sidebar_material_view(frame, kind: str, dark: bool | None = None):
    """Rail material: Liquid Glass on macOS 26+, sidebar vibrancy before that."""
    # Qt Widgets cannot wrap QNSView as NSGlassEffectView.contentView, so the
    # glass pane sits behind the content view and the Qt rail stays clear.
    # Regular glass is the HIG variant for a text-heavy sidebar.
    if kind == "liquid_glass":
        try:
            import objc
            from AppKit import NSView

            glass_cls = objc.lookUpClass("NSGlassEffectView")
            view = glass_cls.alloc().initWithFrame_(frame)
            inner = NSView.alloc().initWithFrame_(view.bounds())
            inner.setAutoresizingMask_(18)
            view.setContentView_(inner)
            if hasattr(view, "setStyle_"):
                view.setStyle_(0)  # NSGlassEffectViewStyleRegular
            if hasattr(view, "setCornerRadius_"):
                view.setCornerRadius_(0.0)
            _sync_appearance_on_view(view, dark=dark)
            logger.info("Sidebar pane: NSGlassEffectView regular (%s)", kind)
            return view
        except Exception as exc:
            logger.debug("NSGlassEffectView sidebar unavailable: %s", exc)

    from AppKit import (
        NSVisualEffectBlendingModeBehindWindow,
        NSVisualEffectMaterialSidebar,
        NSVisualEffectStateActive,
        NSVisualEffectView,
    )

    view = NSVisualEffectView.alloc().initWithFrame_(frame)
    view.setMaterial_(NSVisualEffectMaterialSidebar)
    view.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
    view.setState_(NSVisualEffectStateActive)
    _sync_appearance_on_view(view, dark=dark)
    logger.info("Sidebar pane: NSVisualEffectView sidebar material (%s)", kind)
    return view


def sync_content_material(
    window: QWidget,
    nav: QWidget | None = None,
    *,
    sidebar_width: int | None = None,
    dark: bool | None = None,
) -> bool:
    """Keep the main content material aligned edge-to-edge with the sidebar."""
    if chrome_material() not in ("liquid_glass", "vibrancy"):
        drop_content_material(window)
        return False
    nav = nav if nav is not None else getattr(window, "_nav_panel", None)
    _ns_win, content, host = _sidebar_host_views(window)
    if content is None:
        return False
    host = host if host is not None else content
    view = (
        getattr(window, "_content_material_view", None)
        or _find_content_material(host)
        or _find_content_material(content)
    )
    if view is None:
        return False
    frame = _content_frame_in_host(window, nav, host, sidebar_width=sidebar_width)
    if frame is None:
        try:
            view.setHidden_(True)
        except Exception:
            pass
        return False
    try:
        seam_on_right = float(frame.origin.x) <= 1.0 and nav is not None and nav.isVisible() and window.layoutDirection() == Qt.LayoutDirection.RightToLeft
        view.setHidden_(False)
        view.setFrame_(frame)
        _sync_appearance_on_view(view, dark=dark)
        _sync_content_tint_layer(view, dark=dark, seam_on_right=seam_on_right)
        if view.superview() != host:
            view.removeFromSuperview()
        host.addSubview_positioned_relativeTo_(view, -1, content)
        return True
    except Exception as exc:
        logger.debug("Could not sync the content material: %s", exc)
        return False


def apply_content_material(
    window: QWidget,
    nav: QWidget | None = None,
    *,
    sidebar_width: int | None = None,
    dark: bool | None = None,
) -> bool:
    """Give the main content pane a subtle Golden Gate Finder tinted translucency."""
    if chrome_material() not in ("liquid_glass", "vibrancy"):
        drop_content_material(window)
        return False
    nav = nav if nav is not None else getattr(window, "_nav_panel", None)
    _ns_win, content, host = _sidebar_host_views(window)
    if host is None or content is None:
        return False
    frame = _content_frame_in_host(window, nav, host, sidebar_width=sidebar_width)
    if frame is None:
        return False
    existing = (
        getattr(window, "_content_material_view", None)
        or _find_content_material(host)
        or _find_content_material(content)
    )
    if existing is not None:
        setattr(window, "_content_material_view", existing)
        return sync_content_material(
            window, nav, sidebar_width=sidebar_width, dark=dark
        )
    try:
        seam_on_right = float(frame.origin.x) <= 1.0 and nav is not None and nav.isVisible() and window.layoutDirection() == Qt.LayoutDirection.RightToLeft
        view = _make_content_material_view(frame, dark=dark, seam_on_right=seam_on_right)
        host.addSubview_positioned_relativeTo_(view, -1, content)
        setattr(window, "_content_material_view", view)
        if _ns_win is not None:
            _clear_content_layer(_ns_win)
        _keep_window_transparent_for_sidebar(window)
        return True
    except Exception as exc:
        logger.debug("Could not apply the content material: %s", exc)
        return False


def set_sidebar_width(window: QWidget, width_px: int) -> bool:
    """Push the live sidebar width so glass panes snap edge-to-edge with zero gap."""
    if window is None:
        return False
    w = max(0, int(width_px))
    setattr(window, "_tracked_sidebar_width", w)
    return sync_sidebar_material(
        window, getattr(window, "_nav_panel", None), sidebar_width=w
    )


def sync_window_materials(
    window: QWidget,
    nav: QWidget | None = None,
    *,
    sidebar_width: int | None = None,
    dark: bool | None = None,
) -> bool:
    """Synchronize both sidebar glass and tinted translucent main content material."""
    return sync_sidebar_material(
        window, nav, sidebar_width=sidebar_width, dark=dark
    )


def sync_sidebar_material(
    window: QWidget,
    nav: QWidget | None = None,
    *,
    sidebar_width: int | None = None,
    dark: bool | None = None,
) -> bool:
    """Keep the sidebar pane and content material aligned with the navigation rail."""
    if chrome_material() not in ("liquid_glass", "vibrancy"):
        drop_sidebar_material(window)
        drop_content_material(window)
        return False
    nav = nav if nav is not None else getattr(window, "_nav_panel", None)
    _ns_win, content, host = _sidebar_host_views(window)
    view = (
        getattr(window, "_sidebar_material_view", None)
        or _find_sidebar_material(content)
        or _find_sidebar_material(host)
    )
    if view is None or nav is None or content is None:
        sync_content_material(window, nav, sidebar_width=sidebar_width, dark=dark)
        return False
    host = host if host is not None else content
    frame = _sidebar_frame_in_host(window, nav, host, sidebar_width=sidebar_width)
    if frame is None:
        try:
            view.setHidden_(True)
        except Exception:
            pass
        sync_content_material(window, nav, sidebar_width=sidebar_width, dark=dark)
        return False
    try:
        view.setHidden_(False)
        view.setFrame_(frame)
        _sync_appearance_on_view(view, dark=dark)
        if view.superview() != host:
            view.removeFromSuperview()
        host.addSubview_positioned_relativeTo_(view, -1, content)
        # Ensure main content material meets the sidebar glass edge-to-edge.
        if getattr(window, "_content_material_view", None) is None:
            apply_content_material(window, nav, sidebar_width=sidebar_width, dark=dark)
        else:
            sync_content_material(window, nav, sidebar_width=sidebar_width, dark=dark)
        _keep_window_transparent_for_sidebar(window)
        return True
    except Exception as exc:
        logger.debug("Could not sync the sidebar material: %s", exc)
        return False


def apply_sidebar_material(
    window: QWidget,
    nav: QWidget | None = None,
    *,
    sidebar_width: int | None = None,
    dark: bool | None = None,
) -> bool:
    """Give the left rail a full-height Liquid Glass / sidebar vibrancy pane on macOS.

    Automatically installs a live resize watcher on ``nav`` so language switches
    (such as Breton), collapse toggles, and splitter drags keep the sidebar
    glass and main content material joined edge-to-edge with zero gap.
    """
    kind = chrome_material()
    if kind not in ("liquid_glass", "vibrancy"):
        drop_sidebar_material(window)
        drop_content_material(window)
        return False
    nav = nav if nav is not None else getattr(window, "_nav_panel", None)
    if nav is None:
        return False
    _install_sidebar_watcher(window, nav)
    _ns_win, content, host = _sidebar_host_views(window)
    if host is None or content is None:
        return False
    frame = _sidebar_frame_in_host(window, nav, host, sidebar_width=sidebar_width)
    if frame is None:
        return False
    existing = (
        getattr(window, "_sidebar_material_view", None)
        or _find_sidebar_material(host)
        or _find_sidebar_material(content)
    )
    if existing is not None:
        window._sidebar_material_view = existing
        return sync_sidebar_material(
            window, nav, sidebar_width=sidebar_width, dark=dark
        )
    try:
        view = _make_sidebar_material_view(frame, kind, dark=dark)
        try:
            view.setIdentifier_(_SIDEBAR_MATERIAL_ID)
        except Exception:
            pass
        view.setAutoresizingMask_(0)
        host.addSubview_positioned_relativeTo_(view, -1, content)
        window._sidebar_material_view = view
        apply_content_material(window, nav, sidebar_width=sidebar_width, dark=dark)
        if _ns_win is not None:
            _clear_content_layer(_ns_win)
        _keep_window_transparent_for_sidebar(window)
        try:
            layer = content.layer()
            host_names = []
            try:
                for sub in host.subviews():
                    host_names.append(str(type(sub)))
            except Exception:
                pass
            logger.info(
                "Sidebar pane frame %.0fx%.0f at %.0f,%.0f opaque=%s layer_opaque=%s blend=%s host=%s subs=%s",
                float(frame.size.width),
                float(frame.size.height),
                float(frame.origin.x),
                float(frame.origin.y),
                bool(_ns_win.isOpaque()) if _ns_win is not None else None,
                bool(layer.isOpaque()) if layer is not None else None,
                int(view.blendingMode()) if hasattr(view, "blendingMode") else None,
                str(type(host)),
                host_names,
            )
        except Exception:
            logger.info(
                "Sidebar pane frame %.0fx%.0f at %.0f,%.0f",
                float(frame.size.width),
                float(frame.size.height),
                float(frame.origin.x),
                float(frame.origin.y),
            )
        return True
    except Exception as exc:
        logger.debug("Could not apply the sidebar material: %s", exc)
        return False
