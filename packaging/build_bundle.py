"""Workroom Agent's release files: full builds with Python inside, and the light source archive.

    python packaging/build_bundle.py full       on the system it is for (Windows, macOS, Linux)
    python packaging/build_bundle.py source     anywhere: the light archive
    python packaging/build_bundle.py wheel      anywhere: the packages for PyPI, in dist/pypi (needs the package build)
    options: --engine PATH (default: agent_sim/ of this repository)  --out DIR (default: dist)  --keep-stage

Full build, in dist/:
    Windows   WorkroomAgent-<v>-windows-x64-portable.zip, and with Inno Setup (ISCC) on PATH
              WorkroomAgent-<v>-windows-x64-setup.exe (per-user, no administrator rights)
    macOS     WorkroomAgent-<v>-macos-<arm64|x64>.dmg (the app, to drag into Applications) and .tar.xz (the same
              for packaging/install/install.sh, half of the size)
    Linux     WorkroomAgent-<v>-linux-x64.tar.xz, WorkroomAgent-<v>-linux-x64.AppImage
              (appimagetool and the AppImage runtime are pinned below with their sha256)
              and, with dpkg-deb on PATH, WorkroomAgent-<v>-linux-x64.deb
Each holds a relocatable Python (python-build-standalone, pinned below with its sha256), the
app's and the engine's packages and those of the MCP servers that come with it (exactly the
versions packaging/locks/ names, each file checked against its sha256: packaging/lock.py), the app
and the engine's public code (app/ and app/agent_sim/, as in a checkout), and is started once
(packaging/smoke.py) before it is packed. bin/ holds the command workroom, the app in a terminal (on Windows a
program of its own, packaging/windows/terminal.c); --cli starts the engine's plain console (workroom-cli.cmd on Windows).
SHA256SUMS.txt lists every file made.

The light archive (WorkroomAgent-<v>-source.zip) is the app and the engine's public code with the
setup scripts: a few MB; setup.bat / setup.sh install the packages on the user's own Python.

Only files git tracks go in, as a fresh clone has them: what is only on this disk (notes, .env
files, old copies, data) never does, wherever it lies. From the engine folder only its code goes in
(ENGINE_DIRS, ENGINE_FILES): never its skills, MCP tools, config.ini, mcp_servers.json, data,
notes or old copies. Every file that goes in passes scripts/check_private.py (no private path, key
or token, no mention of this computer's folders), and nothing in the package may name the folder
it was built in: the build stops otherwise.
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
# The AppImage's tools, pinned like Python: a numbered release and its sha256, since the
# "continuous" builds change under the same name. The runtime is the first code that runs from
# the AppImage; without --runtime-file appimagetool would fetch the latest one itself.
APPIMAGETOOL = ("https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage",
                "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0")
APPIMAGE_RUNTIME = ("https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64",
                    "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d")
APP_DIRS = ("sim_gui", "themes", "mcp-servers")
# The English format guides in docs/ that the app hands to an AI (channels, extensions, schemes,
# webhooks, themes): the app reads them from app/docs/. The user guide and its pictures stay online.
APP_DOCS = re.compile(r"^docs/(?!GUIDE\.)[^/]+\.en\.md$")
APP_FILES = ("main.py", "README.md", "LICENSE", "NOTICE", "requirements.txt", "requirements-engine.txt")
SOURCE_EXTRA = ("setup.bat", "setup.sh", "start.bat", "start.sh", "start-console.bat", "start-cli.bat", "start-cli.sh",
                "requirements-terminal.txt", "bin", "pyproject.toml")
# A build's own Python starts so: PYTHONHOME, PYTHONPATH and the packages of whatever Python the user has besides are not for it
# (sim_gui/own_packages.py keeps them from the engines too).
ALONE = "-E -s"
ENGINE_DIRS = ("core", "locales", "mcp_client", "models", "rag", "tools", "ui")
ENGINE_FILES = ("__init__.py", "embed.py", "main.py", "auto_index.py", "requirements.txt", "requirements-rag.txt",
                "config.ini.example",
                "README.md", "MODELS.md", "SKILLS.md", "LICENSE")
SKIP_NAMES = {"__pycache__", ".pytest_cache", "old", "Temp", "screenshots", "browser_tools_old", "md_anomaly_kit",
              "node_modules", ".git", ".venv"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log", ".tmp", ".db", ".sqlite3", ".zip", ".7z"}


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


def git_files(base: Path, names, others: bool = False) -> list[str]:
    """The files git tracks under base among names (folders or files), relative to base; with
    others, the ones it does not track instead (ignored files aside)."""
    command = ["git", "-C", str(base), "ls-files", "-z", *(["--others", "--exclude-standard"] if others else []), "--", *names]
    try:
        listed = subprocess.run(command, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"{base} is not in a git checkout, or git is missing: a release takes only the files git "
                         "tracks, so nothing that is only on this disk goes out") from error
    return sorted(name for name in listed.decode("utf-8").split("\0") if name)


def copy_tracked(base: Path, names, destination: Path, keep=None) -> int:
    """The files git tracks under base among names into destination (as a fresh clone has them),
    without caches or tools' leftovers; keep, when given, picks among them by their path."""
    copied = 0
    for name in git_files(base, names):
        parts = name.split("/")
        if any(part in SKIP_NAMES or part.startswith(".pytest") for part in parts) or Path(name).suffix.lower() in SKIP_SUFFIXES:
            continue
        source = base / name
        if (keep and not keep(name)) or source.is_symlink() or not source.is_file():
            continue  # a link, a submodule, or a file deleted from this disk
        target_path = destination / name
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target_path)
        copied += 1
    left = len(git_files(base, names, others=True))
    if left:
        step(f"Left out {left} files in {base.name} that git does not track (git status lists them)")
    return copied


def put_app(folder: Path, extra=()):
    folder.mkdir(parents=True, exist_ok=True)
    copy_tracked(GUI, (*APP_DIRS, *APP_FILES, *extra), folder)
    copy_tracked(GUI, ("docs",), folder, keep=APP_DOCS.match)


def put_engine(engine: Path, folder: Path):
    if "core/stream.py" not in git_files(engine, ("core/stream.py",)):
        raise SystemExit(f"No engine at {engine}: give --engine the agent_sim folder of a git checkout")
    folder.mkdir(parents=True, exist_ok=True)
    copy_tracked(engine, (*ENGINE_DIRS, *ENGINE_FILES), folder)


def private_check():
    """scripts/check_private.py, the check every commit passes."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_private", GUI / "scripts" / "check_private.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_staged(app: Path, *also: Path):
    """Every file that goes out, read whole, passes the commit check (scripts/check_private.py): no
    private path, nothing that looks like a key or token, no mention of this computer's home folder,
    the folder above the sources or the engine's folder (also)."""
    check = private_check()
    files = [(path.relative_to(app).as_posix(), path.read_bytes()) for path in sorted(app.rglob("*")) if path.is_file()]
    found = check.problems(files, check.needles(*also))
    if found:
        raise SystemExit("These files would go out with the release and carry what stays on this computer:\n  "
                         + "\n  ".join(found))


def build_folder_spellings(stage: Path) -> list[bytes]:
    text = str(stage)
    return sorted({spelling.lower().encode("utf-8") for spelling in (text, text.replace("\\", "/"), text.replace("\\", "\\\\"))})


def scrub_build_paths(root: Path, stage: Path) -> int:
    """Nothing in the package may name the folder it was built in: on a developer's computer that
    names their home folder or where the sources live. Bytecode is compiled without it
    (compile_bytecode); bytecode that still names it is left out (Python compiles it again where
    it runs), and so are the launchers pip made beside the bundled Python (they start a Python at
    the build folder's path, which no other computer has, and nothing in the app starts them).
    Anything else that names it stops the build."""
    needles = build_folder_spellings(stage)
    dropped, left = 0, []
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes().lower()
        if not any(needle in data for needle in needles):
            continue
        launcher = path.parent.name in {"bin", "Scripts"} and (data.startswith(b"#!") or (path.suffix == ".exe" and b"#!" in data))
        if path.suffix == ".pyc" or launcher:
            path.unlink()
            dropped += 1
        else:
            left.append(path.relative_to(root).as_posix())
    if left:
        raise SystemExit("These files name the folder the build ran in and would go out with the release:\n  "
                         + "\n  ".join(left))
    return dropped


def bundle_marker(app: Path, kind: str, where: str):
    (app / "BUNDLE.json").write_text(json.dumps({"kind": kind, "target": where, "version": version(),
                                                 "built": time.strftime("%Y-%m-%d")}, indent=2) + "\n", encoding="utf-8")


def fetch(url: str, expected: str, path: Path, what: str) -> Path:
    """url into path (kept as a cache), used only when it matches its pinned sha256."""
    if not path.is_file() or sha256(path) != expected:
        path.parent.mkdir(parents=True, exist_ok=True)
        step(f"Downloading {what}")
        partial = path.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "WorkroomAgent-build"}), timeout=120) as answer, \
                partial.open("wb") as out:
            shutil.copyfileobj(answer, out)
        if sha256(partial) != expected:
            partial.unlink()
            raise SystemExit(f"{path.name} does not match its pinned sha256")
        partial.replace(path)
    return path


def fetch_python(where: str, cache: Path) -> Path:
    triple, expected = PYTHONS[where]
    name = f"cpython-{PYTHON_VERSION}+{PYTHON_TAG}-{triple}-install_only_stripped.tar.gz"
    url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PYTHON_TAG}/{name}"
    return fetch(url, expected, cache / name, f"Python {PYTHON_VERSION} for {where}")


def python_in(runtime: Path) -> Path:
    return runtime / "python" / ("python.exe" if sys.platform == "win32" else "bin/python3")


def run_bundled(python: Path, *args: str, **options):
    """The bundled Python, writing no bytecode of its own: bytecode written here would name the
    build folder (compile_bytecode writes it without)."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **options.pop("env", {})}
    return subprocess.run([str(python), "-B", *args], env=env, **options)


_LOCK = None


def lock_module():
    """packaging/lock.py (the package locks), loaded from beside this file however it was started."""
    global _LOCK
    if _LOCK is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("workroom_agent_lock", PACKAGING / "lock.py")
        _LOCK = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_LOCK)
    return _LOCK


def bundle_requirements(engine: Path) -> list[str]:
    """What the builds install: the app's and the engine's requirements, RAG included (the app's
    settings offer it), as setup.bat installs them."""
    lock = lock_module()
    return lock.bundle_requirements(engine)


# pip as the builds run it: only what the lock names (no dependency of its own choosing), each file
# checked against the lock's sha256, wheels only (nothing is built from source on the build machine).
LOCKED = ("--require-hashes", "--only-binary=:all:", "--no-deps")


def check_locks():
    """The locks match the requirements in place (packaging/lock.py), or the build stops."""
    lock = lock_module()
    found = lock.stale()
    if found:
        raise SystemExit("These package locks were made from other requirements than the ones now in place: "
                         + ", ".join(found) + ". Run python packaging/lock.py and commit packaging/locks/.")


def install_packages(python: Path, engine: Path, work: Path):
    """The app's and the engine's packages into the bundled Python, as its lock names them."""
    lock = lock_module()
    locked = lock.lock_path("bundle", target())
    step(f"Installing the bundled Python's packages ({locked.name})")
    run_bundled(python, *pip(), "install", "--disable-pip-version-check", "--no-warn-script-location",
                "--no-cache-dir", "--no-compile", *LOCKED, "-r", str(locked), check=True)


# pip takes the files for the system it runs on, and the build machine's macOS is newer than the oldest one a build is for: numpy came
# in the kind that needs 14, though there is one for older ones.
OLDER_MACOS = "import platform, runpy, sys; seen = platform.mac_ver(); platform.mac_ver = lambda *_: ({!r}, *seen[1:]); sys.argv[0] = 'pip'; " \
              "runpy.run_module('pip', run_name='__main__', alter_sys=True)"


def pip() -> list[str]:
    return ["-c", OLDER_MACOS.format(lock_module().MACOS)] if target().startswith("macos") else ["-m", "pip"]


def install_mcp_packages(python: Path, app: Path):
    """The MCP servers that come with the app run on packages of their own (scripts/vendor_mcp.py):
    network, browser and machine-pilot everywhere, desktop-pilot on Windows and Linux (the last two need
    version 2 of the MCP SDK; the engine's client needs version 1)."""
    for name in ("network", "browser", "desktop-pilot", "machine-pilot"):
        server = app / "mcp-servers" / name
        remove(server / "packages")  # never this computer's copy
        if (name == "desktop-pilot" and sys.platform == "darwin") or not (server / "requirements.txt").is_file():
            continue
        lock = lock_module()
        locked = lock.lock_path(f"mcp-{name}", target())
        step(f"Installing {name}'s own packages ({locked.name})")
        run_bundled(python, *pip(), "install", "--disable-pip-version-check", "--no-warn-script-location",
                    "--no-cache-dir", "--no-compile", *LOCKED, "--target", str(server / "packages"), "-r",
                    str(locked), check=True)


def compile_bytecode(python: Path, folder: Path, root: Path):
    """The bytecode of all that Python loads (its own library, the installed packages, the app's code), so the app starts quickly from
    the first time on and even from a read-only AppImage, DMG or /opt, and adds no file to a signed Mac app. Compiled with paths relative
    to the package (pip would write the build folder's own path into every file; Python puts the real path in when it loads them), and
    never compared with the source's time: an archive and an installer give a file another one in every time zone, and Python would
    compile all of it once more at the first start."""
    step(f"Compiling the bytecode of {folder.relative_to(root).as_posix()}")
    run_bundled(python, "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", "-d", folder.relative_to(root).as_posix(),
                str(folder), stdout=subprocess.DEVNULL)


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


def one_half(root: Path, where: str) -> int:
    """macOS: many a package brings its programs for Intel and for Apple silicon in one file. A build is for one of them, and Qt with both
    halves made it twice as large."""
    ours, freed = "arm64" if where.endswith("arm64") else "x86_64", 0
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as file:
            if file.read(4) != b"\xca\xfe\xba\xbe":  # the mark of a file with more halves than one
                continue
        both, half = path.stat(), path.with_name(path.name + ".half")
        if subprocess.run(["lipo", str(path), "-thin", ours, "-output", str(half)], capture_output=True).returncode:
            half.unlink(missing_ok=True)  # it has none of its own for this processor
            continue
        half.chmod(stat.S_IMODE(both.st_mode))
        half.replace(path)
        freed += both.st_size - path.stat().st_size
    return freed


def linked_frameworks(root: Path) -> int:
    """macOS: a wheel holds no links, so what a framework of Qt has in Versions/A lies beside it once more. Links there, as Apple has them."""
    def held(folder: Path) -> dict[str, str]:
        return {path.relative_to(folder).as_posix(): sha256(path) for path in folder.rglob("*") if path.is_file()}
    freed = 0
    for framework in [path for path in root.rglob("*.framework") if (path / "Versions" / "A").is_dir()]:
        if not (framework / "Versions" / "Current").exists():
            (framework / "Versions" / "Current").symlink_to("A")
        for twin in [path for path in framework.iterdir() if path.name != "Versions" and path.is_dir() and not path.is_symlink()]:
            inside = framework / "Versions" / "A" / twin.name
            if inside.is_dir() and held(twin) == held(inside):
                freed += sum(path.stat().st_size for path in twin.rglob("*") if path.is_file())
                remove(twin)
                twin.symlink_to(f"Versions/Current/{twin.name}")
    return freed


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
    # No bytecode from this run: it would name the build folder (the app and the engine it starts
    # take PYTHONDONTWRITEBYTECODE; what still gets written is left out by scrub_build_paths).
    env = {**os.environ, "PYTHONNOUSERSITE": "1", "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTHONPATH", None)
    subprocess.run([str(python), "-I", "-B", str(PACKAGING / "smoke.py"), "--root", str(root)], check=True, env=env)


def zip_folder(folder: Path, out: Path, top: str):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            name = f"{top}/{path.relative_to(folder).as_posix()}"
            if path.suffix == ".sh" or path.relative_to(folder).as_posix().endswith("bin/workroom"):
                # Unpacked on macOS or Linux, ./setup.sh and ./start.sh must run, wherever the archive
                # was made: the bit is set here (Windows keeps none) and marked as a Unix one, which
                # unzip and the Finder honour.
                info = zipfile.ZipInfo.from_file(path, name)
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o755) << 16
                archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
            else:
                archive.write(path, name)


def tar_folder(folder: Path, out: Path, top: str):
    """By xz: a third less to download than by gzip."""
    def mode(info):
        if info.isfile() and (info.name.endswith((".sh", "/workroom-agent", "/AppRun")) or "/bin/" in info.name):
            info.mode |= 0o755
        return info
    with out.open("wb") as packed:
        xz = subprocess.Popen(["xz", "-6", "--threads=0", "--stdout"], stdin=subprocess.PIPE, stdout=packed)
        with tarfile.open(fileobj=xz.stdin, mode="w|") as archive:
            archive.add(folder, arcname=top, filter=mode)
        xz.stdin.close()
        if xz.wait():
            raise SystemExit(f"xz did not pack {out.name}: {xz.returncode}")


def tool(name: str, *candidates: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    return next((path for path in candidates if Path(path).is_file()), None)


# Per system ------------------------------------------------------------------------------------
def put_command(root: Path, name: str):
    """bin/: the command workroom, alone in its folder, which goes on the user's PATH as it is
    (sim_gui/services/terminal_command.py)."""
    (root / "bin").mkdir(exist_ok=True)
    shutil.copy2(GUI / "bin" / name, root / "bin" / name)
    (root / "bin" / name).chmod(0o755)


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
        step("Building workroom.exe")
        shutil.copy2(PACKAGING / "windows" / "terminal.c", build / "terminal.c")
        subprocess.run([compiler, "/nologo", "/O2", "terminal.c", "launcher.res", "/Fe:workroom.exe"], cwd=build, check=True)
        (root / "bin").mkdir(exist_ok=True)
        shutil.copy2(build / "workroom.exe", root / "bin" / "workroom.exe")
    else:
        # No compiler here: a script starts it (a console flashes for a moment).
        (root / f"{NAME}.cmd").write_text(f'@echo off\r\nstart "" "%~dp0runtime\\python\\pythonw.exe" {ALONE} "%~dp0app\\main.py" %*\r\n',
                                          encoding="ascii")
        put_command(root, "workroom.cmd")
    # The engine's console without the window, in the terminal it is started from.
    (root / "workroom-cli.cmd").write_text(f'@echo off\r\n"%~dp0runtime\\python\\python.exe" {ALONE} "%~dp0app\\main.py" --cli %*\r\n',
                                           encoding="ascii")
    command_works(root)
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


def command_works(root: Path):
    """The command workroom starts this build, from another folder and past what the user's own Python has."""
    program = next(root / "bin" / name for name in ("workroom.exe", "workroom.cmd", "workroom") if (root / "bin" / name).is_file())
    step(f"Starting {program.name}")
    said = subprocess.run([str(program), "--version"], cwd=root.parent, capture_output=True, text=True, timeout=120,
                          env={**os.environ, "PYTHONHOME": str(root / "nowhere"), "PYTHONDONTWRITEBYTECODE": "1"})
    if said.returncode != 0 or version() not in said.stdout:
        raise SystemExit(f"{program.name} --version does not name this build: {said.returncode} {said.stdout} {said.stderr}")


def oldest_system(root: Path, kind: str) -> tuple[int, int]:
    """The oldest macOS ("macosx"), or C library of a Linux ("manylinux"), on which every package in here runs, by the packages' own tags."""
    needed = (0, 0)
    for about in root.rglob("*.dist-info/WHEEL"):
        own = [(int(one), int(two)) for one, two in re.findall(rf"^Tag: \S*?{kind}_(\d+)_(\d+)_", about.read_text(encoding="utf-8"), re.M)]
        needed = max(needed, min(own, default=needed))
    return needed


def said_truly(*words: tuple[str, str]):
    """What is written for people about the systems the app runs on is what this build needs: a file, and the words it must have."""
    for name, wanted in words:
        if wanted not in (GUI / name).read_text(encoding="utf-8"):
            raise SystemExit(f"{name} has to say: {wanted}. That is what the packages of this build need.")


def mac_launcher(target: Path, oldest: tuple[int, int]):
    """The program macOS starts, for the processor of this machine. Why it is no script: packaging/macos/launcher.c."""
    words = ", ".join(f'"{word}"' for word in ALONE.split())
    subprocess.run(["cc", "-Os", "-Wall", "-Wextra", "-Werror", "-mmacosx-version-min={}.{}".format(*oldest), f"-DALONE={words}", "-o", str(target),
                    str(Path(__file__).resolve().parent / "macos" / "launcher.c")], check=True)


def macos(stage: Path, out: Path, icons: dict, made: list, where: str):
    v, root = version(), stage / SLUG
    oldest = oldest_system(root, "macosx")
    said_truly(("README.md", f"| macOS {oldest[0]}+ "), ("README.md", f"macOS-{oldest[0]}%2B"), ("scripts/release.py", f"macOS {oldest[0]} and later"))
    put_command(root, "workroom")
    command_works(root)
    bundle = stage / "dmg" / f"{NAME}.app"
    contents = bundle / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    shutil.move(str(root), str(contents / "Resources"))
    resources = contents / "Resources"
    bundle_marker(resources / "app", "dmg", where)
    mac_launcher(contents / "MacOS" / NAME, oldest)
    icon_file = ""
    if tool("iconutil"):
        subprocess.run(["iconutil", "-c", "icns", str(icons["iconset"]), "-o", str(resources / "icon.icns")], check=True)
        icon_file = "icon.icns"
    import plistlib
    sys.path.insert(0, str(GUI))
    from sim_gui.services.shortcut import mac_reasons
    with (contents / "Info.plist").open("wb") as handle:
        plistlib.dump({**mac_reasons(resources), "CFBundleName": NAME, "CFBundleDisplayName": NAME, "CFBundleExecutable": NAME,
                       "CFBundleIdentifier": "dev.workroomagent.app", "CFBundlePackageType": "APPL",
                       "CFBundleShortVersionString": v, "CFBundleVersion": v, "CFBundleIconFile": icon_file,
                       "LSMinimumSystemVersion": "{}.{}".format(*oldest), "NSHighResolutionCapable": True}, handle)
    # Signed for this machine only (not notarized): macOS asks once whether to open it.
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(bundle)], check=False)
    # The same app for packaging/install/install.sh: half of what the image weighs, for that is packed piece by piece.
    archive = out / f"{SLUG}-{v}-{where}.tar.xz"
    step(f"Packing {archive.name}")
    subprocess.run(["tar", "--options", "xz:threads=0", "-cJf", str(archive), "-C", str(stage / "dmg"), bundle.name], check=True)
    made.append(archive)
    os.symlink("/Applications", stage / "dmg" / "Applications")
    image = out / f"{SLUG}-{v}-{where}.dmg"
    step(f"Building {image.name}")
    # hdiutil sometimes finds the folder still held by the system (Spotlight, a scan) and stops
    # with "Resource busy"; a little later the same command goes through.
    for attempt in range(5):
        done = subprocess.run(["hdiutil", "create", "-volname", NAME, "-srcfolder", str(stage / "dmg"), "-ov", "-format", "ULFO",
                               str(image)], capture_output=True, text=True)
        if done.returncode == 0:
            break
        print(done.stdout + done.stderr, flush=True)
        if attempt == 4 or "busy" not in (done.stdout + done.stderr).lower():
            raise subprocess.CalledProcessError(done.returncode, done.args, done.stdout, done.stderr)
        time.sleep(10 * (attempt + 1))
    made.append(image)


# Called by the name workroom, by a link to the AppImage, it opens in the terminal. The name goes from the environment: zsh takes
# ARGV0 for the name of every program it starts, and the agent's commands inherit it.
APPRUN = f"""#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
case "${{ARGV0##*/}}" in workroom) set -- --terminal "$@" ;; esac
unset ARGV0
exec "$HERE/runtime/python/bin/python3" {ALONE} "$HERE/app/main.py" "$@"
"""


def linux(stage: Path, out: Path, icons: dict, made: list):
    v, root = version(), stage / SLUG
    put_command(root, "workroom")
    command_works(root)
    shutil.copy2(icons["png"], root / "workroom-agent.png")
    start = root / "workroom-agent"
    start.write_text('#!/bin/sh\n# Workroom Agent: the app with the Python beside it.\n'
                     'HERE="$(dirname "$(readlink -f "$0")")"\n'
                     f'exec "$HERE/runtime/python/bin/python3" {ALONE} "$HERE/app/main.py" "$@"\n', encoding="utf-8")
    start.chmod(0o755)
    desktop = ("[Desktop Entry]\nType=Application\nName=Workroom Agent\nComment=A desktop workspace for AI agents on your own models\n"
               "Exec={exec}\nIcon={icon}\nCategories=Development;\nTerminal=false\nStartupWMClass=workroom-agent\n")
    install = root / "install-desktop-entry.sh"
    install.write_text('#!/bin/sh\n# Adds Workroom Agent to the applications menu and the command workroom to the terminal (for this\n'
                       '# user), from where this folder is.\n'
                       'HERE="$(dirname "$(readlink -f "$0")")"\n'
                       'mkdir -p "$HOME/.local/share/applications"\n'
                       "cat > \"$HOME/.local/share/applications/workroom-agent.desktop\" <<EOF\n"
                       + desktop.format(exec='"$HERE/workroom-agent"', icon="$HERE/workroom-agent.png") +
                       'EOF\necho "Workroom Agent is in the applications menu."\n'
                       f'cd "$HERE/app" && "$HERE/runtime/python/bin/python3" {ALONE} -m sim_gui.services.terminal_command add\n', encoding="utf-8")
    install.chmod(0o755)
    bundle_marker(root / "app", "portable", "linux-x64")
    archive = out / f"{SLUG}-{v}-linux-x64.tar.xz"
    step(f"Packing {archive.name}")
    tar_folder(root, archive, SLUG)
    made.append(archive)
    cache = out / "cache"
    appimagetool = fetch(*APPIMAGETOOL, cache / "appimagetool-1.9.1-x86_64.AppImage", "appimagetool")
    appimagetool.chmod(0o755)
    runtime_file = fetch(*APPIMAGE_RUNTIME, cache / "appimage-runtime-20251108-x86_64", "the AppImage runtime")
    appdir = stage / f"{SLUG}.AppDir"
    shutil.copytree(root, appdir, symlinks=True)
    bundle_marker(appdir / "app", "appimage", "linux-x64")
    run = appdir / "AppRun"
    run.write_text(APPRUN, encoding="utf-8")
    run.chmod(0o755)
    (appdir / "workroom-agent.desktop").write_text(desktop.format(exec="workroom-agent", icon="workroom-agent"), encoding="utf-8")
    image = out / f"{SLUG}-{v}-linux-x64.AppImage"
    step(f"Building {image.name}")
    # APPIMAGE_EXTRACT_AND_RUN: appimagetool is an AppImage itself and runs without FUSE this way.
    subprocess.run([str(appimagetool), "--runtime-file", str(runtime_file), str(appdir), str(image)], check=True,
                   env={**os.environ, "ARCH": "x86_64", "APPIMAGE_EXTRACT_AND_RUN": "1"})
    made.append(image)
    if tool("dpkg-deb"):
        made.append(debian(root, stage, out, desktop))
    else:
        step("dpkg-deb not found: no .deb this time")


# The package of Debian, Ubuntu and what is made of them ---------------------------------------
# The app with its Python in /opt, a link for each command, and its place in the menu. What Qt needs of the system comes with it
# (sim_gui/launch.py names the same libraries to whoever takes another file), and the built-in window's as well, unless Chrome or Edge is there.
DEBIAN = """Package: workroom-agent
Version: {version}
Architecture: amd64
Maintainer: NjProVk <56306561+NjProVk@users.noreply.github.com>
Installed-Size: {size}
Section: devel
Priority: optional
Homepage: https://github.com/NjProVk/workroom-agent
Depends: libc6 (>= {libc}), {needs}
Recommends: {window}
Description: desktop workspace for AI agents on your own models
 Agents that work in your folders with the model you choose: one on your own
 computer (llama.cpp, Ollama, LM Studio), or one in the cloud with your key.
 workroom-agent opens the window, workroom the same chats in the terminal.
"""
# Python writes nothing there as long as the folder is the system's; started as root it may have.
DEBIAN_GONE = """#!/bin/sh
set -e
if [ "$1" = remove ] || [ "$1" = purge ]; then rm -rf /opt/workroom-agent; fi
"""


def debian(root: Path, stage: Path, out: Path, desktop: str) -> Path:
    v = version()
    folder = stage / "deb"
    opt, share = folder / "opt" / "workroom-agent", folder / "usr" / "share"
    shutil.copytree(root, opt, symlinks=True, ignore=shutil.ignore_patterns("install-desktop-entry.sh"))
    bundle_marker(opt / "app", "deb", "linux-x64")
    (folder / "usr" / "bin").mkdir(parents=True)
    for name, there in (("workroom", "bin/workroom"), ("workroom-agent", "workroom-agent")):
        os.symlink(f"/opt/workroom-agent/{there}", folder / "usr" / "bin" / name)
    for path, text in ((share / "applications" / "workroom-agent.desktop", desktop.format(exec="/usr/bin/workroom-agent", icon="workroom-agent")),
                       (share / "doc" / "workroom-agent" / "copyright", (GUI / "NOTICE").read_text(encoding="utf-8") + "\n" + (GUI / "LICENSE").read_text(encoding="utf-8"))):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    picture = share / "icons" / "hicolor" / "512x512" / "apps" / "workroom-agent.png"
    picture.parent.mkdir(parents=True)
    shutil.copy2(root / "workroom-agent.png", picture)
    sys.path.insert(0, str(GUI))
    from sim_gui.launch import PACKAGES
    _command, server, desktop_ones, built_in, _font = PACKAGES["debian ubuntu"]  # a font comes with fontconfig there
    # Ubuntu 24.04 and Debian 13 gave these two other names. The new one first: by the old one apt takes another program's there.
    other = {"libglib2.0-0": "libglib2.0-0t64 | libglib2.0-0", "alsa-utils": "libasound2t64 | libasound2"}
    listed = [", ".join(other.get(name, name) for name in names.split()) for names in (f"{server} {desktop_ones}", built_in)]
    size = sum(path.lstat().st_size for path in folder.rglob("*") if path.is_file() or path.is_symlink()) // 1024
    control = folder / "DEBIAN"
    control.mkdir()
    libc = oldest_system(opt, "manylinux")
    said_truly(("packaging/install/install.sh", f"x86_64) least={libc[1]} ;;"))
    (control / "control").write_text(DEBIAN.format(version=v.replace("-", "~"), size=size, libc="{}.{}".format(*libc), needs=listed[0], window=listed[1]),
                                     encoding="utf-8")
    (control / "postrm").write_text(DEBIAN_GONE, encoding="utf-8")
    (control / "postrm").chmod(0o755)
    for path in folder.rglob("*"):  # whatever the build machine's umask is
        if not path.is_symlink():
            path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o100 else 0o644)
    package = out / f"{SLUG}-{v}-linux-x64.deb"
    step(f"Building {package.name}")
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "-z6", "--build", str(folder), str(package)], check=True)
    return package


# The two kinds -------------------------------------------------------------------------------
def full(args) -> list[Path]:
    where = target()
    check_locks()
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
    check_staged(root / "app", args.engine)
    install_packages(python, root / "app" / "agent_sim", stage)
    install_mcp_packages(python, root / "app")
    site = next(runtime.rglob("site-packages"))
    step(f"Left out of Qt what the app never loads: {prune_qt(site) / 1e6:.0f} MB")
    if where.startswith("macos"):
        step(f"Left out the halves for the other processor: {one_half(root, where) / 1e6:.0f} MB")
        step(f"Left out what the frameworks of Qt have twice: {linked_frameworks(root) / 1e6:.0f} MB")
    compile_bytecode(python, site.parent, root)
    bundle_marker(root / "app", "portable", where)  # it tells the app that this Python is its own; each kind below writes its name
    smoke(python, root)
    # What the smoke test and pip left beside the sources (caches of this machine's paths).
    for cache in list((root / "app").rglob("__pycache__")):
        remove(cache)
    compile_bytecode(python, root / "app", root)
    step(f"Left out {scrub_build_paths(root, stage)} files that named the build folder (bytecode, pip's launchers)")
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
    for name in ("network", "browser", "desktop-pilot", "machine-pilot"):
        remove(root / "app" / "mcp-servers" / name / "packages")  # setup installs them
    # The app finds the engine inside its own folder, as in a checkout: app/agent_sim/.
    put_engine(args.engine, root / "app" / "agent_sim")
    check_staged(root / "app", args.engine)
    bundle_marker(root / "app", "source", "any")
    (root / "README.txt").write_text(
        "Workroom Agent (light archive)\n\nNeeds Python 3.11+ and Chrome or Edge.\n\n"
        "Windows:        cd app   then  setup.bat   then  start.bat\n"
        "macOS / Linux:  cd app   then  ./setup.sh  then  ./start.sh\n\n"
        "setup installs the app's and the engine's packages into app/.venv (internet needed once).\n"
        "In a terminal: app/bin/workroom, typed in the folder of your project. Without the window at all, for a\n"
        "server: setup.bat --console / ./setup.sh --console.\n",
        encoding="utf-8")
    out = args.out / f"{SLUG}-{v}-source.zip"
    step(f"Packing {out.name}")
    zip_folder(root, out, f"{SLUG}-{v}")
    if not args.keep_stage:
        remove(stage)
    return [out]


HATCHLING = "hatchling==1.33.0"  # builds the wheels
ABOUT = "AI agents that work in your folders, with the model you choose: a desktop app, and the same chats in your terminal."
PROJECT = """[build-system]
requires = ["{hatchling}"]
build-backend = "hatchling.build"

[project]
name = "{name}"
version = "{version}"
description = {about}
readme = "README.md"
requires-python = ">=3.11"
license = "Apache-2.0"
license-files = ["LICENSE", "NOTICE"]
keywords = ["ai", "agent", "coding-agent", "llm", "llama.cpp", "ollama", "mcp", "desktop", "terminal"]
classifiers = [
    "Development Status :: 4 - Beta",
    "Environment :: Console",
    "Environment :: Web Environment",
    "Intended Audience :: Developers",
    "Operating System :: MacOS",
    "Operating System :: Microsoft :: Windows",
    "Operating System :: POSIX :: Linux",
    "Programming Language :: Python :: 3 :: Only",
    "Topic :: Software Development",
]
dependencies = {needs}
{extras}
[project.urls]
Homepage = "https://github.com/NjProVk/workroom-agent"
Changes = "https://github.com/NjProVk/workroom-agent/blob/main/CHANGELOG.md"
Issues = "https://github.com/NjProVk/workroom-agent/issues"

[project.scripts]
workroom = "sim_gui.launch:terminal"
workroom-agent = "sim_gui.launch:window"
{own}
[tool.hatch.build.targets.wheel]
{what}
"""
ALIASES = ("workroom-agent", "workroom-cli", "workroom-app")  # other names people look for it by; each brings workroom
OWN = {"workroom-cli": "terminal", "workroom-app": "window"}  # uvx runs the command that is called as the package


def project(name: str, v: str, needs: list[str], extras: dict[str, list[str]] | None = None) -> str:
    """pyproject.toml of a package for PyPI. A list or a string is written alike in JSON and in TOML."""
    rows = "".join(f"{extra} = {json.dumps(more, indent=4)}\n" for extra, more in (extras or {}).items())
    return PROJECT.format(hatchling=HATCHLING, name=name, version=v, about=json.dumps("Workroom Agent. " + ABOUT), needs=json.dumps(needs, indent=4),
                          extras=f"\n[project.optional-dependencies]\n{rows}" if rows else "", own=f'{name} = "sim_gui.launch:{OWN[name]}"\n' if name in OWN else "",
                          what='packages = ["sim_gui", "agent_sim"]' if name == "workroom" else "bypass-selection = true")


def wheel(args) -> list[Path]:
    """The packages for PyPI: workroom, and those that bring it under another name. What lies beside the code in a checkout is inside of
    it here (agent_sim/core/own_files.py)."""
    v, lock = version(), lock_module()
    check_locks()
    stage = args.out / "stage-wheel"
    remove(stage)
    made: list[Path] = []
    for name in ("workroom", *ALIASES):
        root = stage / name
        root.mkdir(parents=True)
        copy_tracked(GUI, ("LICENSE", "NOTICE"), root)
        if name == "workroom":
            copy_tracked(GUI, ("sim_gui",), root)
            put_engine(args.engine, root / "agent_sim")
            beside = root / "sim_gui" / "beside"
            copy_tracked(GUI, ("docs",), beside, keep=APP_DOCS.match)
            copy_tracked(GUI, ("mcp-servers",), beside)
            for server, places in lock.SERVERS.items():
                locks = beside / "mcp-servers" / server / "locks"
                locks.mkdir()
                for where in places:
                    shutil.copy2(lock.lock_path(f"mcp-{server}", where), locks / f"{where}.txt")
            own = lock.pinned("wheel")
            extras = {extra: [line for line in lock.pinned(f"wheel-{extra}") if line not in own] for extra in lock.wheel_requirements() if extra}
            shutil.copy2(PACKAGING / "pypi" / "README.md", root / "README.md")
            about = project(name, v, own, extras)
        else:
            (root / "README.md").write_text(f"# {name}\n\nWorkroom Agent. {ABOUT}\n\nThis package brings "
                                            "[workroom](https://pypi.org/project/workroom/) and gives the same commands.\n", encoding="utf-8")
            about = project(name, v, [f"workroom>={v}"])
        (root / "pyproject.toml").write_text(about, encoding="utf-8")
        check_staged(root, args.engine)
        step(f"Building {name} for PyPI")
        subprocess.run([sys.executable, "-m", "build", "--quiet", "--outdir", str(args.out / "pypi"), str(root)], check=True)
        slug = f"{name.replace('-', '_')}-{v}"
        made += [args.out / "pypi" / f"{slug}-py3-none-any.whl", args.out / "pypi" / f"{slug}.tar.gz"]
    if not args.keep_stage:
        remove(stage)
    return made


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=["full", "source", "wheel"])
    parser.add_argument("--engine", type=Path, default=GUI / "agent_sim")
    parser.add_argument("--out", type=Path, default=GUI / "dist")
    parser.add_argument("--keep-stage", action="store_true", help="keep the unpacked folder to look at")
    args = parser.parse_args()
    args.engine, args.out = args.engine.resolve(), args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(PACKAGING))
    made = {"full": full, "source": source, "wheel": wheel}[args.kind](args)
    with (args.out / "SHA256SUMS.txt").open("a", encoding="utf-8") as sums:
        for path in made:
            sums.write(f"{sha256(path)}  {path.name}\n")
    for path in made:
        step(f"Made {path.name} ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
