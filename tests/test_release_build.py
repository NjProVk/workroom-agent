"""What a release file carries: only what git tracks, every file checked whole before it goes out,
nothing that names the folder it was built in, scripts that unpack executable, the guides the app
reads, pinned tools and psutil; an installer that deletes only its own folders, and a console start
that runs no Python from a stranger's folder."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def build_bundle():
    spec = importlib.util.spec_from_file_location("build_bundle_under_test", ROOT / "packaging" / "build_bundle.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path: Path, text: str = "x\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def git(folder: Path, *args: str):
    subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)


def test_a_release_takes_only_the_files_git_tracks(tmp_path, monkeypatch):
    bundle = build_bundle()
    repo = tmp_path / "repo"
    tracked = ["main.py", "README.md", "requirements.txt", "sim_gui/app.py", "themes/dark.css",
               "mcp-servers/network/server.py", "docs/CHANNELS.en.md", "docs/EXTENSIONS.en.md", "docs/GUIDE.en.md",
               "docs/media/demo.gif", "agent_sim/core/stream.py", "agent_sim/main.py", "agent_sim/tools/file_tools.py",
               "agent_sim/tests/test_x.py"]
    for name in tracked:
        write(repo / name)
    write(repo / ".gitignore", "themes/New Text Document.txt\n.env\n*.env\nagent_sim/notes.md\n**/* - Copy.*\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    # Only on this disk: an ignored note and keys, an old copy, a file nobody added yet.
    for name in ("themes/New Text Document.txt", "sim_gui/.env", "mcp-servers/network/prod.env",
                 "agent_sim/core/stream - Copy.py", "agent_sim/notes.md", "sim_gui/draft.py"):
        write(repo / name, "private\n")
    monkeypatch.setattr(bundle, "GUI", repo)
    stage = tmp_path / "stage"
    bundle.put_app(stage)
    bundle.put_engine(repo / "agent_sim", stage / "agent_sim")
    shipped = sorted(path.relative_to(stage).as_posix() for path in stage.rglob("*") if path.is_file())
    assert shipped == sorted(["main.py", "README.md", "requirements.txt", "sim_gui/app.py", "themes/dark.css",
                              "mcp-servers/network/server.py", "docs/CHANNELS.en.md", "docs/EXTENSIONS.en.md",
                              "agent_sim/core/stream.py", "agent_sim/main.py", "agent_sim/tools/file_tools.py"])


def test_an_engine_that_git_does_not_track_is_refused(tmp_path):
    bundle = build_bundle()
    engine = write(tmp_path / "agent_sim" / "core" / "stream.py").parents[1]
    with pytest.raises(SystemExit, match="git"):
        bundle.put_engine(engine, tmp_path / "out")


def test_every_file_that_goes_out_is_checked_whole(tmp_path):
    bundle = build_bundle()
    app = tmp_path / "app"
    write(app / "sim_gui" / "app.py", "def main():\n    return 1\n")
    write(app / "docs" / "CHANNELS.en.md", "# Channels\n")
    bundle.check_staged(app)
    write(app / "themes" / "notes.txt", "ntfy token: " + "tk_" + "k3x9" * 7 + "q\n")
    with pytest.raises(SystemExit, match="themes/notes.txt: looks like a key"):
        bundle.check_staged(app)
    (app / "themes" / "notes.txt").unlink()
    engine = tmp_path / "elsewhere" / "agent_sim"
    write(app / "sim_gui" / "paths.json", '{"engine": "%s"}' % str(engine).replace("\\", "/"))
    with pytest.raises(SystemExit, match="sim_gui/paths.json: names this computer's folders"):
        bundle.check_staged(app, engine)


def test_nothing_in_a_package_names_the_folder_it_was_built_in(tmp_path):
    bundle = build_bundle()
    stage = tmp_path / "stage-x"
    root = stage / "WorkroomAgent"
    named = str(stage).encode("utf-8")
    site = root / "runtime" / "python" / "Lib" / "site-packages"
    bytecode = site / "pkg" / "__pycache__" / "m.cpython-312.pyc"
    script = root / "runtime" / "python" / "bin" / "tool"
    launcher = root / "app" / "mcp-servers" / "network" / "packages" / "Scripts" / "tool.exe"
    source = site / "pkg" / "m.py"
    for path, data in ((bytecode, b"\x00\x00" + named + b"/pkg/m.py"), (script, b"#!" + named + b"/runtime/python/bin/python3\n"),
                       (launcher, b"MZ\x00stub#!\"" + named + b"\\python.exe\"\r\nPK"), (source, b"x = 1\n")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    assert bundle.scrub_build_paths(root, stage) == 3
    assert source.is_file() and not bytecode.exists() and not script.exists() and not launcher.exists()
    write(root / "app" / "settings.json", '{"folder": "%s"}' % str(stage).replace("\\", "\\\\"))
    with pytest.raises(SystemExit, match="app/settings.json"):
        bundle.scrub_build_paths(root, stage)


def test_pip_writes_no_bytecode_that_names_the_build_folder():
    text = (ROOT / "packaging" / "build_bundle.py").read_text(encoding="utf-8")
    assert text.count('"--no-compile"') == 2 and '"compileall"' in text and '"-I", "-B"' in text
    order = [text.index(call) for call in ("compile_bytecode(python, site.parent, root)", "smoke(python, root)", 'compile_bytecode(python, root / "app", root)',
                                           "scrub_build_paths(root, stage)")]
    assert order == sorted(order)


def test_pip_takes_the_files_for_the_oldest_mac_the_build_is_for(monkeypatch):
    pytest.importorskip("pip")
    bundle = build_bundle()
    monkeypatch.setattr(bundle, "target", lambda: "linux-x64")
    assert bundle.pip() == ["-m", "pip"]
    monkeypatch.setattr(bundle, "target", lambda: "macos-arm64")
    # Run for real, on whatever system this is: a pip that finds a newer Mac around it.
    before = "import platform; platform.mac_ver = lambda *_: ('27.1', ('', '', ''), 'arm64'); "
    asks = bundle.pip()[1].replace("sys.argv[0] = 'pip'; runpy.run_module('pip', run_name='__main__', alter_sys=True)",
                                   "from pip._vendor.packaging.tags import mac_platforms; print(*list(mac_platforms())[:3])")
    said = subprocess.run([sys.executable, "-c", before + asks], capture_output=True, text=True, timeout=60)
    assert said.stdout.split()[0] == "macosx_13_0_arm64", said.stderr
    said = subprocess.run([sys.executable, *bundle.pip(), "--version"], capture_output=True, text=True, timeout=60)
    assert said.returncode == 0 and said.stdout.startswith("pip "), said.stderr


def test_a_build_for_a_mac_has_the_half_for_its_processor(tmp_path, monkeypatch):
    bundle = build_bundle()
    both, one, text = (tmp_path / "Qt" / name for name in ("QtCore", "sip.so", "notes.txt"))
    for path, data in ((both, b"\xca\xfe\xba\xbe" + b"\0" * 96), (one, b"\xcf\xfa\xed\xfe" + b"\0" * 46), (text, b"x")):
        write(path, "")
        path.write_bytes(data)
    asked = []

    def lipo(command, **_more):
        asked.append(command[:4])
        Path(command[-1]).write_bytes(b"\xcf\xfa\xed\xfe" + b"\0" * 46)
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(bundle.subprocess, "run", lipo)
    assert bundle.one_half(tmp_path, "macos-arm64") == 50 and asked == [["lipo", str(both), "-thin", "arm64"]]
    assert both.stat().st_size == 50 and sorted(path.name for path in both.parent.iterdir()) == ["QtCore", "notes.txt", "sip.so"]


@pytest.mark.skipif(os.name == "nt", reason="Only a Mac has them, and a link of Windows is another thing")
def test_a_framework_has_nothing_twice(tmp_path):
    for name in ("QtCore", "QtOdd"):
        for place in ("Resources", "Versions/A/Resources"):
            write(tmp_path / f"{name}.framework" / place / "a" / "icudtl.dat", "x" * 90)
        write(tmp_path / f"{name}.framework" / "Versions" / "A" / name, "program")
    write(tmp_path / "QtOdd.framework" / "Resources" / "own.txt", "only here")
    freed = build_bundle().linked_frameworks(tmp_path)
    core = tmp_path / "QtCore.framework"
    assert freed == 90 and (core / "Resources").is_symlink() and (core / "Resources" / "a" / "icudtl.dat").read_text() == "x" * 90
    assert os.readlink(core / "Versions" / "Current") == "A" and not (tmp_path / "QtOdd.framework" / "Resources").is_symlink()


def test_the_oldest_system_is_the_one_every_package_runs_on(tmp_path, monkeypatch):
    """README said macOS 11, and Qt had needed 13 for a year: the app did not open on the two in between."""
    bundle = build_bundle()
    for name, tags in (("PySide6", ["cp310-abi3-macosx_13_0_universal2", "cp310-abi3-manylinux_2_34_x86_64"]), ("pure", ["py3-none-any"]),
                       ("cffi", ["cp312-cp312-macosx_10_9_x86_64", "cp312-cp312-macosx_11_0_arm64", "cp312-cp312-manylinux_2_17_x86_64", "cp312-cp312-manylinux2014_x86_64"])):
        write(tmp_path / "site" / f"{name}-1.0.dist-info" / "WHEEL", "Wheel-Version: 1.0\n" + "".join(f"Tag: {tag}\n" for tag in tags))
    assert bundle.oldest_system(tmp_path, "macosx") == (13, 0) and bundle.oldest_system(tmp_path, "manylinux") == (2, 34)
    write(tmp_path / "README.md", "| macOS 13+ |")
    monkeypatch.setattr(bundle, "GUI", tmp_path)
    bundle.said_truly(("README.md", "macOS 13+"))
    with pytest.raises(SystemExit, match="README.md has to say: macOS 14"):
        bundle.said_truly(("README.md", "macOS 14+"))


def test_what_is_compiled_stays_good_whatever_time_a_file_gets(tmp_path):
    """An installer and an archive for Windows gave every file another time: at the first start all of the packages were compiled anew."""
    module = write(tmp_path / "app" / "pack" / "m.py", "WHERE = (lambda: 1).__code__.co_filename\n")
    build_bundle().compile_bytecode(Path(sys.executable), tmp_path / "app", tmp_path)
    compiled = next((module.parent / "__pycache__").glob("m.*.pyc"))
    raw = compiled.read_bytes()
    assert int.from_bytes(raw[4:8], "little") == 1 and str(tmp_path).encode() not in raw  # by the hash of the source, which nobody asks for
    os.utime(module, (1, 1))
    said = subprocess.run([sys.executable, "-c", "import pack.m; print(pack.m.WHERE)"], cwd=tmp_path / "app", capture_output=True, text=True, timeout=60)
    assert said.returncode == 0 and compiled.read_bytes() == raw


@pytest.mark.skipif(not shutil.which("xz"), reason="xz packs it")
def test_the_programs_of_the_linux_archive_can_be_run(tmp_path):
    folder, out = tmp_path / "app", tmp_path / "app.tar.xz"
    for name in ("workroom-agent", "bin/workroom", "app/notes.txt"):
        write(folder / name, "x")
        (folder / name).chmod(0o644)
    build_bundle().tar_folder(folder, out, "Top")
    with tarfile.open(out, "r:xz") as archive:
        assert {one.name: bool(one.mode & 0o111) for one in archive if one.isfile()} == {"Top/workroom-agent": True, "Top/bin/workroom": True, "Top/app/notes.txt": False}


def test_scripts_unpack_executable_from_an_archive_made_anywhere(tmp_path):
    bundle = build_bundle()
    folder = tmp_path / "app"
    write(folder / "setup.sh", "#!/bin/sh\necho ready\n")
    write(folder / "main.py", "print(1)\n")
    out = tmp_path / "light.zip"
    bundle.zip_folder(folder, out, "Top")
    with zipfile.ZipFile(out) as archive:
        script, code = archive.getinfo("Top/setup.sh"), archive.getinfo("Top/main.py")
        assert script.create_system == 3 and stat.S_ISREG(script.external_attr >> 16)
        assert stat.S_IMODE(script.external_attr >> 16) == 0o755
        assert not stat.S_IMODE(code.external_attr >> 16) & 0o111
        assert archive.read("Top/setup.sh") == (folder / "setup.sh").read_bytes()


def test_the_guides_the_app_reads_go_into_every_build():
    bundle = build_bundle()
    read = set()
    for name in bundle.git_files(ROOT, ("sim_gui",)):
        if name.endswith(".py") and (ROOT / name).is_file():
            read |= set(re.findall(r'"([A-Z_]+\.en\.md)"', (ROOT / name).read_text(encoding="utf-8")))
    assert {"CHANNELS.en.md", "EXTENSIONS.en.md"} <= read
    tracked = bundle.git_files(ROOT, ("docs",))
    for name in read:
        assert f"docs/{name}" in tracked and bundle.APP_DOCS.match(f"docs/{name}"), name
    assert not bundle.APP_DOCS.match("docs/GUIDE.en.md") and not bundle.APP_DOCS.match("docs/media/demo.gif")


def test_the_smoke_test_stops_a_build_whose_guides_are_missing():
    # The build is started once before it is packed (packaging/smoke.py) and asks for both guides
    # over the bridge, as the page does.
    spec = importlib.util.spec_from_file_location("smoke_under_test", ROOT / "packaging" / "smoke.py")
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)

    class Bridge:
        def __init__(self, missing=""):
            self.missing, self.listeners, self.response = missing, [], self

        def connect(self, listener):
            self.listeners.append(listener)

        def request(self, raw):
            method = json.loads(raw)["method"]
            reply = ({"id": method, "result": None, "error": "No such file or directory"} if method == self.missing
                     else {"id": method, "result": "# A guide\n", "error": None})
            for listener in self.listeners:
                listener(json.dumps(reply))

    assert smoke.guides_problem(Bridge()) == ""
    assert "channel_docs" in smoke.guides_problem(Bridge("channel_docs"))
    assert "extension_docs" in smoke.guides_problem(Bridge("extension_docs"))


def test_the_appimage_tools_are_pinned_like_python():
    bundle = build_bundle()
    for url, digest in (bundle.APPIMAGETOOL, bundle.APPIMAGE_RUNTIME):
        assert url.startswith("https://github.com/AppImage/") and "/continuous/" not in url
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
    linux = (ROOT / "packaging" / "build_bundle.py").read_text(encoding="utf-8").split("def linux(", 1)[1]
    assert '"--runtime-file"' in linux


def test_the_package_locks_match_the_requirements():
    # After a requirements file changes: python packaging/lock.py, and commit packaging/locks/.
    lock = build_bundle().lock_module()
    assert lock.stale() == []
    for what in lock.inputs():
        for where in lock.systems(what):
            text = lock.lock_path(what, where).read_text(encoding="utf-8")
            pins = [line for line in text.splitlines() if "==" in line and not line.lstrip().startswith("#")]
            # Every package pinned, every pin with the sha256 of its files, no path of this computer. The package for PyPI names
            # what it needs in its own description, where there is no place for a sha256: the index has them.
            assert pins and (where == "any" or text.count("--hash=sha256:") >= len(pins)), (what, where)
            assert str(Path.home()).replace("\\", "/").lower() not in text.replace("\\", "/").lower()


def test_a_version_has_to_be_out_for_some_days_before_a_build_takes_it():
    from datetime import datetime, timezone
    lock = build_bundle().lock_module()
    now = datetime(2026, 12, 28, 22, 0, tzinfo=timezone.utc)
    assert lock.until(False, now) == ["--exclude-newer", "2026-12-25T22:00:00Z"] and lock.until(True, now) == []


def test_a_lock_made_from_other_requirements_stops_the_build(monkeypatch):
    bundle = build_bundle()
    lock = bundle.lock_module()
    inputs = lock.inputs()
    monkeypatch.setattr(lock, "inputs", lambda: {**inputs, "bundle": [*inputs["bundle"], "newpackage>=1"]})
    assert lock.stale() == [lock.lock_path("bundle", where).relative_to(ROOT).as_posix() for where in lock.PLATFORMS]
    with pytest.raises(SystemExit, match="packaging/lock.py"):
        bundle.check_locks()


def test_the_builds_install_only_the_locked_packages(tmp_path, monkeypatch):
    bundle = build_bundle()
    lock = bundle.lock_module()
    calls = []
    monkeypatch.setattr(bundle, "run_bundled", lambda python, *args, **options: calls.append(args))
    monkeypatch.setattr(bundle, "target", lambda: "linux-x64")
    bundle.install_packages(Path("python"), ROOT / "agent_sim", tmp_path)
    app = tmp_path / "app"
    for name in ("network", "browser", "desktop-pilot", "machine-pilot"):
        write(app / "mcp-servers" / name / "requirements.txt", "x\n")
    bundle.install_mcp_packages(Path("python"), app)
    expected = [lock.lock_path("bundle", "linux-x64")] + [lock.lock_path(f"mcp-{name}", "linux-x64")
                                                       for name in ("network", "browser", "desktop-pilot", "machine-pilot")]
    assert [Path(args[args.index("-r") + 1]) for args in calls] == expected
    # Each file checked against the lock's sha256, wheels only, nothing the lock does not name.
    for args in calls:
        assert {"--require-hashes", "--only-binary=:all:", "--no-deps"} <= set(args)


def test_the_builds_carry_psutil():
    # Without it the engine finds nothing a command left running on macOS and Linux.
    bundle = build_bundle()
    assert any(re.match(r"psutil\b", line) for line in bundle.bundle_requirements(ROOT / "agent_sim"))


def test_the_installer_deletes_only_its_own_folders():
    script = (ROOT / "packaging" / "windows" / "workroom-agent.iss").read_text(encoding="utf-8")
    sections = dict(re.findall(r"(?ms)^\[(\w+)\]\r?\n(.*?)(?=^\[|\Z)", script))
    uninstall = [line for line in sections["UninstallDelete"].splitlines() if line.startswith("Type:")]
    assert uninstall == ['Type: filesandordirs; Name: "{app}\\app"', 'Type: filesandordirs; Name: "{app}\\runtime"',
                         'Type: dirifempty; Name: "{app}\\bin"', 'Type: dirifempty; Name: "{app}"']
    install = [line for line in sections["InstallDelete"].splitlines() if line.startswith("Type:")]
    assert len(install) == 2 and all(line.endswith("; Check: InstalledHereBefore") for line in install)
    assert "UninstallLogMode=overwrite" in sections["Setup"]
    app_id = re.search(r"^AppId=\{\{([0-9A-F-]{36})\}", script, re.M).group(1)
    code = sections["Code"]
    assert f"Uninstall\\{{{app_id}}}_is1'" in code
    assert "function InstalledHereBefore: Boolean;" in code and "function NextButtonClick(CurPageID: Integer): Boolean;" in code
    assert "FolderHoldsOtherFiles=" in sections["CustomMessages"]


def test_the_installer_puts_the_command_on_the_path_and_takes_it_off_again():
    script = (ROOT / "packaging" / "windows" / "workroom-agent.iss").read_text(encoding="utf-8-sig")
    sections = dict(re.findall(r"(?ms)^\[(\w+)\]\r?\n(.*?)(?=^\[|\Z)", script))
    module = (ROOT / "sim_gui" / "services" / "terminal_command.py").read_text(encoding="utf-8")
    assert '"add": add, "remove": remove' in module
    [add] = [line for line in sections["Run"].splitlines() if line.startswith("Filename:") and "terminal_command" in line]
    [remove] = [line for line in sections["UninstallRun"].splitlines() if line.startswith("Filename:") and "terminal_command" in line]
    assert "sim_gui.services.terminal_command add" in add and add.endswith("Tasks: terminal") and "terminal_command remove" in remove
    assert 'WorkingDir: "{app}\\app"' in add and 'WorkingDir: "{app}\\app"' in remove
    # Asked in the installer's language, each of them.
    for language in re.findall(r'^Name: "(\w+)"', sections["Languages"], re.M):
        assert language == "en" or f"\n{language}.TerminalCommand=" in sections["CustomMessages"]


def test_the_installer_is_tried_on_the_build_machine_and_nowhere_else():
    script = (ROOT / "packaging" / "windows" / "try_installer.ps1").read_text(encoding="utf-8")
    first = next(line for line in script.splitlines() if line.startswith("if "))
    assert first.startswith("if (-not $env:GITHUB_ACTIONS) { throw ") and script.index(first) < script.index("Invoke-Quiet $Setup")
    assert "packaging\\windows\\try_installer.ps1" in (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def test_the_light_archive_has_the_command_and_it_runs_where_it_is_unpacked(tmp_path):
    bundle = build_bundle()
    app = tmp_path / "source" / "app"
    bundle.put_app(app, bundle.SOURCE_EXTRA)
    assert {"workroom", "workroom.cmd"} == {path.name for path in (app / "bin").iterdir()} and (app / "requirements-terminal.txt").is_file()
    bundle.zip_folder(app.parent, tmp_path / "light.zip", "WorkroomAgent")
    with zipfile.ZipFile(tmp_path / "light.zip") as archive:
        modes = {name: archive.getinfo(f"WorkroomAgent/app/{name}").external_attr >> 16 & 0o777 for name in ("bin/workroom", "setup.sh")}
    assert modes == {"bin/workroom": 0o755, "setup.sh": 0o755}


@pytest.mark.skipif(sys.platform == "win32", reason="a shell script")
@pytest.mark.parametrize("called, words", [("/home/me/.local/bin/workroom", ["--terminal", "fix it"]), ("./WorkroomAgent-0.12.0-linux-x64.AppImage", ["fix it"]), (None, ["fix it"])])
def test_the_appimage_opens_in_the_terminal_when_called_by_the_commands_name(tmp_path, called, words):
    write(tmp_path / "AppRun", build_bundle().APPRUN)
    write(tmp_path / "runtime" / "python" / "bin" / "python3", '#!/bin/sh\nfor one in "$@" "ARGV0=${ARGV0-none}"; do printf "%s|" "$one"; done\n')
    for name in ("AppRun", "runtime/python/bin/python3"):
        (tmp_path / name).chmod(0o755)
    environment = {**{name: value for name, value in os.environ.items() if name != "ARGV0"}, **({"ARGV0": called} if called else {})}
    done = subprocess.run([str(tmp_path / "AppRun"), "fix it"], env=environment, capture_output=True, text=True, timeout=30)
    assert done.stdout.split("|")[:-1] == ["-E", "-s", f"{tmp_path}/app/main.py", *words, "ARGV0=none"], done.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe looks in the current folder first")
def test_the_console_start_runs_no_python_from_the_folder_it_is_started_in(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    shutil.copy2(ROOT / "start-cli.bat", app / "start-cli.bat")
    write(app / "main.py", "import sys\nprint('MAIN', *sys.argv[1:])\n")
    project = tmp_path / "someone-elses-project"
    write(project / "python.cmd", "@echo HIJACKED\r\n")
    system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    env = {key: value for key, value in os.environ.items() if key.lower() != "nodefaultcurrentdirectoryinexepath"}
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), system])
    done = subprocess.run(["cmd", "/c", str(app / "start-cli.bat"), "--help"], cwd=project, env=env, capture_output=True,
                          text=True, timeout=120)
    assert "HIJACKED" not in done.stdout and "MAIN --cli --help" in done.stdout, done.stdout + done.stderr
    env["PATH"] = system
    done = subprocess.run(["cmd", "/c", str(app / "start-cli.bat")], cwd=project, env=env, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 1 and "Run setup.bat first" in done.stderr and "HIJACKED" not in done.stdout
