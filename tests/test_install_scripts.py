"""The lines that install the app from a terminal (packaging/install), against a release that is played: what they fetch, check and put where,
and that nothing is changed when something is wrong. On clean machines they are tried by .github/workflows/install.yml."""
from __future__ import annotations

import hashlib
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import threading
import time

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "packaging" / "install"
LINUX = pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("curl"), reason="Linux, with curl")
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows")


class Releases:
    """GitHub's page of releases, as far as the scripts know it."""

    def __init__(self):
        self.files, self.newest, self.asked = {}, "9.9.9", []
        releases = self

        class Answer(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                path = self.path.removeprefix("/releases")
                releases.asked.append(path)
                if path == "/latest":
                    self.send_response(302)
                    self.send_header("Location", f"/releases/tag/v{releases.newest}")
                    self.end_headers()
                    return
                if path.startswith("/latest/download/"):
                    path = f"/download/v{releases.newest}/" + path.rpartition("/")[2]
                body = b"the page" if path.startswith("/tag/") else releases.files.get(path)
                self.send_response(200 if body is not None else 404)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(body or b"")))
                self.end_headers()
                if self.command == "GET":
                    self.wfile.write(body or b"")

            do_HEAD = do_GET
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.address = f"http://127.0.0.1:{self.server.server_port}/releases"

    def put(self, version, name, body, told=None):
        """told: the sum the release names, when it is another one."""
        self.files[f"/download/v{version}/{name}"] = body
        self.files[f"/download/v{version}/SHA256SUMS.txt"] = (f"{'0' * 64}  other-{name}\n{told or hashlib.sha256(body).hexdigest()}  {name}\n").encode()


@pytest.fixture
def releases():
    made = Releases()
    yield made
    made.server.shutdown()
    made.server.server_close()


# macOS and Linux ---------------------------------------------------------------------------------------------------------------
def archive(version, more=()):
    """The Linux build, as much of it as the script touches. Each program of it writes down that it was called."""
    said = '#!/bin/sh\necho "$(basename "$0") $*" >> "$HOME/said"\n'
    files = {"app/BUNDLE.json": "{}", "runtime/python/bin/python3": said, "install-desktop-entry.sh": said,
             "bin/workroom": f'#!/bin/sh\necho "Workroom Agent {version}"\n', "workroom-agent": said, **dict(more)}
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, text in files.items():
            row = tarfile.TarInfo(f"WorkroomAgent/{name}")
            row.size, row.mode = len(text.encode()), 0o755
            tar.addfile(row, io.BytesIO(text.encode()))
    return out.getvalue()


def line(releases, home, *words, script=None):
    """The line of the README: the script comes through a pipe."""
    said = subprocess.run(["sh", "-s", "--", *words], input=script or (SCRIPTS / "install.sh").read_text(encoding="utf-8"), capture_output=True, text=True, timeout=60,
                          env={"PATH": os.environ["PATH"], "HOME": str(home), "WORKROOM_RELEASES": releases.address})
    return SimpleSaid(said.returncode, said.stdout, said.stderr)


class SimpleSaid:
    def __init__(self, code, out, err):
        self.code, self.out, self.err = code, out, err


@LINUX
def test_the_line_installs_the_newest_version_and_later_replaces_it(releases, tmp_path):
    there = tmp_path / ".local/share/workroom-agent"
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.gz", archive("9.9.9", {"app/old.py": ""}))
    first = line(releases, tmp_path)
    assert first.code == 0, first.err
    assert "Workroom Agent 9.9.9" in first.out and "type: workroom" in first.out and (there / "app/old.py").is_file()
    assert (tmp_path / "said").read_text().splitlines() == ["install-desktop-entry.sh ", "workroom-agent --help"]
    releases.newest = "10.0.0"
    releases.put("10.0.0", "WorkroomAgent-10.0.0-linux-x64.tar.gz", archive("10.0.0"))
    assert line(releases, tmp_path).code == 0 and not (there / "app/old.py").exists()
    assert "10.0.0" in (there / "bin/workroom").read_text() and [one.name for one in there.parent.iterdir()] == ["workroom-agent"]
    assert line(releases, tmp_path, "--version", "v9.9.9").code == 0 and (there / "app/old.py").is_file()


@LINUX
def test_a_file_that_is_not_the_one_named_changes_nothing(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.gz", archive("9.9.9"), told="f" * 64)
    said = line(releases, tmp_path)
    assert said.code == 1 and "not the one the release names" in said.err and not (tmp_path / ".local").exists()
    for words, why in ((["--version", "1.2.3"], "no release 1.2.3"), (["--version"], "needs one"), (["--please"], "does not know --please")):
        said = line(releases, tmp_path, *words)
        assert said.code == 1 and why in said.err and not (tmp_path / ".local").exists()


@LINUX
def test_an_open_app_and_a_folder_of_somebody_elses_are_left_alone(releases, tmp_path):
    there = tmp_path / ".local/share/workroom-agent"
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.gz", archive("9.9.9"))
    there.mkdir(parents=True)
    (there / "letters.txt").write_text("mine")
    said = line(releases, tmp_path)
    assert said.code == 1 and "holds something else" in said.err and (there / "letters.txt").read_text() == "mine"
    assert line(releases, tmp_path, "--uninstall").code == 1 and (there / "letters.txt").is_file()
    shutil.rmtree(there)
    assert line(releases, tmp_path).code == 0
    working = there / "runtime/python/bin/python3"
    working.write_text("#!/bin/sh\nread wait\n")
    app = subprocess.Popen(["sh", str(working), "main.py"], stdin=subprocess.PIPE)
    try:
        for words in ([], ["--uninstall"]):
            said = line(releases, tmp_path, *words)
            assert said.code == 1 and "it is open" in said.err and working.is_file()
    finally:
        app.communicate(b"\n", timeout=10)


@LINUX
def test_the_same_line_takes_it_away_and_leaves_the_chats(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.gz", archive("9.9.9"))
    chats = tmp_path / ".local/share/AgentSim/Agent Sim/sessions.sqlite3"
    chats.parent.mkdir(parents=True)
    chats.write_text("chats")
    assert line(releases, tmp_path).code == 0
    said = line(releases, tmp_path, "--uninstall")
    assert said.code == 0 and "chats and settings are where they were" in said.out and chats.is_file()
    assert not (tmp_path / ".local/share/workroom-agent").exists() and "terminal_command remove" in (tmp_path / "said").read_text()


@LINUX
def test_of_a_script_that_did_not_arrive_whole_nothing_runs(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-linux-x64.tar.gz", archive("9.9.9"))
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


@pytest.fixture(params=["powershell", "pwsh"])
def shell(request):
    if not shutil.which(request.param):
        pytest.skip(f"There is no {request.param} here")
    return request.param


def typed(shell, releases, home, after="", **more):
    """The line of the README in a window of its own, which goes on after it."""
    (home / "Local").mkdir(exist_ok=True)
    command = f"irm {releases.address}/latest/download/install.ps1 | iex; {after}Write-Output 'the window is still there'"
    done = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=100,
                          env={**os.environ, "LOCALAPPDATA": str(home / "Local"), "WORKROOM_RELEASES": releases.address, **more})
    assert "the window is still there" in done.stdout, done.stdout + done.stderr
    return done.stdout


@WINDOWS
def test_the_line_runs_the_installer_of_the_newest_version(shell, releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path))
    releases.files["/download/v9.9.9/install.ps1"] = (SCRIPTS / "install.ps1").read_bytes()
    bin_folder = tmp_path / "Local/Programs/Workroom Agent/bin"
    said = typed(shell, releases, tmp_path, after="Write-Output ('on the PATH: ' + (($env:PATH -split ';') -contains \"$env:LOCALAPPDATA\\Programs\\Workroom Agent\\bin\")); ")
    assert "Workroom Agent 9.9.9 is installed" in said and "on the PATH: True" in said
    assert (bin_folder / "said.txt").read_text() == "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
    assert not list(Path(os.environ["TEMP"]).glob("workroom-install-*"))


@WINDOWS
def test_nothing_is_run_that_the_release_does_not_name(shell, releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path), told="f" * 64)
    releases.files["/download/v9.9.9/install.ps1"] = (SCRIPTS / "install.ps1").read_bytes()
    assert "not the one the release names" in typed(shell, releases, tmp_path)
    assert "There is no release 1.2.3" in typed(shell, releases, tmp_path, WORKROOM_VERSION="1.2.3")
    assert not (tmp_path / "Local/Programs").exists()
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path, 5))
    assert "The installer ended with 5" in typed(shell, releases, tmp_path)


@WINDOWS
def test_it_waits_until_an_open_app_is_closed(releases, tmp_path):
    releases.put("9.9.9", "WorkroomAgent-9.9.9-windows-x64-setup.exe", setup_exe(tmp_path))
    releases.files["/download/v9.9.9/install.ps1"] = (SCRIPTS / "install.ps1").read_bytes()
    runtime = tmp_path / "Local/Programs/Workroom Agent/runtime"
    runtime.mkdir(parents=True)
    shutil.copy2(Path(os.environ["SystemRoot"]) / "System32/PING.EXE", runtime / "app.exe")
    app = subprocess.Popen([str(runtime / "app.exe"), "-n", "120", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    ended = []

    def close():
        time.sleep(8)
        ended.append((runtime.parent / "bin/said.txt").exists())
        app.kill()
    closing = threading.Thread(target=close)
    closing.start()
    said = typed("powershell", releases, tmp_path)
    closing.join()
    assert "It is open. Close it" in said and "is installed" in said and ended == [False]


def test_the_scripts_are_plain_letters_and_name_the_right_release():
    """PowerShell 5 reads what it downloads by the oldest of codings."""
    for name in ("install.sh", "install.ps1"):
        raw = (SCRIPTS / name).read_bytes()
        assert raw.isascii() and b"https://github.com/NjProVk/workroom-agent/releases/latest/download/" + name.encode() in raw
