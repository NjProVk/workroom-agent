"""The packages of the servers that come with the app, in a copy that uv, pipx or pip has installed.

Each server runs on packages of its own (bundled_servers.py). setup and the builds have put them beside it; when a package of Python is
installed, nothing of it can be run, so there they are brought in at the app's first start. They lie in the folder of that Python: it is
the user's own, and they go with it when the app is taken away.

    python -m agent_sim.core.server_packages              brings in those that are missing
    python -m agent_sim.core.server_packages network      that one alone
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

from . import own_files

NAMES = ("network", "browser", "machine-pilot", "desktop-pilot")  # in the order they are wanted in
LIMIT = 900  # seconds for one server: a slow line has to bring some 30 MB


def system() -> str:
    """This system as packaging/lock.py names it."""
    machine = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "x64"
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux") + "-" + machine


def wanted(server: Path) -> tuple[Path, Path]:
    """The exact versions the builds have for this system, and what the server asks for itself."""
    return server / "locks" / f"{system()}.txt", server / "requirements.txt"


def key(server: Path) -> str:
    """Its folder's name: other versions, or another Python, make another one."""
    said = b"".join(path.read_bytes() for path in wanted(server) if path.is_file())
    return f"{server.name}-{hashlib.sha256(said + sys.implementation.cache_tag.encode()).hexdigest()[:12]}"


def homes() -> list[Path]:
    """Where they may lie: beside this Python's own, or with the user where that folder is the system's."""
    cache = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return [Path(sys.prefix) / "workroom-servers", cache / "workroom-servers"]


def place(server: Path) -> Path:
    """Where the packages of this server are, or would be beside it."""
    beside = server / "packages"
    if beside.is_dir() or not own_files.installer():
        return beside
    return next((home / key(server) for home in homes() if (home / key(server)).is_dir()), beside)


def names() -> list[str]:
    return [name for name in NAMES if name != "desktop-pilot" or sys.platform != "darwin"]


def missing(folder: Path | None = None) -> list[str]:
    """The servers whose packages can be brought in, and are not here yet."""
    folder = folder or own_files.beside("mcp-servers")
    if not own_files.installer():
        return []
    return [name for name in names() if (folder / name / "requirements.txt").is_file() and not place(folder / name).is_dir()]


def writable(home: Path) -> bool:
    try:
        home.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=home):
            return True
    except OSError:
        return False


def bring(name: str, folder: Path | None = None, held: list | None = None, stopped=lambda: False) -> Path:
    """The packages of one server, whole or not at all: they get their name once all of them are there. held: is given the pip at work, for
    whoever may have to end it, and says so in stopped()."""
    server = (folder or own_files.beside("mcp-servers")) / name
    home = next((home for home in homes() if writable(home)), None)
    if home is None:
        raise OSError(f"No folder can be written to: {homes()[0]}")
    for left in home.glob(".*-*"):  # of an app that was ended in the middle of it
        if time.time() - left.stat().st_mtime > 2 * LIMIT:
            shutil.rmtree(left, ignore_errors=True)
    lock, asked = wanted(server)
    ways = [["--require-hashes", "--no-deps", "-r", str(lock)]] if lock.is_file() else []
    trouble = ""
    # The versions the builds were tried with; another Python or system may have no files of those, and takes what fits.
    for words in [*ways, ["-r", str(asked)]]:
        if stopped():
            raise OSError(f"The packages of {name} were not waited for")
        part = Path(tempfile.mkdtemp(prefix=f".{name}-", dir=home))
        try:
            # -P: the app is started in the folder of a project, and a pip.py of that one is not pip. --no-user: their own pip.conf may ask for it.
            pip = subprocess.Popen([sys.executable, "-P", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-user", "--quiet", "--only-binary=:all:",
                                    "--target", str(part), *words], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if held is not None:
                held[:] = [pip]
            if stopped():  # this very moment
                pip.kill()
            try:
                said = pip.communicate(timeout=LIMIT)[1]
            except subprocess.TimeoutExpired:
                pip.kill()
                raise OSError(f"pip did not finish the packages of {name} in {LIMIT // 60} minutes") from None
            if pip.returncode == 0:
                return settled(part, home / key(server), name)
            trouble = next((line for line in reversed(said.splitlines()) if line.startswith("ERROR")), said[-300:])
            if "DO NOT MATCH THE HASHES" in said:  # the file is there and is another one: the second way would take it, for it asks for no sums
                break
        finally:
            shutil.rmtree(part, ignore_errors=True)
    raise OSError(trouble or f"pip could not install the packages of {name}")


def settled(part: Path, there: Path, name: str) -> Path:
    if not there.is_dir():
        part.chmod(0o755)  # what root has installed is for everybody: a folder made for a while is its maker's alone
        part.rename(there)
    for old in there.parent.glob(f"{name}-*"):  # of the version before
        if old != there:
            shutil.rmtree(old, ignore_errors=True)
    return there


def main(asked: list[str]) -> int:
    left = [name for name in missing() if not asked or name in asked]
    for name in left:
        print(f"{name}...", end=" ", flush=True)
        print(bring(name))
    if not left:
        print("Nothing is missing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
