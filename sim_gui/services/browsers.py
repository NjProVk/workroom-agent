"""Find a Chromium-based browser for --app windows. No Qt here: the engine process uses it too."""
from __future__ import annotations

import os
from pathlib import Path
import shutil

BROWSERS = (("chrome", r"Google\Chrome\Application\chrome.exe"), ("edge", r"Microsoft\Edge\Application\msedge.exe"),
            ("chrome", r"Chromium\Application\chrome.exe"))
# Linux and macOS: commands on PATH, then app bundles. Chromium-based only, for --app windows.
UNIX_BROWSERS = (("chrome", "google-chrome-stable"), ("chrome", "google-chrome"), ("chrome", "chromium"),
                 ("chrome", "chromium-browser"), ("edge", "microsoft-edge-stable"), ("edge", "microsoft-edge"),
                 ("chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                 ("chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium"),
                 ("edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                 ("chrome", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
                 # A Mac app installed for one user lives in ~/Applications.
                 ("chrome", str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome")),
                 ("edge", str(Path.home() / "Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")))


def find_browser(preferred="auto"):
    if os.name != "nt":
        for name, command in UNIX_BROWSERS:
            path = shutil.which(command) or (command if command.startswith("/") and Path(command).is_file() else None)
            if preferred in {"auto", name} and path:
                return path
        return None
    roots = [os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    for name, relative in BROWSERS:
        for root in filter(None, roots):
            path = Path(root) / relative
            if preferred in {"auto", name} and path.is_file():
                return str(path)
    return None
