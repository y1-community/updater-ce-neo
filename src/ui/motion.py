"""Reduced-motion-aware Qt animation utilities.

Implements lightweight, interruptible transitions following platform HIG timing:
- UI entrances/exits use ease-out deceleration under 250ms (never ease-in).
- Rapid triggers stop and retarget the active animation from its live value.
- Reduced-motion settings on macOS, Windows, and Linux collapse movement into
  instant changes or short opacity fades.
- Zero endless loops.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Callable

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
    QPropertyAnimation,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QGraphicsOpacityEffect, QStackedWidget, QWidget

logger = logging.getLogger(__name__)

# Shared duration tokens (ms). Keep ordinary UI transitions under 300ms.
DURATION_PRESS_MS = 120
DURATION_HOVER_MS = 150
DURATION_SWAP_MS = 180
DURATION_PANEL_MS = 220
DURATION_REDUCED_MS = 100


def _is_offscreen() -> bool:
    app = QGuiApplication.instance()
    if app is not None:
        try:
            return app.platformName().lower() in ("offscreen", "minimal", "vnc")
        except Exception:
            pass
    return os.environ.get("QT_QPA_PLATFORM", "").split(":")[0].strip().lower() in (
        "offscreen",
        "minimal",
        "vnc",
    )


def _linux_reduced_motion() -> bool:
    """Check GTK and KDE config files without spawning a subprocess."""
    home = os.path.expanduser("~")
    config_root = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")

    kde_path = os.path.join(config_root, "kdeglobals")
    try:
        with open(kde_path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                raw = line.strip()
                if raw.startswith("#") or "=" not in raw:
                    continue
                key, value = raw.split("=", 1)
                if key.strip().lower() == "animationdurationfactor":
                    try:
                        if float(value.strip()) <= 0.0:
                            return True
                    except ValueError:
                        pass
    except OSError:
        pass

    for rel in (
        os.path.join("gtk-4.0", "settings.ini"),
        os.path.join("gtk-3.0", "settings.ini"),
    ):
        try:
            with open(
                os.path.join(config_root, rel), encoding="utf-8", errors="replace"
            ) as handle:
                for line in handle:
                    raw = line.strip()
                    if raw.startswith("#") or "=" not in raw:
                        continue
                    key, value = raw.split("=", 1)
                    if key.strip().lower() == "gtk-enable-animations":
                        val = value.strip().lower()
                        if val in ("0", "false", "no", "off"):
                            return True
                        if val in ("1", "true", "yes", "on"):
                            return False
        except OSError:
            continue
    return False


def prefers_reduced_motion() -> bool:
    """True when the host OS asks apps to reduce or disable UI animations."""
    if sys.platform == "darwin":
        try:
            from AppKit import NSWorkspace

            ws = NSWorkspace.sharedWorkspace()
            probe = getattr(ws, "accessibilityDisplayShouldReduceMotion", None)
            return bool(probe()) if callable(probe) else False
        except Exception:
            return False

    if sys.platform == "win32":
        try:
            import ctypes

            # SPI_GETCLIENTAREAANIMATION = 0x1042
            enabled = ctypes.c_int(1)
            ok = ctypes.windll.user32.SystemParametersInfoW(
                0x1042, 0, ctypes.byref(enabled), 0
            )
            if ok:
                return not bool(enabled.value)
        except Exception:
            return False
        return False

    if sys.platform.startswith("linux"):
        return _linux_reduced_motion()

    return False


def ease_out_curve() -> QEasingCurve:
    """Strong ease-out deceleration for entrances, exits, and state changes."""
    return QEasingCurve(QEasingCurve.Type.OutCubic)


def ease_in_out_curve() -> QEasingCurve:
    """Smooth acceleration and deceleration for on-screen movement."""
    return QEasingCurve(QEasingCurve.Type.InOutCubic)


def spring_settle_curve(overshoot: float = 0.0) -> QEasingCurve:
    """Critically damped curve by default; tiny overshoot only when earned."""
    if overshoot <= 0.0:
        return QEasingCurve(QEasingCurve.Type.OutQuart)
    curve = QEasingCurve(QEasingCurve.Type.OutBack)
    curve.setOvershoot(min(1.0, float(overshoot)))
    return curve


def _stop_existing(target: QObject, slot_attr: str) -> None:
    prev = getattr(target, slot_attr, None)
    if prev is not None:
        try:
            prev.stop()
        except Exception:
            pass
        setattr(target, slot_attr, None)


def _clear_opacity_effect(widget: QWidget) -> None:
    """Drop a temporary opacity effect so native views stay sharp."""
    try:
        effect = widget.graphicsEffect()
        if isinstance(effect, QGraphicsOpacityEffect) and getattr(
            effect, "_motion_owned", False
        ):
            widget.setGraphicsEffect(None)
    except Exception:
        pass


def fade_in_widget(
    widget: QWidget | None,
    duration_ms: int = DURATION_SWAP_MS,
    *,
    start_opacity: float = 0.0,
    end_opacity: float = 1.0,
    clear_effect: bool = True,
    on_finished: Callable[[], None] | None = None,
) -> QPropertyAnimation | None:
    """Fade a widget in with ease-out timing, cleaning up its graphics effect.

    Skips the effect offscreen or when the widget is hidden. Under reduced
    motion, uses a short opacity settle only.
    """
    if widget is None:
        if callable(on_finished):
            on_finished()
        return None

    slot = "_motion_fade_anim"
    _stop_existing(widget, slot)

    if _is_offscreen() or not widget.isVisible():
        _clear_opacity_effect(widget)
        if callable(on_finished):
            on_finished()
        return None

    effective_ms = (
        DURATION_REDUCED_MS if prefers_reduced_motion() else max(1, int(duration_ms))
    )
    existing = widget.graphicsEffect()
    if isinstance(existing, QGraphicsOpacityEffect) and getattr(
        existing, "_motion_owned", False
    ):
        effect = existing
        begin = float(effect.opacity())
    else:
        effect = QGraphicsOpacityEffect(widget)
        effect._motion_owned = True
        widget.setGraphicsEffect(effect)
        begin = max(0.0, min(1.0, float(start_opacity)))

    target = max(0.0, min(1.0, float(end_opacity)))
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(effective_ms)
    anim.setEasingCurve(ease_out_curve())
    anim.setStartValue(begin)
    anim.setEndValue(target)

    def _done() -> None:
        if getattr(widget, slot, None) is anim:
            setattr(widget, slot, None)
        if clear_effect and target >= 0.999:
            _clear_opacity_effect(widget)
        if callable(on_finished):
            on_finished()

    anim.finished.connect(_done)
    setattr(widget, slot, anim)
    anim.start()
    return anim


def crossfade_stacked_widget(
    stack: QStackedWidget | None,
    index: int,
    duration_ms: int = DURATION_SWAP_MS,
) -> QPropertyAnimation | None:
    """Switch a ``QStackedWidget`` page and fade the incoming page cleanly.

    Interruptible: rapid page changes stop the prior fade and land on the
    requested page with no queued backlog or layout shift.
    """
    if stack is None:
        return None
    if index < 0 or index >= stack.count():
        return None
    if stack.currentIndex() == index:
        return None

    prev_widget = stack.currentWidget()
    if prev_widget is not None:
        _stop_existing(prev_widget, "_motion_fade_anim")
        _clear_opacity_effect(prev_widget)

    stack.setCurrentIndex(index)
    incoming = stack.currentWidget()
    if incoming is None:
        return None
    return fade_in_widget(
        incoming,
        duration_ms=duration_ms,
        start_opacity=0.82 if prefers_reduced_motion() else 0.0,
        end_opacity=1.0,
    )


def animate_property(
    target: QObject | None,
    prop_name: bytes,
    end_value,
    duration_ms: int = DURATION_PANEL_MS,
    *,
    start_value=None,
    curve: QEasingCurve | None = None,
    on_finished: Callable[[], None] | None = None,
) -> QPropertyAnimation | None:
    """Animate any Qt property cleanly, snapping immediately under reduced motion."""
    if target is None:
        if callable(on_finished):
            on_finished()
        return None

    key = prop_name.decode("ascii", errors="ignore")
    slot = f"_motion_prop_{key}"
    _stop_existing(target, slot)

    if prefers_reduced_motion() or _is_offscreen() or duration_ms <= 0:
        target.setProperty(key, end_value)
        if callable(on_finished):
            on_finished()
        return None

    begin = target.property(key) if start_value is None else start_value
    anim = QPropertyAnimation(target, prop_name, target)
    anim.setDuration(max(1, int(duration_ms)))
    anim.setEasingCurve(curve if curve is not None else ease_out_curve())
    anim.setStartValue(begin)
    anim.setEndValue(end_value)

    def _done() -> None:
        if getattr(target, slot, None) is anim:
            setattr(target, slot, None)
        if callable(on_finished):
            on_finished()

    anim.finished.connect(_done)
    setattr(target, slot, anim)
    anim.start()
    return anim


def animate_widget_width(
    widget: QWidget | None,
    target_width: int,
    duration_ms: int = DURATION_PANEL_MS,
    *,
    on_step: Callable[[int], None] | None = None,
    on_finished: Callable[[], None] | None = None,
) -> QVariantAnimation | None:
    """Smoothly transition a fixed-width panel (such as a sidebar).

    Calls ``on_step(width)`` on each frame so attached native glass panes stay
    locked edge-to-edge with zero gap during the transition.
    """
    if widget is None:
        if callable(on_finished):
            on_finished()
        return None

    target_w = max(0, int(target_width))
    slot = "_motion_width_anim"
    _stop_existing(widget, slot)

    current_w = max(0, int(widget.width()))
    if (
        current_w == target_w
        or prefers_reduced_motion()
        or _is_offscreen()
        or not widget.isVisible()
        or duration_ms <= 0
    ):
        widget.setFixedWidth(target_w)
        if callable(on_step):
            on_step(target_w)
        if callable(on_finished):
            on_finished()
        return None

    anim = QVariantAnimation(widget)
    anim.setDuration(max(1, int(duration_ms)))
    anim.setEasingCurve(ease_out_curve())
    anim.setStartValue(current_w)
    anim.setEndValue(target_w)

    def _apply(val) -> None:
        w = max(0, int(round(float(val))))
        widget.setFixedWidth(w)
        if callable(on_step):
            on_step(w)

    def _done() -> None:
        if getattr(widget, slot, None) is anim:
            setattr(widget, slot, None)
        widget.setFixedWidth(target_w)
        if callable(on_step):
            on_step(target_w)
        if callable(on_finished):
            on_finished()

    anim.valueChanged.connect(_apply)
    anim.finished.connect(_done)
    setattr(widget, slot, anim)
    anim.start()
    return anim


def animate_height_disclosure(
    widget: QWidget | None,
    expanded: bool,
    *,
    target_height: int | None = None,
    duration_ms: int = DURATION_SWAP_MS,
    on_finished: Callable[[], None] | None = None,
) -> QVariantAnimation | None:
    """Expand or collapse a disclosure section smoothly without layout jumps."""
    if widget is None:
        if callable(on_finished):
            on_finished()
        return None

    slot = "_motion_height_anim"
    _stop_existing(widget, slot)

    if expanded:
        measured = (
            int(target_height)
            if target_height is not None
            else max(0, int(widget.sizeHint().height()))
        )
        goal = max(0, measured)
    else:
        goal = 0

    if (
        prefers_reduced_motion()
        or _is_offscreen()
        or duration_ms <= 0
    ):
        if expanded:
            widget.setMaximumHeight(16777215)
            widget.setVisible(True)
        else:
            widget.setMaximumHeight(0)
            widget.setVisible(False)
        if callable(on_finished):
            on_finished()
        return None

    begin = int(widget.height()) if widget.isVisible() else 0
    if expanded:
        widget.setMaximumHeight(begin)
        widget.setVisible(True)

    anim = QVariantAnimation(widget)
    anim.setDuration(max(1, int(duration_ms)))
    anim.setEasingCurve(ease_out_curve())
    anim.setStartValue(begin)
    anim.setEndValue(goal)

    def _apply(val) -> None:
        widget.setMaximumHeight(max(0, int(round(float(val)))))

    def _done() -> None:
        if getattr(widget, slot, None) is anim:
            setattr(widget, slot, None)
        if expanded:
            widget.setMaximumHeight(16777215)
        else:
            widget.setMaximumHeight(0)
            widget.setVisible(False)
        if callable(on_finished):
            on_finished()

    anim.valueChanged.connect(_apply)
    anim.finished.connect(_done)
    setattr(widget, slot, anim)
    anim.start()
    return anim


def slide_crossfade_widget(
    container: QWidget | None,
    widget: QWidget | None,
    *,
    direction: int = 1,
    duration_ms: int = DURATION_PANEL_MS,
    distance_px: int = 24,
    on_finished: Callable[[], None] | None = None,
) -> QPropertyAnimation | None:
    """Directional slide + fade entrance for conversational onboarding steps.

    Moves ``widget`` gently into place along X (``direction=1`` slides in from
    right, ``-1`` from left) while fading opacity 0 -> 1. Interruptible: stops
    any active slide/fade on ``widget``. Snaps immediately with zero movement
    when ``prefers_reduced_motion()`` is True or under offscreen tests.
    """
    target = widget if widget is not None else container
    if target is None:
        if callable(on_finished):
            on_finished()
        return None

    slide_slot = "_motion_slide_anim"
    _stop_existing(target, slide_slot)
    _stop_existing(target, "_motion_fade_anim")

    rest_pos = getattr(target, "_motion_rest_pos", None)
    if rest_pos is None:
        rest_pos = target.pos()
        setattr(target, "_motion_rest_pos", QPoint(rest_pos))
    else:
        rest_pos = QPoint(rest_pos)

    if prefers_reduced_motion() or _is_offscreen() or not target.isVisible() or duration_ms <= 0:
        _clear_opacity_effect(target)
        try:
            target.move(rest_pos)
        except Exception:
            pass
        if callable(on_finished):
            on_finished()
        return None

    offset_x = int(distance_px) if int(direction) >= 0 else -int(distance_px)
    start_pos = QPoint(rest_pos.x() + offset_x, rest_pos.y())
    target.move(start_pos)

    slide_anim = QPropertyAnimation(target, b"pos", target)
    slide_anim.setDuration(max(1, int(duration_ms)))
    slide_anim.setEasingCurve(ease_out_curve())
    slide_anim.setStartValue(start_pos)
    slide_anim.setEndValue(rest_pos)

    fade_anim = fade_in_widget(
        target,
        duration_ms=duration_ms,
        start_opacity=0.0,
        end_opacity=1.0,
        clear_effect=True,
    )

    def _done() -> None:
        if getattr(target, slide_slot, None) is slide_anim:
            setattr(target, slide_slot, None)
        try:
            target.move(rest_pos)
        except Exception:
            pass
        if fade_anim is not None:
            try:
                fade_anim.stop()
            except Exception:
                pass
        _clear_opacity_effect(target)
        if callable(on_finished):
            on_finished()

    slide_anim.finished.connect(_done)
    setattr(target, slide_slot, slide_anim)
    slide_anim.start()
    return slide_anim


def run_step_breather(
    on_done: Callable[[], None],
    *,
    duration_ms: int = 380,
    owner: QObject | None = None,
) -> QTimer | None:
    """Calm cancelable breather delay between manual onboarding transitions.

    Invokes ``on_done()`` immediately when ``prefers_reduced_motion()`` is True
    or under ``QT_QPA_PLATFORM=offscreen`` so tests and reduced-motion users
    never wait. Passing ``owner`` cancels any prior pending breather on that
    owner automatically.
    """
    if not callable(on_done):
        return None

    slot = "_motion_breather_timer"
    if owner is not None:
        prev = getattr(owner, slot, None)
        if prev is not None:
            try:
                prev.stop()
                prev.deleteLater()
            except Exception:
                pass
            setattr(owner, slot, None)

    if prefers_reduced_motion() or _is_offscreen() or duration_ms <= 0:
        on_done()
        return None

    timer = QTimer(owner)
    timer.setSingleShot(True)
    timer.setInterval(max(1, int(duration_ms)))

    def _fire() -> None:
        if owner is not None and getattr(owner, slot, None) is timer:
            setattr(owner, slot, None)
        on_done()
        try:
            timer.deleteLater()
        except Exception:
            pass

    timer.timeout.connect(_fire)
    if owner is not None:
        setattr(owner, slot, timer)
    timer.start()
    return timer


__all__ = [
    "DURATION_HOVER_MS",
    "DURATION_PANEL_MS",
    "DURATION_PRESS_MS",
    "DURATION_REDUCED_MS",
    "DURATION_SWAP_MS",
    "animate_height_disclosure",
    "animate_property",
    "animate_widget_width",
    "crossfade_stacked_widget",
    "ease_in_out_curve",
    "ease_out_curve",
    "fade_in_widget",
    "prefers_reduced_motion",
    "run_step_breather",
    "slide_crossfade_widget",
    "spring_settle_curve",
]
