"""The package for PyPI, installed the way people do it on a machine that has nothing of it (.github/workflows/install.yml):

    python packaging/install/try_package.py uv|pipx|pip dist/pypi

It is put in, the commands answer, the engine answers one message (packaging/smoke.py), the window comes up and is closed, and all of it
goes without a trace but the chats. It changes the PATH and the programs of whoever runs it: for a build machine alone."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
PYTHON = "Scripts/python.exe" if WINDOWS else "bin/python"
TEMP = Path(os.environ.get("RUNNER_TEMP") or "/tmp")


def run(*command, **more) -> str:
    print("$", *command, flush=True)
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, **more)
    print((done.stdout + done.stderr).strip()[-3000:], flush=True)
    if done.returncode:
        raise SystemExit(f"ended with {done.returncode}")
    return done.stdout.strip()


def put_in(by: str, wheel: Path) -> tuple[Path, Path]:
    """(the folder with the commands, the folder of its Python)"""
    if by == "uv":
        run("uv", "tool", "install", "--python", sys.executable, wheel)
        return Path(run("uv", "tool", "dir", "--bin")), Path(run("uv", "tool", "dir")) / "workroom"
    if by == "pipx":
        run("pipx", "install", "--python", sys.executable, wheel)
        return Path(run("pipx", "environment", "--value", "PIPX_BIN_DIR")), Path(run("pipx", "environment", "--value", "PIPX_LOCAL_VENVS")) / "workroom"
    own = TEMP / "a python of mine"
    run(sys.executable, "-m", "venv", own)
    run(own / PYTHON, "-m", "pip", "install", "--quiet", wheel)
    return (own / PYTHON).parent, own


def take_out(by: str, own: Path) -> None:
    if by == "pip":
        shutil.rmtree(own)
    else:
        run(*(["uv", "tool"] if by == "uv" else ["pipx"]), "uninstall", "workroom")


def window(command: Path) -> None:
    """workroom-agent typed in a terminal: a window of Chrome or Edge comes up. On Windows the terminal is free at once."""
    began = time.monotonic()
    typed = subprocess.Popen([str(command)])
    if WINDOWS:
        typed.wait(timeout=20)
        print(f"the terminal is free after {time.monotonic() - began:.1f} s")
    import psutil
    while time.monotonic() - began < 90:
        if any("--app=http://127.0.0.1" in " ".join(one.info["cmdline"] or []) for one in psutil.process_iter(["cmdline"])):
            print(f"the window is up after {time.monotonic() - began:.1f} s", flush=True)
            break
        time.sleep(.5)
    else:
        raise SystemExit("no window came up")
    time.sleep(5)
    run(command, "--quit")
    if not WINDOWS and typed.wait(timeout=30):
        raise SystemExit(f"the app ended with {typed.returncode}")


def main(by: str, folder: str) -> int:
    if not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("It installs the app for whoever runs it: for the build machine alone.")
    wheel = next(Path(folder).glob("workroom-[0-9]*.whl"))
    version = wheel.name.split("-")[1]
    began = time.monotonic()
    commands, own = put_in(by, wheel)
    size = sum(path.stat().st_size for path in own.rglob("*") if path.is_file() and not path.is_symlink())
    print(f"put in by {by} in {time.monotonic() - began:.0f} s, {size / 1e6:.0f} MB")
    ending = ".exe" if WINDOWS else ""
    workroom, agent = commands / f"workroom{ending}", commands / f"workroom-agent{ending}"
    project = TEMP / "a shop"
    project.mkdir(exist_ok=True)
    if version not in run(workroom, "--version", cwd=project):
        raise SystemExit("another version answers")
    run(own / PYTHON, HERE / "smoke.py", "--installed", cwd=project)
    said = run(own / PYTHON, "-c", "from agent_sim.core import own_files as o; print(o.installer(), '|', o.upgrade())", cwd=project)
    if said.split(" | ")[0] != by or not said.split(" | ")[1]:
        raise SystemExit(f"it takes itself for another copy: {said}")
    # The app without a window, as the command in a terminal starts it.
    subprocess.run([str(workroom), "chats"], cwd=project, timeout=120)
    run(agent, "--quit")
    if WINDOWS or sys.platform == "darwin":  # Linux here has no screen
        window(agent)
    take_out(by, own)
    if own.exists() or workroom.exists():
        raise SystemExit(f"left behind: {[str(path) for path in own.rglob('*')][:5] or workroom}")
    print(f"{by}, Python {sys.version.split()[0]}: came, worked and went")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
