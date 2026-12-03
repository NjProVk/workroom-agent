"""Windows backend: Win32 (SendInput, DWM, GDI) + UI Automation."""

from __future__ import annotations

import sys

from ..base import Platform


def create_windows_platform(uia_timeout_ms: int = 5000) -> Platform:
    from . import win32

    # Must happen before anything touches windows/GDI: all coordinates become physical pixels.
    mode = win32.ensure_dpi_awareness()
    sys.coinit_flags = 0  # comtypes: initialise COM as MTA in the importing thread

    from .clipboard import WindowsClipboard
    from .input import WindowsInput
    from .ocr import WindowsOcr
    from .screen import WindowsScreen
    from .system import WindowsSystem
    from .uia import UIAccessibility
    from .windows import WindowsWindows

    notes = []
    if mode not in ("per_monitor_v2", "per_monitor"):
        notes.append(f"DPI awareness is '{mode}' (expected per_monitor_v2); coordinates may be scaled on some monitors")
    return Platform(
        name="windows",
        screen=WindowsScreen(),
        input=WindowsInput(),
        windows=WindowsWindows(),
        accessibility=UIAccessibility(timeout_ms=uia_timeout_ms),
        clipboard=WindowsClipboard(),
        system=WindowsSystem(),
        ocr=WindowsOcr(),
        notes=notes,
    )
