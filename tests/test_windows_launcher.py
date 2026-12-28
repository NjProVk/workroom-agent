"""workroom.exe of the Windows builds (packaging/windows/terminal.c), compiled here and tried with a Python that tells what it got.

It needs a C compiler: cl on PATH, or one named in WORKROOM_CC, for example "zig cc -target x86_64-windows-gnu -municode".
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time

import psutil
import pytest

SOURCE = Path(__file__).resolve().parents[1] / "packaging" / "windows" / "terminal.c"
COMPILER = os.environ.get("WORKROOM_CC") or ("cl" if shutil.which("cl") else "")
pytestmark = pytest.mark.skipif(os.name != "nt" or not COMPILER, reason="a C compiler for Windows")

TELLS = r"""
import json, os, signal, subprocess, sys, time
what = sys.argv[2] if len(sys.argv) > 2 else ""
if what == "told":
    print(json.dumps([sys.argv[1:], os.getcwd(), sys.flags.ignore_environment, sys.stdin.read()]))
    print("aside", file=sys.stderr)
    sys.exit(7)
if what == "waits":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=subprocess.CREATE_NO_WINDOW)
    print(os.getpid(), child.pid, flush=True)
    try:
        time.sleep(60)
    except KeyboardInterrupt:
        print("stopped in its own time", flush=True)
        time.sleep(.5)
        sys.exit(130)
"""


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    """<a folder with a space>/bin/workroom.exe, with runtime/python and app/main.py beside it as in a build."""
    home = tmp_path_factory.mktemp("build") / "Workroom Agent"
    for folder in ("bin", "app", "runtime/python"):
        (home / folder).mkdir(parents=True)
    out = home / "bin" / "workroom.exe"
    command = [*shlex.split(COMPILER, posix=False), str(SOURCE)]
    command += ["/nologo", "/O2", f"/Fe:{out}", f"/Fo:{home / 'terminal.obj'}"] if Path(command[0]).stem.lower() == "cl" else ["-O2", "-o", str(out)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    (home / "app" / "main.py").write_text(TELLS, encoding="utf-8")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(home / "venv")], check=True, timeout=120)
    shutil.copy2(home / "venv" / "Scripts" / "python.exe", home / "runtime" / "python" / "python.exe")
    shutil.copy2(home / "venv" / "pyvenv.cfg", home / "runtime" / "python" / "pyvenv.cfg")
    return out


@pytest.mark.parametrize("words", [
    ["fix the tests"], [""], ["100%", "%PATH%", "%~dp0"], ['say "hi" to a&b | c > d', "^x", "(c)"], ["Привет, ціна 100 ₴", "日本語 🙂"],
    ["trailing\\", "a b\\"], ["two\nlines"], ["npm *", "$HOME", "!x!"]])
def test_the_words_the_folder_the_input_and_the_exit_code_go_through(program, tmp_path, words):
    done = subprocess.run([str(program), "told", *words], cwd=tmp_path, input="from a pipe: ₴".encode(), capture_output=True, timeout=60,
                          env={**os.environ, "PYTHONHOME": "", "PYTHONPATH": str(tmp_path)})
    assert done.returncode == 7 and done.stderr.strip() == b"aside"
    told, folder, alone, given = json.loads(done.stdout)
    assert told == ["--terminal", "told", *words] and folder == str(tmp_path) and alone == 1 and given.startswith("from a pipe: ")


def test_what_stands_before_its_name_is_not_taken_for_a_word(program, tmp_path):
    """As cmd passes it on: the name without quotes and without the .exe, and a space more than needed."""
    done = subprocess.run(f'workroom   told  "a b"', executable=str(program), cwd=tmp_path, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    assert json.loads(done.stdout)[0] == ["--terminal", "told", "a b"]


def gone(pid, seconds=10):
    until = time.monotonic() + seconds
    while psutil.pid_exists(pid) and time.monotonic() < until:
        time.sleep(.05)
    return not psutil.pid_exists(pid)


def test_ended_from_outside_it_takes_its_python_along_and_not_what_that_has_started(program, tmp_path):
    shell = subprocess.Popen([str(program), "waits"], cwd=tmp_path, stdout=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    python, child = map(int, shell.stdout.readline().split())
    try:
        shell.kill()
        assert gone(python) and psutil.pid_exists(child)
    finally:
        if psutil.pid_exists(child):
            psutil.Process(child).kill()


def test_ctrl_c_is_the_apps_to_answer_and_its_exit_code_is_waited_for(program, tmp_path):
    # A console of its own, unseen: the Ctrl+C of this check reaches nobody else. Whoever runs the checks in a process group of their
    # own has Ctrl+C switched off, and so have all they start: it is switched on again first.
    helper = ("import ctypes, os, signal, subprocess, sys\n"
              "ctypes.windll.kernel32.SetConsoleCtrlHandler(None, 0)\n"
              "shell = subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE, text=True)\n"
              "python, child = shell.stdout.readline().split()\n"
              "signal.signal(signal.SIGINT, lambda *_: None)\n"
              "os.kill(0, signal.CTRL_C_EVENT)\n"
              "try:\n"
              "    said, _ = shell.communicate(timeout=20)\n"
              "    print(shell.returncode, said.strip())\n"
              "except subprocess.TimeoutExpired:\n"
              "    print('it did not end')\n"
              "    subprocess.run(['taskkill', '/f', '/pid', python], capture_output=True)\n"
              "subprocess.run(['taskkill', '/f', '/pid', child], capture_output=True)\n")
    done = subprocess.run([sys.executable, "-c", helper, str(program), "waits"], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    assert done.stdout.strip() == "130 stopped in its own time", done.stderr
