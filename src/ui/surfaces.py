"""Glass-friendly surfaces that still erase text.

Liquid Glass and WinUI acrylic sit behind the Qt window. The top-level window
is the only widget with ``WA_TranslucentBackground``. A child that changes
its text replaces only its own rect with the backdrop before drawing the new
glyphs. That is ``CompositionMode_Source`` of a transparent color, which lets
the system material show through. It is not ``CompositionMode_Clear``, and it
is not an opaque theme fill.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QLineEdit,
    QTextEdit,
    QWidget,
)


def glass_surfaces_enabled() -> bool:
    """True when macOS can host Liquid Glass or sidebar vibrancy."""
    try:
        from .glass import is_glass_supported
        return bool(is_glass_supported())
    except Exception:
        return False


def sidebar_chrome_enabled() -> bool:
    """True when the navigation rail is the glassy surface."""
    return glass_surfaces_enabled()


def content_material_enabled() -> bool:
    """True on a live macOS Cocoa session hosting tinted translucent content.

    Offscreen tests and Reduce Transparency / Increase Contrast stay opaque.
    """
    if not glass_surfaces_enabled():
        return False
    try:
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is None or app.platformName().lower() != "cocoa":
            return False
        from .glass import content_material_host

        return content_material_host() == "content"
    except Exception:
        return False


def window_surface_color() -> QColor:
    """Opaque theme fill for the content plate (solid / fallback mode)."""
    from .dark import T

    surface = QColor(T().bg)
    if not surface.isValid() or surface.alpha() == 0:
        surface = QColor("#f8fafc")
    surface.setAlpha(255)
    return surface


def content_surface_color() -> QColor:
    """Fill used behind the content area.

    When the native AppKit Golden Gate Finder translucent material view is
    active behind Qt's content view, Qt leaves the backing clear (alpha 0) so
    we never double-tint it into an opaque slab. Otherwise returns the opaque
    theme surface color.
    """
    if content_material_enabled():
        return QColor(0, 0, 0, 0)
    return window_surface_color()


def windows_sidebar_scrim_color() -> QColor:
    """High-glass sidebar scrim for two-tier Windows 11 Acrylic translucency."""
    from .dark import is_dark

    return QColor(20, 22, 28, 72) if is_dark() else QColor(255, 255, 255, 88)


def windows_content_scrim_color() -> QColor:
    """Calmer Mica-like content scrim paired with a high-glass Windows sidebar."""
    from .dark import is_dark

    return QColor(26, 28, 34, 168) if is_dark() else QColor(246, 248, 251, 188)


def card_surface_color() -> QColor:
    """Card fill tuned for juicy translucent macOS/Windows content or opaque hosts."""
    from .dark import T, is_dark

    if content_material_enabled():
        if is_dark():
            return QColor(28, 30, 38, 138)
        return QColor(255, 255, 255, 164)
    fill = QColor(T().bg_card)
    fill.setAlpha(255)
    return fill


def widget_on_sidebar(widget: QWidget) -> bool:
    """True when ``widget`` sits on the glassy navigation rail."""
    if widget is None:
        return False
    win = widget.window()
    nav = getattr(win, "_nav_panel", None) if win is not None else None
    if nav is None:
        return False
    return widget is nav or nav.isAncestorOf(widget)


def rail_span_in(widget: QWidget) -> tuple[int, int] | None:
    """``(x, width)`` of the navigation rail in ``widget`` coordinates."""
    if widget is None:
        return None
    win = widget.window()
    nav = getattr(win, "_nav_panel", None) if win is not None else None
    if nav is None or not nav.isVisible() or nav.width() < 8:
        return None
    from PySide6.QtCore import QPoint

    left = nav.mapTo(win, QPoint(0, 0)).x()
    origin = widget.mapFrom(win, QPoint(left, 0)).x()
    width = int(nav.width())
    tracked = getattr(win, "_tracked_sidebar_width", None)
    if tracked and int(tracked) >= 8 and abs(int(tracked) - width) <= 2:
        width = int(tracked)
    return int(origin), width


def erase_beside_rail(widget: QWidget, dirty_rect, fill: QColor) -> None:
    """Erase ``dirty_rect``: clear over the rail span, ``fill`` on content side.

    Prevents full-width chrome bars (like the bottom Credits / Thanks strip or
    top title bar) from ever painting an opaque band across the sidebar glass.
    """
    from PySide6.QtGui import QRegion

    if widget is None:
        return
    painter = QPainter(widget)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    span = rail_span_in(widget) if sidebar_chrome_enabled() else None
    if span is None:
        painter.fillRect(dirty_rect, fill)
        painter.end()
        return
    rail_x, rail_w = span
    hole = widget.rect().adjusted(0, 0, 0, 0)
    hole.setX(rail_x)
    hole.setWidth(rail_w)
    hole = hole.intersected(dirty_rect)
    if not hole.isEmpty():
        painter.fillRect(hole, QColor(0, 0, 0, 0))
    content_region = QRegion(dirty_rect).subtracted(QRegion(hole))
    if not content_region.isEmpty():
        painter.setClipRegion(content_region)
        painter.fillRect(dirty_rect, fill)
    painter.end()


def paint_content_beside_rail(widget: QWidget) -> None:
    """Fill the content side of a full-width chrome bar; leave the rail clear."""
    if widget is None:
        return
    erase_beside_rail(widget, widget.rect(), content_surface_color())


def card_surface_fill() -> QColor:
    """The flat colour a painted card lays over the window material.

    Matches ``card_surface_color()`` so ``_BackdropErase`` and
    ``_paint_bento_surface`` always agree on both live translucent macOS
    content and opaque fallback hosts.
    """
    return card_surface_color()


def card_fill_under(widget: QWidget) -> QColor | None:
    """The painted card surface behind ``widget``, or ``None`` on bare glass.

    A label or list viewport inside a bento card must erase itself to that card,
    not to the window: the card is a translucent plate, so clearing to
    transparent removes the plate in that rectangle and leaves a visible box
    (the window material is clearer there than the card around it).
    """
    parent = widget.parentWidget() if widget is not None else None
    while parent is not None:
        if (
            (isinstance(parent, (QFrame, QDialog)))
            and parent.property("cssClass") == "card"
            and not getattr(parent, "_glass_clear", False)
        ):
            return card_surface_fill()
        parent = parent.parentWidget()
    return None


class _BackdropErase(QObject):
    """Replace a widget's dirty rect with the backdrop before it draws."""

    def eventFilter(self, obj, event):  # noqa: N802 (Qt naming)
        if event.type() != QEvent.Type.Paint or not isinstance(obj, QWidget):
            return False
        if not glass_surfaces_enabled():
            return False
        dirty = event.rect() if hasattr(event, "rect") else obj.rect()
        fill = card_fill_under(obj)
        if fill is None:
            if widget_on_sidebar(obj):
                fill = QColor(0, 0, 0, 0)
            else:
                fill = content_surface_color()
                # Full-width chrome bars (status bar, Credits container, header)
                # span across BOTH the sidebar rail and the content pane. Keep
                # the rail half transparent so no dark strip cuts off Credits.
                span = rail_span_in(obj) if sidebar_chrome_enabled() else None
                if span is not None:
                    erase_beside_rail(obj, dirty, fill)
                    return False
        painter = QPainter(obj)
        if hasattr(event, "region"):
            painter.setClipRegion(event.region())
        else:
            painter.setClipRect(dirty)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(dirty, fill)
        painter.end()
        return False


def _install_erase(widget: QWidget) -> None:
    if widget is None or getattr(widget, "_backdrop_erase", None) is not None:
        return
    filt = _BackdropErase(widget)
    widget._backdrop_erase = filt
    widget.installEventFilter(filt)


def show_glass_backdrop(widget: QWidget) -> None:
    """Leave this surface unfilled so the system material shows through."""
    if widget is None:
        return
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
    widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
    widget.setAutoFillBackground(False)
    if glass_surfaces_enabled():
        _install_erase(widget)


def _clear_document_background(view: QTextEdit) -> None:
    """Let the widget's own surface show through a text view's document."""
    frame = view.document().rootFrame()
    fmt = frame.frameFormat()
    fmt.setBackground(QBrush(Qt.BrushStyle.NoBrush))
    frame.setFrameFormat(fmt)


def paint_sidebar_host(widget: QWidget) -> None:
    """Leave a rail host unfilled so the sidebar material can show through.

    These hosts span the rail, so they must not run the content erase that
    fills a dirty rect with the solid window plate.
    """
    if widget is None:
        return
    if sidebar_chrome_enabled():
        widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        widget.setAutoFillBackground(False)
        return
    paint_window_surface(widget)


def paint_window_surface(widget: QWidget) -> None:
    """Make a widget *be* the window's content surface, with no plate of its own.

    When the live macOS tinted translucent content material is active behind
    Qt's content view, leaves the widget clear so the native Golden Gate
    Finder-style translucent material shows through without double-tinting.
    On opaque / fallback desktops, paints the theme's solid ``bg`` token.
    """
    if widget is None:
        return
    if content_material_enabled():
        clear = QColor(0, 0, 0, 0)
        widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        widget.setAutoFillBackground(False)
        pal = widget.palette()
        for group in (
            QPalette.ColorGroup.Active,
            QPalette.ColorGroup.Inactive,
            QPalette.ColorGroup.Disabled,
        ):
            pal.setColor(group, QPalette.ColorRole.Window, clear)
            pal.setColor(group, QPalette.ColorRole.Base, clear)
        widget.setPalette(pal)
        return
    # Match the QSS window surface, which is the theme token, not whatever the
    # live application palette happens to hold. During an install those two can
    # disagree (a stale palette after a palette change), and a page plate in the
    # palette's still-light Window role then painted a white band under the
    # card while the window itself stayed dark.
    from .dark import T

    surface = QColor(T().bg)
    if not surface.isValid():
        app = QApplication.instance()
        surface = QColor(app.palette().color(QPalette.ColorRole.Window)) if app is not None else QColor()
    if not surface.isValid() or surface.alpha() == 0:
        surface = QColor("#f8fafc")
    surface.setAlpha(255)
    app = QApplication.instance()
    text = QColor()
    if app is not None:
        text = app.palette().color(QPalette.ColorRole.WindowText)
    if not text.isValid():
        text = QColor("#1a1a1a")
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
    widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
    widget.setAutoFillBackground(True)
    pal = widget.palette()
    for group in (
        QPalette.ColorGroup.Active,
        QPalette.ColorGroup.Inactive,
        QPalette.ColorGroup.Disabled,
    ):
        pal.setColor(group, QPalette.ColorRole.Window, surface)
        # Base is the plate colour on every desktop that has no glass: keeping
        # it here is the visible box this function exists to remove.
        pal.setColor(group, QPalette.ColorRole.Base, surface)
        pal.setColor(group, QPalette.ColorRole.WindowText, text)
    widget.setPalette(pal)


def harmonise_window_plates(root: QWidget) -> None:
    """On solid desktops, give every self-filling child the window surface.

    Pages and bars that never received the app palette keep Qt's native
    default Window role, which paints as a grey plate on the themed window.
    Input widgets keep their own Base role; only the fill colour is moved.
    """
    if root is None:
        return
    if content_material_enabled():
        return
    # The window paints the theme's window token (see _build_qss); match that,
    # not the card token, or the page plates would be skipped as already equal.
    # A stale application palette must not hand these plates a white surface.
    from .dark import T

    surface = QColor(T().bg)
    if not surface.isValid():
        app = QApplication.instance()
        surface = QColor(app.palette().color(QPalette.ColorRole.Window)) if app is not None else QColor()
    surface.setAlpha(255)
    # Scroll views take the window surface on their Base too, so their
    # contents blend in; real text entry widgets keep their own Base.
    input_like = (QLineEdit, QComboBox, QAbstractSpinBox, QTextEdit)
    nav = getattr(root.window() if hasattr(root, "window") else None, "_nav_panel", None)
    for widget in [root, *root.findChildren(QWidget)]:
        if sidebar_chrome_enabled() and nav is not None and (
            widget is nav or nav.isAncestorOf(widget)
        ):
            continue
        scroll = isinstance(widget, QAbstractScrollArea)
        if not widget.autoFillBackground() and not scroll:
            continue
        pal = widget.palette()
        if pal.color(QPalette.ColorRole.Window) == surface and (
            not scroll or pal.color(QPalette.ColorRole.Base) == surface
        ):
            continue
        widget_surface = surface
        if _inside_card(widget):
            from .dark import T

            widget_surface = QColor(T().bg_card)
            widget_surface.setAlpha(255)
        for group in (
            QPalette.ColorGroup.Active,
            QPalette.ColorGroup.Inactive,
            QPalette.ColorGroup.Disabled,
        ):
            pal.setColor(group, QPalette.ColorRole.Window, surface)
            if scroll or not isinstance(widget, input_like):
                pal.setColor(group, QPalette.ColorRole.Base, widget_surface)
        widget.setPalette(pal)


def _inside_card(widget: QWidget) -> bool:
    """Whether the scroll area is nested inside a painted Card surface."""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QFrame) and parent.property("cssClass") == "card":
            return True
        parent = parent.parentWidget()
    return False


def clear_glass_plate(widget: QWidget) -> None:
    """Remove a child plate while keeping scroll views on their card surface.

    Plain labels inherit the card/window surface and should not paint their
    own rectangle. A scroll area's viewport is the exception: native item/text
    painting uses its Base role to erase old content, so match that role to the
    surrounding bento card rather than Window (which creates a visible box).
    """
    if widget is None:
        return
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
    widget.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
    widget.setAutoFillBackground(False)
    if isinstance(widget, QAbstractScrollArea):
        # A local stylesheet changes QStyleSheetStyle for the whole view,
        # replacing the desktop's native scrollbar. The palette and widget
        # attributes below provide the same transparent surface instead.
        widget.setStyleSheet("")
    else:
        widget.setStyleSheet("background: transparent; border: none;")
    if isinstance(widget, QAbstractScrollArea):
        view = widget.viewport()
        if view is not None:
            # The view is a child of the painted card. Do not fill the
            # viewport from Base: that creates a square plate around the
            # release list / notes. Let the card paint show through and
            # erase stale text or rows against that same surface.
            view.setBackgroundRole(QPalette.ColorRole.Base)
            view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
            view.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
            view.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
            view.setAutoFillBackground(False)
            view.setStyleSheet("")
    if isinstance(widget, QTextEdit):
        _clear_document_background(widget)


def seal_updating_text(widget: QWidget, **_unused) -> None:
    """Erase a changing label from the backdrop, then let it draw the new text.

    The width hint keeps a shorter string from shrinking the label below the
    widest one already painted in it. It is capped at the width the layout has
    already granted, because the erase only ever covers the widget's own rect:
    a larger minimum could not have contained an earlier glyph either, and it
    would stop the window from shrinking on every desktop. No opaque fill is
    painted.
    """
    if widget is None:
        return
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
    widget.setAutoFillBackground(False)
    if not glass_surfaces_enabled():
        return
    _install_erase(widget)
    text = widget.text() if hasattr(widget, "text") else ""
    if not text or not hasattr(widget, "fontMetrics"):
        return
    # Nothing has been painted yet when the widget has no width, so there is
    # nothing to seal and no reason to constrain the layout.
    current = widget.width()
    if current <= 0:
        return
    # Rich text still carries the visible words; width is only a hint.
    width = min(widget.fontMetrics().horizontalAdvance(str(text)) + 12, current)
    if width > widget.minimumWidth():
        widget.setMinimumWidth(width)
