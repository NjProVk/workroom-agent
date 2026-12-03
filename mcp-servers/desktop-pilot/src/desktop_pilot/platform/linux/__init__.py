"""Linux backends. X11 is the fully supported path; Wayland is experimental.

Selection: DESKTOP_PILOT_LINUX_BACKEND=x11|wayland, otherwise XDG_SESSION_TYPE / WAYLAND_DISPLAY / DISPLAY.
"""

from __future__ import annotations

import os

from ..base import OcrBackend, Platform


def detect_session() -> str:
    forced = os.environ.get("DESKTOP_PILOT_LINUX_BACKEND", "").strip().lower()
    if forced in ("x11", "wayland"):
        return forced
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session == "x11":
        return "x11"
    if session == "wayland" or os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    raise RuntimeError(
        "no graphical session found (DISPLAY / WAYLAND_DISPLAY are not set). Start the server from inside "
        "the desktop session or pass these variables in the MCP client config."
    )


def create_linux_platform(uia_timeout_ms: int = 5000) -> Platform:
    from .atspi import AtspiAccessibility
    from .common import CliClipboard, TesseractOcr

    session = detect_session()
    ocr: OcrBackend = TesseractOcr()
    if session == "x11":
        from .x11 import X11Input, X11Screen, X11System, X11Windows, XConn

        conn = XConn()
        return Platform(
            name="linux-x11",
            screen=X11Screen(conn),
            input=X11Input(conn),
            windows=X11Windows(conn),
            accessibility=AtspiAccessibility(uia_timeout_ms),
            clipboard=CliClipboard(wayland=False),
            system=X11System(),
            ocr=ocr,
        )
    from .common import which
    from .wayland import KdotoolWindows, NoWindows, WaylandInput, WaylandScreen, WaylandSystem

    screen = WaylandScreen()
    notes = ["Wayland backend is EXPERIMENTAL: screenshots via grim/spectacle/gnome-screenshot, input via ydotool, "
             "window list only with kdotool (KDE). For full support log in to an X11 session."]
    windows = KdotoolWindows() if which("kdotool") else NoWindows()
    if isinstance(windows, NoWindows):
        notes.append("window list unavailable (no kdotool): use screenshots to find windows")
    return Platform(
        name="linux-wayland",
        screen=screen,
        input=WaylandInput(screen),
        windows=windows,
        accessibility=AtspiAccessibility(uia_timeout_ms),
        clipboard=CliClipboard(wayland=True),
        system=WaylandSystem(),
        ocr=ocr,
        notes=notes,
    )
