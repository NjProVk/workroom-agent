"""The package locks of the release builds: exact versions and the sha256 of every file.

    python packaging/lock.py           write the locks again (needs uv and the network)
    python packaging/lock.py --newest  ... with what came out in the last days too, for a fix that cannot wait
    python packaging/lock.py wheel     ... those whose names begin so, and no others
    python packaging/lock.py check     do the locks still match the requirements? (no network)

A full build installs only what its lock names, with pip --require-hashes and wheels only: a
package replaced on PyPI after the lock was made, or one that would be built from source on the
build machine, stops the build instead of going out in it. There is a lock for the bundled Python
(the app's and the engine's requirements, RAG included) and one for each MCP server that runs on
packages of its own, for each system a build is made on. The package on PyPI asks for exact versions
too (wheel-any): it is a program and not a library, and a new version of a package of somebody's must
not break what is out already.

Run it after a requirements file changes (the tests and the build say so) and before a release to
take newer versions; then commit packaging/locks/. Each lock's first line holds the sha256 of the
requirements it was made from. A version has to be out for a few days first (SETTLED): one that broke
something, or was put there by somebody who had stolen a name, is mostly found and withdrawn by then.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

GUI = Path(__file__).resolve().parents[1]
LOCKS = GUI / "packaging" / "locks"
PYTHON = "3.12"  # the bundled Python's (build_bundle.PYTHON_VERSION)
OLDEST = "3.11"  # the oldest one the package on PyPI works with
SETTLED = timedelta(days=3)
# The systems the builds run on, as uv names them. Linux: the build machine's glibc (ubuntu-22.04,
# 2.35); Qt's own wheels already need 2.34.
PLATFORMS = {
    "windows-x64": "x86_64-pc-windows-msvc",
    "macos-arm64": "aarch64-apple-darwin",
    "macos-x64": "x86_64-apple-darwin",
    "linux-x64": "x86_64-manylinux_2_35",
}
MACOS = "13.0"  # the oldest one the builds are for: uv looks for versions that run on it, and pip takes their files for it (build_bundle.py)
# The MCP servers with packages of their own (scripts/vendor_mcp.py), and the systems they come on.
SERVERS = {
    "network": tuple(PLATFORMS),
    "browser": tuple(PLATFORMS),
    "desktop-pilot": ("windows-x64", "linux-x64"),
    "machine-pilot": tuple(PLATFORMS),
}


def lines(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "-r"))]


def bundle_requirements(engine: Path | None = None) -> list[str]:
    """What the bundled Python gets: the app's and the engine's requirements, RAG included, as
    setup.bat installs them."""
    engine = engine or GUI / "agent_sim"
    wanted = []
    for source in (GUI / "requirements.txt", engine / "requirements.txt", engine / "requirements-rag.txt"):
        wanted += lines(source)
    return list(dict.fromkeys(wanted))


def wheel_requirements() -> dict[str, list[str]]:
    """What the package on PyPI asks for, and each of its extras: a window of the app's own for a computer without Chrome or Edge, and the
    document base. pip brings in the packages of the app's servers (agent_sim/core/server_packages.py)."""
    engine = GUI / "agent_sim"
    return {"": [*lines(GUI / "requirements-terminal.txt"), *lines(engine / "requirements.txt"), "pip>=24"],
            "window": ["PySide6>=6.12,<6.13"], "rag": lines(engine / "requirements-rag.txt")}


def inputs() -> dict[str, list[str]]:
    """Each lock's name and the requirements it is made from."""
    found = {"bundle": bundle_requirements()}
    asked = wheel_requirements()
    for extra, more in asked.items():
        found["wheel" + (extra and "-" + extra)] = list(dict.fromkeys([*asked[""], *more]))
    for name in SERVERS:
        found[f"mcp-{name}"] = lines(GUI / "mcp-servers" / name / "requirements.txt")
    return found


def lock_path(what: str, where: str) -> Path:
    return LOCKS / f"requirements-{what}-{where}.txt"


def digest(requirements: list[str]) -> str:
    return hashlib.sha256("\n".join(requirements).encode("utf-8")).hexdigest()


def header(what: str, where: str, requirements: list[str]) -> str:
    python = OLDEST + " and newer" if where == "any" else PYTHON
    return (f"# inputs sha256:{digest(requirements)}\n"
            f"# {what} for {where}, Python {python}: written by packaging/lock.py (do not edit by hand)\n")


def pinned(what: str) -> list[str]:
    """The requirements of a lock of the wheel: "name==1.2.3 ; marker" each."""
    return lines(lock_path(what, "any"))


def systems(what: str) -> tuple[str, ...]:
    if what.startswith("wheel"):
        return ("any",)  # one list for every system and Python: what is for one of them alone says so
    return SERVERS[what[4:]] if what.startswith("mcp-") else tuple(PLATFORMS)


def stale() -> list[str]:
    """The locks that are missing or were made from other requirements than the ones now in place."""
    found = []
    for what, requirements in inputs().items():
        for where in systems(what):
            path = lock_path(what, where)
            first = path.read_text(encoding="utf-8").splitlines()[:1] if path.is_file() else []
            if first != [f"# inputs sha256:{digest(requirements)}"]:
                found.append(path.relative_to(GUI).as_posix())
    return found


def until(newest: bool, now: datetime) -> list[str]:
    """What tells uv which versions are too new."""
    return [] if newest else ["--exclude-newer", (now - SETTLED).strftime("%Y-%m-%dT%H:%M:%SZ")]


def write(newest: bool = False, only: str = "") -> None:
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv is needed to write the locks: https://docs.astral.sh/uv/")
    LOCKS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        for what, requirements in inputs().items():
            if not what.startswith(only):
                continue
            source = Path(temporary) / f"{what}.in"
            source.write_text("\n".join(requirements) + "\n", encoding="utf-8")
            for where in systems(what):
                result = Path(temporary) / f"{what}-{where}.txt"
                if where == "any":
                    # The extras keep to the versions that the package itself has.
                    same = ["-c", "wheel-any.txt"] if what != "wheel" else []
                    kind = ["--universal", "--python-version", OLDEST, "--no-annotate", *same]
                else:
                    kind = ["--generate-hashes", "--python-version", PYTHON, "--python-platform", PLATFORMS[where]]
                # Run beside the input, so "# via" lines name it alone, never a temporary folder's path.
                subprocess.run([uv, "pip", "compile", source.name, "--quiet", "--no-header", "--only-binary", ":all:", *until(newest, datetime.now(timezone.utc)),
                                *kind, "-o", str(result)], check=True, cwd=temporary, env={**os.environ, "MACOSX_DEPLOYMENT_TARGET": MACOS})
                body = result.read_text(encoding="utf-8").replace("\r\n", "\n")
                lock_path(what, where).write_bytes((header(what, where, requirements) + body).encode("utf-8"))
                print(f"{lock_path(what, where).relative_to(GUI).as_posix()}: "
                      f"{sum(1 for line in body.splitlines() if '==' in line)} packages")
    for path in LOCKS.glob("requirements-*.txt"):
        if path.relative_to(GUI).as_posix() not in {lock_path(w, s).relative_to(GUI).as_posix()
                                                    for w in inputs() for s in systems(w)}:
            path.unlink()  # a lock nothing uses any more


def main(argv: list[str]) -> int:
    if argv[:1] == ["check"]:
        found = stale()
        for path in found:
            print(f"{path}: made from other requirements; run python packaging/lock.py")
        if not found:
            print("packaging/locks/ matches the requirements")
        return 1 if found else 0
    write(newest="--newest" in argv, only=next((word for word in argv if not word.startswith("-")), ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
