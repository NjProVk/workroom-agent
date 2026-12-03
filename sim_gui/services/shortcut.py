"""A shortcut that opens Workroom Agent: on Windows a .lnk with no console window beside it, on
macOS a small Workroom Agent.app in ~/Applications (Launchpad and Spotlight find it).

The shortcut starts pythonw.exe (Python without a console) with main.py, on the desktop and in
the Start menu, with the app's icon (the user's logo when there is one). Paths reach PowerShell
through the environment, never inside the script, so no name can change what it runs.
"""
from __future__ import annotations

import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys

from sim_gui.version import VERSION

ROOT = Path(__file__).resolve().parents[2]
NAME = "Workroom Agent.lnk"
SCRIPT = r"""
$shell = New-Object -ComObject WScript.Shell
if ($env:AGENT_SIM_LINK_FOLDERS) {
  $folders = $env:AGENT_SIM_LINK_FOLDERS -split "`n"
} else {
  $folders = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))
}
foreach ($folder in $folders) {
  if (-not $folder) { continue }
  $path = Join-Path $folder $env:AGENT_SIM_LINK_NAME
  $link = $shell.CreateShortcut($path)
  $link.TargetPath = $env:AGENT_SIM_LINK_TARGET
  $link.Arguments = $env:AGENT_SIM_LINK_ARGUMENTS
  $link.WorkingDirectory = $env:AGENT_SIM_LINK_DIRECTORY
  $link.IconLocation = $env:AGENT_SIM_LINK_ICON
  $link.Description = 'Workroom Agent'
  $link.Save()
  Write-Output $path
}
"""


def pythonw() -> Path:
    """Python without a console: the app's own .venv first, then the Python running the app."""
    for candidate in (ROOT / ".venv" / "Scripts" / "pythonw.exe", Path(sys.executable).with_name("pythonw.exe")):
        if candidate.is_file():
            return candidate
    raise ValueError("pythonw.exe was not found next to Python; run setup.bat again")


def save_icon(icon, path: Path) -> Path:
    """The app's icon as a .ico file for the shortcut, with every size Windows picks from."""
    from sim_gui import brand
    if icon is None or icon.isNull():
        raise ValueError("Could not save the icon for the shortcut")
    return brand.write_ico(path, icon)


MAC_LAUNCHER = """#!/bin/sh
# Workroom Agent: started from the Dock, Launchpad or Spotlight. The app writes its output to its log.
cd {root} || exit 1
exec {python} {main} "$@"
"""


def mac_python() -> Path:
    for candidate in (ROOT / ".venv" / "bin" / "python3", ROOT / ".venv" / "bin" / "python", Path(sys.executable)):
        if candidate.is_file():
            return candidate
    raise ValueError("Python was not found in .venv: run ./setup.sh first")


def make_mac_app(icon, folder: Path | None = None) -> list[str]:
    """~/Applications/Workroom Agent.app: a launcher script, its Info.plist and the app's icon."""
    bundle = (folder or Path.home() / "Applications") / "Workroom Agent.app"
    contents = bundle / "Contents"
    (contents / "MacOS").mkdir(parents=True, exist_ok=True)
    (contents / "Resources").mkdir(parents=True, exist_ok=True)
    launcher = contents / "MacOS" / "workroom-agent"
    launcher.write_text(MAC_LAUNCHER.format(root=shlex.quote(str(ROOT)), python=shlex.quote(str(mac_python())),
                                            main=shlex.quote(str(ROOT / "main.py"))), encoding="utf-8")
    launcher.chmod(0o755)
    info = {"CFBundleName": "Workroom Agent", "CFBundleDisplayName": "Workroom Agent", "CFBundleExecutable": "workroom-agent",
            "CFBundleIdentifier": "app.workroom.agent", "CFBundlePackageType": "APPL", "CFBundleShortVersionString": VERSION,
            "LSMinimumSystemVersion": "11.0", "NSHighResolutionCapable": True}
    if icon is not None:
        from PySide6.QtCore import QSize
        image = icon.pixmap(QSize(512, 512)).toImage()
        # Qt writes .icns on macOS; elsewhere a PNG stands in (the bundle still opens).
        if image.save(str(contents / "Resources" / "app.icns"), "ICNS") or image.save(str(contents / "Resources" / "app.png"), "PNG"):
            info["CFBundleIconFile"] = "app.icns" if (contents / "Resources" / "app.icns").exists() else "app.png"
    with open(contents / "Info.plist", "wb") as handle:
        plistlib.dump(info, handle)
    return [str(bundle)]


def make(icon_file: Path, folders: list[Path] | None = None) -> list[str]:
    """Write the shortcut; returns where it was put."""
    if os.name != "nt":
        raise ValueError("Shortcuts are made on Windows and macOS; on Linux the release's install-desktop-entry.sh adds the menu entry")
    environment = {**os.environ, "AGENT_SIM_LINK_NAME": NAME, "AGENT_SIM_LINK_TARGET": str(pythonw()),
                   "AGENT_SIM_LINK_ARGUMENTS": f'"{ROOT / "main.py"}"', "AGENT_SIM_LINK_DIRECTORY": str(ROOT),
                   "AGENT_SIM_LINK_ICON": str(icon_file), "AGENT_SIM_LINK_FOLDERS": "\n".join(map(str, folders or []))}
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", SCRIPT],
                            env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    paths = [line.strip() for line in result.stdout.splitlines() if line.strip().lower().endswith(".lnk")]
    if result.returncode or not paths:
        raise ValueError("Could not make the shortcut: " + (result.stderr.strip().splitlines() or ["PowerShell failed"])[-1])
    # The app's id on each: notifications then carry the shortcut's name, "Workroom Agent".
    from sim_gui.win_identity import stamp_shortcut
    for path in paths:
        stamp_shortcut(Path(path))
    return paths
