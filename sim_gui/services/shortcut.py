"""A shortcut that opens Workroom Agent: on Windows a .lnk with no console window beside it, on
macOS a small Workroom Agent.app in ~/Applications (Launchpad and Spotlight find it), on Linux an
entry of the applications menu.

The shortcut starts pythonw.exe (Python without a console) with the app, on the desktop and in
the Start menu, with the app's icon (the user's logo when there is one). Paths reach PowerShell
through the environment, never inside the script, so no name can change what it runs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import subprocess
import sys

from agent_sim.core import own_files
from agent_sim.core.own_command import own_image, quoted
from sim_gui.version import VERSION

ROOT = Path(__file__).resolve().parents[2]
NAME = "Workroom Agent.lnk"


def works_in() -> Path:
    """The folder it is started in. A copy that is a package of Python must not hold its own: an update could not replace it on Windows."""
    return Path.home() if own_files.installer() else ROOT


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
cd {folder} || exit 1
exec {start} "$@"
"""


def mac_python() -> Path:
    for candidate in (ROOT / ".venv" / "bin" / "python3", ROOT / ".venv" / "bin" / "python", Path(sys.executable)):
        if candidate.is_file():
            return candidate
    raise ValueError("Python was not found in .venv: run ./setup.sh first")


# What macOS asks its user in the app's name: for the app itself, and for all that it has started, its browser and the programs of the agent.
# Where the app gives no reason, the page gets no microphone and is told nothing, and a program that asks is ended.
MAC_ASKS = {"NSMicrophoneUsageDescription": "macMicrophone", "NSCameraUsageDescription": "macAsked", "NSBluetoothAlwaysUsageDescription": "macAsked"}


def mac_reasons(resources: Path) -> dict:
    """Puts the reasons into the Resources of an app, in every language of the interface; gives back what its Info.plist has of them."""
    said = {}
    for path in sorted((Path(__file__).parents[1] / "frontend" / "locales").glob("*.json")):
        words = json.loads(path.read_text(encoding="utf-8"))
        said[path.stem] = {asked: words[key] for asked, key in MAC_ASKS.items()}
        folder = resources / f"{'zh-Hans' if path.stem == 'zh' else path.stem}.lproj"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "InfoPlist.strings").write_bytes(plistlib.dumps(said[path.stem], fmt=plistlib.FMT_BINARY))
    return {"CFBundleDevelopmentRegion": "en", **said["en"]}


def make_mac_app(icon, folder: Path | None = None) -> list[str]:
    """~/Applications/Workroom Agent.app: a launcher script, its Info.plist and the app's icon."""
    bundle = (folder or Path.home() / "Applications") / "Workroom Agent.app"
    contents = bundle / "Contents"
    (contents / "MacOS").mkdir(parents=True, exist_ok=True)
    (contents / "Resources").mkdir(parents=True, exist_ok=True)
    launcher = contents / "MacOS" / "workroom-agent"
    launcher.write_text(MAC_LAUNCHER.format(folder=shlex.quote(str(works_in())), start=shlex.join([str(mac_python()), *own_files.start(ROOT)])), encoding="utf-8")
    launcher.chmod(0o755)
    info = {"CFBundleName": "Workroom Agent", "CFBundleDisplayName": "Workroom Agent", "CFBundleExecutable": "workroom-agent",
            "CFBundleIdentifier": "app.workroom.agent", "CFBundlePackageType": "APPL", "CFBundleShortVersionString": VERSION,
            "LSMinimumSystemVersion": "13.0", "NSHighResolutionCapable": True, **mac_reasons(contents / "Resources"),
            # A script has no architecture. Without these a Mac with Apple silicon takes the app for one of Intel's, and runs it, its browser and
            # whatever the agent starts in translation (Rosetta).
            "LSArchitecturePriority": ["arm64", "x86_64"], "LSRequiresNativeExecution": True}
    if icon is not None:
        from PySide6.QtCore import QSize
        image = icon.pixmap(QSize(512, 512)).toImage()
        # Qt writes .icns on macOS; elsewhere a PNG stands in (the bundle still opens).
        if image.save(str(contents / "Resources" / "app.icns"), "ICNS") or image.save(str(contents / "Resources" / "app.png"), "PNG"):
            info["CFBundleIconFile"] = "app.icns" if (contents / "Resources" / "app.icns").exists() else "app.png"
    with open(contents / "Info.plist", "wb") as handle:
        plistlib.dump(info, handle)
    return [str(bundle)]


MENU_ENTRY = """[Desktop Entry]
Type=Application
Name=Workroom Agent
Comment=A desktop workspace for AI agents on your own models
Exec={program}
Icon={icon}
Categories=Development;
Terminal=false
StartupWMClass=workroom-agent
"""


def as_entry(part) -> str:
    """A word of a command as a menu entry has it: in quotes, with the signs that mean something there marked."""
    marked = re.sub(r'(["`$\\\\])', r"\\\1", str(part)).replace("\\", "\\\\").replace("%", "%%")
    return marked if re.fullmatch(r"[\w@%+=:,./-]+", marked) else f'"{marked}"'


def make_menu_entry(icon, folder: Path | None = None) -> list[str]:
    """Linux: Workroom Agent in the applications menu of this user."""
    from PySide6.QtCore import QSize
    share = folder or Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    picture, entry = share / "icons/hicolor/256x256/apps/workroom-agent.png", share / "applications/workroom-agent.desktop"
    for path in (picture, entry):
        path.parent.mkdir(parents=True, exist_ok=True)
    if not icon.pixmap(QSize(256, 256)).toImage().save(str(picture), "PNG"):
        raise ValueError("Could not save the icon for the menu")
    built = ROOT.parent / "workroom-agent"
    program = [own_image()] if own_image() else [built] if built.is_file() else [sys.executable, *own_files.start(ROOT)]
    entry.write_text(MENU_ENTRY.format(program=" ".join(map(as_entry, program)), icon=picture), encoding="utf-8")
    return [str(entry)]


def make(icon_file: Path, folders: list[Path] | None = None) -> list[str]:
    """Windows: write the shortcut; returns where it was put."""
    environment = {**os.environ, "AGENT_SIM_LINK_NAME": NAME, "AGENT_SIM_LINK_TARGET": str(pythonw()),
                   "AGENT_SIM_LINK_ARGUMENTS": " ".join(map(quoted, own_files.start(ROOT))), "AGENT_SIM_LINK_DIRECTORY": str(works_in()),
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
