"""Segmented controls for Select Software.

The same control answers a mouse click and a keyboard activation. Tab and
the arrow keys move the focus; Enter activates whatever is focused. Nothing
here imports Qt.
"""

from __future__ import annotations

import re

# Longer labels first so "Install from a file" is not read as "Install".
_LABELS = (
    ("Open project website", "action_website"),
    ("View author on GitHub", "action_author"),
    ("Install from a file", "file"),
    ("Open release page", "open_release"),
    ("Report an issue", "action_bug"),
    ("Keep my data:", "keep"),
    ("Check again", "refresh"),
    ("Support Us", "support"),
    ("Software:", "software"),
    ("Download", "download"),
    ("Get help", "action_chat"),
    ("Settings", "settings"),
    ("Language", "language"),
    ("Refresh", "refresh"),
    ("Notices", "notices"),
    ("Updates", "updates"),
    ("Credits", "credits"),
    ("Themes", "themes"),
    ("Install", "install"),
    ("Brand:", "brand"),
    ("Model:", "model"),
    ("Type:", "type"),
    ("Back", "back"),
    ("Next", "next"),
    ("Menu", "menu"),
)


def control_order(state) -> list[str]:
    """Every control on Select Software, left to right, top to bottom."""
    order = ["back", "next", "brand", "model", "type", "software", "refresh", "list"]
    package = getattr(state, "package", None)
    if package is not None:
        from .catalog import firmware_action_links

        releases = getattr(state, "releases", None) or []
        idx = getattr(state, "index", 0)
        rel = None
        if 0 <= idx < len(releases):
            row = releases[idx]
            rel = {"html_url": getattr(row, "html_url", ""), "tag_name": getattr(row, "tag", ""), "name": getattr(row, "name", "")}
        for item in firmware_action_links(package, rel=rel):
            order.append(item["control"])
    order += ["keep", "install", "file"]
    if (state.software or "").casefold() == "rockbox":
        order.append("themes")
    order += ["settings", "support", "language", "notices", "updates", "credits", "menu"]
    return order


def cycle_focus(state, step: int) -> str:
    """Move focus by ``step`` controls and return the newly focused one."""
    order = control_order(state)
    if not order:
        return state.focus
    try:
        index = order.index(state.focus)
    except ValueError:
        index = 0
    state.focus = order[(index + step) % len(order)]
    return state.focus


def segment(focused: bool, label: str) -> str:
    """A button. The focused one is marked so a keyboard user can see it."""
    if focused:
        return f"« {label} »"
    return f"[ {label} ]"


def spans_on_line(line: str) -> list[tuple[str, int, int]]:
    """``(control, start, end)`` for every button drawn on ``line``."""
    found: list[tuple[str, int, int]] = []
    occupied: list[tuple[int, int]] = []
    for label, control in _LABELS:
        for match in re.finditer(re.escape(label), line):
            start = match.start()
            # Include only the button's own wrapping bracket/guillemet so
            # spaces between adjacent buttons never cause overlaps.
            close_char = ""
            if start >= 2 and line[start - 2:start] in ("[ ", "« "):
                close_char = "]" if line[start - 2] == "[" else "»"
                start -= 2
            elif start >= 1 and line[start - 1] in "[«":
                close_char = "]" if line[start - 1] == "[" else "»"
                start -= 1
            end = match.end()
            if close_char:
                close_pos = line.find(close_char, end)
                if close_pos != -1:
                    end = close_pos + 1
            elif end + 2 <= len(line) and line[end:end + 2] in (" ]", " »"):
                end += 2
            elif end + 1 <= len(line) and line[end] in "]»":
                end += 1
            if any(not (end <= left or start >= right) for left, right in occupied):
                continue
            occupied.append((start, end))
            found.append((control, start, end))
    found.sort(key=lambda item: item[1])
    return found


def hit(lines: list[str], x: int, y: int) -> str | None:
    """The control under a pointer, or ``None`` when the click missed."""
    if y < 0 or y >= len(lines) or x < 0:
        return None
    line = lines[y]
    for control, start, end in spans_on_line(line):
        if start <= x < end:
            return control
    if re.match(r"^[> ] \S", line):
        return "list"
    return None


def parse_mouse_event(text: str) -> dict | None:
    """Parse an SGR mouse report (``CSI < btn ; x ; y M/m``) into a structured event.

    Supports left/middle/right clicks, releases, and wheel up/down (64/65).
    """
    match = re.search(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])", text or "")
    if not match:
        return None
    button = int(match.group(1))
    x = int(match.group(2)) - 1
    y = int(match.group(3)) - 1
    terminator = match.group(4)
    if button & 64:
        kind = "wheel_down" if (button & 1) else "wheel_up"
    elif terminator == "m":
        kind = "release"
    else:
        kind = "press"
    return {"kind": kind, "button": button, "x": x, "y": y}


def hit_page(state, lines: list[str], x: int, y: int) -> tuple[str, object] | None:
    """Map a mouse click on any TUI/CLI screen to the same action as keyboard input."""
    if y < 0 or y >= len(lines) or x < 0:
        return None
    line = lines[y]
    control = hit(lines, x, y)
    if control and control != "list":
        return ("control", control)
    page = getattr(state, "page", "software")
    if page == "software":
        if re.match(r"^[> ] \S", line):
            release_rows = [i for i, row in enumerate(lines) if re.match(r"^[> ] \S", row)]
            if y in release_rows:
                return ("release", release_rows.index(y))
        return None
    if page == "settings":
        match = re.match(r"^[> ]\s*(\d+)\s", line)
        if match:
            return ("setting", int(match.group(1)) - 1)
    elif page == "language":
        match = re.match(r"^[> ]\s*(\d+)\s", line)
        if match:
            return ("language", int(match.group(1)) - 1)
    elif page == "menu":
        match = re.match(r"^(\d+)\s+\S", line.strip())
        if match:
            return ("menu", int(match.group(1)) - 1)
    elif page in ("notices", "support", "credits", "update"):
        url_match = re.search(r"https?://\S+", line)
        if url_match:
            return ("url", url_match.group(0).rstrip(".,;)"))
    return None
