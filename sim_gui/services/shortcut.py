"""A Windows shortcut that opens Workroom Agent with no console window beside it.

The shortcut starts pythonw.exe (Python without a console) with main.py, on the desktop and in
the Start menu, with the app's icon (the user's logo when there is one). Paths reach PowerShell
through the environment, never inside the script, so no name can change what it runs.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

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
    """The app's icon as a .ico file for the shortcut."""
    from PySide6.QtCore import QSize
    pixmap = icon.pixmap(QSize(256, 256))
    if pixmap.isNull() or not pixmap.toImage().save(str(path), "ICO"):
        raise ValueError("Could not save the icon for the shortcut")
    return path


def make(icon_file: Path, folders: list[Path] | None = None) -> list[str]:
    """Write the shortcut; returns where it was put."""
    if os.name != "nt":
        raise ValueError("Shortcuts are made on Windows; on Linux install.sh adds the menu entry")
    environment = {**os.environ, "AGENT_SIM_LINK_NAME": NAME, "AGENT_SIM_LINK_TARGET": str(pythonw()),
                   "AGENT_SIM_LINK_ARGUMENTS": f'"{ROOT / "main.py"}"', "AGENT_SIM_LINK_DIRECTORY": str(ROOT),
                   "AGENT_SIM_LINK_ICON": str(icon_file), "AGENT_SIM_LINK_FOLDERS": "\n".join(map(str, folders or []))}
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", SCRIPT],
                            env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    paths = [line.strip() for line in result.stdout.splitlines() if line.strip().lower().endswith(".lnk")]
    if result.returncode or not paths:
        raise ValueError("Could not make the shortcut: " + (result.stderr.strip().splitlines() or ["PowerShell failed"])[-1])
    return paths
