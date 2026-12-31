"""The package for Python, installed the way people do it on a machine that has nothing of it (.github/workflows/install.yml):

    python packaging/install/try_package.py uv|pipx|pip dist/pypi      the wheel in this folder
    python packaging/install/try_package.py uv|pipx|pip workroom       what PyPI has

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


def tried(*command, **more) -> subprocess.CompletedProcess:
    print("$", *command, flush=True)
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, **more)
    print((done.stdout + done.stderr).strip()[-3000:], flush=True)
    return done


def run(*command, **more) -> str:
    done = tried(*command, **more)
    if done.returncode:
        raise SystemExit(f"ended with {done.returncode}")
    return done.stdout.strip()


def put_in(by: str, what) -> tuple[Path, Path]:
    """(the folder with the commands, the folder of its Python)"""
    if by == "uv":
        run("uv", "tool", "install", "--python", sys.executable, what)
        return Path(run("uv", "tool", "dir", "--bin")), Path(run("uv", "tool", "dir")) / "workroom"
    if by == "pipx":
        if not WINDOWS:  # GitHub's own place for it belongs to everybody, which pipx refuses
            os.environ.update(PIPX_HOME=str(TEMP / "pipx"), PIPX_BIN_DIR=str(TEMP / "pipx-bin"))
        run("pipx", "install", "--python", sys.executable, what)
        return Path(run("pipx", "environment", "--value", "PIPX_BIN_DIR")), Path(run("pipx", "environment", "--value", "PIPX_LOCAL_VENVS")) / "workroom"
    own = TEMP / "a python of mine"
    run(sys.executable, "-m", "venv", own)
    run(own / PYTHON, "-m", "pip", "install", "--quiet", what)
    return (own / PYTHON).parent, own


def take_out(by: str, own: Path) -> None:
    if by == "pip":
        shutil.rmtree(own)
    else:
        run(*(["uv", "tool"] if by == "uv" else ["pipx"]), "uninstall", "workroom")


def ended(own: Path) -> None:
    """As its user ends it by the icon near the clock, when there is no command to do it with."""
    import psutil
    for one in psutil.process_iter(["exe", "cmdline"]):
        if any(str(own).lower() in (word or "").lower() for word in [one.info["exe"], *(one.info["cmdline"] or [])]) and one.pid != os.getpid():
            print(f"ended: {one.info['cmdline']}", flush=True)
            one.kill()
    time.sleep(2)


def window(agent: Path, own: Path, meanwhile) -> None:
    """workroom-agent typed in a terminal: a window of Chrome or Edge comes up. On Windows the terminal is free at once."""
    began = time.monotonic()
    typed = subprocess.Popen([str(agent)])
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
    if sys.platform.startswith("linux"):  # a screen of its own, with nothing on it but this window: it stays black without it
        picture = TEMP / "shown" / "window.png"
        picture.parent.mkdir(exist_ok=True)
        while run("import", "-window", "root", picture) or picture.stat().st_size < 20_000:
            if time.monotonic() - began > 90:
                raise SystemExit("there is a browser, and no window of it")
            time.sleep(1)
        print(f"something is drawn after {time.monotonic() - began:.1f} s", flush=True)
    time.sleep(5)
    if sys.platform.startswith("linux"):
        run("import", "-window", "root", picture)
    if meanwhile():
        run(agent, "--quit")
    else:
        ended(own)
    if not WINDOWS and typed.wait(timeout=30):
        raise SystemExit(f"the app ended with {typed.returncode}")


def main(by: str, what: str) -> int:
    if not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("It installs the app for whoever runs it: for the build machine alone.")
    wheel = next(Path(what).glob("workroom-[0-9]*.whl"), None)
    began = time.monotonic()
    commands, own = put_in(by, wheel or what)
    size = sum(path.stat().st_size for path in own.rglob("*") if path.is_file() and not path.is_symlink())
    print(f"put in by {by} in {time.monotonic() - began:.0f} s, {size / 1e6:.0f} MB")
    ending = ".exe" if WINDOWS else ""
    workroom, agent = commands / f"workroom{ending}", commands / f"workroom-agent{ending}"
    project = TEMP / "a shop"
    project.mkdir(exist_ok=True)
    version = run(workroom, "--version", cwd=project)
    if wheel and wheel.name.split("-")[1] not in version or not version.startswith("Workroom Agent "):
        raise SystemExit("another version answers")
    run(own / PYTHON, HERE / "smoke.py", "--installed", cwd=project)
    said = run(own / PYTHON, "-c", "from agent_sim.core import own_files as o; print(o.installer(), '|', o.upgrade())", cwd=project)
    if said.split(" | ")[0] != by or not said.split(" | ")[1]:
        raise SystemExit(f"it takes itself for another copy: {said}")
    if sys.platform.startswith("linux"):
        entry = run(own / PYTHON, "-c", "from PySide6.QtWidgets import QApplication; a = QApplication([]); from sim_gui.app import app_icon; "
                    "from sim_gui.services import shortcut; print(shortcut.make_menu_entry(app_icon())[0])", cwd=project)
        run("desktop-file-validate", entry)
    run(workroom, "chats", cwd=project)  # it starts the app without a window
    run(agent, "--quit")

    def over_it() -> bool:
        """What happens to whoever updates it without closing it. On Windows a file that is read at that very moment cannot be replaced: uv breaks off
        then, with half of the old copy taken away already. Whether the commands of the app still work."""
        if not (WINDOWS and by == "uv" and wheel):
            return True
        with (own / "Lib" / "site-packages" / "sim_gui" / "launch.py").open():
            if tried("uv", "tool", "install", "--reinstall", "--python", sys.executable, wheel).returncode == 0:
                raise SystemExit("a file in use was replaced: there is nothing to try here")
        return False
    if run(own / PYTHON, "-c", "from sim_gui.services.browsers import find_browser; print(find_browser() or '')", cwd=project):
        window(agent, own, over_it)
        if WINDOWS and by == "uv" and wheel:  # closed now, as the app asks for: the same command puts everything right
            run("uv", "tool", "install", "--reinstall", "--python", sys.executable, wheel)
            run(workroom, "--version", cwd=project)
    else:
        done = tried(agent, cwd=project)
        if done.returncode != 1 or "workroom[window]" not in done.stderr:
            raise SystemExit("without a browser it does not say what to do")
    take_out(by, own)
    if own.exists() or workroom.exists():
        raise SystemExit(f"left behind: {[str(path) for path in own.rglob('*')][:5] or workroom}")
    print(f"{by}, Python {sys.version.split()[0]}: came, worked and went")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
