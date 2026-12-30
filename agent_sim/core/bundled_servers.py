"""The MCP servers that come with the app (mcp-servers/, copied in at pinned versions by scripts/vendor_mcp.py). Each runs on a
packages folder of its own, which setup, the release builds or the app itself fill (server_packages.py); without it a server is not
offered."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

from . import server_packages
from .own_files import beside

BUNDLED = beside("mcp-servers")
ANY_PYTHON = re.compile(r"(python|pythonw|py)[\d.]*(\.exe)?", re.I)  # named without its folder: whichever is found first


def bundled_servers(folder=BUNDLED, python=None, coming=False):
    """name -> its entry, as in mcp_servers.json. desktop-pilot needs version 2 of the MCP SDK while the engine's client needs
    version 1, hence the packages of their own. network gives the agent the internet (HTTP, DNS, a connection check); browser
    drives the installed Chrome or Edge and shows in the app's browser tab; desktop-pilot runs on Windows and Linux. coming: with those
    whose packages are on their way."""
    python = python or sys.executable
    folder = Path(folder)
    due = server_packages.missing(folder) if coming else ()
    servers = {}
    network = folder / "network"
    packages = server_packages.place(network)
    if (network / "server.py").is_file() and ("network" in due or (packages / "curl_cffi").is_dir() and (packages / "bs4").is_dir()):
        servers["network"] = {"transport": "stdio", "command": python, "args": [str(network / "server.py")],
                              "env": {"PYTHONPATH": str(packages), "PYTHONNOUSERSITE": "1"}}
    pilot = folder / "desktop-pilot"
    packages = server_packages.place(pilot)
    supported = sys.platform == "win32" or sys.platform.startswith("linux")
    if supported and ("desktop-pilot" in due or (packages / "mcp").is_dir()) and (pilot / "src" / "desktop_pilot").is_dir():
        # -P: the folder it runs in (the user's project) never goes first on the module path, so a
        # file there named like one of its modules cannot run in its place.
        safe = ["-P"] if sys.version_info >= (3, 11) else []
        servers["desktop-pilot"] = {"transport": "stdio", "command": python, "args": [*safe, "-m", "desktop_pilot"],
                                    "env": {"PYTHONPATH": os.pathsep.join([str(packages), str(pilot / "src")]),
                                            "PYTHONNOUSERSITE": "1"}}
    browser = folder / "browser"
    packages = server_packages.place(browser)
    if (browser / "server.py").is_file() and ("browser" in due or (packages / "curl_cffi").is_dir()):
        servers["browser"] = {"transport": "stdio", "command": python, "args": [str(browser / "server.py")],
                              "env": {"PYTHONPATH": os.pathsep.join([str(packages), str(browser)]),
                                      "PYTHONNOUSERSITE": "1"}}
    return servers


def brought_by_setup() -> tuple[str, ...]:
    """The servers whose packages setup installs on this system, for the console to start by their name."""
    pilot = ("desktop-pilot",) if sys.platform == "win32" or sys.platform.startswith("linux") else ()
    return ("network", "browser", *pilot)


def _same_file(first, second) -> bool:
    try:
        return Path(str(first)).expanduser().resolve() == Path(second).resolve()
    except (OSError, ValueError):
        return False


def completed(name: str, entry: dict, folder=BUNDLED) -> dict | None:
    """An entry of mcp_servers.json with what a server of the app's own needs to run: the name alone is enough ({"network": {}}),
    and so is the path of its script. Any other entry as it is; None for an own one whose packages are not installed."""
    servers = bundled_servers(folder)
    if not entry.get("command") and not entry.get("url"):
        if name not in servers:
            return None if name in brought_by_setup() else entry
        own = servers[name]
        return {**own, **entry, "env": {**own["env"], **(entry.get("env") or {})}}
    script = next((Path(argument) for argument in entry.get("args") or [] for kind in ("network", "browser")
                   if _same_file(argument, Path(folder) / kind / "server.py")), None)
    if script is None:
        return entry
    own = servers.get(script.resolve().parent.name)
    if own is None:
        return None
    # The packages were installed for the Python this runs on, not for whichever "python" is on the PATH.
    command = own["command"] if ANY_PYTHON.fullmatch(str(entry["command"])) else entry["command"]
    return {**entry, "command": command, "env": {**own["env"], **(entry.get("env") or {})}}


def example(folder=BUNDLED) -> str:
    """An mcp_servers.json to begin with: the servers that are here, and one of one's own."""
    own = {name: {} for name in bundled_servers(folder) if name in ("network", "browser")}
    script = "C:\\path\\to\\server.py" if os.name == "nt" else "/path/to/server.py"
    return json.dumps({**own, "mine": {"command": "python", "args": [script]}}, indent=2)
