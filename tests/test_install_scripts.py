"""The lines that install the app from a terminal (packaging/install), against a release that is played: what they fetch, check and put where,
and that nothing is changed when something is wrong. On clean machines they are tried by .github/workflows/install.yml."""
from __future__ import annotations

import importlib.util
import io
import os
from pathlib import Path
import plistlib
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "packaging" / "install"
spec = importlib.util.spec_from_file_location("release_here", SCRIPTS / "release_here.py")
release_here = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_here)
LINUX = pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("curl"), reason="Linux, with curl")
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows")


@pytest.fixture
def releases():
    made = release_here.Releases()
    made.newest = "9.9.9"
    threading.Thread(target=made.server.serve_forever, daemon=True).start()
    yield made
    made.server.shutdown()
    made.server.server_close()


# macOS and Linux ---------------------------------------------------------------------------------------------------------------
def archive(version, more=(), top="WorkroomAgent"):
    """The Linux build, as much of it as the script touches. Each program of it writes down that it was called."""
    said = '#!/bin/sh\necho "$(basename "$0") $*" >> "$HOME/said"\n'
    files = {"app/BUNDLE.json": "{}", "runtime/python/bin/python3": said, "install-desktop-entry.sh": said,
             "bin/workroom": f'#!/bin/sh\necho "Workroom Agent {version}"\n', "workroom-agent": said, **dict(more)}
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:xz") as tar:
        for name, text in files.items():
            row = tarfile.TarInfo(f"{top}/{name}")
            row.size, row.mode = len(text.encode()), 0o755
            tar.addfile(row, io.BytesIO(text.encode()))
    return out.getvalue()


def around(releases, home, wait="600", first="", path=""):
    """What the script finds around it. first: a folder of programs that are found before the system's; path: one that is there in their place."""
    return {"PATH": str(path) if path else f"{first}:{os.environ['PATH']}" if first else os.environ["PATH"], "HOME": str(home), "WORKROOM_RELEASES": releases.address, "WORKROOM_WAIT": wait}


def line(releases, home, *words, script=None, **more):
    """The line of the README: the script comes through a pipe."""
    said = subprocess.run(["sh", "-s", "--", *words], input=script or (SCRIPTS / "install.sh").read_text(encoding="utf-8"), capture_output=True, text=True, timeout=60,
                          env=around(releases, home, **more))
    return SimpleSaid(said.returncode, said.stdout, said.stderr)


def program(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + text + "\n")
    path.chmod(0o755)


class SimpleSaid:
    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err


@LINUX
def test_the_line_installs_the_newest_version_and_later_replaces_it(releases, tmp_path):
    there = tmp_path / ".local/share/workroom-agent"
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9", {"app/old.py": ""}))
    first = line(releases, tmp_path)
    assert first.code == 0, first.err
    assert "Workroom Agent 9.9.9" in first.out and "type: workroom" in first.out and (there / "app/old.py").is_file()
    assert (tmp_path / "said").read_text().splitlines() == ["install-desktop-entry.sh ", "workroom-agent --libraries"]
    releases.newest = "10.0.0"
    releases.put("10.0.0", "WorkroomAgent-10.0.0-linux-x64.tar.xz", archive("10.0.0"))
    assert line(releases, tmp_path).code == 0 and not (there / "app/old.py").exists()
    assert "10.0.0" in (there / "bin/workroom").read_text() and [one.name for one in there.parent.iterdir()] == ["workroom-agent"]
    assert line(releases, tmp_path, "--version", "v9.9.9").code == 0 and (there / "app/old.py").is_file()


@LINUX
def test_a_file_that_is_not_the_one_named_changes_nothing(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"), told="f" * 64)
    said = line(releases, tmp_path)
    assert said.code == 1 and "not the one the release names" in said.err and not (tmp_path / ".local").exists()
    for words, why in ((["--version", "1.2.3"], "no release 1.2.3"), (["--version"], "needs one"), (["--please"], "does not know --please")):
        said = line(releases, tmp_path, *words)
        assert said.code == 1 and why in said.err and not (tmp_path / ".local").exists()

    class Cut(bytes):
        def __len__(self):  # what is told of its size, and not what comes
            return 1_000_000
    releases.files["/download/v9.9.9/WorkroomAgent-9.9.9-linux-x64.tar.xz"] = Cut(archive("9.9.9"))
    said = line(releases, tmp_path)
    assert said.code == 1 and "the download did not finish" in said.err and not (tmp_path / ".local").exists()


@LINUX
def test_a_curl_that_may_not_write_everywhere_brings_it_all_the_same(releases, tmp_path):
    """Ubuntu offers the curl of its snap first, and that one has a /tmp of its own."""
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    program(tmp_path / "bin/curl", f'''for word; do case "$word" in /tmp/*) echo "curl: (23) Failure writing output to destination" >&2; exit 23 ;; esac; done
exec {shutil.which("curl")} "$@"''')
    said = line(releases, tmp_path, first=tmp_path / "bin")
    assert said.code == 0 and (tmp_path / ".local/share/workroom-agent/bin/workroom").is_file(), said.err


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("wget"), reason="Linux, with wget")
def test_without_curl_wget_brings_it(releases, tmp_path):
    """A Debian or an Ubuntu has wget from the beginning, and no curl."""
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    (tmp_path / "programs").mkdir()
    for name in ("sh", "wget", "basename", "cat", "cut", "getconf", "grep", "head", "mkdir", "mktemp", "mv", "ps", "rm", "sed", "sha256sum", "sleep", "tail", "tar", "tr", "uname", "xz"):
        (tmp_path / "programs" / name).symlink_to(shutil.which(name))
    said = line(releases, tmp_path, path=tmp_path / "programs")
    assert said.code == 0 and "Workroom Agent 9.9.9" in said.out and (tmp_path / ".local/share/workroom-agent/bin/workroom").is_file(), said.err


@LINUX
@pytest.mark.parametrize("name", ["me", "c++ [me] (home", "дім", "a link to another disk"])
def test_it_waits_for_an_open_app_and_leaves_a_folder_of_somebody_elses_alone(releases, tmp_path, name):
    home = tmp_path / name
    if "link" in name:
        (tmp_path / "disk").mkdir()
        home.symlink_to(tmp_path / "disk")
    there = home / ".local/share/workroom-agent"
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    there.mkdir(parents=True)
    (there / "letters.txt").write_text("mine")
    said = line(releases, home)
    assert said.code == 1 and "holds something else" in said.err and (there / "letters.txt").read_text() == "mine"
    assert line(releases, home, "--uninstall").code == 1 and (there / "letters.txt").is_file()
    shutil.rmtree(there)
    assert line(releases, home).code == 0
    working = there / "runtime/python/bin/python3"
    working.write_text("#!/bin/sh\nread wait\n")
    app = subprocess.Popen(["sh", str(working.resolve()), "main.py"], stdin=subprocess.PIPE)  # by the place itself, as its start scripts do
    for words in ([], ["--uninstall"]):
        said = line(releases, home, *words, wait="1")
        assert said.code == 1 and "It is open. Close it" in said.out and "still open" in said.err and "read wait" in working.read_text()
    closing = threading.Timer(3, app.communicate, [b"\n"])
    closing.start()
    said = line(releases, home)
    closing.join()
    assert said.code == 0 and "It is open. Close it" in said.out and "read wait" not in working.read_text()


@LINUX
@pytest.mark.parametrize("stopped", ["while it unpacks", "never"])
def test_a_terminal_that_is_closed_meanwhile_leaves_nothing_behind(releases, tmp_path, stopped):
    """The app unpacked is more than a gigabyte, in a folder that nobody would look into."""
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    program(tmp_path / "bin/tar", f'{shutil.which("tar")} "$@"; touch "$HOME/unpacked"; {"sleep 30" if stopped != "never" else ""}')
    (tmp_path / "tmp").mkdir()
    typed_in = subprocess.Popen(["sh", "-s"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                                env={**around(releases, tmp_path, first=tmp_path / "bin"), "TMPDIR": str(tmp_path / "tmp")})
    typed_in.stdin.write((SCRIPTS / "install.sh").read_bytes())
    typed_in.stdin.close()
    if stopped != "never":
        end = time.monotonic() + 30
        while not (tmp_path / "unpacked").exists() and time.monotonic() < end:
            time.sleep(.05)
        os.killpg(typed_in.pid, signal.SIGHUP)
    code = typed_in.wait(timeout=30)
    left = [one.name for folder in (".local/share", "tmp") for one in (tmp_path / folder).iterdir()]
    assert (code, left) == ((129, []) if stopped != "never" else (0, ["workroom-agent"]))


@LINUX
@pytest.mark.parametrize("machine, libc, words, container", [
    ("x86_64", "glibc 2.31", "x86_64, glibc 2.31); on Ubuntu 22.04, Debian 12, Fedora 35 and newer it does", True), ("x86_64", "", "x86_64, no glibc", True),
    ("aarch64", "glibc 2.36", "glibc 2.36); with uv it does on Ubuntu 24.04, Debian 13, Fedora 40 and newer", True), ("aarch64", "glibc 2.39", "uv tool install workroom", False),
    ("armv7l", "glibc 2.41", "there is none for this processor (armv7l)", False), ("x86_64", "glibc 2.34", "", False)])
def test_a_linux_it_does_not_run_on_is_told_of_a_way_that_works_there(releases, tmp_path, machine, libc, words, container):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    program(tmp_path / "bin/uname", f'[ "$1" = -m ] && echo {machine} || echo Linux')
    program(tmp_path / "bin/getconf", f'[ -n "{libc}" ] && echo "{libc}"')
    said = line(releases, tmp_path, first=tmp_path / "bin")
    assert said.code == bool(words) and words in said.err, said.err
    if words:
        assert releases.asked == [] and ("docker run -it --rm --user \"$(id -u):$(id -g)\" -v \"$PWD:/work\"" in said.err) is container and ("Debian 12" in said.err) is (machine == "x86_64")


@LINUX
def test_a_name_that_is_taken_stops_nothing_but_the_command(releases, tmp_path):
    """pip install --user has put a program there. The app is in its place all the same, and is told by its own one."""
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9", {"install-desktop-entry.sh": "#!/bin/sh\nexit 1\n"}))
    said = line(releases, tmp_path)
    assert said.code == 0 and f"type: '{tmp_path}/.local/share/workroom-agent/bin/workroom'" in said.out and "--libraries" in (tmp_path / "said").read_text(), said.err


@LINUX
def test_the_same_line_takes_it_away_and_leaves_the_chats(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    chats = tmp_path / ".local/share/AgentSim/Agent Sim/sessions.sqlite3"
    chats.parent.mkdir(parents=True)
    chats.write_text("chats")
    assert line(releases, tmp_path).code == 0
    said = line(releases, tmp_path, "--uninstall")
    assert said.code == 0 and "chats and settings are where they were" in said.out and chats.is_file()
    assert not (tmp_path / ".local/share/workroom-agent").exists() and "terminal_command remove" in (tmp_path / "said").read_text()


@LINUX
def test_a_place_in_the_menu_goes_with_the_copy_that_it_opens(releases, tmp_path):
    """Settings -> About of a copy from uv has put that one there since."""
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    entry = tmp_path / ".local/share/applications/workroom-agent.desktop"
    for opens, stays in ((f'"{tmp_path}/.local/share/workroom-agent/workroom-agent"', False), ("/home/me/.local/share/uv/tools/workroom/bin/python -P -m sim_gui", True)):
        assert line(releases, tmp_path).code == 0
        entry.parent.mkdir(exist_ok=True)
        entry.write_text(f"[Desktop Entry]\nExec={opens}\n")
        assert line(releases, tmp_path, "--uninstall").code == 0 and entry.exists() is stays


@LINUX
@pytest.mark.parametrize("system, code", [("11.7.10", 1), ("13.6", 0)])
def test_a_mac_that_is_too_old_is_told_so_and_nothing_is_changed(releases, tmp_path, system, code):
    """Played on Linux: a Mac has these programs, and none that reads the least system out of the app on macOS 11."""
    app = {"Info.plist": plistlib.dumps({"CFBundleName": "Workroom Agent", "LSMinimumSystemVersion": "13.0"}).decode(), "Resources/app/BUNDLE.json": "{}",
           "Resources/bin/workroom": "#!/bin/sh\necho 'Workroom Agent 9.9.9'\n", "Resources/runtime/python/bin/python3": "#!/bin/sh\nexit 1\n"}
    releases.put("9.9.9", "WorkroomAgent-9.9.9-macos-x64.tar.xz", archive("9.9.9", app, "Workroom Agent.app/Contents"))
    program(tmp_path / "bin/uname", '[ "$1" = -m ] && echo x86_64 || echo Darwin')
    program(tmp_path / "bin/sw_vers", f"echo {system}")
    said = line(releases, tmp_path, first=tmp_path / "bin")
    there = tmp_path / "Applications/Workroom Agent.app"
    assert said.code == code and there.is_dir() is (code == 0) and ("needs macOS 13 or newer, and this is 11.7.10" in said.err) is bool(code), said.err
    assert [one.name for one in (tmp_path / "Applications").iterdir()] == ([] if code else [there.name])
    if not code:  # the name workroom could not be had here
        assert (tmp_path / ".local/state/workroom-agent/installed").read_text().strip() == str(there) and f"type: '{there}/Contents/Resources/bin/workroom'" in said.out


@LINUX
def test_of_a_script_that_did_not_arrive_whole_nothing_runs(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.xz", archive("9.9.9"))
    whole = (SCRIPTS / "install.sh").read_text(encoding="utf-8")
    for share in (.3, .6, .9, .98):
        line(releases, tmp_path, script=whole[:int(len(whole) * share)])
    assert releases.asked == [] and not (tmp_path / ".local").exists()


# Windows ---------------------------------------------------------------------------------------------------------------------------
SETUP = r"""using System; using System.IO;
class Setup { static int Main(string[] words) {
  string there = Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"), @"Programs\Workroom Agent\bin");
  Directory.CreateDirectory(there); File.WriteAllText(Path.Combine(there, "said.txt"), string.Join(" ", words)); return CODE; } }"""


def setup_exe(folder, code=0):
    source, made = folder / f"setup{code}.cs", folder / f"setup{code}.exe"
    source.write_text(SETUP.replace("CODE", str(code)))
    csc = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(csc), "/nologo", f"/out:{made}", str(source)], check=True, capture_output=True, timeout=60)
    return made.read_bytes()


X86 = str(Path(os.environ.get("SystemRoot", "")) / "SysWOW64/WindowsPowerShell/v1.0/powershell.exe")  # it stands in the Start menu too
WAS_THERE = "function Get-ItemProperty { [pscustomobject]@{ 'Inno Setup: App Path' = \"$env:LOCALAPPDATA\\Programs\\Workroom Agent\" } }; "  # what the installer has written of itself


@pytest.fixture(params=["powershell", "pwsh"])
def shell(request):
    return found(request.param)


def found(shell):
    if not shutil.which(shell):
        pytest.skip(f"There is no {shell} here")
    return shell


def typed(shell, releases, home, before="", after="", **more):
    """The line of the README in a window of its own, which goes on after it. before: what that window has heard already."""
    (home / "Local").mkdir(exist_ok=True)
    releases.files["/download/v9.9.9/install.ps1"] = (SCRIPTS / "install.ps1").read_bytes()
    command = f"{before}irm {releases.address}/latest/download/install.ps1 | iex; {after}Write-Output 'the window is still there'"
    done = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=100,
                          env={**os.environ, "LOCALAPPDATA": str(home / "Local"), "WORKROOM_RELEASES": releases.address, "WORKROOM_TRIAL": "1", **more})
    assert "the window is still there" in done.stdout, done.stdout + done.stderr
    return done.stdout


@WINDOWS
def test_the_line_runs_the_installer_of_the_newest_version(shell, releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path))
    bin_folder = tmp_path / "Local/Programs/Workroom Agent/bin"
    said = typed(shell, releases, tmp_path, after="Write-Output ('on the PATH: ' + (($env:PATH -split ';') -contains \"$env:LOCALAPPDATA\\Programs\\Workroom Agent\\bin\")); ")
    assert "Workroom Agent 9.9.9 is installed" in said and "on the PATH: True" in said
    assert (bin_folder / "said.txt").read_text() == "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
    assert not list(Path(os.environ["TEMP"]).glob("workroom-install-*"))


@WINDOWS
def test_nothing_is_run_that_the_release_does_not_name(shell, releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path), told="f" * 64)
    assert "not the one the release names" in typed(shell, releases, tmp_path)
    assert "There is no release 1.2.3" in typed(shell, releases, tmp_path, WORKROOM_VERSION="1.2.3")
    assert not (tmp_path / "Local/Programs").exists()
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path, 5))
    assert "The installer ended with 5" in typed(shell, releases, tmp_path)


@WINDOWS
@pytest.mark.parametrize("which", ["powershell", "pwsh", pytest.param(X86, id="powershell of 32 bits")])
def test_it_waits_until_an_open_app_is_closed(releases, tmp_path, which):
    shell = found(which)
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path))
    python = tmp_path / "Local/Programs/Workroom Agent/runtime/python"
    python.mkdir(parents=True)
    shutil.copy2(Path(os.environ["SystemRoot"]) / "System32/PING.EXE", python / "pythonw.exe")
    app = subprocess.Popen([str(python / "pythonw.exe"), "-n", "120", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    ended = []

    def close():
        time.sleep(8)
        ended.append((python.parents[1] / "bin/said.txt").exists())
        app.kill()
    closing = threading.Thread(target=close)
    closing.start()
    try:
        said = typed(shell, releases, tmp_path, before=WAS_THERE, WORKROOM_TRIAL="")
    finally:
        app.kill()
        closing.join()
    assert "It is open. Close it" in said and "is installed" in said and ended == [False]


@WINDOWS
def test_a_folder_with_other_files_is_told_of_before_anything_is_fetched(releases, tmp_path):
    """What an uninstaller has left there, for a terminal was still open: the installer does not go into such a folder, and says nothing."""
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path))
    left = tmp_path / "Local/Programs/Workroom Agent/bin/workroom.exe"
    left.parent.mkdir(parents=True)
    left.write_bytes(b"")
    said = typed("powershell", releases, tmp_path)
    assert f"{left.parents[1]} holds other files" in said and "is installed" not in said and not any("setup.exe" in one for one in releases.asked)
    assert "is installed" in typed("powershell", releases, tmp_path, before=WAS_THERE, WORKROOM_TRIAL="")  # its own files are no others
    gone = next(f"{letter}:" for letter in "ZYXWVUTSRQP" if not Path(f"{letter}:/").exists())  # what is wrong with a disk that was taken away the installer says
    assert "is installed" in typed("powershell", releases, tmp_path, before=WAS_THERE.replace("$env:LOCALAPPDATA", gone), WORKROOM_TRIAL="")


@WINDOWS
def test_a_window_that_is_strict_about_names_has_it_too(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path))
    said = typed("powershell", releases, tmp_path, before="Set-StrictMode -Version Latest; ", after="try { $null.nothing } catch { 'strict as before' }; ")
    assert "is installed" in said and "strict as before" in said


def test_the_scripts_are_plain_letters_and_name_the_right_release():
    """PowerShell 5 reads what it downloads by the oldest of codings."""
    for name in ("install.sh", "install.ps1"):
        raw = (SCRIPTS / name).read_bytes()
        assert raw.isascii() and b"https://github.com/NjProVk/workroom-agent/releases/latest/download/" + name.encode() in raw
