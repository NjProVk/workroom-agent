"""The pinned copy of machine-pilot-mcp (mcp-servers/machine-pilot, scripts/vendor_mcp.py), behind Settings ->
Devices: the hub, a process of the user's own that keeps their other machines and the connections to them; its
client, which the app loads (it needs the standard library alone); and the program for the other machines, one file.

The hub is shared: a chat's tools, another MCP client and a terminal all use the one of the user's home folder.
It listens on the network only while a machine is being added or a paired one may call.
"""
from __future__ import annotations

from dataclasses import replace
import ipaddress
import os
from pathlib import Path
import sys

from agent_sim.core import server_packages
from .mcp import BUNDLED

FOLDER = BUNDLED / "machine-pilot"
PROGRAM = FOLDER / "device" / "machine_pilot_device.py"


def places(folder: Path = FOLDER) -> list[Path]:
    """Where its modules are, its own packages first: it needs version 2 of the MCP SDK."""
    return [server_packages.place(folder), folder / "src", folder / "device"]


def available(folder: Path = FOLDER) -> bool:
    return (server_packages.place(folder) / "cryptography").is_dir() and (folder / "src" / "machine_pilot").is_dir() and (folder / "device" / PROGRAM.name).is_file()


def load():
    """Its client and the module of the device program, which knows the lines, the codes and the port."""
    for place in places()[1:]:
        if str(place) not in sys.path:
            sys.path.append(str(place))  # last: nothing of the app's is hidden by a name of theirs
    from machine_pilot import client
    import machine_pilot_device as device
    return client, device


def hub_folder() -> Path:
    """What the hub keeps, the way into it included. Every chat asks where it is, so nothing is loaded for it."""
    return Path(os.path.expanduser(os.environ.get("MACHINE_PILOT_HOME") or "~/.machine-pilot")) / "hub"


def server(project) -> dict:
    """The MCP server for one chat, as the engine starts it. Of this computer its tools reach the project's folder alone,
    for copies from there and to there."""
    safe = ["-P"] if sys.version_info >= (3, 11) else []  # nothing in the project's folder is taken for a module
    env = {"PYTHONPATH": os.pathsep.join(map(str, places())), "PYTHONNOUSERSITE": "1"}
    env.update({name: os.environ[name] for name in ("MACHINE_PILOT_HOME", "SSH_AUTH_SOCK") if os.environ.get(name)})
    return {"transport": "stdio", "command": sys.executable, "args": [*safe, "-m", "machine_pilot", "--local-files", str(project)], "env": env}


def launch(folder: Path):
    """The hub from this copy, on the app's Python."""
    client, _device = load()
    return client.launch_hub(folder, places())


def address(place: str, port: int) -> str:
    _client, device = load()
    if port == device.DEFAULT_PORT:
        return place
    return f"[{place}]:{port}" if ":" in place else f"{place}:{port}"


def commands(line: str = "", place: str = "") -> dict[str, str]:
    """What to run on the other machine, by its system. line: with a pairing line nothing is typed there, and it need
    not be on this network. place: this computer's address, for a system whose programs cannot look for it (iOS), or
    for all when the hub has a port of its own."""
    _client, device = load()
    program, file = device.PROGRAM, PROGRAM.name
    here = f" --hub {place}" if place and ":" in place else ""  # at the usual port it is found
    tail = f" pair {line}" if line else here
    phone = f" pair {line}" if line else f" --hub {place}" if place else ""
    fetch = f"curl -fsSLO {device.RELEASE}/download/{file}"
    return {"windows": f"uvx {program}{tail}", "unix": f"{fetch} && python3 {file}{tail}",
            "android": f"pkg install -y python && pip install {program} && {program}{tail}",
            "ios": f"apk add python3 curl && {fetch} && python3 {file}{phone}", "file": f"python3 {file}{tail}"}


def short_line(line: str, most: int = 2) -> str:
    """The same line with fewer addresses, for a QR code: a phone in the room needs the first of them."""
    _client, device = load()
    whole = device.read_line(line)

    def rank(text: str) -> int:
        try:
            return ipaddress.ip_address(text).version
        except ValueError:
            return 5  # a name
    return device.make_line(replace(whole, addresses=sorted(whole.addresses, key=rank)[:most]))
