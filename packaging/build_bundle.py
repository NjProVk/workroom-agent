"""Workroom Agent's release files: full builds with Python inside, and the light source archive.

    python packaging/build_bundle.py full       on the system it is for (Windows, macOS, Linux)
    python packaging/build_bundle.py source     anywhere: the light archive
    options: --engine PATH (default: agent_sim/ of this repository)  --out DIR (default: dist)  --keep-stage

Full build, in dist/:
    Windows   WorkroomAgent-<v>-windows-x64-portable.zip, and with Inno Setup (ISCC) on PATH
              WorkroomAgent-<v>-windows-x64-setup.exe (per-user, no administrator rights)
    macOS     WorkroomAgent-<v>-macos-<arm64|x64>.dmg (the app, to drag into Applications)
    Linux     WorkroomAgent-<v>-linux-x64.tar.gz, and with appimagetool on PATH
              WorkroomAgent-<v>-linux-x64.AppImage
Each holds a relocatable Python (python-build-standalone, pinned below with its sha256), the
app's and the engine's packages, the app and the engine's public code (app/ and app/agent_sim/,
as in a checkout), and is started once (packaging/smoke.py) before it is packed. The console
without the window is the same build started with --cli (workroom-cli.cmd on Windows).
SHA256SUMS.txt lists every file made.

The light archive (WorkroomAgent-<v>-source.zip) is the app and the engine's public code with the
setup scripts: about 5 MB; setup.bat / setup.sh install the packages on the user's own Python.

From the engine folder only its code goes in (ENGINE_DIRS, ENGINE_FILES): never its skills, MCP
tools, config.ini, mcp_servers.json, data, notes or old copies; and the build stops if any file
that goes in names this computer's home folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

GUI = Path(__file__).resolve().parents[1]
PACKAGING = GUI / "packaging"
NAME, SLUG = "Workroom Agent", "WorkroomAgent"
PYTHON_TAG, PYTHON_VERSION = "20261124", "3.12.16"
PYTHONS = {
    "windows-x64": ("x86_64-pc-windows-msvc", "96694b50dcfde13d56e40346ddaa552a9cd650290e9b933cecf83c1d82226960"),
    "macos-arm64": ("aarch64-apple-darwin", "9d6d9d0d85feda3f9cb4eb3e048f0fed21ed280feda087927eaa4fbc7124826f"),
    "macos-x64": ("x86_64-apple-darwin", "6d7ef4efa1adf65f312e6e865040ce03ef8a4bd7e1b45415193295c9ffc0dbdd"),
    "linux-x64": ("x86_64-unknown-linux-gnu", "7e1adaea26c959d13aa1120be1ae62a1ea1bb52adcb382679fffe9217e22adff"),
}
APP_DIRS = ("sim_gui", "themes", "mcp-servers")
APP_FILES = ("main.py", "README.md", "LICENSE", "NOTICE", "requirements.txt", "requirements-engine.txt")
SOURCE_EXTRA = ("setup.bat", "setup.sh", "start.bat", "start.sh", "start-console.bat", "start-cli.bat", "start-cli.sh",
                "pyproject.toml")
ENGINE_DIRS = ("core", "locales", "mcp_client", "models", "rag", "tools", "ui")
ENGINE_FILES = ("__init__.py", "embed.py", "main.py", "auto_index.py", "requirements.txt", "requirements-rag.txt",
                "config.ini.example",
                "README.md", "MODELS.md", "SKILLS.md", "LICENSE")
SKIP_NAMES = {"__pycache__", ".pytest_cache", "old", "Temp", "screenshots", "browser_tools_old", "md_anomaly_kit",
              "node_modules", ".git", ".venv"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log", ".tmp", ".db", ".sqlite3", ".zip", ".7z"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".ini", ".example", ".toml", ".yaml", ".yml", ".js", ".html", ".css", ".bat", ".sh"}


def version() -> str:
    found = re.search(r'^VERSION = "([^"]+)"', (GUI / "sim_gui" / "version.py").read_text(encoding="utf-8"), re.M)
    return found.group(1)


def target() -> str:
    machine = platform.machine().lower()
    if sys.platform == "win32":
        return "windows-x64"
    if sys.platform == "darwin":
        return "macos-arm64" if machine in {"arm64", "aarch64"} else "macos-x64"
    if sys.platform.startswith("linux") and machine in {"x86_64", "amd64"}:
        return "linux-x64"
    raise SystemExit(f"No full build for {sys.platform}/{machine}; the source archive works there")


def step(text):
    print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def remove(path: Path):
    def writable(function, name, _info):
        os.chmod(name, stat.S_IWRITE)
        function(name)
    if path.is_dir():
        shutil.rmtree(path, onexc=writable) if sys.version_info >= (3, 12) else shutil.rmtree(path, onerror=writable)
    elif path.exists():
        path.unlink()


def copy_tree(source: Path, destination: Path, root: Path):
    """source into destination, without caches, old copies or this computer's leftovers."""
    destination.mkdir(parents=True, exist_ok=True)
    for item in sorted(source.iterdir()):
        if item.name in SKIP_NAMES or item.suffix.lower() in SKIP_SUFFIXES or item.name.startswith(".pytest"):
            continue
        if item.is_symlink():
            continue
        target_path = destination / item.name
        if item.is_dir():
            target_path.mkdir(parents=True, exist_ok=True)
            copy_tree(item, target_path, root)
        else:
            shutil.copy2(item, target_path)


def put_app(folder: Path, extra=()):
    folder.mkdir(parents=True, exist_ok=True)
    for name in (*APP_DIRS, *APP_FILES, *extra):
        source = GUI / name
        if source.is_dir():
            copy_tree(source, folder / name, GUI)
        elif source.is_file():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, folder / name)


def put_engine(engine: Path, folder: Path):
    if not (engine / "core" / "stream.py").is_file():
        raise SystemExit(f"No engine at {engine}: give --engine the agent_sim folder")
    folder.mkdir(parents=True, exist_ok=True)
    for name in ENGINE_DIRS:
        if (engine / name).is_dir():
            copy_tree(engine / name, folder / name, engine)
    for name in ENGINE_FILES:
        if (engine / name).is_file():
            shutil.copy2(engine / name, folder / name)


def check_private(folder: Path, *also: Path):
    """No file that goes out names this computer's home folder or where the sources live."""
    needles = {str(Path.home()), str(GUI.parent), *map(str, also)}
    needles |= {value.replace("\\", "/") for value in needles} | {value.replace("\\", "\\\\") for value in needles}
    needles = {value.lower() for value in needles if len(value) > 3}
    found = []
    for path in folder.rglob("*"):
        if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES and "site-packages" not in path.parts and "runtime" not in path.parts:
            text = path.read_text(encoding="utf-8", errors="ignore").lower()
            if any(needle in text for needle in needles):
                found.append(str(path.relative_to(folder)))
    if found:
        raise SystemExit("These files name this computer's folders and would go out with the release:\n  " + "\n  ".join(found))


def bundle_marker(app: Path, kind: str, where: str):
    (app / "BUNDLE.json").write_text(json.dumps({"kind": kind, "target": where, "version": version(),
                                                 "built": time.strftime("%Y-%m-%d")}, indent=2) + "\n", encoding="utf-8")


def fetch_python(where: str, cache: Path) -> Path:
    triple, expected = PYTHONS[where]
    name = f"cpython-{PYTHON_VERSION}+{PYTHON_TAG}-{triple}-install_only_stripped.tar.gz"
    path = cache / name
    if not path.is_file() or sha256(path) != expected:
        cache.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PYTHON_TAG}/{name}"
        step(f"Downloading Python {PYTHON_VERSION} for {where}")
        partial = path.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "WorkroomAgent-build"}), timeout=120) as answer, \
                partial.open("wb") as out:
            shutil.copyfileobj(answer, out)
        if sha256(partial) != expected:
            partial.unlink()
            raise SystemExit(f"{name} does not match its pinned sha256")
        partial.replace(path)
    return path


def python_in(runtime: Path) -> Path:
    return runtime / "python" / ("python.exe" if sys.platform == "win32" else "bin/python3")


def install_packages(python: Path, engine: Path, work: Path):
    """The app's and the engine's packages into the bundled Python, as setup.bat installs them."""
    lines = []
    # The builds carry RAG too: the app's settings offer it.
    for source in (GUI / "requirements.txt", engine / "requirements.txt", engine / "requirements-rag.txt"):
        for line in source.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith(("#", "-r")):
                lines.append(line.strip())
    wanted = work / "requirements-bundle.txt"
    wanted.write_text("\n".join(dict.fromkeys(lines)) + "\n", encoding="utf-8")
    step(f"Installing {len(lines)} requirements into the bundled Python")
    subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                    "--no-cache-dir", "-r", str(wanted)], check=True)


def install_mcp_packages(python: Path, app: Path):
    """The MCP servers that come with the app run on packages of their own (scripts/vendor_mcp.py):
    network and browser everywhere, desktop-pilot on Windows and Linux (it needs version 2 of the MCP
    SDK; the engine's client needs version 1)."""
    for name in ("network", "browser", "desktop-pilot"):
        server = app / "mcp-servers" / name
        remove(server / "packages")  # never this computer's copy
        if (name == "desktop-pilot" and sys.platform == "darwin") or not (server / "requirements.txt").is_file():
            continue
        step(f"Installing {name}'s own packages")
        subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                        "--no-cache-dir", "--target", str(server / "packages"), "-r", str(server / "requirements.txt")],
                       check=True)


# Parts of Qt the app never loads: its tools, files for building against it, and whole modules.
# The smoke test then imports every Qt module the app uses, so a part that one of them needs is
# missed at once, not on a user's computer.
QT_UNUSED = ("3D", "Quick3D", "Charts", "DataVisualization", "Graphs", "Location", "Designer", "VirtualKeyboard",
             "SpatialAudio", "Sensors", "Bluetooth", "Nfc", "SerialPort", "SerialBus", "RemoteObjects", "Scxml",
             "StateMachine", "TextToSpeech", "HttpServer", "Multimedia", "Help", "UiTools")
QT_TOOLS = {"assistant", "designer", "linguist", "lrelease", "lupdate", "qmlls", "qmllint", "qmlformat", "qmlcachegen",
            "qmlimportscanner", "qmltyperegistrar", "qsb", "balsam", "balsamui", "svgtoqml", "rcc", "uic",
            "Assistant.app", "Designer.app", "Linguist.app"}
QT_PLUGINS = {"multimedia", "sensors", "geoservices", "sceneparsers", "assetimporters", "renderers", "texttospeech",
              "designer", "canbus", "virtualkeyboard"}
FFMPEG = ("avcodec", "avformat", "avutil", "swresample", "swscale", "libavcodec", "libavformat", "libavutil",
          "libswresample", "libswscale")


def prune_qt(site: Path) -> int:
    qt = site / "PySide6"
    prefixes = tuple(f"{lead}{module}" for module in QT_UNUSED for lead in ("Qt", "Qt6", "libQt6")) + FFMPEG
    freed = 0
    for path in sorted(qt.rglob("*"), key=lambda item: len(item.parts)):
        if not path.exists():
            continue
        name, stem = path.name, path.name.split(".")[0]
        drop = (name.startswith(prefixes) or stem in QT_TOOLS or name in QT_TOOLS
                or (path.is_dir() and path.parent.name == "plugins" and name in QT_PLUGINS)
                or (path.parent == qt and name in {"include", "typesystems", "glue"})
                or name.endswith(".pyi") or name.endswith(".debug.pak"))
        if drop:
            freed += sum(item.stat().st_size for item in path.rglob("*") if item.is_file()) if path.is_dir() else path.stat().st_size
            remove(path)
    return freed


def smoke(python: Path, root: Path):
    step("Starting the build once (packaging/smoke.py)")
    env = {**os.environ, "PYTHONNOUSERSITE": "1", "QT_QPA_PLATFORM": "offscreen"}
    env.pop("PYTHONPATH", None)
    subprocess.run([str(python), "-I", str(PACKAGING / "smoke.py"), "--root", str(root)], check=True, env=env)


def zip_folder(folder: Path, out: Path, top: str):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, f"{top}/{path.relative_to(folder).as_posix()}")


def tar_folder(folder: Path, out: Path, top: str):
    def mode(info):
        if info.isfile() and (info.name.endswith((".sh", "/workroom-agent", "/AppRun")) or "/bin/" in info.name):
            info.mode |= 0o755
        return info
    with tarfile.open(out, "w:gz", compresslevel=9) as archive:
        archive.add(folder, arcname=top, filter=mode)


def tool(name: str, *candidates: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    return next((path for path in candidates if Path(path).is_file()), None)


# Per system ------------------------------------------------------------------------------------
def windows(stage: Path, out: Path, icons: dict, made: list):
    v, root = version(), stage / SLUG
    shutil.copy2(icons["ico"], root / "icon.ico")
    shutil.copy2(icons["png"], root / "icon.png")  # the notifications' logo (the installer's [Registry])
    compiler = tool("cl")
    if compiler:
        step("Building Workroom Agent.exe")
        build = stage / "launcher"
        build.mkdir(exist_ok=True)
        shutil.copy2(PACKAGING / "windows" / "launcher.c", build / "launcher.c")
        (build / "launcher.rc").write_text('1 ICON "icon.ico"\n', encoding="ascii")
        shutil.copy2(icons["ico"], build / "icon.ico")
        subprocess.run(["rc", "/nologo", "launcher.rc"], cwd=build, check=True)
        subprocess.run([compiler, "/nologo", "/O2", "launcher.c", "launcher.res", f"/Fe:{NAME}.exe", "/link", "/SUBSYSTEM:WINDOWS",
                        "user32.lib", "shell32.lib"], cwd=build, check=True)
        shutil.copy2(build / f"{NAME}.exe", root / f"{NAME}.exe")
    else:
        # No compiler here: a script starts it (a console flashes for a moment).
        (root / f"{NAME}.cmd").write_text('@echo off\r\nstart "" "%~dp0runtime\\python\\pythonw.exe" "%~dp0app\\main.py" %*\r\n',
                                          encoding="ascii")
    # The engine's console without the window, in the terminal it is started from.
    (root / "workroom-cli.cmd").write_text('@echo off\r\n"%~dp0runtime\\python\\python.exe" "%~dp0app\\main.py" --cli %*\r\n',
                                           encoding="ascii")
    bundle_marker(root / "app", "portable", "windows-x64")
    portable = out / f"{SLUG}-{v}-windows-x64-portable.zip"
    step(f"Packing {portable.name}")
    zip_folder(root, portable, SLUG)
    made.append(portable)
    iscc = tool("ISCC", r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe")
    if not iscc:
        step("Inno Setup (ISCC) not found: no installer this time")
        return
    bundle_marker(root / "app", "installer", "windows-x64")
    name = f"{SLUG}-{v}-windows-x64-setup"
    step(f"Building {name}.exe")
    subprocess.run([iscc, "/Q", f"/DAppVersion={v}", f"/DSource={root}", f"/DOutDir={out}", f"/DOutName={name}",
                    f"/DIcon={icons['ico']}", str(PACKAGING / "windows" / "workroom-agent.iss")], check=True)
    made.append(out / f"{name}.exe")


def macos(stage: Path, out: Path, icons: dict, made: list, where: str):
    v, root = version(), stage / SLUG
    bundle = stage / "dmg" / f"{NAME}.app"
    contents = bundle / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    shutil.move(str(root), str(contents / "Resources"))
    resources = contents / "Resources"
    bundle_marker(resources / "app", "dmg", where)
    launcher = contents / "MacOS" / NAME
    launcher.write_text('#!/bin/sh\n# Workroom Agent: the app with the Python inside this bundle.\n'
                        'HERE="$(cd "$(dirname "$0")/../Resources" && pwd)"\n'
                        'exec "$HERE/runtime/python/bin/python3" "$HERE/app/main.py" "$@"\n', encoding="utf-8")
    launcher.chmod(0o755)
    icon_file = ""
    if tool("iconutil"):
        subprocess.run(["iconutil", "-c", "icns", str(icons["iconset"]), "-o", str(resources / "icon.icns")], check=True)
        icon_file = "icon.icns"
    import plistlib
    with (contents / "Info.plist").open("wb") as handle:
        plistlib.dump({"CFBundleName": NAME, "CFBundleDisplayName": NAME, "CFBundleExecutable": NAME,
                       "CFBundleIdentifier": "dev.workroomagent.app", "CFBundlePackageType": "APPL",
                       "CFBundleShortVersionString": v, "CFBundleVersion": v, "CFBundleIconFile": icon_file,
                       "LSMinimumSystemVersion": "11.0", "NSHighResolutionCapable": True}, handle)
    # Signed for this machine only (not notarized): macOS asks once whether to open it.
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(bundle)], check=False)
    os.symlink("/Applications", stage / "dmg" / "Applications")
    image = out / f"{SLUG}-{v}-{where}.dmg"
    step(f"Building {image.name}")
    # hdiutil sometimes finds the folder still held by the system (Spotlight, a scan) and stops
    # with "Resource busy"; a little later the same command goes through.
    for attempt in range(5):
        done = subprocess.run(["hdiutil", "create", "-volname", NAME, "-srcfolder", str(stage / "dmg"), "-ov", "-format", "UDZO",
                               str(image)], capture_output=True, text=True)
        if done.returncode == 0:
            break
        print(done.stdout + done.stderr, flush=True)
        if attempt == 4 or "busy" not in (done.stdout + done.stderr).lower():
            raise subprocess.CalledProcessError(done.returncode, done.args, done.stdout, done.stderr)
        time.sleep(10 * (attempt + 1))
    made.append(image)


def linux(stage: Path, out: Path, icons: dict, made: list):
    v, root = version(), stage / SLUG
    shutil.copy2(icons["png"], root / "workroom-agent.png")
    start = root / "workroom-agent"
    start.write_text('#!/bin/sh\n# Workroom Agent: the app with the Python beside it.\n'
                     'HERE="$(dirname "$(readlink -f "$0")")"\n'
                     'exec "$HERE/runtime/python/bin/python3" "$HERE/app/main.py" "$@"\n', encoding="utf-8")
    start.chmod(0o755)
    desktop = ("[Desktop Entry]\nType=Application\nName=Workroom Agent\nComment=A desktop workspace for AI agents on your own models\n"
               "Exec={exec}\nIcon={icon}\nCategories=Development;\nTerminal=false\nStartupWMClass=workroom-agent\n")
    install = root / "install-desktop-entry.sh"
    install.write_text('#!/bin/sh\n# Adds Workroom Agent to the applications menu (for this user), from where this folder is.\n'
                       'HERE="$(dirname "$(readlink -f "$0")")"\n'
                       'mkdir -p "$HOME/.local/share/applications"\n'
                       "cat > \"$HOME/.local/share/applications/workroom-agent.desktop\" <<EOF\n"
                       + desktop.format(exec='"$HERE/workroom-agent"', icon="$HERE/workroom-agent.png") +
                       'EOF\necho "Workroom Agent is in the applications menu."\n', encoding="utf-8")
    install.chmod(0o755)
    bundle_marker(root / "app", "portable", "linux-x64")
    archive = out / f"{SLUG}-{v}-linux-x64.tar.gz"
    step(f"Packing {archive.name}")
    tar_folder(root, archive, SLUG)
    made.append(archive)
    appimagetool = tool("appimagetool", "appimagetool-x86_64.AppImage")
    if not appimagetool:
        step("appimagetool not found: no AppImage this time")
        return
    appdir = stage / f"{SLUG}.AppDir"
    shutil.copytree(root, appdir, symlinks=True)
    bundle_marker(appdir / "app", "appimage", "linux-x64")
    run = appdir / "AppRun"
    run.write_text('#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\n'
                   'exec "$HERE/runtime/python/bin/python3" "$HERE/app/main.py" "$@"\n', encoding="utf-8")
    run.chmod(0o755)
    (appdir / "workroom-agent.desktop").write_text(desktop.format(exec="workroom-agent", icon="workroom-agent"), encoding="utf-8")
    image = out / f"{SLUG}-{v}-linux-x64.AppImage"
    step(f"Building {image.name}")
    subprocess.run([appimagetool, str(appdir), str(image)], check=True, env={**os.environ, "ARCH": "x86_64"})
    made.append(image)


# The two kinds -------------------------------------------------------------------------------
def full(args) -> list[Path]:
    where = target()
    stage = args.out / f"stage-{where}"
    remove(stage)
    root = stage / SLUG
    runtime = root / "runtime"
    runtime.mkdir(parents=True)
    archive = fetch_python(where, args.out / "cache")
    step("Unpacking Python")
    with tarfile.open(archive) as source:
        source.extractall(runtime, filter="tar") if sys.version_info >= (3, 12) else source.extractall(runtime)
    python = python_in(runtime)
    put_app(root / "app")
    put_engine(args.engine, root / "app" / "agent_sim")
    check_private(root, args.engine)
    install_packages(python, root / "app" / "agent_sim", stage)
    install_mcp_packages(python, root / "app")
    site = next(runtime.rglob("site-packages"))
    step(f"Left out of Qt what the app never loads: {prune_qt(site) / 1e6:.0f} MB")
    smoke(python, root)
    # What the smoke test and pip left beside the sources (caches of this machine's paths).
    for cache in (root / "app").rglob("__pycache__"):
        remove(cache)
    from icon import write as write_icons
    icons = write_icons(stage / "icons")
    made: list[Path] = []
    if where == "windows-x64":
        windows(stage, args.out, icons, made)
    elif where.startswith("macos"):
        macos(stage, args.out, icons, made, where)
    else:
        linux(stage, args.out, icons, made)
    if not args.keep_stage:
        remove(stage)
    return made


def source(args) -> list[Path]:
    v = version()
    stage = args.out / "stage-source"
    remove(stage)
    root = stage / SLUG
    put_app(root / "app", SOURCE_EXTRA)
    for name in ("network", "browser", "desktop-pilot"):
        remove(root / "app" / "mcp-servers" / name / "packages")  # setup installs them
    # The app finds the engine inside its own folder, as in a checkout: app/agent_sim/.
    put_engine(args.engine, root / "app" / "agent_sim")
    check_private(root, args.engine)
    bundle_marker(root / "app", "source", "any")
    (root / "README.txt").write_text(
        "Workroom Agent (light archive)\n\nNeeds Python 3.11+ and Chrome or Edge.\n\n"
        "Windows:        cd app   then  setup.bat   then  start.bat\n"
        "macOS / Linux:  cd app   then  ./setup.sh  then  ./start.sh\n\n"
        "setup installs the app's and the engine's packages into app/.venv (internet needed once).\n"
        "The console without the window: start-cli.bat / ./start-cli.sh (the same as main.py --cli).\n",
        encoding="utf-8")
    out = args.out / f"{SLUG}-{v}-source.zip"
    step(f"Packing {out.name}")
    zip_folder(root, out, f"{SLUG}-{v}")
    if not args.keep_stage:
        remove(stage)
    return [out]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=["full", "source"])
    parser.add_argument("--engine", type=Path, default=GUI / "agent_sim")
    parser.add_argument("--out", type=Path, default=GUI / "dist")
    parser.add_argument("--keep-stage", action="store_true", help="keep the unpacked folder to look at")
    args = parser.parse_args()
    args.engine, args.out = args.engine.resolve(), args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(PACKAGING))
    made = full(args) if args.kind == "full" else source(args)
    with (args.out / "SHA256SUMS.txt").open("a", encoding="utf-8") as sums:
        for path in made:
            sums.write(f"{sha256(path)}  {path.name}\n")
    for path in made:
        step(f"Made {path.name} ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
