"""The MCP servers that come with Workroom Agent, each copied from its own repository at a pinned tag.

    python scripts/vendor_mcp.py             check mcp-servers/ against the pins (no network)
    python scripts/vendor_mcp.py --update    fetch each pinned tag and copy its files in
    python scripts/vendor_mcp.py --update machine-pilot --from FOLDER
                                             one server, from a clone on this computer: its last commit

A server is developed in its own repository; mcp-servers/<name>/ holds only what the app runs. To
move a server to a new version: change its tag below, run --update, run the tests, commit. The one
exception is mcp-servers/network (the agent's internet access): it is kept in this repository, is
not pinned here, and its requirements.txt is edited by hand.

desktop-pilot needs version 2 of the MCP SDK while the engine's MCP client needs version 1, so it
runs with packages of its own: mcp-servers/desktop-pilot/packages, installed by setup.bat/setup.sh
and by the release builds from the requirements.txt written here (never committed). machine-pilot is
Settings -> Devices (sim_gui/services/machine_pilot.py), not a server of the MCP page.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "mcp-servers"
PINS = FOLDER / "versions.json"
SERVERS = {
    "desktop-pilot": {"repository": "NjProVk/desktop-pilot-mcp", "tag": "v0.2.0",
                      "files": ["LICENSE", "pyproject.toml", "src/desktop_pilot"]},
    # Its browser engine is leanpage, installed from PyPI into its packages (see its requirements).
    "browser": {"repository": "NjProVk/browser-mcp", "tag": "v0.3.1",
                "files": ["LICENSE", "pyproject.toml", "server.py", "browser_mcp"]},
    # The program for the other machines is one file of its own package; it comes along.
    "machine-pilot": {"repository": "NjProVk/machine-pilot-mcp", "tag": "v0.2.0",
                      "files": ["LICENSE", "pyproject.toml", "src/machine_pilot", "device/machine_pilot_device.py"],
                      "brings": "machine-pilot-device"},
}
# Servers that run with packages of their own (see above): their requirements.txt comes from
# their pyproject.toml.
OWN_PACKAGES = {"desktop-pilot", "browser", "machine-pilot"}


def requirements(folder: Path) -> list[str]:
    """What the server needs beside what is copied with it."""
    project = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    brings = SERVERS[folder.name].get("brings")
    return [line for line in project.get("dependencies") or [] if not brings or not line.startswith(brings)]


def problems() -> list[str]:
    found = []
    pins = json.loads(PINS.read_text(encoding="utf-8")) if PINS.is_file() else {}
    for name, server in SERVERS.items():
        pin = pins.get(name) or {}
        if (pin.get("repository"), pin.get("tag")) != (server["repository"], server["tag"]) or not pin.get("commit"):
            found.append(f"{name}: versions.json does not match {server['repository']}@{server['tag']}; run --update")
        for item in server["files"]:
            if not (FOLDER / name / item).exists():
                found.append(f"{name}: {item} is missing; run --update")
        if name in OWN_PACKAGES:
            wanted = (FOLDER / name / "requirements.txt")
            if not wanted.is_file() or wanted.read_text(encoding="utf-8").split() != " ".join(requirements(FOLDER / name)).split():
                found.append(f"{name}: requirements.txt does not match its pyproject.toml; run --update")
    if set(pins) - set(SERVERS):
        found.append(f"versions.json names servers that are not here: {sorted(set(pins) - set(SERVERS))}")
    return found


def update(only: str = "", source: str = ""):
    pins = json.loads(PINS.read_text(encoding="utf-8")) if only else {}
    for name, server in SERVERS.items():
        if only and name != only:
            continue
        with tempfile.TemporaryDirectory() as temporary:
            clone = Path(temporary) / name
            where = [source] if source else ["--depth", "1", "--branch", server["tag"], f"https://github.com/{server['repository']}.git"]
            subprocess.run(["git", "-c", "advice.detachedHead=false", "clone", "--quiet", *where, str(clone)], check=True)
            commit = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], check=True,
                                    capture_output=True, text=True).stdout.strip()
            target = FOLDER / name
            # The copied files go; the packages that setup installed beside them stay.
            for old in (target.iterdir() if target.exists() else []):
                if old.name != "packages":
                    shutil.rmtree(old) if old.is_dir() else old.unlink()
            for item in server["files"]:
                source, destination = clone / item, target / item
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "README.md"))
                else:
                    shutil.copy2(source, destination)
            if name in OWN_PACKAGES:
                (target / "requirements.txt").write_text("\n".join(requirements(target)) + "\n", encoding="utf-8")
        pins[name] = {"repository": server["repository"], "tag": server["tag"], "commit": commit}
        print(f"{name}: {server['repository']}@{server['tag']} ({commit[:10]})")
    PINS.write_text(json.dumps(pins, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    if "--update" in argv:
        words = [word for word in argv if word != "--update"]
        source = words.pop(words.index("--from") + 1) if "--from" in words else ""
        only = next((word for word in words if word in SERVERS), "")
        if source and not only:
            raise SystemExit("--from needs the name of the server that is in that folder")
        update(only, source)
    found = problems()
    for line in found:
        print(line)
    if not found:
        print("mcp-servers/ matches the pins")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
