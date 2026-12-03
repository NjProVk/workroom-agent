"""Select and build the platform backend for the current OS/session."""

from __future__ import annotations

import sys

from .base import Platform


def create_platform(uia_timeout_ms: int = 5000) -> Platform:
    if sys.platform == "win32":
        from .windows import create_windows_platform

        return create_windows_platform(uia_timeout_ms)
    if sys.platform.startswith("linux"):
        from .linux import create_linux_platform

        return create_linux_platform(uia_timeout_ms)
    raise RuntimeError(f"unsupported platform: {sys.platform} (supported: Windows, Linux)")
